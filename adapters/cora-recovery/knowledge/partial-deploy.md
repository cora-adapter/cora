---
type: Procedure
title: Partial deploy
license: Apache-2.0
language: en
---

Compare the version reported by each instance behind the load balancer before changing
anything, because a partial deployment means some instances still serve the old
build. Record the instance list and the version of each one. Roll the changed instances
back to the previous image and confirm that every instance reports the same version.
If the image was replaced rather than restarted, verify the image digest of every
instance, since a restarted instance can still pull the new image. Check the health
checks and the connection pool limits while the versions differ. Record the instance
list, the per instance version and the final state.
