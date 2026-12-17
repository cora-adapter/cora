"""Independent conformance verifier for the CoRA 1.0-rc.1 (lexical-rank2) profile.

Clean-room Python implementation of spec/README.md. It never calls the Rust
reference implementation. Weights are read with the official ``safetensors``
library, maths uses ``numpy``, and package documents are checked against the
JSON Schemas in ``schemas/``.

CLI
---
    python scripts/verify.py PATH [--legacy examples/build.cora]
                                 [--query TEXT] [--rewrite NEWFOLDER]

PATH may be a new-format package folder, a stored ZIP ``.cora`` archive, or a
legacy v1 JSON bundle. ``--rewrite`` writes a new folder with Python: a legacy
bundle is migrated into the 1.0-rc.1 format, a package is materialised as a
folder with byte-identical files. ``--legacy`` compares every value and every
score against a legacy v1 JSON bundle.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
from safetensors import deserialize

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None

FORMAT = "cora"
VERSION = "1.0-rc.1"
ARCHITECTURE = "lexical-rank2"
RANK = 2
DEFAULT_ALPHA = 2.0
DIGEST_PREFIX = "wiki-rank2-v1:"

CONFIG = "adapter_config.json"
MODEL = "adapter_model.safetensors"
VOCABULARY = "vocabulary.json"
MANIFEST = "manifest.json"
INDEX = "knowledge/index.md"
LICENSE = "LICENSE"
README = "README.md"
EVALUATION = "evaluation.json"
A_KEY = "router.lora_A.weight"
B_KEY = "router.lora_B.weight"

MAX_PAYLOAD = 64 * 1024 * 1024
MAX_ENTRIES = 4096
MAX_OVERHEAD = 1024 * 1024
MAX_DOCUMENT_BYTES = 8192
MIN_SCORE = 0.5
MIN_GAP = 0.15
TOLERANCE = 1e-12

STOPWORDS = frozenset("the of and to in on with for is an before that".split())
DEVICE_NAMES = frozenset(
    ["con", "prn", "aux", "nul", "index"]
    + [f"com{i}" for i in range(1, 10)]
    + [f"lpt{i}" for i in range(1, 10)]
)
PAGE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,120}\.md$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
DIGEST_RE = re.compile(r"^wiki-rank2-v1:[0-9a-f]{64}$")


class Report:
    """Collects check outcomes without aborting on the first problem."""

    def __init__(self) -> None:
        self.failures = []
        self.passes = []

    def check(self, ok, message):
        (self.passes if ok else self.failures).append(message)
        return ok

    def note(self, message):
        self.passes.append(message)

    @property
    def ok(self):
        return not self.failures


class VerifyError(Exception):
    pass


# --------------------------------------------------------------------------
# Text, tokens and digest (spec sections 2 and 3)
# --------------------------------------------------------------------------


def token_runs(text):
    """Maximal Unicode alphanumeric runs, as the reference runtime splits them."""
    runs = []
    current = []
    for ch in text:
        if ch.isalnum():
            current.append(ch)
        else:
            if current:
                runs.append("".join(current))
                current = []
    if current:
        runs.append("".join(current))
    return runs


def tokenize(text):
    """Lowercased, deduplicated, stop-word free token set."""
    terms = set()
    for run in token_runs(text):
        if len(run) < 2:
            continue
        lowered = run.lower()
        if lowered in STOPWORDS:
            continue
        terms.add(lowered)
    return terms


def compact_json(value):
    """Compact JSON with non-ASCII and slash left unescaped."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def wiki_digest(pages):
    """SHA-256 over the concatenation of compact [basename, document] arrays."""
    digest = hashlib.sha256()
    for page_id, document in pages:
        digest.update(compact_json([page_id, document]).encode("utf-8"))
    return DIGEST_PREFIX + digest.hexdigest()


def parse_okf(document):
    """Return (frontmatter, body) when the document is a valid OKF procedure."""
    if not document.startswith("---\n"):
        return None
    head, sep, body = document[4:].partition("\n---\n")
    if not sep:
        return None
    typed = any(
        line.strip().startswith("type:") and line.split(":", 1)[1].strip()
        for line in head.split("\n")
    )
    if not typed:
        return None
    if not body.strip() or len(body.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        return None
    return head, body


def is_page_id(name):
    if not PAGE_ID_RE.fullmatch(name):
        return False
    return name[:-3].lower() not in DEVICE_NAMES


def allowed_path(name):
    if name in (CONFIG, MODEL, VOCABULARY, MANIFEST, LICENSE, README, EVALUATION):
        return True
    if name == INDEX:
        return True
    if name.startswith("knowledge/"):
        return is_page_id(name[len("knowledge/"):])
    return False


# --------------------------------------------------------------------------
# Package reading
# --------------------------------------------------------------------------


def read_folder(root):
    if root.is_symlink():
        raise VerifyError("package root is a symlink")
    files = {}
    remaining = MAX_PAYLOAD
    def bounded(entry):
        nonlocal remaining
        if len(files) >= MAX_ENTRIES or entry.stat().st_size > remaining:
            raise VerifyError("package limit exceeded")
        with entry.open("rb") as handle:
            data = handle.read(remaining + 1)
        remaining -= len(data)
        if remaining < 0:
            raise VerifyError("package limit exceeded")
        return data
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if entry.is_symlink():
            raise VerifyError(f"symlink entry {entry.name}")
        if entry.name == "knowledge":
            if not entry.is_dir():
                raise VerifyError("knowledge is not a directory")
            continue
        if not entry.is_file():
            raise VerifyError(f"expected regular file {entry.name}")
        files[entry.name] = bounded(entry)
    knowledge = root / "knowledge"
    if knowledge.is_dir():
        for entry in sorted(knowledge.iterdir(), key=lambda p: p.name):
            if entry.is_symlink():
                raise VerifyError(f"symlink entry knowledge/{entry.name}")
            if not entry.is_file():
                raise VerifyError(f"expected regular file knowledge/{entry.name}")
            files["knowledge/" + entry.name] = bounded(entry)
    return files


def read_zip(path):
    if path.is_symlink():
        raise VerifyError("archive is a symlink")
    files = {}
    if path.stat().st_size > MAX_PAYLOAD + MAX_OVERHEAD:
        raise VerifyError("archive too large")
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise VerifyError("too many archive entries")
        if sum(i.file_size for i in infos) > MAX_PAYLOAD:
            raise VerifyError("payload too large")
        if archive.comment:
            raise VerifyError("archive comment present")
        names = [info.filename for info in infos]
        if names != sorted(names):
            raise VerifyError("archive entries are not in lexical order")
        for info in infos:
            name = info.filename
            if not allowed_path(name) or (info.external_attr >> 16) & 0o170000 not in (0, 0o100000):
                raise VerifyError("unsupported archive entry")
            if info.is_dir():
                raise VerifyError(f"explicit directory entry {name}")
            if info.compress_type != zipfile.ZIP_STORED:
                raise VerifyError(f"entry {name} is not stored")
            if info.flag_bits & 0x1:
                raise VerifyError(f"entry {name} is encrypted")
            if info.date_time != (1980, 1, 1, 0, 0, 0):
                raise VerifyError(f"entry {name} has a non canonical timestamp")
            mode = (info.external_attr >> 16) & 0o7777
            if mode != 0o644:
                raise VerifyError(f"entry {name} has mode {oct(mode)}")
            if "\\" in name or name.startswith("/") or ".." in name.split("/"):
                raise VerifyError(f"entry {name} has an unsafe path")
            if name in files:
                raise VerifyError(f"duplicate entry {name}")
            files[name] = archive.read(info)
    payload = sum(len(v) for v in files.values())
    if payload > MAX_PAYLOAD:
        raise VerifyError("payload exceeds 64 MiB")
    if path.stat().st_size - payload > MAX_OVERHEAD:
        raise VerifyError("archive overhead exceeds 1 MiB")
    return files


def read_package(path):
    if path.is_dir():
        return read_folder(path), "folder"
    if path.is_file() and zipfile.is_zipfile(path):
        return read_zip(path), "zip"
    return {}, "unknown"


# --------------------------------------------------------------------------
# JSON helpers
# --------------------------------------------------------------------------


def load_json_strict(data, label):
    def hook(pairs):
        seen = set()
        for key, _ in pairs:
            if key in seen:
                raise VerifyError(f"{label} has duplicate key {key}")
            seen.add(key)
        return dict(pairs)

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=hook)
    except VerifyError:
        raise
    except Exception as exc:
        raise VerifyError(f"{label} is not valid JSON: {exc}") from exc


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def schema_dir():
    return Path(__file__).resolve().parent.parent / "schemas"


def validate_schema(document, name, report):
    if jsonschema is None:
        report.check(False, "jsonschema missing (pip install -r scripts/requirements.txt)")
        return
    path = schema_dir() / name
    if not path.is_file():
        report.check(False, f"missing schema {name}")
        return
    schema = json.loads(path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(document), key=lambda e: list(e.path))
    if errors:
        for error in errors:
            location = "/".join(str(p) for p in error.path) or "<root>"
            report.check(False, f"{name} schema violation at {location}: {error.message}")
    else:
        report.check(True, f"{name} matches {name}")


# --------------------------------------------------------------------------
# Package validation
# --------------------------------------------------------------------------


def validate_package(files, report):
    """Validate a new-format package and return its decoded values."""
    result = {}

    for name in files:
        report.check(allowed_path(name), f"allowed path {name}")
    lowered = [name.lower() for name in files]
    report.check(len(set(lowered)) == len(lowered), "no case colliding paths")
    report.check(len(files) <= MAX_ENTRIES, "entry count within 4096")
    report.check(
        sum(len(v) for v in files.values()) <= MAX_PAYLOAD, "payload within 64 MiB"
    )

    for name, data in files.items():
        if name == MODEL:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            report.check(False, f"{name} is not valid UTF-8")
            continue
        report.check(not text.startswith("\ufeff"), f"{name} has no BOM")
        report.check("\r" not in text, f"{name} uses LF newlines")

    for required in (CONFIG, MODEL, VOCABULARY, MANIFEST, INDEX, LICENSE, README, EVALUATION):
        report.check(required in files, f"contains {required}")

    if EVALUATION in files:
        validate_schema(load_json_strict(files[EVALUATION], EVALUATION), "evaluation.schema.json", report)
    if MANIFEST in files:
        manifest = load_json_strict(files[MANIFEST], MANIFEST)
        report.check(isinstance(manifest, dict), "manifest is a JSON object")
        if isinstance(manifest, dict):
            report.check(set(manifest) == {"files"}, "manifest has only a files map")
            entries = manifest.get("files")
            report.check(isinstance(entries, dict), "manifest.files is a JSON object")
            if isinstance(entries, dict):
                expected = {k: sha256_hex(v) for k, v in files.items() if k != MANIFEST}
                report.check(
                    set(entries) == set(expected),
                    "manifest covers every file except itself",
                )
                for name, want in sorted(expected.items()):
                    got = entries.get(name)
                    if got == want:
                        report.check(True, f"manifest digest for {name}")
                    else:
                        report.check(False, f"manifest digest mismatch for {name}: {got} != {want}")
                report.check(
                    all(isinstance(v, str) and HEX64_RE.match(v) for v in entries.values()),
                    "manifest digests are lowercase sha256",
                )
            validate_schema(manifest, "manifest.schema.json", report)

    if CONFIG not in files:
        return result
    config = load_json_strict(files[CONFIG], CONFIG)
    validate_schema(config, "adapter_config.schema.json", report)
    if not isinstance(config, dict):
        return result
    report.check(
        set(config) == {"format", "version", "architecture", "rank", "alpha", "pages", "base"},
        "adapter_config.json has exactly the seven required fields",
    )
    report.check(config.get("format") == FORMAT, "format is 'cora'")
    report.check(config.get("version") == VERSION, "version is '1.0-rc.1'")
    report.check(config.get("architecture") == ARCHITECTURE, "architecture is 'lexical-rank2'")
    report.check(config.get("rank") == RANK, "rank is 2")
    alpha = config.get("alpha")
    report.check(
        isinstance(alpha, (float, int)) and not isinstance(alpha, bool) and math.isfinite(alpha) and alpha > 0,
        "alpha is a positive finite float",
    )
    pages = config.get("pages")
    if isinstance(pages, list) and all(isinstance(p, str) for p in pages):
        report.check(all(PAGE_ID_RE.fullmatch(p) for p in pages), "page names are valid .md basenames")
        report.check(
            all(p[:-3].lower() not in DEVICE_NAMES for p in pages),
            "page names avoid reserved device names",
        )
        report.check(
            all(pages[i] < pages[i + 1] for i in range(len(pages) - 1)),
            "pages are strictly ascending",
        )
        report.check("index.md" not in pages, "pages exclude index.md")
        report.check(len(set(pages)) == len(pages), "pages are unique")
    else:
        report.check(False, "pages is an array of strings")
        pages = []
    base = config.get("base")
    report.check(
        isinstance(base, str) and bool(DIGEST_RE.match(base)),
        "base is a legacy wiki digest string",
    )

    vocab = []
    if VOCABULARY in files:
        raw = load_json_strict(files[VOCABULARY], VOCABULARY)
        validate_schema(raw, "vocabulary.schema.json", report)
        if isinstance(raw, list):
            vocab = raw
            report.check(len(vocab) > 0, "vocabulary is nonempty")
            report.check(
                all(isinstance(t, str) and t for t in vocab),
                "vocabulary holds nonempty strings",
            )
            report.check(
                all(vocab[i].encode("utf-8") < vocab[i + 1].encode("utf-8")
                    for i in range(len(vocab) - 1)),
                "vocabulary is sorted by UTF-8 bytes",
            )
            report.check(len(set(vocab)) == len(vocab), "vocabulary is unique")
        else:
            report.check(False, "vocabulary is an array")

    report.check(len(files) == len(pages) + 8, "exact file set")
    report.check(bool(pages) and bool(vocab), "positive dimensions")
    for key in (INDEX, LICENSE, README):
        report.check(bool(files.get(key,b"").strip()), f"nonempty {key}")
    documents = {}
    for name in pages:
        key = f"knowledge/{name}"
        if key not in files:
            report.check(False, f"knowledge/{name} exists")
            continue
        document = files[key].decode("utf-8", errors="replace")
        documents[name] = document
        report.check(
            parse_okf(document) is not None, f"knowledge/{name} is a valid OKF procedure"
        )
    present = sorted(
        n[len("knowledge/"):] for n in files
        if n.startswith("knowledge/") and n != INDEX
    )
    report.check(present == sorted(pages), "knowledge holds exactly the configured pages")
    report.check(INDEX in files, "knowledge/index.md present")
    if INDEX in files:
        report.check(
            bool(files[INDEX].decode("utf-8", errors="replace").strip()),
            "knowledge/index.md is not empty",
        )

    digest = wiki_digest([(pid, documents[pid]) for pid in pages])
    report.check(digest == base, f"knowledge digest matches base ({digest})")

    a = b = None
    if MODEL in files:
        try:
            size = int.from_bytes(files[MODEL][:8], "little")
            load_json_strict(files[MODEL][8:8+size], MODEL)
            decoded = deserialize(bytes(files[MODEL]))
        except Exception as exc:
            report.check(False, f"adapter_model.safetensors parses: {exc}")
            decoded = []
        tensors = {}
        for name, info in decoded:
            dtype = str(info["dtype"])
            shape = tuple(int(v) for v in info["shape"])
            array = None
            if dtype == "F64":
                array = np.frombuffer(bytes(info["data"]), dtype="<f8").reshape(shape)
            tensors[name] = (dtype, shape, array)
        report.check(set(tensors) == {A_KEY, B_KEY}, "model holds exactly the two router tensors")
        if A_KEY in tensors:
            dtype, shape, a = tensors[A_KEY]
            report.check(dtype == "F64", "router.lora_A.weight is F64")
            report.check(
                len(shape) == 2 and shape == (RANK, len(vocab)),
                f"router.lora_A.weight has shape [2,{len(vocab)}]",
            )
            report.check(a is not None and bool(np.all(np.isfinite(a))), "A weights are finite")
        if B_KEY in tensors:
            dtype, shape, b = tensors[B_KEY]
            report.check(dtype == "F64", "router.lora_B.weight is F64")
            report.check(
                len(shape) == 2 and shape == (len(pages), RANK),
                f"router.lora_B.weight has shape [{len(pages)},2]",
            )
            report.check(b is not None and bool(np.all(np.isfinite(b))), "B weights are finite")

    result.update(
        config=config,
        pages=pages,
        documents=documents,
        vocabulary=vocab,
        digest=digest,
        a=a,
        b=b,
        alpha=alpha if isinstance(alpha, (float, int)) else DEFAULT_ALPHA,
    )
    return result


# --------------------------------------------------------------------------
# Scoring (spec section 3)
# --------------------------------------------------------------------------


def score_package(package, query):
    """Score a decoded package for a query and apply the abstention rules."""
    pages = package["pages"]
    documents = package["documents"]
    vocabulary = package["vocabulary"]
    a = package["a"]
    b = package["b"]
    alpha = package["alpha"]

    features = tokenize(query)
    index = {term: i for i, term in enumerate(vocabulary)}
    vector = np.zeros(len(vocabulary), dtype=np.float64)
    for term in features:
        if term in index:
            vector[index[term]] = 1.0
    z = a @ vector
    page_terms = {pid: tokenize(documents[pid]) for pid in pages}
    scores = []
    for i, pid in enumerate(pages):
        lexical = float(len(page_terms[pid] & features))
        scores.append(lexical + (alpha / 2.0) * float(np.dot(b[i], z)))

    order = sorted(range(len(pages)), key=lambda i: -scores[i])
    best = scores[order[0]]
    second = scores[order[1]] if len(order) > 1 else None
    matched = any(
        not term.startswith("@")
        and (term in index or any(term in page_terms[pid] for pid in pages))
        for term in features
    )
    abstain = (
        not matched
        or best < MIN_SCORE
        or (second is not None and best - second < MIN_GAP)
    )
    if abstain:
        return {"status": "abstain", "source": None, "evidence": None, "scores": scores}
    winner = order[0]
    return {
        "status": "retrieved",
        "source": pages[winner],
        "evidence": documents[pages[winner]],
        "wiki": package["digest"],
        "scores": scores,
    }


def legacy_view(bundle, query):
    """Page order, digest, term pairs, page pairs and scores of a legacy bundle."""
    pages = sorted(bundle["pages"].items())
    if any(not is_page_id(name) for name, _ in pages):
        raise VerifyError("invalid legacy page id")
    adapter = bundle["adapter"]
    a_map = {k: [float(v[0]), float(v[1])] for k, v in adapter["a"].items()}
    b_rows = [[float(v[0]), float(v[1])] for v in adapter["b"]]
    features = tokenize(query)
    z = [0.0, 0.0]
    for term in features:
        if term in a_map:
            z[0] += a_map[term][0]
            z[1] += a_map[term][1]
    page_terms = {pid: tokenize(body) for pid, body in pages}
    scores = {}
    lexical = {}
    for i, (pid, _) in enumerate(pages):
        lexical[pid] = float(len(page_terms[pid] & features))
        scores[pid] = lexical[pid] + b_rows[i][0] * z[0] + b_rows[i][1] * z[1]
    return {
        "pages": [pid for pid, _ in pages],
        "documents": dict(pages),
        "digest": wiki_digest(pages),
        "a": a_map,
        "b": b_rows,
        "z": z,
        "features": features,
        "lexical": lexical,
        "scores": scores,
    }


# --------------------------------------------------------------------------
# Legacy comparison
# --------------------------------------------------------------------------


def compare_with_legacy(package, bundle, query, report):
    """Compare every package value and score against a legacy v1 bundle."""
    view = legacy_view(bundle, query or "")
    adapter = bundle["adapter"]
    alpha = package["alpha"]
    scale = alpha / 2.0

    report.check(
        package["digest"] == view["digest"], "knowledge digest equals the legacy wiki digest"
    )
    report.check(package["pages"] == view["pages"], "page list equals the legacy page order")
    report.check(
        package["vocabulary"] == sorted(adapter["a"].keys()),
        "vocabulary equals the sorted legacy term pairs",
    )
    for pid, body in view["documents"].items():
        report.check(
            package["documents"].get(pid) == body, f"knowledge/{pid} equals the legacy document"
        )
    for j, term in enumerate(package["vocabulary"]):
        expected = view["a"].get(term)
        actual = [float(package["a"][0][j]), float(package["a"][1][j])]
        ok = (
            expected is not None
            and abs(expected[0] - actual[0]) <= TOLERANCE
            and abs(expected[1] - actual[1]) <= TOLERANCE
        )
        report.check(ok, f"A column for {term} equals the legacy term pair")
    for i, row in enumerate(view["b"]):
        actual = [float(package["b"][i][0]), float(package["b"][i][1])]
        ok = abs(row[0] - actual[0]) <= TOLERANCE and abs(row[1] - actual[1]) <= TOLERANCE
        report.check(ok, f"B row for {package['pages'][i]} equals the legacy page pair")

    if query:
        actual_scores = score_package(package, query)["scores"]
        for i, pid in enumerate(package["pages"]):
            update = scale * (
                view["b"][i][0] * view["z"][0] + view["b"][i][1] * view["z"][1]
            )
            expected = view["lexical"][pid] + update
            actual = actual_scores[i]
            ok = abs(expected - actual) <= TOLERANCE + TOLERANCE * abs(expected)
            report.check(
                ok, f"score for {pid} equals the legacy score with the alpha/2 scale "
                    f"({actual} vs {expected})"
            )


# --------------------------------------------------------------------------
# Rewriting
# --------------------------------------------------------------------------


def build_manifest(files):
    entries = {k: sha256_hex(v) for k, v in sorted(files.items()) if k != MANIFEST}
    return (json.dumps({"files": entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def migrate_legacy(bundle, destination):
    """Migrate a legacy v1 bundle into a 1.0-rc.1 package folder."""
    from safetensors.numpy import save_file

    pages = sorted(bundle["pages"].items())
    if any(not is_page_id(name) for name, _ in pages):
        raise VerifyError("invalid legacy page id")
    adapter = bundle["adapter"]
    vocabulary = sorted(adapter["a"].keys())
    a = np.zeros((RANK, len(vocabulary)), dtype=np.float64)
    for j, term in enumerate(vocabulary):
        pair = adapter["a"][term]
        a[0][j] = float(pair[0])
        a[1][j] = float(pair[1])
    b = np.array(
        [[float(row[0]), float(row[1])] for row in adapter["b"]], dtype=np.float64
    )
    digest = wiki_digest(pages)
    config = {
        "format": FORMAT,
        "version": VERSION,
        "architecture": ARCHITECTURE,
        "rank": RANK,
        "alpha": DEFAULT_ALPHA,
        "pages": [pid for pid, _ in pages],
        "base": digest,
    }
    files = {
        CONFIG: (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        VOCABULARY: (json.dumps(vocabulary, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        INDEX: ("# Procedures\n\n" + "".join(f"- [{pid}]({pid})\n" for pid, _ in pages)).encode("utf-8"),
        README: (
            "# CoRA retrieval adapter\n\nLocal, supervised rank-two procedure selection. "
            "Verify sources and permissions before sharing. No foundation model weights.\n"
        ).encode("utf-8"),
        LICENSE: (
            "No license granted by the exporter. Supply an authorized license before "
            "distribution.\n"
        ).encode("utf-8"),
        EVALUATION: b'{"status":"unevaluated"}',
    }
    for pid, body in pages:
        files[f"knowledge/{pid}"] = body.encode("utf-8")
    destination.mkdir(parents=True, exist_ok=False)
    (destination / "knowledge").mkdir(parents=True, exist_ok=True)
    model_path = destination / MODEL
    save_file({A_KEY: a, B_KEY: b}, str(model_path))
    files[MODEL] = model_path.read_bytes()
    model_path.unlink()
    for name, data in files.items():
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (destination / MANIFEST).write_bytes(build_manifest(files))


def materialise(files, destination):
    """Write a package folder with byte-identical files."""
    destination.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def load_legacy_bundle(path):
    if path.is_symlink() or path.stat().st_size > MAX_PAYLOAD:
        raise VerifyError("invalid legacy source")
    data = load_json_strict(path.read_bytes(), "legacy")
    if not isinstance(data, dict) or data.get("version") != 1:
        raise VerifyError("legacy bundle is not version 1")
    if not isinstance(data.get("pages"), dict) or not isinstance(data.get("adapter"), dict):
        raise VerifyError("legacy bundle is missing pages or adapter")
    adapter = data["adapter"]
    if not isinstance(adapter.get("a"), dict) or not isinstance(adapter.get("b"), list):
        raise VerifyError("legacy adapter is malformed")
    return data


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------


def verify_legacy_bundle(bundle, report):
    pages = sorted(bundle["pages"].items())
    report.check(len(pages) > 0, "legacy bundle has pages")
    report.check(
        str(bundle["adapter"].get("base", "")).startswith(DIGEST_PREFIX),
        "legacy base digest has the expected prefix",
    )
    for pid, body in pages:
        report.check(parse_okf(body) is not None, f"legacy page {pid} is a valid procedure")
    report.check(
        wiki_digest(pages) == bundle["adapter"].get("base"),
        "legacy base digest matches the legacy pages",
    )
    report.check(
        len(bundle["adapter"]["b"]) == len(pages), "legacy B rows match the page count"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Independent CoRA 1.0-rc.1 conformance verifier."
    )
    parser.add_argument("path", help="package folder, stored ZIP .cora, or legacy bundle")
    parser.add_argument("--legacy", help="legacy v1 JSON bundle to compare against")
    parser.add_argument("--query", help="run a retrieval query and print the result")
    parser.add_argument("--rewrite", help="write a Python generated folder to this path")
    args = parser.parse_args(argv)

    report = Report()
    path = Path(args.path)
    if path.is_symlink() or not (path.is_dir() or path.is_file()):
        print(f"FAIL {path} does not exist")
        print("RESULT FAIL (0 checks passed, 1 failed)")
        return 1

    files = {}
    kind = "unknown"
    legacy_source = None
    if path.is_dir():
        try:
            files, kind = read_package(path)
        except VerifyError as exc:
            report.check(False, f"folder rejected: {exc}")
    elif path.is_file() and zipfile.is_zipfile(path):
        try:
            files, kind = read_package(path)
        except VerifyError as exc:
            report.check(False, f"archive rejected: {exc}")
    elif path.is_file():
        try:
            legacy_source = load_legacy_bundle(path)
            kind = "legacy"
            report.note(f"legacy v1 bundle {path}")
        except Exception as exc:
            report.check(False, f"package rejected: {exc}")

    package = {}
    rewritten = False
    if kind == "legacy":
        verify_legacy_bundle(legacy_source, report)
        if args.rewrite and report.ok:
            migrate_legacy(legacy_source, Path(args.rewrite))
            report.note(f"migrated the legacy bundle into {args.rewrite}")
            files, kind = read_package(Path(args.rewrite))
            rewritten = True
        else:
            if args.query and report.ok:
                view = legacy_view(legacy_source, args.query)
                print(json.dumps(
                    {"status": "legacy-scores", "scores": view["scores"]}, ensure_ascii=False
                ))
            if args.legacy:
                report.check(False, "--legacy needs a package; use --rewrite to migrate first")

    if kind in ("folder", "zip"):
        package = validate_package(files, report)
        if args.rewrite and not rewritten and report.ok:
            materialise(files, Path(args.rewrite))
            report.note(f"materialised the package into {args.rewrite}")
        if args.legacy:
            try:
                compare_with_legacy(
                    package, load_legacy_bundle(Path(args.legacy)), args.query, report
                )
            except Exception as exc:
                report.check(False, f"legacy comparison failed: {exc}")
        if args.query and report.ok:
            outcome = score_package(package, args.query)
            printed = outcome
            print(json.dumps(printed, ensure_ascii=False))
            report.note(f"query {args.query!r} -> {outcome['status']}")

    for message in report.passes:
        print(f"PASS {message}")
    for message in report.failures:
        print(f"FAIL {message}")
    print(
        f"RESULT {'PASS' if report.ok else 'FAIL'} "
        f"({len(report.passes)} checks passed, {len(report.failures)} failed)"
    )
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
