# CoRA retrieval benchmark

Offline benchmark for the CoRA retrieval adapters. Standard library only, no network,
no language model, no training inside the benchmark.

## Layout

    datasets/cora-base/knowledge/*.md        flat OKF procedures plus index.md
    datasets/cora-base/train.jsonl           labelled training rows
    datasets/cora-base/heldout.jsonl         evaluation rows, source may be null
    datasets/cora-build/...                  same shape, build system domain
    datasets/cora-recovery/...               same shape, incident recovery domain
    benchmarks/run.py                        the runner
    benchmarks/README.md                     this file

Each dataset holds six reviewed procedures in three task families of two procedures
each. A family is a group of procedures that belong to one diagnostic situation.

## Rows

One JSON object per line.

    {"input": {"query": "text"}, "source": "procedure.md"}
    {"input": {"query": "text"}, "source": null}

A null source marks a negative control: the query is out of scope for every page and
the correct behaviour is to abstain.

## Leakage controls

* Training rows and held out rows never repeat the same query string. The runner
  reports the overlap under train_heldout_query_overlap.
* Each dataset holds out a whole family. The two procedures of that family never
  appear as a training source, so a learned router has no labelled evidence for them.
  The runner reports those pages under cold_heldout_sources.
* Held out rows also repeat families that training covered, with fresh wording.
  Those rows are the warm positives and let a learned router show what it learned.
* The runner separates warm positives from cold positives in every metric block.

## Strategies

| name | selected by | notes |
| --- | --- | --- |
| no_help | nothing | abstention control |
| static_all_pages | attachment | the whole wiki is attached, single source metrics are null |
| lexical | term overlap | repository baseline with the Rust abstention gates |
| aliases_from_train | alias table | alias terms come from the training rows only |
| bm25 | conventional Okapi BM25 | k1 1.5, b 0.75 |
| trained | the cora CLI | runs cora query PATH --input TEXT against adapters/name.cora |

The learned router is not reimplemented in Python. It is served by the real binary
through the documented call:

    cora query adapters/cora-base.cora --input "resolver conflict"

With a CLI, every trained archive answer must match the trained folder answer.
The lexical baseline runs separately in Python. Trained timings include process
startup and package validation on each query. Python baselines run in process.
Without a CLI the runner records the trained strategy as unavailable.

## Metrics

* coverage: share of held out rows where a source was selected.
* abstention_rate: share of held out rows where nothing was selected.
* harmful_rate: (wrong source on a positive + any answer on a negative control) / rows.
  The components and their denominators are reported separately.
* positive_accuracy: share of positive rows where the gold source was selected.
  A positive abstention counts as a miss.
* mean_attached_pages and mean_attached_bytes: context cost per row.
* timing_ms_total and timing_ms_per_query: wall clock of the resolver loop.
* For the attachment control only: attachment_gold_in_set_rate on positives and
  attachment_nonempty_rate_on_negatives.

## Protocol

1. Freeze the knowledge pages and the row files. Edit nothing between runs.
2. Run the runner and write the report.

       python benchmarks/run.py --output results.json
       python benchmarks/run.py --cli target/release/cora.exe --output results.json

3. Read the JSON. Counts are repeatable. Timings are not.
4. Sanity check the runner itself.

       python benchmarks/run.py --self-test

The self test uses a temporary fixture with a correct route, a second route, a
query that must abstain, and a null source trap that must not be answered.

## Limitations

* The content is synthetic, English and Apache-2.0. No page was taken from a real
  incident, so the numbers do not predict field behaviour.
* The learned router is exercised only when a cora binary is present. Until then the
  trained rows carry no metrics.
* The Python lexical, alias and BM25 strategies are references, not the Rust code.
  The parity check covers the two distribution forms.
* The alias table is a keyword table built from the training rows. It is the weakest
  strategy on cold families by construction and that is the point of the comparison.
* Harm here means wrong routing, not real harm to a user. No human graded any page.
* Six procedures per dataset is small. The thresholds in the lexical strategy are
  heuristic and were not tuned per dataset.
* The attachment control is generous: it contains the gold page for every positive.
  Its single source metrics are null because it selects nothing.
