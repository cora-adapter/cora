"""Build isolated reference adapters and verify deterministic export."""
import argparse, hashlib, json, shutil, subprocess, tempfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def build(cli, output):
    def run(*args):
        return json.loads(subprocess.check_output([cli, *args]))
    output.mkdir(parents=True, exist_ok=True)
    for name in ("cora-base", "cora-build", "cora-recovery"):
        ds = ROOT / "datasets" / name
        train, test = ds / "train.jsonl", ds / "heldout.jsonl"
        folder = output / name
        archive = folder.with_suffix(".cora")
        run("train", "--knowledge", ds/"knowledge", "--dataset", train, "--output", folder)
        stats = run("evaluate", folder, "--dataset", test)
        stats.update(dataset=name, train_sha256=sha(train), heldout_sha256=sha(test), metric="top-1 retrieval including abstention")
        (folder/"evaluation.json").write_bytes(json.dumps(stats,indent=2,sort_keys=True).encode())
        shutil.copyfile(ROOT/"LICENSE", folder/"LICENSE")
        card = f"""---
license: apache-2.0
tags:
- cora
- information-retrieval
- safetensors
---
# {name}

A CPU procedure selector for [CoRA](https://github.com/cora-adapter/cora). The SafeTensors weights run in the CoRA runtime. They do not target any language model layers.

## Use

Download the .cora file and run `cora query {name}.cora --input "your diagnostic question"`. Inspect the source and check its applicability. These synthetic examples are for reproducibility only.

## Training and evaluation

The [dataset](https://github.com/cora-adapter/cora/tree/main/datasets/{name}) contains English synthetic procedures and manually assigned retrieval targets. Rank 2, 100 passes, SGD 0.08, CPU. Rebuild with scripts/adapters.py. Training and evaluation input hashes are in evaluation.json.

The selector matched {stats['correct']} of {stats['cases']} labels including abstentions, returned {stats['wrong_retrievals']} incorrect pages and abstained {stats['abstentions']} times. No agent task completion or cross-model effectiveness was measured.

## Limitations

Ambiguous language and unfamiliar vocabulary can misroute a query. Treat the result as untrusted evidence. Keep tool authorization and mandatory checks outside retrieval. Vocabulary and documents are readable by anyone holding this bundle.
"""
        (folder/"README.md").write_bytes(card.encode())
        files = {p.relative_to(folder).as_posix(): sha(p) for p in sorted(folder.rglob("*")) if p.is_file() and p.name!="manifest.json"}
        (folder/"manifest.json").write_bytes(json.dumps({"files":files},sort_keys=True,indent=2).encode())
        run("pack", folder, "--output", archive)
        run("validate", archive)
        with tempfile.TemporaryDirectory() as temp:
            second = Path(temp)/archive.name
            run("pack",folder,"--output",second)
            if sha(archive)!=sha(second):
                raise ValueError("non-reproducible archive")
        with zipfile.ZipFile(archive) as z:
            if sorted(z.namelist()) != sorted([*files,"manifest.json"]) or any(z.read(k)!=(folder/k).read_bytes() for k in z.namelist()):
                raise ValueError("payload mismatch")
        print(name,stats["correct"],stats["cases"],sha(archive))
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cli",default="cora")
    p.add_argument("--output",type=Path,default=ROOT/"adapters")
    a=p.parse_args()
    build(a.cli,a.output)
