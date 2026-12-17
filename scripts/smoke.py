"""Offline integration gate. Run against an installed binary from any directory."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def check(cli):
    def invoke(*args):
        result = subprocess.run([cli, *args], check=True, capture_output=True, cwd=work)
        return json.loads(result.stdout)

    with tempfile.TemporaryDirectory() as work:
        invoke("init", "demo")
        invoke("train", "--dataset", "demo/train.jsonl", "--knowledge", "demo/knowledge",
               "--output", "model")
        invoke("pack", "model", "--output", "model.cora")
        invoke("validate", "model.cora")
        if invoke("evaluate", "model.cora", "--dataset", "demo/heldout.jsonl")["correct"] != 7:
            raise ValueError("quickstart replay mismatch")
        for archive in sorted((ROOT / "adapters").glob("*.cora")):
            folder = archive.with_suffix("")
            dataset = ROOT / "datasets" / archive.stem / "heldout.jsonl"
            expected = json.loads((folder / "evaluation.json").read_bytes())
            stats = invoke("evaluate", archive, "--dataset", dataset)
            if any(expected[key] != value for key, value in stats.items()):
                raise ValueError(f"evaluation drift in {archive.name}")
            invoke("unpack", archive, "--output", archive.stem)
            unpacked = Path(work) / archive.stem
            def files(path):
                return {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}
            if files(unpacked) != files(folder):
                raise ValueError(f"payload mismatch in {archive.name}")
            for q in [json.loads(dataset.read_bytes().splitlines()[0])["input"]["query"], "未知xyzzy"]:
                def render(fmt, model, budget):
                    return invoke("render", archive, "--input", q, "--model", model,
                                  "--format", fmt, "--max-context-bytes", str(budget))
                message = render("chat", "local", 16384)["messages"][0]
                content = render("responses", "hosted", 16384)["input"]
                if message != {"role": "user", "content": content} or not content.startswith(q):
                    raise ValueError("provider context drift")
                if render("responses", "hosted", 0)["input"] != q:
                    raise ValueError("zero budget violated")
                if q == "未知xyzzy" and content != q:
                    raise ValueError("unknown query should abstain")
            print(archive.name, stats["correct"], "/", stats["cases"])
        if len(list((ROOT / "adapters").glob("*.cora"))) != 3:
            raise ValueError("expected three reference adapters")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", default="cora")
    cli = parser.parse_args().cli
    check(str(Path(cli).resolve()) if Path(cli).is_file() else cli)
