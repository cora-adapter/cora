![CoRA — Models change. Skills stay.](docs/assets/banner.svg)

# CoRA · Contextual Low-Rank Adaptation

[简体中文](README.zh-CN.md) · [Specification](spec/README.md) · [Authoring](docs/guide.md) · [Security](SECURITY.md) · [Hub](https://huggingface.co/cora-adapter)

**Experimental source preview** · Rust 1.95 · Apache-2.0 · Format 1.0 candidate

CoRA learns which procedure to give a language model. A small Rust program reads your question, ranks reviewed Markdown pages, and returns a source or abstains. You can switch from a local model to a closed API while keeping the same bundle. All commands below run locally.

For example, a developer sees `LNK2019`. The most relevant procedure explains missing linker symbols but never mentions that code. A few labeled examples teach CoRA to find the procedure anyway. A keyword alias can solve this example too. Compare both on new cases before adopting the learned router.

## Five-minute quickstart

From the repository root, install into a temporary directory or use Cargo directly. On Windows use a working MSVC toolchain and the C++ build tools.

```sh
cargo install --locked --path . --root ./target/quick --bin cora
```

Add `target/quick/bin` to your shell's PATH, or replace `cora` with `cargo run --quiet --locked --` below. Use fresh output names.

```sh
cora init demo
cora train --dataset demo/train.jsonl --knowledge demo/knowledge --output demo/checkpoint
cora pack demo/checkpoint --output demo/build.cora
cora validate demo/build.cora
cora query demo/build.cora --input "Windows LNK2019 on release" --scores
cora evaluate demo/build.cora --dataset demo/heldout.jsonl
```

Expect `link.md` for the query. The seven synthetic replay cases check wiring. They share vocabulary with training. They do not measure agent success.

## Use the same file with two hosts

```sh
cora render demo/build.cora --input "LNK2019" --format chat --model example-open
cora render demo/build.cora --input "LNK2019" --format responses --model example-closed
cora render demo/build.cora --input "LNK2019" --format text --max-context-bytes 512
```

The first two commands create request bodies with the same user text. The example model IDs are placeholders. Your application decides whether to send the result. The last command limits additional UTF-8 bytes. If the full reference would exceed the budget, the original question passes through unchanged. Keep system instructions, permissions and conversation history under host control.

## What travels with the skill?

| Artifact | Purpose |
| --- | --- |
| `adapter_model.safetensors` | Two low-rank matrices for procedure selection |
| `adapter_config.json` and `vocabulary.json` | Version, axes, features and scale |
| `knowledge/` | Reviewed OKF Markdown that the host can inspect |
| Card, license, manifest and evaluation | Provenance, rights, checksums and measured results |

The same files live inside a deterministic .cora ZIP. Use `cora inspect` to review dimensions and digests, and `cora unpack demo/build.cora --output demo/copy` to inspect the content. A generic training export has no redistribution license until supplied by its owner.

## Architecture

```mermaid
flowchart LR
  L[Reviewed labels] --> S[CPU trainer]
  K[OKF wiki] --> S
  S --> P[CoRA bundle]
  P --> R[Local selector]
  Q[Question] --> R
  R -->|Match| E[Procedure + citation]
  R -->|Abstain| U[Original question]
  E --> H[Host application]
  U --> H
  H --> M[Local or hosted LLM]
```

The low-rank update changes **retrieval scores**. SafeTensors readers can inspect both factors. Native transformer LoRA loaders such as PEFT cannot apply them to a foundation model. No live model improvement, automatic tool gating, online learning or universal transfer is claimed.

## Does training help?

On this [synthetic benchmark](benchmarks/README.md), simple lexical matching gave the most correct decisions. Start there for similar work. Use CoRA to test whether training on domain examples improves your own held-out cases.

| Selector | Correct page / 120 | Correct abstention / 39 | Total correct / 159 |
| --- | ---: | ---: | ---: |
| Lexical overlap | 107 | 29 | 136 |
| BM25 | 112 | 18 | 130 |
| CoRA rank 2 | 105 | 20 | 125 |
| Training aliases | 18 | 30 | 48 |

All 159 trained folder and archive answers agreed. See [raw results](benchmarks/results.json) and [training data](datasets). These numbers measure selection only. No language model ran.

Try [base](adapters/cora-base.cora), [build](adapters/cora-build.cora) or [recovery](adapters/cora-recovery.cora) with `cora query adapters/cora-build.cora --input "cache eviction"`. Run `python scripts/adapters.py --output rebuilt` with the CLI on PATH to reproduce the bundles.

## Development

```sh
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
cargo doc --locked --no-deps
```

Use a separate Python environment for independent verification. The runtime has no Python dependency. See the [release checklist](docs/release.md) for cross-language and installation checks. The historical command `portable-skill-adapter` remains available to read prototype JSON. Use `cora migrate examples/build.cora --output legacy-export` before using new package commands.

## Related work

The project draws on [LoRA](https://arxiv.org/abs/2106.09685), [PEFT checkpoint conventions](https://huggingface.co/docs/peft/developer_guides/checkpoint), [SafeTensors](https://github.com/huggingface/safetensors), [OKF](https://github.com/GoogleCloudPlatform/knowledge-catalog/blob/main/okf/SPEC.md) and research on [skill routing](https://arxiv.org/abs/2603.22455). It is independent of the [common-subspace CoRA paper](https://arxiv.org/abs/2409.02119).

[Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md) · [License](LICENSE)
