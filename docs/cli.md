# ClaimRoster CLI and JSON v1

The entry points are `python relay.py` in the checkout and `claimroster` or
`python -m claimroster` after installation. Use `--help` on any command.
`--project DIR` and `--json` work before the command or at the end.
The project defaults to `RELAY_LEDGER_PROJECT` or the current directory.

## Command syntax

Brackets below mark optional arguments. Quote a value containing spaces in
your shell. To pass text beginning with a hyphen, use `--message=-example`.

```text
init
task add --id ID --title TEXT [--resource NAME]
claim --task ID --agent LABEL [--resource NAME] [--ttl SECONDS]
heartbeat --claim-id KEY [--ttl SECONDS]
update --claim-id KEY --message TEXT
release --claim-id KEY --reason TEXT
block --claim-id KEY --reason TEXT
unblock --task ID
complete --claim-id KEY [--evidence TEXT]
cancel --task ID --reason TEXT
status [--limit N]
events [--limit N]
```

- Task IDs, agents and resources use 1–64 ASCII letters, digits, dots,
  underscores or hyphens. Start with a letter or digit. Task and agent labels
  are case-sensitive. Resources discard outer ASCII spaces and use lowercase.
  A resource is required on the first claim if none was registered earlier.
- A claim ID is 32 opaque lowercase hexadecimal digits. It distinguishes lease
  attempts. It is visible to anyone who can inspect the ledger.
- Titles allow up to 200 characters. Messages and reasons allow 1,000. Evidence
  allows 4,096. All are nonblank, printable, single-line Unicode strings. Length
  counts code points before stripping outer spaces. No commands are executed.
- Use up to ten decimal ASCII digits for numbers, without signs. TTL is 1–86,400
  seconds, default 600 on both claim and heartbeat. Limit is 1–1,000 events,
  default 10 on status or 30 on events. A status limit leaves other lists intact.

## Process results

Without `--json`, success goes to stdout and errors go to stderr. With `--json`,
each operation writes one JSON object followed by a newline to stdout, including
on errors. Help and version are informational text. Parse the object and check
the exit status before acting. Avoid parsing the human display.

| Exit | Error code | Action |
| --- | --- | --- |
| 0 | — | Read the result. |
| 2 | `invalid` | Correct arguments, ID format, text or numeric range. |
| 3 | `not_found` | Check the directory, initialization and task ID. |
| 4 | `conflict` | Inspect the live owner, binding or task state. This includes duplicate IDs. |
| 5 | `stale` | Stop using this well-formed but unknown or closed claim ID. |
| 6 | `storage` | Check the path, permissions, format and integrity. A busy writer times out after about five seconds. |

A synthetic empty status response looks like this.

```json
{"version":1,"ok":true,"command":"status","advisory":true,"as_of":"2026-01-01T12:00:00.000Z","events":[],"tasks":[],"leases":[],"evidence":[]}
```

A synthetic error response looks like this.

```json
{"version":1,"ok":false,"command":"heartbeat","error":{"code":"stale","message":"Unknown or closed claim. Check status and acquire a new lease."}}
```

## Success fields

Every success includes integer `version` (1), Boolean `ok` (true), string
`command` (including the space in `task add`) and Boolean `advisory` (true).
An error includes version, false `ok`, the parsed command or null on syntax
failure, and `error` with string `code` and `message`. Depend on codes and
field names. Human wording can change. Ignore additional keys.

| Operation | Additional fields |
| --- | --- |
| `init` | Boolean `created`. False means the existing ledger was retained. |
| Task and lease mutations | `task`, `lease` (null for task-only actions) and `event` after the operation. Read `lease.claim_id` after a successful claim. |
| `events` | `as_of` and array `events` in descending event ID order. |
| `status` | `as_of`, recent `events`, all `tasks` ordered by ID, live `leases` by resource, and all `evidence` by descending event ID. |

Times are UTC ISO 8601 strings with milliseconds and a trailing Z.
All nested fields are strings unless specified below. Nullable fields are
present with JSON null when absent.

| Object | Required values | Nullable values |
| --- | --- | --- |
| Task | `id`, `title`, `state`, `created_at`, `updated_at` | `resource`, `note` |
| Lease | `claim_id`, `task_id`, `agent`, `resource`, `acquired_at`, `expires_at` | `ended_at`, `outcome` |
| Event | `id` (integer), `type`, `task_id`, `recorded_at` | `resource`, `claim_id`, `agent`, `message`, `expires_at`, `evidence` |
| Evidence | `event_id` (integer), `task_id`, `claim_id`, `recorded_at`, `text` | None |

Task states are `pending`, `active`, `blocked`, `completed` and `cancelled`.
A live lease has null outcome and end time. Closed outcomes are `released`,
`blocked`, `expired` and `completed`. Every lease action records the deadline at
that step. The expiry event retains the deadline even when its recording time
is later. Event types are `task_added`, `claimed`, `renewed`, `updated`,
`released`, `blocked`, `unblocked`, `expired`, `completed` and `cancelled`.
There is one completion event, with optional evidence. No second release is
needed. The `events` command returns a recent window, with no pagination in v0.1.
