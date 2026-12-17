---
type: Procedure
title: Certificate expiry
license: Apache-2.0
language: en
---

Read the expiry date and the issuer of the certificate named by the failing handshake
and check the system clock of the host that opens the connection. A certificate that
looks valid in the issuing system can already be expired on a host whose clock is
wrong. Confirm the full chain that the client sees and note the intermediate that is
missing, because an expired intermediate is reported as a generic trust failure.
Install the renewed certificate on the hosts that consume it, verify the chain from one
of those hosts, and restart the service so the old material is no longer held in
memory. Record the expiry date, the issuer, the host that failed and the verification
result.
