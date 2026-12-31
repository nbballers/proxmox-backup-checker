# Proxmox Backup Checker

A small, dependency-free Python CLI for monitoring the freshness and visibility of Proxmox VE VM and container backup **metadata**. Designed for operators who want a cautious machine-readable result without installing an agent or mutating a hypervisor.

**Status:** 0.1.0 alpha. Not deployed to production, and not affiliated with Proxmox. Tested against synthetic fixtures and a local HTTPS fake API; a real version/backend compatibility matrix is still pending.

## Why this exists

A successful backup job alone is not evidence that an expected archive is available, and a visible archive alone is not evidence that it can be restored. This tool reports the three evidence classes separately:

- Explicit expected VM/LXC inventory and per-guest age threshold.
- Backup storage metadata with nonzero exact size and plausible timestamps; shared storage observations deduplicated and checked for conflicts.
- Recent exact-guest finished vzdump task status from configured nodes. Newer failed tasks override a healthy receipt. A failed bulk task without a guest identity is ambiguous, not attributed to every guest. When the inventory supplies a restoration epoch, older completed tasks are excluded for that guest; relevant tasks spanning the epoch are UNKNOWN.

It never downloads an archive, launches a backup, restores a guest, changes configuration, writes to the cluster or sends an alert.

## Quickstart (safe offline demo)

Requires Python 3.10 or later; runtime uses only the standard library. Run from the project directory:

```sh
python -m proxmox_backup_checker --config examples/config.json --fixture examples/fixture.json
python -m proxmox_backup_checker --config examples/config.json --fixture examples/fixture.json --json
python -m unittest discover -s tests -v
```

The example is fictional. It returns VM 501 HEALTHY, CT 502 HEALTHY, VM 503 EXCLUDED; exit 0. It neither reads an API token nor creates a network client. The observation epoch is fixed for reproducibility.

The optional local package installation is `python -m pip install .` (requires the declared setuptools build backend; pip may download build dependencies). Without installation, the module commands above work directly. No package is published. See [installation and live-mode checklist](docs/INSTALL.md).

## Monitoring contract

| Exit | Result | Meaning |
|---:|---|---|
| 0 | HEALTHY / EXCLUDED | Fresh, visible, nonempty archive metadata for expected included guests; configured exceptions are labeled |
| 1 | STALE | At least one included guest exceeds its threshold |
| 2 | MISSING / FAILED | At least one visible guest has no matching archive or a newer exact guest backup task reports non-OK |
| 3 | UNKNOWN / input error | Evidence incomplete, inconsistent or invalid; never silently pass |

Severity precedence is 3 > 2 > 1 > 0. Inspect per-guest statuses when multiple conditions coexist. All results say `integrity=UNVERIFIED` and `restore=UNVERIFIED`. Exclusion is explicit, never inferred from power state. Output schema v1 includes mode, observation time, exit code, source issue codes and sorted guest records. Invalid command-line arguments return exit 3, not a backup failure, and `--json` returns `INVALID_ARGUMENTS` with mode `unknown`. Flags must be spelled out; abbreviated `--live` flags are not accepted.

**Important:** API endpoints can silently omit data based on token privileges; a 200 response does not establish complete visibility. Live mode requires explicit operator validation of visibility and a server-side GET-only security boundary before relying on negative results. See [security notes](docs/SECURITY.md). No recommendation to grant broad roles or unsafe capabilities just to make a checker green.

## Architecture and documentation

- [Design and plan](docs/DESIGN.md)
- [Architecture and API evidence](docs/ARCHITECTURE.md)
- [Install and operate](docs/INSTALL.md)
- [Security and limitations](docs/SECURITY.md)
- [MIT license](LICENSE)

The manually triggered CI workflow tests the project only; there is no automated release workflow.
