# Installation and live-mode checklist

1. Run the synthetic fixture and all tests from the project directory. OpenSSL CLI is required only for the ephemeral TLS loopback tests, not runtime. If the loopback tests are skipped, do not claim full transport verification.
2. Copy the example configuration outside the repository. Replace the reserved example origin with the intended trusted HTTPS origin, list every node and backup datastore containing expected receipts, and explicitly configure the expected VM/CT IDs, exclusions and thresholds. Use the same storage ID with `shared: true` only for actually shared storage.
3. Start with `visibility_confirmed: false`; negative evidence remains UNKNOWN. Confirm complete per-guest inventory, archive visibility and node task history against an independently trusted administrative report before setting true. This is a manual attestation, not automatic ACL discovery.
4. Review the [security notes](SECURITY.md) before obtaining a token. The live client issues GET calls only, but read visibility in Proxmox can require privileges that also permit modification. Use an independently enforced GET-only scoped proxy; **do not** create a broadly privileged key for this project. If the operator cannot establish that boundary, keep fixture mode or use a reviewed external metadata-exporter instead.
5. Supply the actual token value `USER@REALM!TOKENID=UUID` via the process environment variable `PVE_API_TOKEN` using an approved secret manager or supervised shell. Never put it in config, source, CLI arguments, screenshots, environment dumps or shell history. Remove it from the process environment when finished. Certificate validation is mandatory; optional `ca_file` points to a trusted CA PEM.
6. Explicitly request live mode:

```sh
python -m proxmox_backup_checker --config /path/to/private-config.json --live --json
```

No mode default, no insecure mode, no automatic fallback. The output contains only selected fields; guest IDs can still be private metadata. Protect monitor output and do not commit real reports. Use exit codes as documented in README. Do not mount or read backup contents for this workflow.

## Configuration keys

- `base_url`: verified HTTPS origin only; no path, query, credentials or fragment.
- `nodes`: explicit node names; up to 32.
- `storages`: objects with node, storage and boolean shared; up to 64.
- `guests`: VMID, type (`qemu` or `lxc`), optional max_age_hours and excluded_reason. IDs unique. Up to 2048.
- `max_age_hours`: default threshold, 1..87600.
- `visibility_confirmed`: explicit boolean; absent/false yields UNKNOWN for included guests. Fixture only sets true as a synthetic assumption.
- `timeout_seconds`: optional per-request timeout 1..60 seconds; default 10.
- `ca_file`: optional file path to trusted CA PEM. Never a URL.

The elapsed runtime depends on the number of nodes, storages and task pages. Set monitor timeout appropriately and treat an interrupted check as unknown.
