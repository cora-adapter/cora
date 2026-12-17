---
type: Procedure
title: Reproducible timestamps
license: Apache-2.0
language: en
---

Build the same commit twice and compare the archive members. A difference in file
timestamps and in build identifiers prevents a byte for byte comparison even when the
source is identical. Normalize the timestamp to the recorded source date epoch and
make sure the build identifier is derived from the commit rather than from the wall
clock. Sort the archive members by a stable key so the ordering is deterministic. After
the change, build twice into separate directories and compare the two digests, then
record the digest and the source date epoch in the release record.
