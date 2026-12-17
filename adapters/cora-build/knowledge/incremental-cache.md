---
type: Procedure
title: Incremental cache
license: Apache-2.0
language: en
---

Measure the cache hit rate of the incremental build before and after a change and
compare the two numbers. A cache that grows without bound, or whose hit rate drops
after an unrelated change, points at stale fingerprints rather than at the source.
Disable the incremental cache for one build and compare the output with the cached
build; if the two outputs differ, the cache is stale and the cached result cannot be
trusted. Locate the cache directory, record its size and the number of entries, and
clear it completely before the next build. Verify the rebuilt program against the
recorded checksum of the previous release. Report the cache size, the hit rate and
whether clearing the cache changed the output.
