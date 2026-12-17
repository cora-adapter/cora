"""Generate the asymmetric conformance fixture and its expected scores.

The fixture is a small but fully valid CoRA 1.0-rc.1 folder. It is asymmetric
on purpose: the vocabulary holds 5 terms, the package holds 3 pages, alpha is
3.0 instead of the default 2.0 and the A and B factors differ.

Expected scores are computed here with exact rational arithmetic (fractions,
no numpy, no safetensors) so that the verifier is checked against an
independent implementation instead of against itself.

Usage:
    python scripts/make_fixture.py [--out tests/conformance/asymmetric]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from fractions import Fraction
from pathlib import Path

import numpy as np
from safetensors.numpy import save_file

ROOT = Path(__file__).resolve().parent.parent
A_KEY = "router.lora_A.weight"
B_KEY = "router.lora_B.weight"
ALPHA = 3.0
VOCABULARY = ["build", "cache", "link", "stamp", "vendor"]
A_ROWS = [
    [Fraction(1, 2), Fraction(-1, 4), Fraction(3, 4), Fraction(3, 2), Fraction(-1, 2)],
    [Fraction(1), Fraction(1, 2), Fraction(-1, 4), Fraction(3, 4), Fraction(2)],
]
B_ROWS = [
    [Fraction(1), Fraction(-1, 2)],
    [Fraction(1, 4), Fraction(3, 2)],
    [Fraction(-1), Fraction(1, 4)],
]
PAGES = {
    "alpha.md": (
        "---\ntype: Procedure\ntitle: Alpha build\n---\n"
        "Build the cache and verify the vendor tree.\n"
    ),
    "beta.md": (
        "---\ntype: Procedure\ntitle: Beta link\n---\n"
        "Inspect the linker and record the missing stamp.\n"
    ),
    "gamma.md": (
        "---\ntype: Procedure\ntitle: Gamma\n---\n"
        "Repeat the flaky tests and record a mismatch.\n"
    ),
}
QUERIES = [
    "build stamp vendor",
    "flaky mismatch",
    "cache",
    "nothingmatches",
]
# Hand computed with the formulas in spec/README.md section 3.
KNOWN_SCORES = {
    "build stamp vendor": {"alpha.md": 1.4375, "beta.md": 10.0, "gamma.md": -0.84375},
}


def tokenize(text):
    terms = set()
    run = []
    for ch in text:
        if ch.isalnum():
            run.append(ch)
        else:
            if run:
                terms.add("".join(run))
                run = []
    if run:
        terms.add("".join(run))
    return {
        t for t in terms
        if len(t) > 1 and t.lower() not in
        {"the", "of", "and", "to", "in", "on", "with", "for", "is", "an", "before", "that"}
    }


def digest(pages):
    hasher = hashlib.sha256()
    for name, body in pages:
        hasher.update(json.dumps([name, body], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return "wiki-rank2-v1:" + hasher.hexdigest()


def expected(query):
    """Score the fixture with exact rational arithmetic."""
    features = tokenize(query)
    z = [Fraction(0), Fraction(0)]
    for j, term in enumerate(VOCABULARY):
        if term in features:
            z[0] += A_ROWS[0][j]
            z[1] += A_ROWS[1][j]
    scores = {}
    for i, (name, body) in enumerate(sorted(PAGES.items())):
        lexical = len(tokenize(body) & features)
        update = (Fraction(ALPHA) / 2) * (B_ROWS[i][0] * z[0] + B_ROWS[i][1] * z[1])
        scores[name] = Fraction(lexical) + update
    order = sorted(scores, key=lambda k: -scores[k])
    best = scores[order[0]]
    second = scores[order[1]] if len(order) > 1 else None
    matched = any(
        term in VOCABULARY or any(term in tokenize(body) for body in PAGES.values())
        for term in features
    )
    abstain = (
        not matched
        or best < Fraction(1, 2)
        or (second is not None and best - second < Fraction(3, 20))
    )
    return {
        "scores": {k: float(v) for k, v in scores.items()},
        "status": "abstain" if abstain else "retrieved",
        "source": None if abstain else order[0],
    }


def build(destination):
    pages = sorted(PAGES.items())
    files = {}
    files["adapter_config.json"] = (
        json.dumps(
            {
                "format": "cora",
                "version": "1.0-rc.1",
                "architecture": "lexical-rank2",
                "rank": 2,
                "alpha": ALPHA,
                "pages": [name for name, _ in pages],
                "base": digest(pages),
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    ).encode("utf-8")
    files["vocabulary.json"] = (
        json.dumps(VOCABULARY, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    files["knowledge/index.md"] = (
        "# Procedures\n\n" + "".join(f"- [{name}]({name})\n" for name, _ in pages)
    ).encode("utf-8")
    for name, body in pages:
        files[f"knowledge/{name}"] = body.encode("utf-8")
    files["README.md"] = (
        "# CoRA conformance fixture\n\nAsymmetric lexical-rank2 package used by the "
        "Python conformance verifier. alpha is 3.0, the vocabulary holds 5 terms and the "
        "package holds 3 pages.\n"
    ).encode("utf-8")
    files["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    files["evaluation.json"] = b'{"status":"unevaluated"}'

    destination.mkdir(parents=True)
    (destination / "knowledge").mkdir()
    a = np.array([[float(v) for v in row] for row in A_ROWS], dtype=np.float64)
    b = np.array([[float(v) for v in row] for row in B_ROWS], dtype=np.float64)
    save_file({A_KEY: a, B_KEY: b}, str(destination / "adapter_model.safetensors"))
    files["adapter_model.safetensors"] = (destination / "adapter_model.safetensors").read_bytes()
    for name, data in files.items():
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    manifest = {
        "files": {
            name: hashlib.sha256(data).hexdigest()
            for name, data in sorted(files.items())
            if name != "manifest.json"
        }
    }
    (destination / "manifest.json").write_bytes(
        (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the asymmetric conformance fixture.")
    parser.add_argument(
        "--out", default=str(ROOT / "tests" / "conformance" / "asymmetric")
    )
    parser.add_argument(
        "--expected", default=str(ROOT / "tests" / "conformance" / "expected_scores.json")
    )
    args = parser.parse_args(argv)

    if Path(args.expected).exists() or Path(args.out).exists():
        parser.error("use fresh output paths")
    destination = build(Path(args.out))
    expectations = {query: expected(query) for query in QUERIES}
    for query, wanted in KNOWN_SCORES.items():
        got = expectations[query]["scores"]
        assert got == wanted, f"hand computed scores disagree: {got} != {wanted}"
    Path(args.expected).write_text(
        json.dumps(
            {
                "fixture": os.path.relpath(destination, ROOT).replace("\\", "/"),
                "alpha": ALPHA,
                "vocabulary": VOCABULARY,
                "pages": sorted(PAGES),
                "queries": expectations,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {destination} and {args.expected}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
