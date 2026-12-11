# PulseTape engineering design

The workbench ingests capture fragments and builds a content-addressed card. The operator can wire one or more of its physical pages to a device. State and evidence are persisted in the same SQLite transaction and can be reopened from the CLI or HTTP API.

| Area | Responsibility | Entry points | Package | Tests |
|---|---|---|---|---|
| Capture | Validate transport shape and rebuild logical ticks | `capture`, `coverage` | `fragments` | `test_fragments.py` |
| Fixed-point tracing | Compute a signed pulse stream and audit exact prefixes | `trace`, `prefix-range` | `fixedpoint` | `test_fixedpoint.py` |
| Page encoding | Seal pages and select a bounded portable range | `compile`, `page`, `wire` | `pages` | `test_pages.py` |
| Replay | Check device eligibility and execute actual pulse words | `apply`, `apply-wire`, `readiness` | `replay` | `test_replay.py` |
| Durable state | SQLite schema, artifact identity, transactions and snapshots | `snapshot`, `check` | `ledger` | `test_ledger.py` |
| Receipt inspection | Verify parameter chronology and expose real tick ranges | `export`, `audit-device`, `applied-range` | `receipts` | `test_receipts.py` |
| Operator workbench | Connect input, card and device operations | `stage-device`, `history`, `inventory` | `workbench` | `test_workbench.py` |

## Data flow

- A capture stores normalized fractions and absolute tick evidence. Logical identity covers the values and the hardware layout. Fragment order and transport keys remain available for tracing provenance.
- The compiler produces a signed pulse stream. Integration domains come from the sealed profile and the hardware page geometry, never from transport fragmentation, so repartitioned transports of one round seal one card. A card's page boundaries are part of its physical format. The card digest covers the profile and all page digests. Aliases only reference card identity.
- The consumer validates the selected page against the manifest and advances an initially configured device by the signed payload words. A continuous page after page 0 is executed only once its predecessor is applied on the same device; seekable pages execute independently. Intermediate extrema can affect applicability even if the final total is in range.
- The SQLite ledger binds a page receipt to an actual device and its application serial. Its uniqueness key guards retries. The consumer receipt includes both the materialized payload and the before/after state. The reader rechecks the chain against the device's totals.

The implementation targets development and test environments using only Python 3.11 and SQLite. It models the device accumulator and persists actual parameter changes per application.
