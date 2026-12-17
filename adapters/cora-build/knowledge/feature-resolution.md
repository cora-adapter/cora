---
type: Procedure
title: Feature resolution
license: Apache-2.0
language: en
---

List the features that every dependent member requests and compare the resolved feature
set with the declared manifest. A feature that one member enables and another member
requires has to appear exactly once in the resolved graph. When a build fails with an
unexpected feature set, print the resolved features of the whole workspace and compare
them with the feature list of the member that failed. Check whether a default feature
pulls in an optional dependency that is unavailable for the chosen target. Disable the
feature at the highest level that owns it, confirm that the resolved feature set became
smaller, and run the same profile again. Keep the printed feature list in the report so
a later change can be compared against it.
