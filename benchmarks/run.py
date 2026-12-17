#!/usr/bin/env python3
"""CoRA offline retrieval benchmark.

Standard library only, no network, no language model. The runner reads the datasets
in ``datasets/``, checks them offline, and compares retrieval strategies over the
held out cases.

Strategies
    no_help             no procedure is offered (abstention control)
    static_all_pages   the whole wiki is attached to every request (attachment control)
    lexical            term overlap retrieval over the knowledge pages
    aliases_from_train keyword alias table built from the training rows only
    bm25               conventional Okapi BM25 over the knowledge pages
    trained            the learned router, served by the real CLI from
                       ``adapters/<name>.cora`` (not reimplemented here)

The learned router is exercised through the documented call
``cora query PATH --input TEXT``, which prints one JSON object on stdout. The same
call against the folder checks trained archive and folder parity. Without a CLI the trained rows are reported as
unavailable together with the exact command that would be run.

Usage
    python benchmarks/run.py --output results.json
    python benchmarks/run.py --cli ./target/release/cora.exe --output results.json
    python benchmarks/run.py --self-test
"""

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASETS_DIR = os.path.join(ROOT, "datasets")
ADAPTERS_DIR = os.path.join(ROOT, "adapters")
DEFAULT_DATASETS = ("cora-base", "cora-build", "cora-recovery")
CLI_TIMEOUT_SECONDS = 30

# Tokenization and stop words mirror src/lib.rs so that the Python reference and the
# Rust implementation agree on which terms exist.
STOPWORDS = frozenset(
    (
        "the", "of", "and", "to", "in", "on", "with", "for", "is", "an",
        "before", "that",
    )
)

BM25_K1 = 1.5
BM25_B = 0.75

PYTHON_STRATEGIES = ("no_help", "static_all_pages", "lexical", "aliases_from_train", "bm25")
CLI_STRATEGIES = ("trained",)
ALL_STRATEGIES = PYTHON_STRATEGIES + CLI_STRATEGIES


def tokenize(text):
    """Lowercase alphanumeric tokens, drop one character tokens and stop words."""
    tokens = set()
    current = []
    for char in text:
        if char.isalnum():
            current.append(char)
        else:
            if len(current) > 1:
                tokens.add("".join(current).lower())
            current = []
    if len(current) > 1:
        tokens.add("".join(current).lower())
    return {token for token in tokens if token not in STOPWORDS}


def wiki_digest(pages):
    """Mirror the Rust digest: sha256 over the ordered (id, body) pairs."""
    digest = hashlib.sha256()
    for page in pages:
        payload = json.dumps([page["id"], page["body"]], ensure_ascii=False, separators=(",", ":"))
        digest.update(payload.encode("utf-8"))
    return "wiki-rank2-v1:%s" % digest.hexdigest()


def load_wiki(knowledge_dir):
    """Load the flat OKF page folder exactly like the Rust loader."""
    pages = []
    for name in sorted(os.listdir(knowledge_dir)):
        if not name.endswith(".md") or name == "index.md" or name.startswith("."):
            continue
        path = os.path.join(knowledge_dir, name)
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8") as handle:
            body = handle.read().replace("\r\n", "\n")
        if not body.startswith("---\n") or "\n---\n" not in body:
            continue
        header, _, rest = body.partition("\n---\n")
        typed = any(
            line.split(":", 1)[1].strip()
            for line in header.splitlines()
            if line.strip().startswith("type:")
        )
        if not typed or not rest.strip() or len(rest.encode("utf-8")) > 8192:
            continue
        pages.append({"id": name, "body": body, "terms": tokenize(body)})
    pages.sort(key=lambda page: page["id"])
    if not pages:
        raise SystemExit("no OKF pages in %s" % knowledge_dir)
    return pages


def load_rows(path):
    rows = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def check_rows(rows, pages, kind):
    """Offline data checks for one row file."""
    page_ids = {page["id"] for page in pages}
    problems = []
    seen = set()
    positives = 0
    negatives = 0
    for number, row in enumerate(rows, 1):
        if set(row) != {"input", "source"}:
            problems.append("row %d has unexpected keys %s" % (number, sorted(row)))
            continue
        if set(row["input"]) != {"query"}:
            problems.append("row %d has unexpected input keys %s" % (number, sorted(row["input"])))
            continue
        query = row["input"]["query"]
        if not isinstance(query, str) or not query.strip():
            problems.append("row %d has an empty query" % number)
            continue
        if query in seen:
            problems.append("row %d repeats a query inside the file" % number)
        seen.add(query)
        source = row["source"]
        if source is None:
            negatives += 1
        elif source in page_ids:
            positives += 1
        else:
            problems.append("row %d names an unknown source %r" % (number, source))
    return {
        "file": "%s.jsonl" % kind,
        "rows": len(rows),
        "positives": positives,
        "negatives": negatives,
        "problems": problems,
    }


def load_dataset(name, datasets_dir):
    base = os.path.join(datasets_dir, name)
    knowledge = os.path.join(base, "knowledge")
    pages = load_wiki(knowledge)
    train = load_rows(os.path.join(base, "train.jsonl"))
    heldout = load_rows(os.path.join(base, "heldout.jsonl"))
    train_sources = {row["source"] for row in train}
    train_queries = {row["input"]["query"] for row in train}
    leaked = sorted(train_queries & {row["input"]["query"] for row in heldout})
    index_present = os.path.isfile(os.path.join(knowledge, "index.md"))
    checks = {
        "knowledge_pages": len(pages),
        "index_md_present": index_present,
        "train": check_rows(train, pages, "train"),
        "heldout": check_rows(heldout, pages, "heldout"),
        "train_heldout_query_overlap": leaked,
        "cold_heldout_sources": sorted(
            {row["source"] for row in heldout if row["source"] is not None} - train_sources),
    }
    problems = list(checks["train"]["problems"]) + list(checks["heldout"]["problems"])
    if not index_present:
        problems.append("index.md is missing")
    if leaked:
        problems.append("train and heldout share %d queries" % len(leaked))
    checks["problems"] = problems
    return {
        "name": name,
        "dir": base,
        "knowledge": knowledge,
        "pages": pages,
        "train": train,
        "heldout": heldout,
        "train_sources": train_sources,
        "checks": checks,
    }


def build_alias_table(rows):
    """Keyword alias table built from the training rows only.

    An alias is a query term that occurs in exactly one training query, so it cannot be
    a generic word of the domain. The table maps the alias to the labelled page.
    """
    counts = {}
    for row in rows:
        for term in tokenize(row["input"]["query"]):
            counts[term] = counts.get(term, 0) + 1
    table = {}
    for row in rows:
        page = row["source"]
        for term in tokenize(row["input"]["query"]):
            if counts[term] == 1 and len(term) >= 4:
                table.setdefault(term, page)
    return table


def lexical_select(pages, query):
    """Term overlap retrieval, the repository baseline, with the Rust abstention gates."""
    terms = tokenize(query)
    if not terms:
        return None
    scores = [len(page["terms"] & terms) for page in pages]
    order = sorted(range(len(pages)), key=lambda position: (-scores[position], pages[position]["id"]))
    best = order[0]
    score = scores[best]
    if score < 1:
        return None
    if len(order) > 1 and score - scores[order[1]] < 1:
        return None
    return pages[best]["id"]


def bm25_select(pages, query):
    """Conventional Okapi BM25 over the knowledge pages."""
    documents = [page["terms"] for page in pages]
    lengths = [len(document) for document in documents]
    average = sum(lengths) / float(len(lengths)) if lengths else 0.0
    document_frequency = {}
    for document in documents:
        for term in document:
            document_frequency[term] = document_frequency.get(term, 0) + 1
    total = len(documents)
    terms = tokenize(query)
    scores = []
    for position, document in enumerate(documents):
        frequencies = {}
        for term in document:
            frequencies[term] = frequencies.get(term, 0) + 1
        score = 0.0
        for term in terms:
            if term not in frequencies:
                continue
            df = document_frequency.get(term, 0)
            idf = math.log(1.0 + (total - df + 0.5) / (df + 0.5))
            frequency = frequencies[term]
            denominator = frequency + BM25_K1 * (1.0 - BM25_B + BM25_B * lengths[position] / average)
            score += idf * (frequency * (BM25_K1 + 1.0)) / denominator
        scores.append(score)
    order = sorted(range(total), key=lambda position: (-scores[position], pages[position]["id"]))
    if not order or scores[order[0]] <= 0.0:
        return None
    return pages[order[0]]["id"]


def alias_select(pages, aliases, query):
    """Answer from the alias table built on the training rows only."""
    terms = tokenize(query)
    hits = {}
    for term in terms:
        page = aliases.get(term)
        if page:
            hits[page] = hits.get(page, 0) + 1
    if not hits:
        return None
    best = max(hits.values())
    winners = sorted(page for page, count in hits.items() if count == best)
    if len(winners) != 1:
        return None
    return winners[0]


def page_bytes(pages, page_id):
    for page in pages:
        if page["id"] == page_id:
            return len(page["body"].encode("utf-8"))
    return 0


def evaluate(rows, resolver, pages, train_sources, kind):
    """Score one resolver against the held out rows.

    A resolver returns the selected page id or None for an abstention. The attachment
    control resolves to every page and is reported with attachment metrics only.
    """
    positives = 0
    negatives = 0
    correct = 0
    wrong = 0
    missed = 0
    answered_negative = 0
    abstained_negative = 0
    warm = {"n": 0, "correct": 0, "wrong": 0, "abstained": 0}
    cold = {"n": 0, "correct": 0, "wrong": 0, "abstained": 0}
    attached_pages = 0
    attached_bytes = 0
    selected_count = 0
    gold_in_set = 0
    nonempty_on_negatives = 0
    total = len(rows)
    started = time.perf_counter()
    for row in rows:
        query = row["input"]["query"]
        gold = row["source"]
        selected, attached = resolver(query)
        attached_pages += len(attached)
        attached_bytes += sum(page_bytes(pages, page) for page in attached)
        if selected is not None:
            selected_count += 1
        if gold is None:
            negatives += 1
            if selected is None:
                abstained_negative += 1
            else:
                answered_negative += 1
            if kind == "attach" and attached:
                nonempty_on_negatives += 1
        else:
            positives += 1
            bucket = warm if gold in train_sources else cold
            bucket["n"] += 1
            if kind == "attach":
                if gold in attached:
                    gold_in_set += 1
            elif selected == gold:
                correct += 1
                bucket["correct"] += 1
                gold_in_set += 1
            elif selected is None:
                missed += 1
                bucket["abstained"] += 1
            else:
                wrong += 1
                bucket["wrong"] += 1
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    harmful = wrong + answered_negative
    result = {
        "kind": kind,
        "rows": total,
        "selected": selected_count,
        "positives": positives,
        "negatives": negatives,
        "coverage": round(selected_count / float(total), 6) if total else None,
        "abstention_rate": round((total - selected_count) / float(total), 6) if total else None,
        "harmful_rate": round(harmful / float(total), 6) if total else None,
        "harmful_count": harmful,
        "harmful_wrong_source": wrong,
        "harmful_answered_negative": answered_negative,
        "positive_accuracy": round(correct / float(positives), 6) if positives else None,
        "positive_correct": correct,
        "positive_wrong_source": wrong,
        "positive_abstained": missed,
        "negative_abstained": abstained_negative,
        "warm_positives": warm,
        "cold_positives": cold,
        "attached_pages": attached_pages,
        "attached_bytes": attached_bytes,
        "gold_in_set": gold_in_set,
        "mean_attached_pages": round(attached_pages / float(total), 4) if total else None,
        "mean_attached_bytes": round(attached_bytes / float(total), 2) if total else None,
        "timing_ms_total": round(elapsed_ms, 3),
        "timing_ms_per_query": round(elapsed_ms / float(total), 4) if total else None,
    }
    if kind == "attach":
        for key in ("coverage", "abstention_rate", "harmful_rate", "harmful_count",
                    "harmful_wrong_source", "harmful_answered_negative",
                    "positive_accuracy", "positive_correct", "positive_wrong_source",
                    "positive_abstained", "negative_abstained", "selected"):
            result[key] = None
        result["attachment_gold_in_set_rate"] = (
            round(gold_in_set / float(positives), 6) if positives else None)
        result["attachment_nonempty_rate_on_negatives"] = (
            round(nonempty_on_negatives / float(negatives), 6) if negatives else None)
        result["single_source_metrics"] = None
    return result


def find_cli(explicit):
    """Locate the cora binary."""
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    found = shutil.which("cora")
    if found:
        return found
    for name in ("cora.exe", "cora"):
        candidate = os.path.join(ROOT, "target", "release", name)
        if os.path.isfile(candidate):
            return candidate
    return None


def cli_query(cli, path, query):
    """Run ``cora query PATH --input TEXT`` and read the JSON answer."""
    command = [cli, "query", path, "--input", query]
    try:
        finished = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  timeout=CLI_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return None, command, "timeout after %ds" % CLI_TIMEOUT_SECONDS
    except OSError as error:
        return None, command, str(error)
    if finished.returncode != 0:
        return None, command, finished.stderr.decode("utf-8", "replace").strip()[:400]
    text = finished.stdout.decode("utf-8", "replace").strip()
    try:
        payload = json.loads(text)
    except ValueError:
        return None, command, "stdout is not JSON: %s" % text[:200]
    if not isinstance(payload, dict) or "source" not in payload:
        return None, command, "missing source"
    source = payload["source"]
    if not ((payload.get("status") == "abstain" and source is None)
            or (payload.get("status") == "retrieved" and isinstance(source, str) and source)):
        return None, command, "inconsistent retrieval result"
    return source, command, None


def directory_bytes(path):
    total = 0
    for root, _, names in os.walk(path):
        for name in names:
            full = os.path.join(root, name)
            if os.path.isfile(full):
                total += os.path.getsize(full)
    return total


def file_bytes(path):
    return os.path.getsize(path) if os.path.isfile(path) else None


def self_test():
    """Tiny fixture: a correct route, a wrong route, an abstention and an answered trap."""
    fixture = tempfile.mkdtemp(prefix="cora-selftest-")
    knowledge = os.path.join(fixture, "knowledge")
    os.makedirs(knowledge, exist_ok=True)
    with open(os.path.join(knowledge, "index.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write("---\ntype: Index\ntitle: Fixture\n---\n\nindex\n")
    for name, title, body in (
        ("alpha.md", "Alpha", "alpha procedure about resolver conflicts and lockfiles"),
        ("beta.md", "Beta", "beta procedure about linker symbols and archives"),
    ):
        with open(os.path.join(knowledge, name), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("---\ntype: Procedure\ntitle: %s\n---\n\n%s\n" % (title, body))
    pages = load_wiki(knowledge)
    aliases = build_alias_table([{"input": {"query": "resolver conflict lockfile"}, "source": "alpha.md"}])
    cases = [
        ("resolver conflict", "alpha.md", "correct route"),
        ("linker symbol archive", "beta.md", "correct route"),
        ("weather forecast tomorrow", None, "abstention"),
        ("lockfile resolver", None, "answered null source trap"),
    ]
    observations = []
    for query, gold, label in cases:
        selected = lexical_select(pages, query)
        alias_answer = alias_select(pages, aliases, query)
        observations.append({
            "query": query,
            "label": label,
            "gold": gold,
            "lexical": selected,
            "aliases": alias_answer,
        })
    checks = [
        observations[0]["lexical"] == "alpha.md",
        observations[1]["lexical"] == "beta.md",
        observations[2]["lexical"] is None,
        observations[3]["lexical"] is not None,
        observations[3]["aliases"] == "alpha.md",
    ]
    shutil.rmtree(fixture, ignore_errors=True)
    report = {"cases": observations, "checks_passed": sum(1 for ok in checks if ok),
              "checks_total": len(checks), "ok": all(checks)}
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if all(checks) else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="CoRA offline retrieval benchmark")
    parser.add_argument("--datasets-dir", default=DATASETS_DIR)
    parser.add_argument("--adapters-dir", default=ADAPTERS_DIR)
    parser.add_argument("--cli", default=None, help="path to the cora binary")
    parser.add_argument("--output", default=None, help="write the JSON report here")
    parser.add_argument("--datasets", nargs="*", default=None)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    names = tuple(args.datasets) if args.datasets else DEFAULT_DATASETS
    cli = find_cli(args.cli)
    report = {
        "schema": "cora-benchmark/1",
        "generated_with": "python %s" % sys.version.split()[0],
        "datasets_dir": os.path.relpath(args.datasets_dir, ROOT) if os.path.isdir(args.datasets_dir) else args.datasets_dir,
        "adapters_dir": os.path.relpath(args.adapters_dir, ROOT) if os.path.isdir(args.adapters_dir) else args.adapters_dir,
        "cli": {
            "requested": bool(args.cli),
            "resolved": os.path.basename(cli) if cli else None,
            "available": bool(cli),
            "command_template": ["cora", "query", "PATH", "--input", "TEXT"],
            "timeout_seconds": CLI_TIMEOUT_SECONDS,
        },
        "metric_definitions": {
            "coverage": "share of held out rows where a source was selected",
            "abstention_rate": "share of held out rows where no source was selected",
            "harmful_rate": "(wrong source on a positive + any answer on a negative control) / rows",
            "positive_accuracy": "share of positive rows where the gold source was selected",
            "warm_positives": "positives whose gold page also appears as a training source",
            "cold_positives": "positives whose gold page never appears as a training source",
            "timing": "wall clock of the resolver loop; counts are repeatable, timings are not",
        },
        "datasets": {},
        "strategies": {},
        "cli_parity": {},
    }

    for name in names:
        dataset = load_dataset(name, args.datasets_dir)
        wiki_path = os.path.join(args.adapters_dir, name)
        bundle_path = os.path.join(args.adapters_dir, "%s.cora" % name)
        vocabulary = set()
        for page in dataset["pages"]:
            vocabulary |= page["terms"]
        report["datasets"][name] = {
            "knowledge_dir": os.path.relpath(dataset["knowledge"], ROOT),
            "adapter_wiki_path": os.path.relpath(wiki_path, ROOT),
            "adapter_bundle_path": os.path.relpath(bundle_path, ROOT),
            "adapter_bundle_present": os.path.isfile(bundle_path),
            "checks": dataset["checks"],
            "sizes": {
                "knowledge_dir_bytes": directory_bytes(dataset["knowledge"]),
                "procedure_pages_bytes": sum(page_bytes(dataset["pages"], page["id"])
                                           for page in dataset["pages"]),
                "bundle_bytes": file_bytes(bundle_path),
                "pages": len(dataset["pages"]),
                "vocabulary_terms": len(vocabulary),
                "train_rows": len(dataset["train"]),
                "heldout_rows": len(dataset["heldout"]),
            },
        }

        pages = dataset["pages"]
        if dataset["checks"]["problems"]:
            raise ValueError(dataset["checks"]["problems"])
        if cli and os.path.isfile(bundle_path):
            with open(bundle_path, "rb") as handle:
                report["datasets"][name]["archive_sha256"] = hashlib.sha256(handle.read()).hexdigest()
            with open(os.path.join(wiki_path, "adapter_config.json"), encoding="utf8") as handle:
                if json.load(handle)["base"] != wiki_digest(pages):
                    raise ValueError("benchmark wiki and adapter differ")
        aliases = build_alias_table(dataset["train"])
        rows = dataset["heldout"]
        per_dataset = {}

        per_dataset["no_help"] = evaluate(rows, lambda query: (None, []), pages,
                                         dataset["train_sources"], "select")
        per_dataset["static_all_pages"] = evaluate(
            rows, lambda query: (None, [page["id"] for page in pages]), pages,
            dataset["train_sources"], "attach")
        per_dataset["lexical"] = evaluate(
            rows, lambda query: (lambda source: (source, [source] if source else []))(
                lexical_select(pages, query)), pages, dataset["train_sources"], "select")
        per_dataset["aliases_from_train"] = evaluate(
            rows, lambda query: (lambda source: (source, [source] if source else []))(
                alias_select(pages, aliases, query)), pages, dataset["train_sources"], "select")
        per_dataset["bm25"] = evaluate(
            rows, lambda query: (lambda source: (source, [source] if source else []))(
                bm25_select(pages, query)), pages, dataset["train_sources"], "select")

        if cli and os.path.isfile(bundle_path):
            answers = []
            def resolve(query):
                source, _, error = cli_query(cli, bundle_path, query)
                if error:
                    raise RuntimeError(error)
                answers.append(source)
                return source, [source] if source else []

            per_dataset["trained"] = evaluate(rows, resolve, pages, dataset["train_sources"], "select")
            per_dataset["trained"]["available"] = True
            disagreements = []
            for row, reference in zip(rows, answers, strict=True):
                q = row["input"]["query"]
                source, _, error = cli_query(cli, wiki_path, q)
                if error:
                    raise RuntimeError(error)
                if source != reference:
                    disagreements.append({"query": q, "folder": source, "archive": reference})
            report["cli_parity"][name] = {
                "compared": len(rows), "agreements": len(rows) - len(disagreements),
                "disagreements": disagreements,
            }
            if disagreements:
                raise ValueError("folder and archive disagree")
        elif args.cli:
            raise FileNotFoundError("requested CLI or bundle unavailable")
        else:
            per_dataset["trained"] = {"kind": "select", "available": False}

        report["strategies"].setdefault(name, {}).update(per_dataset)

    totals = {}
    for name, per_dataset in report["strategies"].items():
        for strategy, metrics in per_dataset.items():
            if not isinstance(metrics, dict) or "rows" not in metrics:
                continue
            entry = totals.setdefault(strategy, {"datasets": 0, "rows": 0, "positives": 0,
                                                "negatives": 0, "harmful_count": 0,
                                                "correct": 0, "selected": 0, "attached_bytes": 0})
            entry["datasets"] += 1
            entry["rows"] += metrics["rows"]
            entry["positives"] += metrics["positives"]
            entry["negatives"] += metrics["negatives"]
            entry["harmful_count"] += metrics["harmful_count"] or 0
            entry["correct"] += metrics["positive_correct"] or 0
            entry["selected"] += metrics["selected"] or 0
            entry["attached_bytes"] += metrics["attached_bytes"]
            entry["attached_pages"] = entry.get("attached_pages", 0) + metrics["attached_pages"]
            entry["gold_in_set"] = entry.get("gold_in_set", 0) + metrics["gold_in_set"]
            if metrics["kind"] == "select":
                entry["negative_abstained"] = entry.get("negative_abstained", 0) + metrics["negative_abstained"]
            entry["kind"] = metrics.get("kind")
    for strategy, entry in totals.items():
        rows = entry["rows"]
        if entry.get("kind") == "attach":
            for key in ("coverage", "abstention_rate", "harmful_rate", "harmful_count",
                        "positive_accuracy", "correct", "selected"):
                entry[key] = None
            entry["attachment_gold_in_set_rate"] = entry["gold_in_set"] / entry["positives"] if entry["positives"] else None
            entry["mean_attached_pages"] = round(entry["attached_pages"] / float(rows), 4) if rows else None
        else:
            entry["matches"] = entry["correct"] + entry["negative_abstained"]
            entry["coverage"] = round(entry["selected"] / float(rows), 6) if rows else None
            entry["abstention_rate"] = round(1.0 - entry["selected"] / float(rows), 6) if rows else None
            entry["harmful_rate"] = round(entry["harmful_count"] / float(rows), 6) if rows else None
            entry["positive_accuracy"] = round(entry["correct"] / float(entry["positives"]), 6) if entry["positives"] else None
        entry["mean_attached_bytes"] = round(entry["attached_bytes"] / float(rows), 2) if rows else None
    report["totals"] = totals

    text = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text + "\n")
        print("wrote %s" % args.output)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
