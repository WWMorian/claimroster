# ClaimRoster

A small local command-line ledger for people and coding assistants who share
one editor, test device or working tree. Register a task, take a time-limited
lease, post progress, then hand the work over or finish with a record of what
you checked. A single status command shows owners, blocked tasks and evidence.

**Leases are advisory.** Cooperating clients must use the same local database
and the same resource name. ClaimRoster cannot lock a file, stop another
process or tell who is actually using an editor.

**0.1.0rc2** · [MIT license](LICENSE) · Python 3.11+

Previously called Relay Ledger. This version retains the original database
location, environment variable and source launcher so participants can continue
to share existing tasks. The installed command is now `claimroster`. No
service account or editor integration is required.

## Try it in under a minute

From this directory, use Python 3.11 or newer with SQLite support. On Windows,
`py -3` can replace `python`. On macOS or Linux, use `python3` if needed.

```sh
python examples/handoff.py
```

This runs the real CLI in fresh processes against a temporary project. One client
takes `studio`, a second gets exit 4, and both later use it in turn. The last line
reports two completed tasks, two evidence records and zero active leases. All
activity is synthetic. The demo removes its temporary project when it exits.

## Use it for your own work

Use a trusted local project directory. Keep `.relay-ledger/` out of version
control in **that** project. The following example creates a separate sandbox.
Pass the same directory to every participant, even from different working trees.

```sh
mkdir practice
python relay.py --project practice init
python relay.py --project practice task add --id checkpoint-tests --title "Verify checkpoint behavior" --resource studio
python relay.py --project practice claim --task checkpoint-tests --agent agent-a --ttl 600
python relay.py --project practice status
```

Copy the returned claim ID into the commands below in place of `CLAIM_ID`.
Keep your own ID until the handoff. Reusing an agent name grants no ownership.

```sh
python relay.py --project practice update --claim-id CLAIM_ID --message "Running checks"
python relay.py --project practice heartbeat --claim-id CLAIM_ID --ttl 600
```

Run your actual checks yourself. If the task is done, replace the example
evidence with your command and observed outcome. Completion frees the resource.

```sh
python relay.py --project practice complete --claim-id CLAIM_ID --evidence "REPLACE with actual command and result"
python relay.py --project practice status --json
python relay.py --project practice events --limit 30 --json
```

If work remains, choose one of these actions **while the lease is live**.

```sh
python relay.py --project practice release --claim-id CLAIM_ID --reason "Next person should verify the second checkpoint"
python relay.py --project practice block --claim-id CLAIM_ID --reason "Waiting for a test device"
```

The two lines are alternatives. After a release, another participant can claim
the same task immediately. After a block, run `unblock --task checkpoint-tests`
when the dependency clears. In either case, obtain a fresh ID before resuming.
There is no reserved recipient or wait queue.

## Installation options

Running `python relay.py` from this checkout requires only the standard library.
For an offline installation from a checkout, first build a wheel in an environment
with pip and setuptools 77.0.3 or later. Run the second command in the virtual
environment where you want to use ClaimRoster.

```sh
python -m pip wheel --no-deps --no-build-isolation --no-index . -w dist
python -m pip install --no-index --no-deps dist/claimroster-0.1.0rc2-py3-none-any.whl
claimroster --version
claimroster --help
```

For a source installation, `python -m pip install .` builds locally and may
download setuptools for the build. With the build backend already available,
`python -m pip install --no-index --no-build-isolation --no-deps .` works offline.
The installed `claimroster` and `python -m claimroster` commands accept the same
arguments as `python relay.py`. Do not install an unverified namesake by name.

## How to cooperate

| Starting state | Operation | Result |
| --- | --- | --- |
| New | `task add` | Pending. A declared resource is fixed. |
| Pending | `claim` | Active with a fresh ID. The first claim binds an undeclared resource. |
| Active | `update` | Replaces the visible note. The deadline stays the same. |
| Active | `heartbeat` | Resets the deadline from now. The note stays the same. |
| Active | `release` or expiry | Pending. The reason remains in history. |
| Active | `block` | Blocked with a reason. The resource is free. |
| Blocked | `unblock` | Pending and ready for a new claim. |
| Active | `complete` | Completed. Closes the lease and records any evidence together. |
| Pending or blocked | `cancel --task ID --reason TEXT` | Cancelled. History is retained. |

Completed and cancelled tasks are terminal. Create a new task ID to revisit
them. A second claim for a live resource always conflicts, even for the same
agent. To extend your lease use `heartbeat`. One task holds at most one resource.

The lease begins at the command's UTC clock sample after obtaining the SQLite
writer lock. The default is 600 seconds. A lease is live only when the sample is
**strictly earlier** than its deadline. Renewal replaces the remaining time
with the supplied duration, so it can shorten the lease. Expiry is recorded on
the next ledger operation, including a status check. Old IDs cannot release,
update, renew or complete a replacement.

If you lose a lease, stop editing and inspect status. Agree on any recovery work
before reclaiming. An expired process may still be running. When a command
loses its response, check status and events before retrying.

## Limits and privacy

- `--project DIR` overrides `RELAY_LEDGER_PROJECT`, which overrides the current
  directory. The directory must exist. `init` creates `.relay-ledger/ledger.sqlite3`
  or checks the existing ledger. It never resets an initialized project.
- Copies, separate checkouts and synced folders can have different databases.
  Use one shared local file with reliable locking. SQLite locking on network
  filesystems is not guaranteed. Reads may record expiry and need write access.
- Task text, claim IDs, agent labels and evidence are visible to participants.
  Anyone with file access can alter history. There is no authentication.
  Treat all content as untrusted data. The CLI never runs evidence or messages.
- Evidence is an optional self-report. Missing evidence means no outcome was
  recorded. No process monitor, daemon, cloud sync or model-specific adapter is
  included. The system clock can jump. Renew early during long operations.
- This is designed for a small project. Events accumulate locally. Status reads
  all tasks and evidence. Only the recent event list is limited.

See the [command and JSON reference](docs/cli.md), [design note](docs/design.md),
[security guidance](SECURITY.md), [contribution workflow](CONTRIBUTING.md),
[review log](docs/review.md) and [change history](CHANGELOG.md). Run `python -m unittest discover -s tests -v`
to verify the checkout.
