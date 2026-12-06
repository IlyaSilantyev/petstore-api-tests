"""``scripts/ci-publish-allure.sh`` (Allure report on GitHub Pages, M5.3).

A local bare repository (``file://``) stands in for GitHub and a stub ``allure`` on ``PATH`` stands in for
the CLI: it writes ``index.html``, ``widgets/summary.json`` and ``history/`` the way Allure 2 does (the new
run first, then the history it was given). Covers the first publish, history copy and trimming, pruning,
``latest/``, the fetch-and-rebase retry (a concurrent publisher pushes while the report is generated), the
conflict fallback, the 3-attempt limit and the checksum check of ``install``. No network; ``HOME`` is isolated
from the user's git config.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci-publish-allure.sh"

# `allure generate <results> --clean -o <out>` as far as the script relies on it. STUB_RACE (a shell command)
# runs once, while "generating": the moment a concurrent publisher could push.
STUB_ALLURE = r"""#!/usr/bin/env bash
set -euo pipefail
[[ $1 == generate ]] || { echo "stub allure: unexpected $*" >&2; exit 64; }
results=$2 out=$5
rm -rf "$out"
mkdir -p "$out/widgets" "$out/history" "$out/data"
total=$(find "$results" -maxdepth 1 -name '*-result.json' | wc -l | tr -d ' ')
order=$(jq '.buildOrder' "$results/executor.json")
printf '{"statistic": {"passed": %s, "failed": 0, "broken": 0, "skipped": 0, "unknown": 0, "total": %s}}\n' \
  "$total" "$total" >"$out/widgets/summary.json"
previous='[]'
trend_in="$results/history/history-trend.json"
if [[ -f "$trend_in" ]]; then previous=$(cat "$trend_in"); fi
jq -n --argjson order "$order" --argjson total "$total" --argjson previous "$previous" \
  '[{buildOrder: $order, data: {total: $total}}] + $previous' >"$out/history/history-trend.json"
ls "$results" >"$out/data/results-listing.txt"
cp "$results/environment.properties" "$results/executor.json" "$results/categories.json" "$out/data/"
echo "<html>report $order</html>" >"$out/index.html"
if [[ -n "${STUB_RACE:-}" && ! -e "$STUB_RACE_DONE" ]]; then
  touch "$STUB_RACE_DONE"
  bash -c "$STUB_RACE"
fi
"""


@dataclass
class Repo:
    tmp: Path
    remote: Path  # the bare repository ("GitHub")
    url: str

    def git(self, *args: str, cwd: Path | None = None) -> str:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd or self.tmp,
            env=base_env(self.tmp),
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        return proc.stdout

    def branch_exists(self) -> bool:
        return bool(self.git("--git-dir", str(self.remote), "branch", "--list", "gh-pages").strip())

    def checkout(self) -> Path:
        """A fresh clone of gh-pages (what GitHub Pages serves)."""
        target = self.tmp / f"view-{len(list(self.tmp.glob('view-*')))}"
        self.git("clone", "--quiet", "--branch", "gh-pages", self.url, str(target))
        return target

    def log(self) -> list[str]:
        return self.git("--git-dir", str(self.remote), "log", "--format=%s", "gh-pages").splitlines()


def base_env(tmp: Path) -> dict[str, str]:
    home = tmp / "home"
    home.mkdir(exist_ok=True)
    return {
        "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ.get('PATH', '/usr/bin:/bin')}",
        "HOME": str(home),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "other",
        "GIT_AUTHOR_EMAIL": "other@example.invalid",
        "GIT_COMMITTER_NAME": "other",
        "GIT_COMMITTER_EMAIL": "other@example.invalid",
        "TMPDIR": str(tmp),
    }


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    allure = bin_dir / "allure"
    allure.write_text(STUB_ALLURE, encoding="utf-8")
    allure.chmod(0o755)
    remote = tmp_path / "remote.git"
    r = Repo(tmp_path, remote, f"file://{remote}")
    r.git("init", "--quiet", "--bare", str(remote))
    return r


def artifact(tmp: Path, name: str, results: int, env: dict[str, str] | None = None) -> Path:
    """A downloaded artifact: ``<name>/allure-results/`` with ``results`` result files (as pytest writes them,
    with its own categories.json and environment.properties)."""
    folder = tmp / "artifacts" / name / "allure-results"
    folder.mkdir(parents=True)
    for i in range(results):
        (folder / f"{name}-{i}-result.json").write_text(json.dumps({"name": f"t{i}"}), encoding="utf-8")
    (folder / f"{name}-attachment.txt").write_text("body", encoding="utf-8")
    (folder / "categories.json").write_text("[]", encoding="utf-8")
    props = env or {"env": "local", "workers": "1"}
    (folder / "environment.properties").write_text(
        "".join(f"{k}={v}\n" for k, v in props.items()), encoding="utf-8"
    )
    return folder.parent


def publish(
    repo: Repo,
    report: str,
    run: int,
    *artifacts: Path,
    keep: int | None = None,
    folders: int | None = None,
    race: str | None = None,
    extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = {
        **base_env(repo.tmp),
        "RUN_NUMBER": str(run),
        "RUN_URL": f"https://github.com/o/r/actions/runs/{run}",
        "PAGES_REMOTE": repo.url,
        "PAGES_URL": "https://o.github.io/r",
        "WORK_DIR": str(repo.tmp / "work"),
        "GITHUB_STEP_SUMMARY": str(repo.tmp / "summary.md"),
        "GITHUB_SHA": "abc1234",
        "GITHUB_WORKFLOW": "tests",
        "GITHUB_EVENT_NAME": "push",
        "GITHUB_REF_NAME": "main",
        "STUB_RACE_DONE": str(repo.tmp / f"race-done-{run}"),
        **(extra or {}),
    }
    if keep is not None:
        env["KEEP_RUNS"] = str(keep)
    if folders is not None:
        env["KEEP_FOLDERS"] = str(folders)
    if race is not None:
        env["STUB_RACE"] = race
    return subprocess.run(
        [str(SCRIPT), "publish", report, *map(str, artifacts)],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def ok(proc: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc


def trend(site: Path, report: str, folder: str) -> list[Any]:
    path = site / "reports" / report / folder / "history" / "history-trend.json"
    return list(json.loads(path.read_text(encoding="utf-8")))


def runs(site: Path, report: str) -> list[int]:
    return sorted(int(p.name) for p in (site / "reports" / report).iterdir() if p.name.isdigit())


# First publish, layout, merged results


def test_first_publish_creates_the_branch_with_run_latest_and_index_pages(repo: Repo) -> None:
    api = artifact(repo.tmp, "results-api-local-attempt1", 3, {"env": "local", "seed": "1"})
    contract = artifact(repo.tmp, "results-contract-attempt1", 2, {"env": "local", "seed": "2"})
    proc = ok(publish(repo, "tests", 7, api, contract))
    assert "does not exist yet; this run creates it" in proc.stdout
    assert "no history for tests yet" in proc.stdout
    site = repo.checkout()
    assert runs(site, "tests") == [7]
    for folder in ("7", "latest"):
        assert (site / "reports" / "tests" / folder / "index.html").read_text() == "<html>report 7</html>\n"
    assert (site / ".nojekyll").exists()
    assert 'href="reports/tests/latest/"' in (site / "index.html").read_text()
    report_index = (site / "reports" / "tests" / "index.html").read_text()
    assert '<a href="7/">Run #7</a> passed 5, failed 0, broken 0, skipped 0' in report_index
    assert repo.log() == ["Allure report: tests #7"]

    data = site / "reports" / "tests" / "7" / "data"
    listing = (data / "results-listing.txt").read_text().split()
    assert len([n for n in listing if n.endswith("-result.json")]) == 5
    assert {"results-api-local-attempt1-attachment.txt", "results-contract-attempt1-attachment.txt"} <= set(
        listing
    )
    # categories.json from config/, not the artifacts' copies
    assert (data / "categories.json").read_text() == (ROOT / "config" / "allure-categories.json").read_text()
    props = (data / "environment.properties").read_text().splitlines()
    assert props[:2] == ["env=local", "seed=1, 2"]
    assert {"ci.report=tests", "ci.run=7", "ci.event=push", "ci.ref=main", "ci.commit=abc1234"} <= set(props)
    executor = json.loads((data / "executor.json").read_text())
    assert executor["buildOrder"] == 7
    assert executor["buildName"] == "tests #7"
    assert executor["buildUrl"] == "https://github.com/o/r/actions/runs/7"
    assert executor["reportUrl"] == "https://o.github.io/r/reports/tests/7/"

    summary = (repo.tmp / "summary.md").read_text()
    assert "- This run: https://o.github.io/r/reports/tests/7/" in summary
    assert "- Latest: https://o.github.io/r/reports/tests/latest/" in summary


def test_default_pages_url_from_the_repository(repo: Repo) -> None:
    api = artifact(repo.tmp, "a", 1)
    ok(
        publish(
            repo, "tests", 1, api, extra={"PAGES_URL": "", "GITHUB_REPOSITORY": "IlyaX/petstore-api-tests"}
        )
    )
    summary = (repo.tmp / "summary.md").read_text()
    assert "https://ilyax.github.io/petstore-api-tests/reports/tests/1/" in summary


def test_missing_artifact_is_skipped_and_no_results_publish_nothing(repo: Repo) -> None:
    proc = ok(publish(repo, "tests", 1, repo.tmp / "artifacts" / "nope"))
    assert "has no allure-results/, skipped" in proc.stdout
    assert "::warning::" in proc.stdout
    assert "nothing was published" in (repo.tmp / "summary.md").read_text()
    assert not repo.branch_exists()


# History


def test_history_comes_from_latest_and_latest_moves_forward(repo: Repo) -> None:
    ok(publish(repo, "tests", 7, artifact(repo.tmp, "r7", 2)))
    proc = ok(publish(repo, "tests", 8, artifact(repo.tmp, "r8", 3)))
    assert "history from reports/tests/latest/history" in proc.stdout
    site = repo.checkout()
    assert runs(site, "tests") == [7, 8]
    assert [e["buildOrder"] for e in trend(site, "tests", "latest")] == [8, 7]
    assert [e["buildOrder"] for e in trend(site, "tests", "8")] == [8, 7]
    assert [e["buildOrder"] for e in trend(site, "tests", "7")] == [7]
    assert repo.log() == ["Allure report: tests #8", "Allure report: tests #7"]


def test_reports_keep_separate_histories(repo: Repo) -> None:
    ok(publish(repo, "tests", 1, artifact(repo.tmp, "a", 1)))
    ok(publish(repo, "tests-public", 2, artifact(repo.tmp, "b", 1)))
    ok(publish(repo, "tests", 3, artifact(repo.tmp, "c", 1)))
    site = repo.checkout()
    assert [e["buildOrder"] for e in trend(site, "tests", "latest")] == [3, 1]
    assert [e["buildOrder"] for e in trend(site, "tests-public", "latest")] == [2]
    root = (site / "index.html").read_text()
    assert 'href="reports/tests/latest/"' in root
    assert 'href="reports/tests-public/latest/"' in root


def seed_branch(repo: Repo, files: dict[str, str]) -> None:
    """Push one commit with ``files`` to gh-pages (an existing Pages branch)."""
    work = repo.tmp / "seed"
    repo.git("init", "--quiet", str(work))
    repo.git("checkout", "--quiet", "--orphan", "gh-pages", cwd=work)
    for name, content in files.items():
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    repo.git("add", "-A", cwd=work)
    repo.git("commit", "--quiet", "-m", "seed", cwd=work)
    repo.git("push", "--quiet", repo.url, "HEAD:refs/heads/gh-pages", cwd=work)


def test_history_is_trimmed_so_the_report_holds_keep_runs(repo: Repo) -> None:
    old = [{"buildOrder": n, "data": {"total": 1}} for n in range(30, 0, -1)]  # newest first, 30 entries
    history = {"abc": {"statistic": {"total": 30}, "items": [{"uid": str(n)} for n in range(30)]}}
    seed_branch(
        repo,
        {
            "reports/tests/30/index.html": "x",
            "reports/tests/latest/index.html": "x",
            "reports/tests/latest/history/history-trend.json": json.dumps(old),
            "reports/tests/latest/history/duration-trend.json": json.dumps(old),
            "reports/tests/latest/history/history.json": json.dumps(history),
        },
    )
    ok(publish(repo, "tests", 31, artifact(repo.tmp, "a", 1), keep=20))
    site = repo.checkout()
    orders = [e["buildOrder"] for e in trend(site, "tests", "latest")]
    assert orders == [31, *range(30, 11, -1)]  # this run plus the 19 newest of the old trend
    assert len(orders) == 20
    # The input given to allure (copied into the stub's results) was trimmed to KEEP_RUNS - 1.
    work_history = repo.tmp / "work" / "results" / "history"
    assert len(json.loads((work_history / "duration-trend.json").read_text())) == 19
    assert len(json.loads((work_history / "history.json").read_text())["abc"]["items"]) == 19


# Pruning and latest


def test_only_the_newest_keep_folders_run_folders_remain(repo: Repo) -> None:
    files = {f"reports/tests/{n}/index.html": str(n) for n in range(1, 23)}
    files["reports/tests/latest/index.html"] = "22"
    files["reports/nightly/5/index.html"] = "other report, untouched"
    seed_branch(repo, files)
    proc = ok(publish(repo, "tests", 23, artifact(repo.tmp, "a", 1), keep=20, folders=5))
    assert "pruning reports/tests/1 (keeping the newest 5 run folders)" in proc.stdout
    assert "pruning reports/tests/18 " in proc.stdout
    site = repo.checkout()
    assert runs(site, "tests") == list(range(19, 24))
    assert (site / "reports" / "tests" / "latest" / "index.html").exists()
    assert runs(site, "nightly") == [5]
    index = (site / "reports" / "tests" / "index.html").read_text()
    assert index.index('href="23/"') < index.index('href="19/"')
    assert 'href="18/"' not in index
    assert "older runs are visible in the trend only" in index


def test_default_trend_holds_20_runs_while_only_5_folders_remain(repo: Repo) -> None:
    old = [{"buildOrder": n, "data": {"total": 1}} for n in range(30, 0, -1)]  # newest first, 30 entries
    files = {f"reports/tests/{n}/index.html": str(n) for n in range(1, 31)}
    files["reports/tests/latest/index.html"] = "30"
    files["reports/tests/latest/history/history-trend.json"] = json.dumps(old)
    seed_branch(repo, files)
    proc = ok(publish(repo, "tests", 31, artifact(repo.tmp, "a", 1)))  # KEEP_RUNS and KEEP_FOLDERS unset
    site = repo.checkout()
    orders = [e["buildOrder"] for e in trend(site, "tests", "latest")]
    assert orders == [31, *range(30, 11, -1)]
    assert len(orders) == 20
    assert runs(site, "tests") == [27, 28, 29, 30, 31]
    index = (site / "reports" / "tests" / "index.html").read_text()
    assert "its trend covers the last 20 runs" in index
    assert "Full reports are kept for the newest 5 runs" in index
    assert [line for line in index.splitlines() if line.startswith("<li>")] == [
        f'<li><a href="{n}/">Run #{n}</a> {"passed 1, failed 0, broken 0, skipped 0" if n == 31 else ""}</li>'
        for n in (31, 30, 29, 28, 27)
    ]
    summary = (repo.tmp / "summary.md").read_text()
    assert "the trend covers the last 20 runs; full reports are kept for the newest 5." in summary
    assert proc.stdout.count("pruning reports/tests/") == 26


@pytest.mark.parametrize(
    ("name", "value"), [("KEEP_FOLDERS", "0"), ("KEEP_FOLDERS", "x"), ("KEEP_RUNS", "1")]
)
def test_retention_settings_are_validated(repo: Repo, name: str, value: str) -> None:
    proc = publish(repo, "tests", 1, artifact(repo.tmp, "a", 1), extra={name: value})
    assert proc.returncode == 1
    assert f"{name} must be a number" in proc.stderr
    assert not repo.branch_exists()


def test_an_older_run_does_not_replace_latest(repo: Repo) -> None:
    ok(publish(repo, "tests", 9, artifact(repo.tmp, "a", 1)))
    proc = ok(publish(repo, "tests", 8, artifact(repo.tmp, "b", 1)))
    assert "latest/ stays at run 9" in proc.stdout
    site = repo.checkout()
    assert runs(site, "tests") == [8, 9]
    assert (site / "reports" / "tests" / "latest" / "index.html").read_text() == "<html>report 9</html>\n"


def test_a_rerun_replaces_its_run_folder(repo: Repo) -> None:
    ok(publish(repo, "tests", 4, artifact(repo.tmp, "a", 1)))
    ok(publish(repo, "tests", 4, artifact(repo.tmp, "b", 2)))
    site = repo.checkout()
    assert runs(site, "tests") == [4]
    listing = (site / "reports" / "tests" / "4" / "data" / "results-listing.txt").read_text()
    assert "b-0-result.json" in listing
    assert "a-0-result.json" not in listing


# Concurrency: fetch-and-rebase retry


def race_push(repo: Repo, path: str, content: str) -> str:
    """A shell command that pushes one commit changing ``path`` to gh-pages from another clone."""
    other = repo.tmp / "other"
    return (
        f"set -e; rm -rf '{other}'; git clone --quiet --branch gh-pages '{repo.url}' '{other}'; "
        f"mkdir -p \"$(dirname '{other}/{path}')\"; printf '%s' '{content}' > '{other}/{path}'; "
        f"git -C '{other}' add -A; git -C '{other}' commit --quiet -m 'concurrent: {path}'; "
        f"git -C '{other}' push --quiet origin HEAD:gh-pages"
    )


def test_rejected_push_is_rebased_on_the_concurrent_commit(repo: Repo) -> None:
    ok(publish(repo, "tests", 1, artifact(repo.tmp, "a", 1)))
    proc = ok(
        publish(
            repo,
            "tests",
            2,
            artifact(repo.tmp, "b", 1),
            race=race_push(repo, "reports/nightly/40/index.html", "nightly 40"),
        )
    )
    assert "push rejected; fetching gh-pages and rebasing (attempt 2 of 3)" in proc.stdout
    assert "rebase conflict" not in proc.stdout
    assert "(push attempt 2)" in proc.stdout
    assert repo.log() == [
        "Allure report: tests #2",
        "concurrent: reports/nightly/40/index.html",
        "Allure report: tests #1",
    ]
    site = repo.checkout()
    assert (site / "reports" / "nightly" / "40" / "index.html").read_text() == "nightly 40"
    assert runs(site, "tests") == [1, 2]


def test_index_pages_are_rewritten_after_a_clean_rebase(repo: Repo) -> None:
    ok(publish(repo, "tests", 1, artifact(repo.tmp, "a", 1)))
    # The concurrent commit adds a report and overwrites the root index; this run does not touch index.html
    # (same reports as before), so the rebase is clean but would keep their stale index.
    race = (
        race_push(repo, "reports/nightly/40/index.html", "n") + "; " + race_push(repo, "index.html", "theirs")
    )
    proc = ok(publish(repo, "tests", 2, artifact(repo.tmp, "b", 1), race=race))
    assert "rebase conflict" not in proc.stdout
    assert "index pages rewritten after the rebase" in proc.stdout
    site = repo.checkout()
    assert runs(site, "tests") == [1, 2]
    assert runs(site, "nightly") == [40]
    root = (site / "index.html").read_text()
    assert 'href="reports/nightly/latest/"' in root
    assert 'href="reports/tests/latest/"' in root
    assert repo.log()[0] == "Allure report: tests #2"


def test_rebase_conflict_applies_the_report_again(repo: Repo) -> None:
    ok(publish(repo, "tests", 1, artifact(repo.tmp, "a", 1)))
    # The concurrent commit changes a file this run also changes: the rebase stops on a conflict.
    race = race_push(repo, "reports/nightly/40/index.html", "n") + "; "
    race += race_push(repo, "reports/tests/latest/index.html", "theirs")
    proc = ok(publish(repo, "tests", 2, artifact(repo.tmp, "b", 1), race=race))
    assert "rebase conflict; applying the report again on top of origin/gh-pages" in proc.stdout
    site = repo.checkout()
    assert runs(site, "tests") == [1, 2]
    assert runs(site, "nightly") == [40]
    assert (site / "reports" / "tests" / "latest" / "index.html").read_text() == "<html>report 2</html>\n"
    assert 'href="reports/nightly/latest/"' in (site / "index.html").read_text()
    assert repo.log()[0] == "Allure report: tests #2"
    status = repo.git("status", "--porcelain", cwd=repo.tmp / "work" / "site")
    assert status == ""


def test_concurrent_first_publish_of_the_branch(repo: Repo) -> None:
    race = race_push_new_branch(repo)
    proc = ok(publish(repo, "tests", 1, artifact(repo.tmp, "a", 1), race=race))
    assert "push rejected" in proc.stdout
    site = repo.checkout()
    assert (site / "reports" / "nightly" / "9" / "index.html").exists()
    assert runs(site, "tests") == [1]


def race_push_new_branch(repo: Repo) -> str:
    other = repo.tmp / "other-new"
    return (
        f"set -e; git init --quiet '{other}'; git -C '{other}' checkout --quiet --orphan gh-pages; "
        f"mkdir -p '{other}/reports/nightly/9'; echo n > '{other}/reports/nightly/9/index.html'; "
        f"echo theirs > '{other}/index.html'; git -C '{other}' add -A; "
        f"git -C '{other}' commit --quiet -m 'concurrent first publish'; "
        f"git -C '{other}' push --quiet '{repo.url}' HEAD:refs/heads/gh-pages"
    )


def reject_hook(repo: Repo, rejections: int) -> Path:
    """A pre-receive hook on the remote that rejects the first ``rejections`` pushes; returns its counter
    file."""
    counter = repo.tmp / "pushes"
    hook = repo.remote / "hooks" / "pre-receive"
    hook.write_text(
        "#!/usr/bin/env bash\n"
        f"echo x >>'{counter}'\n"
        f"if [ \"$(wc -l <'{counter}')\" -le {rejections} ]; then\n"
        "  echo 'rejected by test hook' >&2; exit 1\n"
        "fi\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    return counter


def test_push_succeeds_on_the_third_attempt(repo: Repo) -> None:
    ok(publish(repo, "tests", 1, artifact(repo.tmp, "a", 1)))
    counter = reject_hook(repo, 2)
    proc = ok(publish(repo, "tests", 2, artifact(repo.tmp, "b", 1)))
    assert "(push attempt 3)" in proc.stdout
    assert len(counter.read_text().splitlines()) == 3


def test_gives_up_after_three_rejected_pushes(repo: Repo) -> None:
    ok(publish(repo, "tests", 1, artifact(repo.tmp, "a", 1)))
    counter = reject_hook(repo, 99)
    proc = publish(repo, "tests", 2, artifact(repo.tmp, "b", 1))
    assert proc.returncode == 1
    assert "push to gh-pages rejected 3 times; giving up" in proc.stderr
    assert len(counter.read_text().splitlines()) == 3
    assert repo.log() == ["Allure report: tests #1"]


def test_the_script_never_force_pushes() -> None:
    pushes = [line for line in SCRIPT.read_text().splitlines() if "git push" in line or " push " in line]
    assert pushes
    for line in pushes:
        assert "--force" not in line, line
        assert " -f " not in line, line
        assert "+HEAD" not in line, line


# Token handling, usage


def test_token_is_never_printed_or_written_to_disk(repo: Repo) -> None:
    token = "ghs_exampleTokenValue0123456789"
    proc = ok(publish(repo, "tests", 1, artifact(repo.tmp, "a", 1), extra={"PUBLISH_TOKEN": token}))
    assert token not in proc.stdout + proc.stderr
    config = (repo.tmp / "work" / "site" / ".git" / "config").read_text()
    assert token not in config
    assert "extraheader" not in config


@pytest.mark.parametrize(
    ("report", "run", "message"),
    [
        ("Tests", "1", "report name 'Tests' must match"),
        ("../x", "1", "must match"),
        ("tests", "abc", "RUN_NUMBER must be a number"),
    ],
)
def test_invalid_input_fails_before_any_git_call(repo: Repo, report: str, run: str, message: str) -> None:
    env = {**base_env(repo.tmp), "RUN_NUMBER": run, "PAGES_REMOTE": repo.url}
    proc = subprocess.run(
        [str(SCRIPT), "publish", report, str(artifact(repo.tmp, "a", 1))],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 1
    assert message in proc.stderr
    assert not repo.branch_exists()


def test_usage_errors_exit_2() -> None:
    for args in ([], ["frobnicate"], ["publish", "tests"], ["install"]):
        proc = subprocess.run([str(SCRIPT), *args], capture_output=True, text=True, timeout=10, check=False)
        assert proc.returncode == 2, args
        assert "usage:" in proc.stderr


# Install: pinned version and checksum


def fake_release(tmp: Path, version: str) -> tuple[str, str]:
    """A zip shaped like the Allure release (``allure-<v>/bin/allure``); returns its file:// URL and
    SHA-256."""

    zip_path = tmp / "release" / f"allure-{version}.zip"
    zip_path.parent.mkdir()
    with zipfile.ZipFile(zip_path, "w") as archive:
        info = zipfile.ZipInfo(f"allure-{version}/bin/allure")
        info.external_attr = 0o755 << 16
        archive.writestr(info, "#!/bin/sh\necho allure stub\n")
    return f"file://{zip_path}", hashlib.sha256(zip_path.read_bytes()).hexdigest()


def install(tmp: Path, url: str, sha: str, version: str = "9.9.9") -> subprocess.CompletedProcess[str]:
    github_path = tmp / "github_path"
    github_path.touch()
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "ALLURE_VERSION": version,
        "ALLURE_SHA256": sha,
        "ALLURE_URL": url,
        "GITHUB_PATH": str(github_path),
    }
    return subprocess.run(
        [str(SCRIPT), "install", str(tmp / "tools")],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_install_checks_the_checksum_and_adds_the_bin_dir_to_the_path(tmp_path: Path) -> None:
    url, sha = fake_release(tmp_path, "9.9.9")
    proc = install(tmp_path, url, sha)
    assert proc.returncode == 0, proc.stderr
    bin_dir = tmp_path / "tools" / "allure-9.9.9" / "bin"
    assert proc.stdout.strip() == str(bin_dir)
    assert (tmp_path / "github_path").read_text() == f"{bin_dir}\n"
    assert subprocess.run([str(bin_dir / "allure")], capture_output=True, text=True, check=True).stdout == (
        "allure stub\n"
    )
    assert not (tmp_path / "tools" / "allure-9.9.9.zip").exists()


def test_install_refuses_a_zip_with_another_checksum(tmp_path: Path) -> None:
    url, _ = fake_release(tmp_path, "9.9.9")
    proc = install(tmp_path, url, "0" * 64)
    assert proc.returncode == 1
    assert "checksum mismatch for allure-9.9.9.zip: expected " + "0" * 64 in proc.stderr
    assert not (tmp_path / "tools" / "allure-9.9.9").exists()
    assert (tmp_path / "github_path").read_text() == ""


def test_install_needs_the_pinned_version_and_checksum(tmp_path: Path) -> None:
    proc = install(tmp_path, "file:///nonexistent", "")
    assert proc.returncode == 1
    assert "ALLURE_VERSION and ALLURE_SHA256 are required" in proc.stderr
