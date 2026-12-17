---
type: Procedure
title: Link failure
license: Apache-2.0
language: en
---

Inspect the linker input list and the target architecture before touching the source.
The missing symbol has to exist in the library that was actually chosen for that
target. A debug library paired with a release binary, or a static object consumed as a
dynamic import, produces an unresolved symbol even though every translation unit
compiles. Compare the import declaration with the exported names of the dependency and
rebuild with the linker in verbose mode so the exact object and archive pair appears.
Remove the stale artifact, rebuild the dependency for the same architecture, and run a
smoke test that calls the new symbol. For version conflicts behind the same symptom
see [dependency resolution](dependency-resolution.md).
