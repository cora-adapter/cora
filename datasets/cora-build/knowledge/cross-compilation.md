---
type: Procedure
title: Cross compilation
license: Apache-2.0
language: en
---

Confirm the target triple, the linker and the C toolchain are the ones the project
expects before changing any source. A cross build that fails on a missing standard
library target usually points at the wrong toolchain installation rather than at the
code. Check the path of the linker that the build really used and compare it with the
intended target. Verify that the C runtime and the C++ runtime for the target are
installed and that the linker can find them. Build one small program for the target
first, run it on the target device, and only then build the whole workspace. Record the
target triple and the linker path that the build used.
