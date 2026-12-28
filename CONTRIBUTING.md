# Contributing to ClaimRoster

Use [GitHub Issues](https://github.com/WWMorian/claimroster/issues) for
reproducible bugs and feature proposals. Submit focused changes through pull requests.
Follow [SECURITY.md](SECURITY.md) for sensitive reports.

## Reproduce a problem

Use a fresh disposable project. Include the CLI version, Python and SQLite
versions, operating system, minimal command sequence, expected result and
observed exit codes. Include redacted JSON when it helps. Replace actual paths,
labels and claim IDs with synthetic values. For a race, include both clients'
input and the order in which the processes reached the shared resource.

## Verify a change

From the repository root, no installation is needed for the source checks.

```sh
python -c "import sys, sqlite3; print(sys.version, sqlite3.sqlite_version)"
python -m unittest discover -s tests -v
python -m unittest tests.test_races -v
python examples/handoff.py
```

The test suite uses temporary databases. Boundary tests inject an integer UTC
clock. Process tests use the spawn start method and a barrier. Use the same
techniques for deterministic reproductions. Keep tests independent of the
network and real project data.

For packaging changes, build a wheel in a development environment with
setuptools 77.0.3 or later and pip, then install it into a fresh environment.

```sh
python -m pip wheel --no-deps --no-build-isolation --no-index . -w dist
python -m venv .venv-check
```

Activate the environment using its platform-specific activation command or
call its Python interpreter directly. For this candidate, run the following.

```sh
python -m pip install --no-index --no-deps dist/claimroster-0.1.0rc2-py3-none-any.whl
python -m claimroster --version
claimroster --help
```

## Submit a focused change

1. Describe the user-visible problem and agree on a narrow scope.
2. Add a regression test that fails for the reported behavior. Make the smallest
   maintainable change and run the complete suite.
3. Document state, JSON or exit-code changes and update the change history.
   Describe any database migration and recovery path before changing the schema.
4. Review the diff for credentials, local paths, private ledgers and generated files.
   Preserve authorship and identify the origin and license of contributed material.
5. Link the issue, summarize the fix and report exact commands, results, skips and
   platforms tested. Distinguish local results from remote workflow results.
