---
type: Procedure
title: Workspace drift
license: Apache-2.0
language: en
---

Compare the workspace manifest with the workspace lockfile and list every member that
is missing or that points to a different path than the lockfile records. Members that
were added locally and never recorded are the usual cause of a build that works on one
machine and fails on another. Record the member list, the shared dependency versions
and the resolved patch versions of the workspace dependencies. Regenerate the workspace
lockfile on a clean checkout of the recorded commit and rebuild with the shared
dependencies pinned. Confirm that the member list printed by the build matches the
recorded list, and keep the regenerated lockfile together with the change that
introduced the drift.
