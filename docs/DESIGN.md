# Design and implementation plan
A dependency-free CLI separates input/configuration, HTTPS data acquisition and pure evaluation. Explicit guest inventory anchors permission-filtered API visibility and requires complete configured node/storage coverage. Only fixed GET routes; no mutation, no secrets in output, strict TLS and no redirects. Shared storage uses operator-declared scope and deduplicates consistent observations; conflicts and incomplete evidence are UNKNOWN. Task failure is independent evidence, never integrity or restore proof.
1. Test pure evaluation with invented data and edge cases, then implement.
2. Test transport against a loopback fake HTTPS API with verified certificate, invalid TLS, status errors and redirects, then implement.
3. Build CLI/config/fixture and stable JSON, run synthetic example and full suite. Add docs, package metadata, MIT license and manually triggered CI template; review for secrets before publication.
