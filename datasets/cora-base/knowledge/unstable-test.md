---
type: Procedure
title: Unstable test
license: Apache-2.0
language: en
---

Repeat the failing case with a fixed seed and compare a serial run with a parallel
run. A case that passes in one mode and fails in the other depends on shared state or
on ordering. Isolate the shared state and rerun both modes before accepting a fix. When
the failure only appears under a timeout, measure the real duration of the step and
raise the limit only after the waiting is removed. When it only appears in a repeated
suite run, look for a resource that the previous case leaves behind. Put the seed, the
execution mode and the observed timing in the report so the next run is comparable.
