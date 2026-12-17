---
type: Procedure
title: Release artifact integrity
license: Apache-2.0
language: en
---

Recompute the checksum and the digest of the published artifact and compare them with
the values recorded at packaging time. A mismatch means the file that reached the
registry is not the file that was built, so treat the artifact as unsafe until the
difference is explained. Verify the signature and the attestation against the signing
key and confirm that the provenance statement names the source commit that produced
the build. Regenerate the software bill of materials from the built artifact rather
than from the source tree and compare the component list with the previous release.
Check the mirror for a stale copy that is being served in preference to the new upload.
Publish a replacement only after the digest, the signature and the bill of materials
agree with each other. Record the recomputed digest, the signer and the serving mirror.
