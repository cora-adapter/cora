# Release checklist

The project is an experimental source preview. Run checks on the workstation, separately for each native target. No hosted build runs are needed. Treat all generated wheels, archives and binaries as candidates until independently verified.

## Check

Use Rust 1.95 with rustfmt and Clippy, Python 3.11+ and an isolated virtual environment. On Windows select the MSVC toolchain with the Visual Studio C++ build tools. On Linux use a native compiler and linker.

```sh
python -m pip install -r scripts/requirements.txt
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
cargo build --locked --release --bin cora
cargo package --locked
cargo doc --locked --no-deps
```

Install from the generated .crate in a clean temporary folder, then repeat the README commands outside the source tree. Use fresh paths for all of the following.

```sh
cora migrate examples/build.cora --output migrated
cora pack migrated --output migrated.cora
python scripts/verify.py migrated --legacy examples/build.cora
python scripts/verify.py migrated.cora --legacy examples/build.cora --rewrite rewritten
cora validate rewritten
cora query rewritten --input "Windows LNK2019" --scores
python scripts/adapters.py --output rebuilt
python tests/conformance/test_conformance.py
python scripts/interop.py
python scripts/smoke.py
```

The legacy JSON belongs to the example. Preserve the original for future regression checks. Compare independent scores and decisions, including abstentions. Verify the example with alpha different from rank. Compare the files of each rebuilt adapter to its published manifest. Benchmark measurements vary by host.

## Stage and distribute

1. Review the actual Git diff, dependencies, notices, dataset rights, generated examples and all history that will become public. Scan for credentials, private traces, machine paths and account metadata. Keep incomplete targets out of the release.
2. On each clean host run `python scripts/release.py` after building. Store binary, license, third-party notices, checksums, provenance and dependency inventory together. Test Windows x64, Linux x64 and both Intel and Apple Silicon macOS before a stable multi-platform release.
3. Use a reviewed staging PR followed by promotion to main. Confirm the candidate tree matches the reviewed tree. Review the rendered documentation before enabling Pages. Verify the exact organization and publishing rights on each service.
4. Upload only approved adapters and cards to their model repositories. Publish the Rust crate only after a clean local install, registry ownership check and a successful dry run. Tag the approved commit and attach matching artifacts. Re-download each public artifact, compare digests and repeat the quickstart.
5. Record untested or inaccessible channels separately. For an incorrect publication, stop distribution, mark affected versions withdrawn and ship a corrected version with new digests. Do not silently replace versioned binaries.
