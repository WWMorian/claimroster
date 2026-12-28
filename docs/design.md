# Design decisions for v0.1

## Why a ledger

Two helpers can edit different branches and still need the same running editor.
A chat message saying “I'm testing” can outlast the process that wrote it. The
next person needs to know whether the slot is available, how the last attempt
ended and which checks actually ran. A single assistant and a human can use the
same handoff. This problem comes from the owner's workflow. Broader demand has
yet to be measured.

## Storage and concurrency

Each project has one local SQLite file. The application ID and schema version
identify it. Four tables hold tasks, leases (including closed leases), events
and optional evidence keyed by completion event. Partial unique indexes on
open leases protect both resource and task. A task may declare its resource
early. Its first claim fixes the resource if it was omitted. Resource keys are
ASCII, trimmed and lowercased before comparison. A second claim always conflicts
while the first is live, even for the same label.

A command takes a SQLite write reservation with BEGIN IMMEDIATE before reading
the clock or checking ownership. It closes due leases in deadline order, moves
their tasks back to pending and appends expiry events. The requested operation
runs inside a savepoint. A rejected request preserves the sweep. Unexpected
storage failures roll the transaction back. A successful command returns only
after commit. Even status and events sweep, so they require write access. This
trades some read throughput for one consistent snapshot on a small local ledger.

## Time and lifecycle

One sample of the system UTC clock per transaction, in integer milliseconds.
A lease is usable strictly before its deadline. Renewal replaces the deadline
with the sample plus the requested duration. The next sweep closes a due
lease at the deadline. The expiry event records the sweep time and retains the
original deadline. Event IDs give recording order. No scheduler is required.
System clock changes can make expiry early or late. Closing a lease is final.

Pending tasks become active on claim. Release or expiry returns them to pending.
Block closes the lease and requires an explicit unblock to resume. Completion
closes the lease, stores any supplied evidence and ends the task atomically.
Only pending or blocked work can be cancelled. There is no force takeover.

## Boundaries and deliberate choices

All clients must cooperate and share one database on a local disk. The lease
cannot stop an editor, fence off an old process or authenticate an agent.
Progress uses the live claim ID instead of the provisional task/agent pair so a
stale worker with the same label cannot overwrite the next worker's note.
Release followed by claim is an open handoff, with no reserved recipient.
Evidence is optional, self-reported text. No ledger string is ever an instruction
to the tool. A user with file access can alter the entire history. Use OS access
controls, keep backups private and avoid secrets in arguments.

The CLI handles parsing and output. The ledger owns validation and state changes.
SQLite is the only persistence layer. Any future client should use the same
transaction boundary or the versioned CLI, and avoid direct writes to the file.
