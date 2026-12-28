# Candidate review log

**0.1.0rc1 · 28 December 2026 · local engineering review**

The implementer reviewed the transaction and CLI paths and deliberately
damaged disposable test databases. An independent review remains open.
These findings describe the development build before the two fixes below.

## Reproduced and fixed

### 1. Incomplete expiry after inconsistent input

When an externally edited database contained a due lease whose task no longer
existed, the expiry operation could write the end of the lease and then fail
looking up its task. The transaction handler committed that partial change
without an expiry event. A status request returned a missing-task error.

In `src/claimroster/storage.py` and `src/claimroster/ledger.py`, only a
completed sweep followed by a rejected user operation can now be committed
separately. A failed sweep rolls back and reports storage exit 6.

Reproduce with `python -m unittest tests.test_storage.Storage.test_inconsistent_expiry_cannot_partially_commit -v`.
The regression test failed before the fix and passed afterward. It verifies
that neither the lease outcome nor the event count changes on failure.

### 2. Invalid stored values broke machine-readable errors

With a blob in a title or a nonnumeric timestamp, the output code could raise
a TypeError and exit 1. The row reader in `src/claimroster/storage.py` now
rejects unexpected storage types before serialization and returns exit 6.

Reproduce with `python -m unittest tests.test_storage.Storage.test_bad_column_types_return_storage_error_without_traceback -v`.
The regression test failed before the fix and passed afterward. Both damaged
fields are checked. These checks do not make a hostile database safe to open.

## Further checks and open questions

- In a disposable database, an injected evidence write failure left the lease,
  task, events and a separate due lease unchanged. A retry after removing the
  fault passed SQLite integrity and foreign-key checks.
- Independent processes exercised simultaneous initialization, the same
  resource, different resources, two resources for one task and competing
  release and completion. The test suite also checks the exact expiry boundary.
- A future maintainer can consider event pagination if real workloads outgrow
  the recent history window. This is a suggestion with no measured demand yet.
- Before a public release, arrange an independent review, verify the OS matrix,
  verify repository and package availability, confirm reporting
  channels, and repeat the private-data check on the actual release contents.
