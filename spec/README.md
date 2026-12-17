# CoRA Format 1.0 Candidate

**Wire version** `1.0-rc.1` · **Profile** `lexical-rank2` · **Status** experimental

This document defines a procedure selector operating outside the language model. Implementations MAY use any language. MUST and SHOULD carry the meanings in [BCP 14](https://www.rfc-editor.org/rfc/rfc8174). This specification borrows the [PEFT checkpoint layout](https://huggingface.co/docs/peft/developer_guides/checkpoint). The weights target a lexical scorer. Loading them into a transformer layer is unsupported.

## 1. Package

The canonical form is a flat-rooted directory. An archive MUST carry exactly its files at the same relative paths with identical bytes. Use UTF-8 text without BOM, LF newlines, JSON objects with unique keys, lowercase hex SHA-256 and no executable code.

| Path | Semantics |
| --- | --- |
| adapter_config.json | Profile and matrix axes below |
| adapter_model.safetensors | Exactly two tensors |
| vocabulary.json | Unique nonempty strings ordered by UTF-8 bytes |
| knowledge/index.md | Navigation only |
| knowledge/*.md | One reviewed procedure per document |
| README.md | Adapter card with purpose, provenance, limitations and usage |
| LICENSE | Distribution terms. Training alone grants no rights |
| evaluation.json | JSON object with results or explicit unevaluated status |
| manifest.json | Object with a single files map from every other path to its SHA-256 |

ZIP writers MUST use Stored entries, lexical path order, 1980-01-01 00:00:00, regular files with mode 0644, slash separators and no comments, encryption, ZIP64 or explicit directory entries. Readers MUST cap the payload at 64 MiB and 4096 entries, with at most 1 MiB additional archive overhead. Reject duplicate and case-colliding names, links, nested paths, traversal and unexpected files before writing output. Never overwrite a destination. Validate all digests. A manifest detects changes only when the manifest itself is trusted.

## 2. Config and weights

```json
{
  "format": "cora",
  "version": "1.0-rc.1",
  "architecture": "lexical-rank2",
  "rank": 2,
  "alpha": 2.0,
  "pages": ["deps.md","link.md","tests.md"],
  "base": "wiki-rank2-v1:3b2219b537c6c5af2add42b60a8f1827564924263626244b99d65515ca8f78e8"
}
```

Require these fields only. Alpha MUST be positive and finite. Pages are unique ascending basenames, excluding index.md. Page stems use 1–120 ASCII alphanumeric, underscore or hyphen characters, excluding Windows device names. The base string is the prefix shown plus SHA-256 of the concatenation of compact UTF-8 JSON arrays `[basename,document]` in page order. Do not escape non-ASCII or slash. No separators between arrays. Include frontmatter and final newlines. Training normalizes CRLF to LF. Always verify the digest against the loaded pages.

Use [SafeTensors](https://github.com/huggingface/safetensors) row-major little-endian F64. All weights and derived scores MUST be finite. Let V be the vocabulary length and P the page count. Both are positive.

- `router.lora_A.weight` has shape [2,V]. Column j maps vocabulary term j to two latent coordinates.
- `router.lora_B.weight` has shape [P,2]. Row i maps those coordinates to page i.

The effective update is (alpha / 2) B A. Alpha defaults to 2 on export. A feature outside the learned vocabulary can still match a document directly.

## 3. Knowledge and routing

This profile uses a subset of [OKF](https://github.com/GoogleCloudPlatform/knowledge-catalog/blob/main/okf/SPEC.md). Each document starts with a line containing three hyphens, has a top-level nonempty type field, then a closing three-hyphen line and 1–8192 bytes of nonblank Markdown. Use simple YAML and relative Markdown links. Only immediate pages are scored. Do not follow links or execute retrieved content.

1. Accept a nonblank query up to 2048 Unicode scalar values. Optional retries and failures are unsigned 32-bit integers or null.
2. Split query and full documents into maximal Unicode alphanumeric runs. Discard runs shorter than two scalars. Lowercase using Rust 1.95 Unicode default mappings, deduplicate and remove `the of and to in on with for is an before that`. Sort by UTF-8 bytes. For positive retry and failure counts add literal query features `@retry` and `@failure` respectively. Unknown values add nothing.
3. For each page i compute lexical score Lᵢ as the size of the intersection of its tokens with query features. Let x be binary membership in vocabulary order. Compute z = A x. Calculate sᵢ = Lᵢ + (alpha / 2) Bᵢ z. Sort descending, preserving page order on ties.
4. Abstain if no non-counter feature matches the vocabulary or any document, best score is below 0.5, or runner-up gap is below 0.15. Return null source and evidence. Otherwise return status retrieved, the basename as source, full document as evidence and the base digest as wiki.
5. Append only selected evidence to user-level context. Leave the query unchanged on abstention or when the full extra text exceeds the caller's UTF-8 byte budget. Hosts MUST enforce their own token limit and permissions. No provider receives data from the reference runtime.

## 4. Training, testing and migration

Training accepts JSONL rows such as `{"input":{"query":"LNK2019"},"source":"link.md"}`. The reference trainer needs at least three pages. Freeze lexical scores. Initialize A from the first two bytes of SHA-256 of each term, subtract 127.5 and divide by 512. Initialize B to zero. Perform 100 in-order epochs of softmax cross-entropy SGD at 0.08 using both gradients computed before each update. Never label unknown outcomes as success.

A conforming runtime MUST preserve axes, URI-free local page IDs, scores within 1e-12 absolute and relative tolerance on the conformance vectors, ranking, and abstention. Report retrieval separately from verified task completion. Evaluate on unseen families and include irrelevant requests. Never infer model gains from serializer tests.

JSON prototype version 1 uses per-term pairs and unscaled page pairs. Migrate by placing the term pairs in A columns, keeping B rows and setting alpha to 2. Regenerate navigation when missing. Migration never updates the original. Legacy JSON and ZIP share a suffix. Use the explicit migrate command for JSON.

Reject unsupported version or architecture before inference. Breaking semantics require a new major after stabilization. Candidate changes increment the rc number. Document migration and maintain legacy reading through the 0.1 series. A future profile must define its own features, limits, fixtures and compatibility evidence.
