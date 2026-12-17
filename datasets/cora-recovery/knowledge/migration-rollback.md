---
type: Procedure
title: Migration rollback
license: Apache-2.0
language: en
---

Before rolling a schema change back, check whether the new version is still writing
data that the old version cannot read. A rollback that stops the writer but leaves the
schema ahead of the application leaves the next deploy blocked. Take the backup of the
affected tables and record the backup identifier before any change is made. Roll back
the application first and apply the reverse migration only when the reverse script has
been reviewed. Verify with a read of the affected tables and a write of one
representative row. Keep the forward migration and its reverse together in the same
review, and record the backup identifier and the verification result.
