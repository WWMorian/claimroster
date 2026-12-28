# Change history

## 0.1.0rc2 · 2026-12-28

- Renamed Relay Ledger to ClaimRoster and adopted the MIT license.
- Changed the installed command and Python module to `claimroster`. The source
  launcher, database location, environment variable and JSON v1 remain compatible.

## 0.1.0rc1 · private candidate · 2026-12-28

- Added a local SQLite task ledger with normalized resource bindings, opaque
  claim IDs, deadlines, progress, renewal, release and expiry recovery.
- Added blocking, unblocking, cancellation and atomic completion with optional
  self-reported evidence.
- Added human output, a versioned JSON interface, defined process exits, event
  history and a temporary two-client demonstration.
- Added deterministic time tests, independent process races, rollback and
  restart checks, installation metadata and a cross-platform workflow definition.
- Fixed two issues during candidate testing. Malformed stored field types now
  return a storage error. Expiry failures roll back incomplete changes.

No public release or remote workflow run is recorded here.
