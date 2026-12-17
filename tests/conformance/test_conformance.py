"""Conformance tests for the independent Python verifier.

Run with plain Python or with pytest:

    python tests/conformance/test_conformance.py
    python -m pytest tests/conformance -q

The tests cover the asymmetric fixture, the equivalence of the folder and the
stored ZIP forms, and the agreement between the verifier and the exact
rational expectations recorded in expected_scores.json.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import verify  # noqa: E402

FIXTURE = ROOT / "tests" / "conformance" / "asymmetric"
EXPECTED = ROOT / "tests" / "conformance" / "expected_scores.json"
TOLERANCE = 1e-12


def load_expected():
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "verify.py"), *[str(a) for a in args]],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )


def test_fixture_valid():
    result = run_cli(FIXTURE)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "RESULT PASS" in result.stdout


def test_scores_match_exact_expectations():
    expected = load_expected()
    files, _ = verify.read_package(FIXTURE)
    report = verify.Report()
    package = verify.validate_package(files, report)
    assert report.ok, report.failures
    assert package["alpha"] == expected["alpha"]
    assert package["vocabulary"] == expected["vocabulary"]
    assert package["pages"] == expected["pages"]
    for query, wanted in expected["queries"].items():
        outcome = verify.score_package(package, query)
        assert outcome["status"] == wanted["status"], query
        assert outcome["source"] == wanted["source"], query
        for i, page in enumerate(package["pages"]):
            got = outcome["scores"][i]
            want = wanted["scores"][page]
            assert abs(got - want) <= TOLERANCE + TOLERANCE * abs(want), (query, page)


def test_cli_query_reports_the_expected_page():
    result = run_cli(FIXTURE, "--query", "build stamp vendor")
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout.splitlines()[0])
    assert payload["status"] == "retrieved"
    assert payload["source"] == "beta.md"
    assert payload["wiki"].startswith("wiki-rank2-v1:")


def test_folder_and_zip_carry_identical_files():
    files, _ = verify.read_package(FIXTURE)
    with tempfile.TemporaryDirectory() as tmp:
        archive_path = Path(tmp) / "asymmetric.cora"
        with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_STORED) as archive:
            for name in sorted(files):
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_STORED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, files[name])
        zipped, kind = verify.read_package(archive_path)
        assert kind == "zip"
        assert zipped == files
        result = run_cli(archive_path)
        assert result.returncode == 0, result.stdout + result.stderr


def test_fixture_generation_is_deterministic():
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "asymmetric"
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "make_fixture.py"), "--out", str(out),
             "--expected", str(Path(tmp) / "expected_scores.json")],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
        )
        assert result.returncode == 0, result.stdout + result.stderr
        original = {p.relative_to(FIXTURE): p.read_bytes() for p in FIXTURE.rglob("*") if p.is_file()}
        regenerated = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
        assert regenerated == original


def test_refuses_existing_fixture_directory():
    with tempfile.TemporaryDirectory() as tmp:
        sentinel = Path(tmp) / "keep"
        sentinel.write_bytes(b"preserve")
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "make_fixture.py"),
             "--out", tmp, "--expected", str(Path(tmp) / "new.json")],
            capture_output=True,
        )
        assert result.returncode != 0 and sentinel.read_bytes() == b"preserve"


def main():
    failures = []
    for name, function in sorted(globals().items()):
        if name.startswith("test_") and callable(function):
            try:
                function()
                print(f"PASS {name}")
            except AssertionError as exc:
                failures.append(name)
                print(f"FAIL {name}: {exc}")
    print(f"RESULT {'PASS' if not failures else 'FAIL'} ({len(failures)} failed)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
