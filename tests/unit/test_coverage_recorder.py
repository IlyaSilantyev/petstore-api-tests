"""Coverage recorder (brief M2.4 section 1): ``CallRecord``, ``CoverageRecorder``, worker files, cleanup.

G2 decisions: teardown deletes are tagged ``cleanup`` (2); a worker without records writes no file and
empty raw files are skipped when reading (5)."""

from __future__ import annotations

import json
import textwrap
from collections.abc import Callable
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import SimpleNamespace

import allure
import httpx
import pytest
from mock_sut import UNIT_SETTINGS, MockSut

from petstore.client import CallRecord, PetstoreClient
from petstore.data import CleanupRegistry
from petstore.models import Pet, User
from petstore.utils.coverage_recorder import (
    OUTPUT_DIR,
    CoverageRecorder,
    RecordedCall,
    allure_id_of,
    is_worker,
    output_dir,
    read_raw_files,
    recording_enabled,
    reset_output_dir,
    worker_id,
)

pytestmark = pytest.mark.unit
pytest_plugins = ["pytester"]

SECRETS = ("s3cr3t-value", "hunter2-password", "Rex-the-name", "sold-status", "meta-value", "PNGDATA")


@pytest.fixture
def seen(api: PetstoreClient) -> list[CallRecord]:
    records: list[CallRecord] = []
    api.response_callbacks.append(records.append)
    return records


def no_values_leak(record: CallRecord) -> None:
    text = json.dumps(RecordedCall(record, "gw0", "t::x", "PET-01").to_json()) + repr(record)
    for secret in SECRETS:
        assert secret not in text


# CallRecord: one location at a time, names only


def test_path_parameters(api: PetstoreClient, seen: list[CallRecord]) -> None:
    api.store.get_order_by_id(5)
    api.user.get_user_by_name("Rex-the-name")
    assert [r.path for r in seen] == [("orderId",), ("username",)]
    assert seen[0].query == seen[0].header == seen[0].form_data == seen[0].body == ()
    no_values_leak(seen[1])


def test_query_parameters_once_per_name(api: PetstoreClient, seen: list[CallRecord]) -> None:
    api.pet.find_pets_by_status(["available", "sold-status"])
    api.pet.find_pets_by_tags(None)
    api.user.login_user("Rex-the-name", "hunter2-password")
    assert [r.query for r in seen] == [("status",), (), ("username", "password")]
    for record in seen:
        no_values_leak(record)


def test_header_parameters_without_accept_and_content_type(
    api: PetstoreClient, seen: list[CallRecord]
) -> None:
    api.pet.delete_pet(1, api_key="s3cr3t-value")
    api.pet.delete_pet(2)
    api.pet.get_pet_by_id(3)  # spec security api_key, sent by default
    api.pet.get_pet_by_id(4, api_key=None)
    assert [r.header for r in seen] == [("api_key",), (), ("api_key",), ()]
    no_values_leak(seen[0])


def test_form_data_parameters(api: PetstoreClient, seen: list[CallRecord]) -> None:
    api.pet.update_pet_with_form(1, name="Rex-the-name", status="sold-status")
    api.pet.update_pet_with_form(1, status="sold-status")
    api.pet.upload_file(1, file=("a.png", b"PNGDATA", "image/png"), additional_metadata="meta-value")
    api.pet.upload_file(1)
    assert [r.form_data for r in seen] == [
        ("name", "status"),
        ("status",),
        ("additionalMetadata", "file"),
        (),
    ]
    assert all(r.body == () for r in seen)
    assert seen[2].path == ("petId",)
    for record in seen:
        no_values_leak(record)


def test_body_parameter(api: PetstoreClient, seen: list[CallRecord]) -> None:
    api.pet.add_pet(Pet(name="Rex-the-name", photo_urls=[]))
    api.user.create_user(User(username="Rex-the-name", password="hunter2-password"))
    api.pet.add_pet('{"name": ')  # malformed JSON is still a body
    assert [r.body for r in seen] == [("body",)] * 3
    assert [r.operation_id for r in seen] == ["addPet", "createUser", "addPet"]
    for record in seen:
        no_values_leak(record)


def test_build_direct_and_locations_in_order() -> None:
    record = CallRecord.build(
        "put",
        "/user/{username}",
        operation_id="updateUser",
        status=404,
        path_params={"username": "x"},
        params=[("a", "1"), ("a", "2"), ("b", "3")],
        headers={"Accept": "application/json", "Content-Type": "application/json", "X-Trace": "v"},
        content=b"{}",
        data={"f": "v"},
        files={"file": ("n", b"", "t")},
    )
    assert record.method == "PUT"
    assert record.params() == {
        "path": ("username",),
        "query": ("a", "b"),
        "header": ("X-Trace",),
        "formData": ("f", "file"),
        "body": ("body",),
    }


def test_call_record_is_frozen() -> None:
    record = CallRecord("GET", "/store/inventory", "getInventory", 200)
    with pytest.raises(FrozenInstanceError):
        record.__setattr__("status", 500)


# CoverageRecorder


def test_recorder_attributes_calls_to_the_current_test(tmp_path: Path, sut: MockSut) -> None:
    recorder = CoverageRecorder(worker="gw1")
    with PetstoreClient(
        UNIT_SETTINGS, transport=httpx.MockTransport(sut), response_callbacks=[recorder]
    ) as client:
        client.store.get_inventory()  # outside a test (session fixture)
        recorder.start_test("tests/smoke/test_pet.py::test_get", "PET-03")
        sut.script = [httpx.Response(404)]
        client.pet.get_pet_by_id(9)
        recorder.end_test()
        recorder.start_test("tests/x.py::test_no_id")
        client.user.logout_user()
    assert [(r.node_id, r.allure_id, r.worker) for r in recorder.records] == [
        (None, None, "gw1"),
        ("tests/smoke/test_pet.py::test_get", "PET-03", "gw1"),
        ("tests/x.py::test_no_id", None, "gw1"),
    ]
    path = recorder.write(tmp_path)
    assert path == tmp_path / "raw-gw1.jsonl"
    lines = path.read_text().splitlines()
    assert len(lines) == 3
    line = json.loads(lines[1])
    attempts = line.pop("attempts")  # M4.3: (status, ms) per attempt; the time varies
    assert [status for status, _ in attempts] == [404]
    assert all(isinstance(ms, float) and ms >= 0 for _, ms in attempts)
    assert line == {
        "known_issue": None,
        "method": "GET",
        "path": "/pet/{petId}",
        "operation_id": "getPetById",
        "status": 404,
        "params": {"path": ["petId"], "query": [], "header": ["api_key"], "formData": [], "body": []},
        "node_id": "tests/smoke/test_pet.py::test_get",
        "allure_id": "PET-03",
        "worker": "gw1",
        "cleanup": False,
        "setup": False,
    }
    files, records = read_raw_files(tmp_path)
    assert files == [path]
    assert records == recorder.records  # round trip


def recorder_with_one_call(worker: str = "main") -> CoverageRecorder:
    recorder = CoverageRecorder(worker=worker)
    recorder(CallRecord("GET", "/store/inventory", "getInventory", 200))
    return recorder


def test_each_worker_writes_its_own_file_and_deletes_nothing(tmp_path: Path) -> None:
    (tmp_path / "raw-gw0.jsonl").write_text("")
    (tmp_path / "keep.txt").write_text("x")
    recorder_with_one_call("gw1").write(tmp_path)
    recorder_with_one_call().write(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "keep.txt",
        "raw-gw0.jsonl",
        "raw-gw1.jsonl",
        "raw-main.jsonl",
    ]


def test_a_recorder_without_records_writes_nothing(tmp_path: Path) -> None:
    assert CoverageRecorder(worker="gw0").write(tmp_path / "out") is None
    assert not (tmp_path / "out").exists()  # not even the directory
    (tmp_path / "raw-gw1.jsonl").write_text("old")
    assert CoverageRecorder(worker="gw1").write(tmp_path) is None
    assert (tmp_path / "raw-gw1.jsonl").read_text() == "old"  # an existing file is left alone


# M4.3: per-test flush (F15), the test's DEV-ID, per-attempt timing


def test_flush_appends_only_new_records_and_first_flush_replaces(tmp_path: Path) -> None:
    (tmp_path / "raw-gw0.jsonl").write_text('{"stale": true}\n')
    recorder = CoverageRecorder(worker="gw0")
    assert recorder.flush(tmp_path) is None  # nothing yet: the old file is left alone
    assert (tmp_path / "raw-gw0.jsonl").read_text() == '{"stale": true}\n'
    recorder.start_test("t.py::test_a", "PET-01")
    recorder(CallRecord("GET", "/store/inventory", "getInventory", 200))
    recorder.end_test()
    path = recorder.flush(tmp_path)
    assert path is not None
    assert len(path.read_text().splitlines()) == 1  # the stale line is gone
    assert recorder.flush(tmp_path) == path  # nothing new: unchanged
    assert len(path.read_text().splitlines()) == 1
    recorder.start_test("t.py::test_b", "PET-02")
    recorder(CallRecord("GET", "/pet/{petId}", "getPetById", 404))
    recorder.end_test()
    recorder.write(tmp_path)
    assert [r.node_id for r in read_raw_files(tmp_path)[1]] == ["t.py::test_a", "t.py::test_b"]
    assert read_raw_files(tmp_path)[1] == recorder.records


def test_known_issue_dev_id_is_recorded_and_reset() -> None:
    recorder = CoverageRecorder(worker="gw0")
    recorder.start_test("t.py::test_ki", "PET-08", "DEV-16")
    recorder(CallRecord("PUT", "/pet", "updatePet", 500))
    recorder.end_test()
    recorder(CallRecord("GET", "/store/inventory", "getInventory", 200))
    assert [r.known_issue for r in recorder.records] == ["DEV-16", None]
    line = recorder.records[0].to_json()
    assert line["known_issue"] == "DEV-16"
    assert RecordedCall.from_json(line) == recorder.records[0]
    old = {"method": "GET", "path": "/x", "status": 200}  # a line from before M4.3
    assert RecordedCall.from_json(old).known_issue is None
    assert RecordedCall.from_json(old).call.attempts == ()


def test_known_issue_of_reads_the_marker() -> None:
    from petstore.utils.coverage_recorder import known_issue_of

    marked = SimpleNamespace(get_closest_marker=lambda name: pytest.mark.known_issue("DEV-15").mark)
    unmarked = SimpleNamespace(get_closest_marker=lambda name: None)
    assert known_issue_of(marked) == "DEV-15"
    assert known_issue_of(unmarked) is None
    assert known_issue_of(object()) is None


def test_every_attempt_is_timed_retries_included(api: PetstoreClient, sut: MockSut) -> None:
    seen: list[CallRecord] = []
    api.response_callbacks.append(seen.append)
    sut.script = [httpx.Response(503), httpx.Response(502), httpx.Response(200, json={})]
    api.store.get_inventory()
    assert [status for status, _ in seen[0].attempts] == [503, 502, 200]
    assert all(ms >= 0 for _, ms in seen[0].attempts)
    sut.script = [httpx.ConnectError("down"), httpx.Response(404)]
    api.pet.get_pet_by_id(1)
    assert [status for status, _ in seen[1].attempts] == [404]  # a transport error has no status


def test_call_record_build_rounds_attempt_times() -> None:
    record = CallRecord.build(
        "get", "/store/inventory", operation_id="getInventory", status=200, attempts=[(200, 12.3456)]
    )
    assert record.attempts == ((200, 12.3),)


# Cleanup tagging


def test_cleanup_phase_tags_calls_and_restores(sut: MockSut) -> None:
    recorder = CoverageRecorder(worker="gw0")
    with PetstoreClient(
        UNIT_SETTINGS, transport=httpx.MockTransport(sut), response_callbacks=[recorder]
    ) as client:
        recorder.start_test("t.py::test_a", "PET-01")
        client.pet.get_pet_by_id(1)
        with recorder.cleanup_phase():
            client.pet.delete_pet(1)
            with recorder.cleanup_phase():  # nesting keeps the outer state
                client.user.delete_user("u")
            client.store.delete_order(2)
        client.store.get_inventory()
    assert [(r.call.operation_id, r.cleanup) for r in recorder.records] == [
        ("getPetById", False),
        ("deletePet", True),
        ("deleteUser", True),
        ("deleteOrder", True),
        ("getInventory", False),
    ]
    assert {(r.node_id, r.allure_id) for r in recorder.records} == {("t.py::test_a", "PET-01")}


def test_cleanup_phase_is_reset_on_error_and_by_end_test() -> None:
    recorder = CoverageRecorder()
    with pytest.raises(RuntimeError), recorder.cleanup_phase():
        raise RuntimeError("delete blew up")
    assert recorder.in_cleanup is False
    recorder.in_cleanup = True
    recorder.end_test()
    assert recorder.in_cleanup is False


def test_setup_phase_tags_calls_and_round_trips(sut: MockSut, tmp_path: Path) -> None:
    """Decision C6: factory calls are tagged ``setup`` (still attributed to the test)."""
    recorder = CoverageRecorder()
    with PetstoreClient(
        UNIT_SETTINGS, transport=httpx.MockTransport(sut), response_callbacks=[recorder]
    ) as client:
        recorder.start_test("t.py::test_a", "PET-14")
        with recorder.setup_phase():
            client.pet.add_pet({"name": "x", "photoUrls": []})
            with recorder.setup_phase():
                client.store.place_order({"id": 1})
            client.user.create_user({"username": "u"})
        client.pet.get_pet_by_id(1)
        with pytest.raises(RuntimeError), recorder.setup_phase():
            raise RuntimeError("factory blew up")
        client.store.get_inventory()
    assert [(r.call.operation_id, r.setup, r.cleanup) for r in recorder.records] == [
        ("addPet", True, False),
        ("placeOrder", True, False),
        ("createUser", True, False),
        ("getPetById", False, False),
        ("getInventory", False, False),
    ]
    assert {r.allure_id for r in recorder.records} == {"PET-14"}
    recorder.write(tmp_path)
    assert read_raw_files(tmp_path)[1] == recorder.records
    assert RecordedCall.from_json({"method": "GET", "path": "/x", "status": 200}).setup is False
    recorder.in_setup = True
    recorder.end_test()
    assert recorder.in_setup is False


def test_cleanup_registry_close_inside_cleanup_phase(sut: MockSut) -> None:
    recorder = CoverageRecorder()
    with PetstoreClient(
        UNIT_SETTINGS, transport=httpx.MockTransport(sut), response_callbacks=[recorder]
    ) as client:
        registry = CleanupRegistry.for_client(client)
        registry.register_pet(7)
        registry.register_user("qa_x_12345678")
        client.store.get_inventory()
        with recorder.cleanup_phase():
            registry.close()
    assert [(r.call.operation_id, r.cleanup) for r in recorder.records] == [
        ("getInventory", False),
        ("deleteUser", True),
        ("deletePet", True),
    ]


def test_cleanup_flag_round_trip_and_old_lines() -> None:
    call = CallRecord("DELETE", "/pet/{petId}", "deletePet", 200, path=("petId",))
    tagged = RecordedCall(call, "gw0", "t.py::a", None, cleanup=True)
    assert tagged.to_json()["cleanup"] is True
    assert RecordedCall.from_json(json.loads(json.dumps(tagged.to_json()))) == tagged
    old_line = {"method": "GET", "path": "/store/inventory", "status": 200}  # before the flag existed
    assert RecordedCall.from_json(old_line).cleanup is False


def test_worker_id_and_is_worker() -> None:
    assert worker_id(SimpleNamespace(workerinput={"workerid": "gw3"})) == "gw3"
    assert worker_id(SimpleNamespace()) == "main"
    assert is_worker(SimpleNamespace(workerinput={"workerid": "gw0"}))
    assert not is_worker(SimpleNamespace())


def test_reset_output_dir_only_on_the_controller(tmp_path: Path) -> None:
    target = tmp_path / "coverage"
    target.mkdir()
    for name in ("raw-gw0.jsonl", "raw-main.jsonl", "index.html", "coverage.json", "summary.md"):
        (target / name).write_text("old")
    assert reset_output_dir(SimpleNamespace(workerinput={"workerid": "gw0"}), target) is False
    assert len(list(target.iterdir())) == 5  # a worker never deletes
    assert reset_output_dir(SimpleNamespace(), target) is True
    assert list(target.iterdir()) == []
    assert reset_output_dir(SimpleNamespace(), tmp_path / "new" / "dir") is True  # created when missing
    assert (tmp_path / "new" / "dir").is_dir()


def test_recording_switch_and_output_dir() -> None:
    assert recording_enabled({})
    assert recording_enabled({"PETSTORE_COVERAGE": "1"})
    for off in ("0", "false", "OFF", " no "):
        assert not recording_enabled({"PETSTORE_COVERAGE": off})
    assert output_dir({}) == OUTPUT_DIR
    assert OUTPUT_DIR.parts[-2:] == ("reports", "coverage")
    assert output_dir({"PETSTORE_COVERAGE_DIR": "/tmp/x"}) == Path("/tmp/x")


def test_allure_id_of_reads_the_allure_label_mark(request: pytest.FixtureRequest) -> None:
    @allure.id("PET-42")
    def marked() -> None: ...

    item = SimpleNamespace(
        iter_markers=lambda name: [m for m in getattr(marked, "pytestmark", []) if m.name == name]
    )
    assert allure_id_of(item) == "PET-42"
    assert allure_id_of(request.node) is None
    assert allure_id_of(object()) is None


def test_read_raw_files_missing_dir_and_blank_lines(tmp_path: Path) -> None:
    assert read_raw_files(tmp_path / "missing") == ([], [])
    (tmp_path / "raw-gw0.jsonl").write_text("\n\n")
    (tmp_path / "raw-gw2.jsonl").write_text("")
    assert read_raw_files(tmp_path) == ([], [])  # empty files are skipped silently
    written = recorder_with_one_call("gw1").write(tmp_path)
    files, records = read_raw_files(tmp_path)
    assert files == [written]
    assert len(records) == 1


# The real conftest wiring under xdist (-n 2), in a subprocess, against a temporary output directory

ROOT_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def make_unit_test_file(pytester: pytest.Pytester, name: str, source: str) -> None:
    """Write a test file under ``unit/``: the real conftest's rule-3 collection check skips that directory
    (these fixtures test the coverage wiring, not the suite rules; ``test_collection_rules.py`` does)."""
    unit = pytester.path / "unit"
    unit.mkdir(exist_ok=True)
    (unit / f"{name}.py").write_text(textwrap.dedent(source))


def run_wired_session(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, *args: str
) -> Callable[[], list[RecordedCall]]:
    out = pytester.path / "cov"
    out.mkdir()
    (out / "raw-stale.jsonl").write_text('{"method": "GET", "path": "/old", "status": 200}\n')
    (out / "index.html").write_text("old report")
    monkeypatch.setenv("PETSTORE_COVERAGE_DIR", str(out))
    pytester.makeconftest(ROOT_CONFTEST.read_text())
    make_unit_test_file(
        pytester,
        "test_wired",
        """
            import allure
            import httpx
            import pytest

            from petstore.client import PetstoreClient


            @pytest.fixture
            def client(api, coverage_recorder):
                transport = httpx.MockTransport(lambda request: httpx.Response(404, json={}))
                callbacks = [coverage_recorder] if coverage_recorder else []
                settings = api.settings
                with PetstoreClient(settings, transport=transport, response_callbacks=callbacks) as c:
                    yield c


            @allure.id("PET-03")
            @pytest.mark.parametrize("n", range(4))
            def test_with_id(client, n):
                client.pet.get_pet_by_id(n)


            @pytest.mark.parametrize("n", range(4))
            def test_without_id(client, n):
                client.user.login_user("u", "pw-value")
            """,
    )
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", *args)
    result.assert_outcomes(passed=8)

    def records() -> list[RecordedCall]:
        return read_raw_files(out)[1]

    return records


def test_wired_session_under_xdist(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PETSTORE_COVERAGE", raising=False)
    records = run_wired_session(pytester, monkeypatch, "-n", "2")()
    out = pytester.path / "cov"
    assert sorted(p.name for p in out.iterdir()) == ["raw-gw0.jsonl", "raw-gw1.jsonl"]  # stale files gone
    assert len(records) == 8
    assert {r.worker for r in records} == {"gw0", "gw1"}
    by_op = {(r.call.operation_id, r.allure_id) for r in records}
    assert by_op == {("getPetById", "PET-03"), ("loginUser", None)}
    assert all(r.node_id and r.node_id.startswith("unit/test_wired.py::test_") for r in records)
    assert "pw-value" not in "".join(p.read_text() for p in out.iterdir())


def test_wired_session_without_xdist(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PETSTORE_COVERAGE", raising=False)
    records = run_wired_session(pytester, monkeypatch, "-p", "no:xdist")()
    assert sorted(p.name for p in (pytester.path / "cov").iterdir()) == ["raw-main.jsonl"]
    assert len(records) == 8


def test_wired_session_with_recording_off(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PETSTORE_COVERAGE", "0")
    run_wired_session(pytester, monkeypatch, "-n", "2")
    # nothing written and nothing deleted
    assert sorted(p.name for p in (pytester.path / "cov").iterdir()) == ["index.html", "raw-stale.jsonl"]


def test_wired_cleanup_fixture_tags_teardown_deletes(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real ``cleanup`` fixture runs ``CleanupRegistry.close`` inside ``cleanup_phase``, pass or fail."""
    monkeypatch.delenv("PETSTORE_COVERAGE", raising=False)
    out = pytester.path / "cov"
    monkeypatch.setenv("PETSTORE_COVERAGE_DIR", str(out))
    pytester.makeconftest(ROOT_CONFTEST.read_text())
    make_unit_test_file(
        pytester,
        "test_cleanup_tag",
        """
            import allure
            import httpx
            import pytest

            from petstore.client import PetstoreClient


            @pytest.fixture(scope="session")
            def api(settings, coverage_recorder):
                transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
                callbacks = [coverage_recorder] if coverage_recorder else []
                with PetstoreClient(settings, transport=transport, response_callbacks=callbacks) as c:
                    yield c


            @allure.id("PET-09")
            def test_passes(api, cleanup):
                api.pet.get_pet_by_id(1)
                cleanup.register_pet(1)
                cleanup.register_user("qa_x_1")


            def test_fails(api, cleanup):
                cleanup.register_order(5)
                api.store.get_order_by_id(5)
                assert False
            """,
    )
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-p", "no:xdist", "-p", "no:randomly")
    result.assert_outcomes(passed=1, failed=1)
    records = read_raw_files(out)[1]
    assert [(r.call.operation_id, r.cleanup, r.allure_id) for r in records] == [
        ("getPetById", False, "PET-09"),
        ("deleteUser", True, "PET-09"),
        ("deletePet", True, "PET-09"),
        ("getOrderById", False, None),
        ("deleteOrder", True, None),
    ]


def test_wired_session_without_calls_writes_no_file(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PETSTORE_COVERAGE", raising=False)
    out = pytester.path / "cov"
    monkeypatch.setenv("PETSTORE_COVERAGE_DIR", str(out))
    pytester.makeconftest(ROOT_CONFTEST.read_text())
    make_unit_test_file(
        pytester, "test_quiet", "def test_no_calls(coverage_recorder):\n    assert coverage_recorder\n"
    )
    pytester.runpytest_subprocess("-p", "no:cacheprovider", "-n", "2").assert_outcomes(passed=1)
    assert list(out.iterdir()) == []  # the controller created the directory; no worker wrote a file


def test_wired_per_test_flush_survives_a_worker_crash_and_records_the_dev_id(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M4.3 F15: the records of every finished test are on disk before the next test runs, so a worker that
    dies loses at most the test it was running. Known-issue tests record their DEV-ID."""
    monkeypatch.delenv("PETSTORE_COVERAGE", raising=False)
    out = pytester.path / "cov"
    monkeypatch.setenv("PETSTORE_COVERAGE_DIR", str(out))
    pytester.makeconftest(ROOT_CONFTEST.read_text())
    make_unit_test_file(
        pytester,
        "test_crash",
        """
            import os

            import allure
            import httpx
            import pytest

            from petstore.client import PetstoreClient
            from petstore.utils.known_issues import known_issue


            @pytest.fixture(scope="session")
            def api(settings, coverage_recorder):
                transport = httpx.MockTransport(lambda request: httpx.Response(500, json={}))
                callbacks = [coverage_recorder]
                with PetstoreClient(settings, transport=transport, response_callbacks=callbacks) as c:
                    yield c


            @allure.id("PET-08")
            @known_issue("DEV-16")
            def test_1_known(api):
                result = api.pet.get_pet_by_id(1)
                assert result.status == 200, result


            @allure.id("PET-09")
            def test_2_plain(api):
                api.pet.get_pet_by_id(2)


            def test_3_crash(api):
                api.pet.get_pet_by_id(3)
                os._exit(1)  # the worker dies: no teardown, no session-end write
            """,
    )
    pytester.runpytest_subprocess("-p", "no:cacheprovider", "-p", "no:randomly", "-n", "1")
    records = read_raw_files(out)[1]
    assert [(r.allure_id, r.known_issue) for r in records] == [("PET-08", "DEV-16"), ("PET-09", None)]
