"""Compare independent Python scores and Rust results across all held-out queries."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import verify

ROOT = Path(__file__).resolve().parents[1]


def check(cli):
    def rust(*args):
        return json.loads(subprocess.check_output([cli, *args]))

    fixture = ROOT / "tests" / "conformance"
    expected = json.loads((fixture / "expected_scores.json").read_bytes())
    for q, want in expected["queries"].items():
        got = rust("query", fixture / "asymmetric", "--input", q, "--scores")
        if any(got[key] != value for key, value in want.items()):
            raise ValueError(f"asymmetric fixture mismatch for {q}")
    print(len(expected["queries"]), "exact rational fixture checks passed")
    count = 0
    for archive in sorted((ROOT / "adapters").glob("*.cora")):
        report = verify.Report()
        package = verify.validate_package(verify.read_zip(archive), report)
        if not report.ok:
            raise ValueError(report.failures)
        dataset = ROOT / "datasets" / archive.stem / "heldout.jsonl"
        for line in dataset.read_bytes().splitlines():
            q = json.loads(line)["input"]["query"]
            actual = rust("query", archive, "--input", q, "--scores")
            expected = verify.score_package(package, q)
            for key in ("source", "status", "evidence"):
                if actual[key] != expected[key]:
                    raise ValueError((archive.name, q, key))
            np.testing.assert_allclose(
                [actual["scores"][name] for name in package["pages"]],
                expected["scores"], rtol=1e-12, atol=1e-12,
            )
            count += 1
    if count != 159:
        raise ValueError(f"incomplete benchmark ({count})")
    print(count, "independent score and decision comparisons passed")
    with tempfile.TemporaryDirectory() as tmp:
        legacy = ROOT / "examples" / "build.cora"
        migrated = Path(tmp) / "rust"
        rewritten = Path(tmp) / "python"
        rust("migrate", legacy, "--output", migrated)
        verify.migrate_legacy(verify.load_legacy_bundle(legacy), rewritten)
        rust("validate", rewritten)
        for q in ("LNK2019", "dependency resolution", "xyzzy"):
            def query(path):
                return rust("query", path, "--input", q, "--scores")
            if query(rewritten) != query(migrated):
                raise ValueError(f"migration mismatch for {q}")
        print("Independent export matches Rust migration")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", default="cora")
    check(parser.parse_args().cli)
