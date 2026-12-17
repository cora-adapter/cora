---
type: Procedure
title: Disk pressure
license: Apache-2.0
language: en
---

Measure the free space on the volume that holds the build or cache directories and
compare the recorded baseline with the current value. A full volume stops writes in
ways that look like corrupted data, so free space is checked before any file is
deleted. Identify the largest directories and confirm which of them belong to this
workload before removing anything. Reclaim space in a way that leaves the current
release intact, then rerun the failed step and confirm that it now completes. Watch
free space during the next build, because a workload that consumes space faster than
it frees it will return. Record the free space before and after, the directories that
were removed and the outcome of the rerun.
