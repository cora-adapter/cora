---
type: Procedure
title: Release rollback
license: Apache-2.0
language: en
---

Decide between a traffic shift and a full revert before changing anything and record
which one was chosen. For a traffic shift, reduce the share of the new release step by
step, watch the error rate at every step and keep the previous release warm so the
shift can be reversed quickly. For a full revert, promote the last known good release
and confirm that the canary, the preview and the production environment all run the
same version. Check that any schema change made by the release is compatible with the
reverted application version, and that queued background jobs from the failed release
are drained before the old version resumes. Verify with an end to end check on the
production endpoint and confirm that the release flag no longer points at the failed
version. Record the version pair, the error rate per step and the outcome.
