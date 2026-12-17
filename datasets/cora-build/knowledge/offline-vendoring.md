---
type: Procedure
title: Offline vendoring
license: Apache-2.0
language: en
---

Run the dependency fetch inside a network isolated directory and record every package
that could not be downloaded. Compare the vendored directory with the lockfile and
confirm that each locked package is present with its recorded checksum. When a vendor
directory is stale, remove it completely and re-fetch from the recorded registry
mirror instead of patching single files. Keep the vendor directory out of the search
path of unrelated workspaces so that a stale copy cannot be picked up by accident. After
the fetch, build with the network disabled and record the first package that is still
missing if the build fails. Store the vendored tree in the artifact store so the next
isolated build can reuse it.
