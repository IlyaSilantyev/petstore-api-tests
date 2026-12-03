"""Coverage recorder (brief M2.4 section 1): ``CallRecord``, ``CoverageRecorder``, worker files, cleanup."""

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
    assert json.loads(lines[1]) == {
        "method": "GET",
        "path": "/pet/{petId}",
        "operation_id": "getPetById",
        "status": 404,
        "params": {"path": ["petId"], "query": [], "header": ["api_key"], "formData": [], "body": []},
        "node_id": "tests/smoke/test_pet.py::test_get",
        "allure_id": "PET-03",
        "worker": "gw1",
    }
    files, records = read_raw_files(tmp_path)
    assert files == [path]
    assert records == recorder.records  # round trip


def test_each_worker_writes_its_own_file_and_deletes_nothing(tmp_path: Path) -> None:
    (tmp_path / "raw-gw0.jsonl").write_text("")
    (tmp_path / "keep.txt").write_text("x")
    CoverageRecorder(worker="gw1").write(tmp_path)
    CoverageRecorder().write(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "keep.txt",
        "raw-gw0.jsonl",
        "raw-gw1.jsonl",
        "raw-main.jsonl",
    ]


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
    files, records = read_raw_files(tmp_path)
    assert [f.name for f in files] == ["raw-gw0.jsonl"]
    assert records == []


# The real conftest wiring under xdist (-n 2), in a subprocess, against a temporary output directory

ROOT_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def run_wired_session(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, *args: str
) -> Callable[[], list[RecordedCall]]:
    out = pytester.path / "cov"
    out.mkdir()
    (out / "raw-stale.jsonl").write_text('{"method": "GET", "path": "/old", "status": 200}\n')
    (out / "index.html").write_text("old report")
    monkeypatch.setenv("PETSTORE_COVERAGE_DIR", str(out))
    pytester.makeconftest(ROOT_CONFTEST.read_text())
    pytester.makepyfile(
        test_wired=textwrap.dedent(
            """
            import allure
            import httpx
            import pytest

            from petstore.client import PetstoreClient


            @pytest.fixture
            def client(api, coverage_recorder):
                transport = httpx.MockTransport(lambda request: httpx.Response(404, json={}))
                callbacks = [coverage_recorder] if coverage_recorder else []
                settings = api.http.settings
                with PetstoreClient(settings, transport=transport, response_callbacks=callbacks) as c:
                    yield c


            @allure.id("PET-03")
            @pytest.mark.parametrize("n", range(4))
            def test_with_id(client, n):
                client.pet.get_pet_by_id(n)


            @pytest.mark.parametrize("n", range(4))
            def test_without_id(client, n):
                client.user.login_user("u", "pw-value")
            """
        )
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
    assert all(r.node_id and r.node_id.startswith("test_wired.py::test_") for r in records)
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
