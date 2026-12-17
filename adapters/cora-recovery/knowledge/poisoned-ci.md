---
type: Procedure
title: Poisoned CI cache
license: Apache-2.0
language: en
---

A shared cache that serves a bad artifact to every later job hides the failure instead
of fixing it. Confirm whether the failing job read an entry that an earlier job wrote.
Disable the cache for one run and compare the result with the cached run; if the
uncached run passes, the cached entry is poisoned. Purge the cache namespace of the
branch rather than of the whole project, then rerun the job and check the artifact
digest against the expected value. Keep the cache write disabled until the producing
job is fixed, and record which namespace was purged and whether the rerun produced a
matching digest.
