---
type: Procedure
title: Test suite regression
license: Apache-2.0
language: en
---

Compare the failing case with the last accepted baseline. Bisect the change list and
run only that single case at every step, keeping the whole suite out of the loop until
the failing step is found. Read the assertion values: a changed expectation is a
different failure from a changed result, and a review needs both the observed and the
expected value. When a golden file is involved, regenerate it only after confirming the
new content is intended. When a coverage or mutation threshold moved, record the old
and the new threshold together with the measured gap. Keep a quarantined case visible
in the report and restore it once the fix lands.
