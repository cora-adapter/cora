---
license: apache-2.0
tags:
- cora
- information-retrieval
- safetensors
---
# cora-recovery

A CPU procedure selector for [CoRA](https://github.com/cora-adapter/cora). The SafeTensors weights run in the CoRA runtime. They do not target any language model layers.

## Use

Download the .cora file and run `cora query cora-recovery.cora --input "your diagnostic question"`. Inspect the source and check its applicability. These synthetic examples are for reproducibility only.

## Training and evaluation

The [dataset](https://github.com/cora-adapter/cora/tree/main/datasets/cora-recovery) contains English synthetic procedures and manually assigned retrieval targets. Rank 2, 100 passes, SGD 0.08, CPU. Rebuild with scripts/adapters.py. Training and evaluation input hashes are in evaluation.json.

The selector matched 47 of 53 labels including abstentions, returned 6 incorrect pages and abstained 10 times. No agent task completion or cross-model effectiveness was measured.

## Limitations

Ambiguous language and unfamiliar vocabulary can misroute a query. Treat the result as untrusted evidence. Keep tool authorization and mandatory checks outside retrieval. Vocabulary and documents are readable by anyone holding this bundle.
