"""Build local candidate from clean Git sources. Does not upload anything."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if run("git", "status", "--porcelain"):
        raise SystemExit("commit or isolate changes before release")
    commit = run("git", "rev-parse", "HEAD")
    compiler = run("rustc", "-vV")
    host = next(s[6:] for s in compiler.splitlines() if s.startswith("host: "))
    metadata = json.loads(run("cargo", "metadata", "--locked", "--format-version", "1",
                              "--filter-platform", host))
    project = metadata["resolve"]["root"]
    packages = {p["id"]: p for p in metadata["packages"]}
    version = packages[project]["version"]
    stem = f"cora-{version}-{host}"
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    output = dist / (stem + ".zip")
    checksum = output.with_suffix(".zip.sha256")
    if output.exists() or checksum.exists():
        raise SystemExit(f"existing release candidate {output}")
    with tempfile.TemporaryDirectory(dir=dist) as tmp:
        stage = Path(tmp) / stem
        stage.mkdir()
        # Build from the exact tracked tree, independent of ignored local files.
        source = Path(tmp) / "source"
        snapshot = Path(tmp) / "source.zip"
        run("git", "archive", "--format=zip", "-o", str(snapshot), commit)
        with zipfile.ZipFile(snapshot) as z:
            z.extractall(source)
        build = Path(tmp) / "build"
        for args in (["test"], ["build", "--release", "--bin", "cora"]):
            subprocess.run(["cargo", *args, "--locked", "--target-dir", build], cwd=source, check=True)
        binary = "cora.exe" if "windows" in host else "cora"
        shutil.copy2(build / "release" / binary, stage)
        run(stage / binary, "--version")
        for name in ("README.md", "LICENSE"):
            shutil.copy2(source / name, stage)
        inventory = []
        for key, pkg in sorted(packages.items()):
            if key == project:
                continue
            label = pkg["name"] + "-" + pkg["version"]
            base = Path(pkg["manifest_path"]).parent
            legal = [p for p in base.iterdir() if p.is_file() and
                     p.name.lower().startswith(("licen", "notice", "copying"))]
            if not legal:
                raise SystemExit(f"review missing license for {label}")
            dest = stage / "notices" / label
            dest.mkdir(parents=True)
            for path in legal:
                shutil.copy2(path, dest)
            inventory.append({k: pkg[k] for k in ("name", "version", "license", "source")})
        record = dict(commit=commit, version=version, compiler=compiler,
                      lock_sha256=digest(source / "Cargo.lock"), binary_sha256=digest(stage / binary),
                      dependencies=inventory)
        (stage / "provenance.json").write_text(json.dumps(record, indent=2), encoding="utf8")
        candidate = Path(tmp) / output.name
        with zipfile.ZipFile(candidate, "x", compression=zipfile.ZIP_DEFLATED,
                             strict_timestamps=False) as z:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    z.write(path, path.relative_to(tmp))
        with zipfile.ZipFile(candidate) as z:
            if z.testzip() or z.read(f"{stem}/{binary}") != (stage / binary).read_bytes():
                raise SystemExit("release archive failed readback")
        candidate.rename(output)
        checksum.write_text(f"{digest(output)}  {output.name}\n", encoding="ascii")
        print(checksum.read_text())


if __name__ == "__main__":
    main()
