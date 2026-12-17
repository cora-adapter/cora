---
type: Procedure
title: Corrupted cache
license: Apache-2.0
language: en
---

Treat a cache that produces a wrong result as corrupted, not as merely stale. Compare a
build served from the cache with a build served from an empty cache and check whether
the two outputs differ. When they differ, the cached entry is corrupt and the result
cannot be trusted. Inspect the cache directory for entries that are truncated, that are
empty, or that fail their own checksum. Measure the size of the directory and the
number of entries before deleting anything, because the size is needed for the
comparison against the healthy baseline. Remove the whole cache directory rather than
single files, then rebuild and confirm the output matches the recorded digest. Record
the cache size, the entry count and the comparison result in the report.
