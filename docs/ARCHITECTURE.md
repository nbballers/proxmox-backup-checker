# Architecture and API evidence

```text
explicit guest/node/storage policy
          |
    validate config
          |
 --fixture     --live (explicit)
     |             |
 synthetic JSON    HTTPS GET-only client
     |             |
     +-- normalized evidence --+
                               |
                     pure guest evaluator
                               |
                    text / schema-v1 JSON
                               |
                   external monitor (optional)
```

Fixed GET routes under the configured HTTPS origin:

| API path / query | Evidence | Official source |
|---|---|---|
| /api2/json/cluster/resources?type=vm | VMID, type, node and optional guest identity restoration time | [Cluster.pm](https://github.com/proxmox/pve-manager/blob/master/PVE/API2/Cluster.pm) |
| /api2/json/nodes/{node}/storage/{storage}/content?content=backup | Volume identifier, owner VMID, creation epoch, byte size | [Storage Content.pm](https://github.com/proxmox/pve-storage/blob/master/src/PVE/API2/Storage/Content.pm) |
| /api2/json/nodes/{node}/tasks?typefilter=vzdump&source=archive&start=0&limit=100 | Completed task fields, exact guest ID where present, status | [Tasks.pm](https://github.com/proxmox/pve-manager/blob/master/PVE/API2/Tasks.pm) |

The node task list is paginated up to ten pages of 100; if the bounded window is exhausted it returns UNKNOWN rather than silently truncating. Every page must contain unique valid task UPIDs for the queried node; duplicates, malformed identifiers and repeated pages invalidate the task source. No automatic retries. Responses over 8 MiB fail closed. No task logs or archive contents. Every configured endpoint must respond with valid evidence; a partial failure remains UNKNOWN. The API viewer [official method reference](https://pve.proxmox.com/pve-docs/api-viewer/) should be checked against the installed release. Authentication documented in [pveum](https://github.com/proxmox/pve-docs/blob/master/pveum.adoc).

Storage names may refer to local storage on separate nodes or one shared store. Declare `shared: true` only when views really represent the same store. Consistent duplicates are collapsed by storage and volume identifier; identical local names remain distinct by node. Inconsistent shared views, missing fields, impossible dates and ownership-kind mismatches are UNKNOWN. Matching file archive and PBS-style volume identifiers are recognized; backends without exact positive size or supported identifiers remain UNKNOWN. No PBS verification result is treated as an isolated restore test.

Only explicitly listed guest IDs are checked. Inventory mismatch/missing rows cannot be inferred as backup failure. If the inventory includes an optional restoration epoch, previous archives and validated backup tasks that finished before it are not counted for that guest. A task spanning the epoch is ambiguous if it could affect the current evidence and no newer archive supersedes it. On older releases where guest identity is absent, re-used VMIDs require manual policy review.

The schema is not a universal archive parser or job scheduler. External monitors should persist incident history and deduplicate statuses; this CLI is deliberately stateless. Compare reports only when configuration and visibility guarantees are unchanged.

