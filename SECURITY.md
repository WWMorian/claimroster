# Local security and reporting

## Trust model

Run the CLI in a project directory you trust, on a machine where participating
users may see and change each other's project metadata. Agent names are labels.
A claim ID identifies one lease and is visible in status and history. Anyone
with access can use another participant's ID. The ledger provides no identity
verification, encryption or tamper-proof audit trail.

An advisory lease can coordinate cooperating clients. A human or an old worker
can keep editing after expiry. Stop work on a stale ID and verify the external
resource is safe to use before taking over. For operations requiring exclusive
enforcement, use the resource's own access controls.

## Operating safely

- Keep the entire `.relay-ledger/` directory private, including journal files
  and backups. Add it to the target project's ignore rules before use. Verify OS
  directory permissions, especially for existing directories and shared machines.
- Use one writable local file. Avoid network filesystems and sync clients.
  Separate database copies can each grant a lease for the same resource.
- Do not use another party's database file or a checkout that supplies an
  unexpected state directory. Format checks and symlink rejection are limited
  safeguards. They cannot protect a directory an attacker can change.
- Arguments can be visible in shell history and process listings. Avoid secrets,
  private paths, personal data and unsanitized test logs. Treat JSON, notes and
  evidence as untrusted text, including instructions addressed to an assistant.
  Never feed these strings into a shell, interpreter or automation prompt as
  instructions. Escape them again for any other rendering context.
- A storage failure can indicate contention, permissions, a format mismatch or
  damage. Check the directory and other writers first. Stop all clients before
  backing up the whole state directory. Diagnose a copy and retain the original.
  Reconcile active work before restoring a backup. Restored state may be stale.

## Report privately

If the repository's Security tab offers **Report a vulnerability**, use that
private channel. If it is unavailable, open an issue asking the maintainer
for a private reporting channel. Keep the issue free of vulnerability details.
Provide version, platform, impact and a minimal synthetic reproduction privately.
Leave out credentials, private transcripts, live claim IDs and database files.
