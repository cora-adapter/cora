---
type: Procedure
title: Dependency resolution
license: Apache-2.0
language: en
---

Compare the declared version ranges with the resolved versions in the lockfile before
changing anything. A range that excludes the locked version is the actual conflict, so
relaxing a range only hides the disagreement. Find out whether two packages need
incompatible versions of one shared dependency, and whether a feature or an optional
dependency pulls a second copy of it into the graph. Remove the redundant requirement
before downgrading the shared one. After every edit, regenerate the lockfile with the
same resolver version the pipeline uses, then run a locked install and confirm that the
conflicting pair no longer appears in the resolved graph. Re-run the failing install
with verbose output so the selected versions are on the record.
