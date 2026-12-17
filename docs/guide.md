# Build an adapter

Write a short procedure in a dedicated OKF directory. Use one document per decision. The filename is a label. Keep operational checks and explicit limits in the body.

```markdown
---
type: Procedure
title: Native symbol failure
---
Check the build target and library architecture. Confirm the symbol exists in the linked binary. Rebuild the affected target, then run its smoke test.
```

Provide at least three distinct pages. Link them from index.md. Training reads full documents including headers. The index is for navigation. Unsupported documents should be corrected before training. Keep input data in a dedicated, approved directory.

## Teacher handoff

```mermaid
flowchart LR
  A[Teacher action] --> B[Independent check]
  B --> C[Approved symptom and page]
  C --> D[JSONL labels]
  D --> E[Train]
  E --> F[Evaluate on unseen families]
  F --> G[Review then distribute]
```

Use a short symptom that was visible before the solution. Ask a reviewer to assign a verified procedure. Split by incident family before training. Put unrelated requests in the evaluation set with a null source. Never treat failures as labels without review.

The example importer accepts an explicit local handoff shape. It does not connect to a live collector or read an existing personal wiki. Copy only the approved subset of Second Brain pages to an isolated directory. The application must associate each Lite Skill span with the correct teaching case. No inference from timestamps.

```sh
python scripts/teaching.py examples/integrations/teaching.jsonl > approved.jsonl
cora train --knowledge examples/wiki --dataset approved.jsonl --output approved-export
```

Use UTF-8 output redirection. In Rust, Input::from_span accepts a symptom and a single OTLP span object. Only positive Lite Skill retries and failures activate optional features. Other attributes are ignored.

## Integration

```rust
use cora_adapter::{Input, Package, Result};
use std::path::Path;

fn lookup(question: String) -> Result<()> {
    let skill = Package::load(Path::new("demo/build.cora"))?;
    let task = Input {query: question, retries: None, failures: None};
    println!("{}", skill.render(&task, "chat", "example", 2048)?);
    Ok(())
}
```

Keep validated packages in memory and choose one approved instance per request. For function calling, expose the output of `cora schema` or the Responses-style tool.json. Route consult_skill_v1 arguments as JSON on stdin to `cora query PATH` using a fixed path. Send the JSON reply under the original call ID. The optional skill/SKILL.md describes expected agent behavior.

Exit codes are 0 for success including abstention, 1 for input or runtime errors, and 2 for CLI usage errors. Successful CLI responses are JSON except help and version. Diagnostics go to stderr.

## Before sharing

Inspect every page, feature and label. Include only redistributable content. Replace the generic card and license and record independent evaluation results. Regenerate the manifest as demonstrated by scripts/adapters.py, then validate and pack. A matching checksum alone cannot establish consent, authorship or quality.
