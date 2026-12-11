# PulseTape data contracts

## Capture and compilation

`capture NAME TICKS WIDTH FILE` freezes a capture with a planned tick count of 1 through 8192. `WIDTH` is the fixed hardware page width, up to 256. JSON contains a nonempty array of transport fragments with an `id`, zero-based `start`, and contiguous `values`. A `null` slot is padding. It can fall outside the final declared tick. A non-null slot holds an exact integer or a rational string such as `-5/8` or `1.25`. Working residual magnitude is at most 4096 and denominator at most 1,000,000. Absolute ticks identify repeated observations and are distinct from transport IDs. Differing observations for the same tick cause rejection. A capture with gaps can be inspected but not compiled.

A card freezes one `profile`. The profiles are `continuous` (one integration domain for the round) and `seekable` (each hardware page uses its own integration domain). For every in-domain prefix, the integer pulse sum equals the exact residual prefix rounded to the nearest integer, with ties going to the even integer. Integration boundaries come only from the profile and the hardware page geometry, so transport fragmentation never changes the pulse stream: refragmenting the same round and compiling with the same profile yields the same card identity and page words. `compile NAME ALIAS [--profile PROFILE]` persists the selected manifest and wires. Omitting `--profile` seals `continuous`: the default promise is that a fully replayed round advances the parameter by the round's exact residual rounded once, while a device holding only a mid-card page must wait for its predecessors. `seekable` is compiled explicitly for devices that must apply pages independently; its per-page rounding can drift from the whole-round total. `trace` shows the proposed pulse vector and its prefix audit. `prefix-range` provides an absolute timeline view. The alias identifies immutable content. `page` and `pages` inspect the physical partition of the card.

## Portable wire receipts

A card manifest includes `schema`, `profile`, `ticks`, `width`, the logical input digest, and the ordered list of physical page hashes. Each page has a zero-based `page`, starting `start` tick, `count`, `payload` and `page_id`. The payload is lowercase hexadecimal with one big-endian signed 16-bit word per tick. The last page may be smaller than `width`. Digest calculations use UTF-8 canonical JSON with sorted keys, tight separators, and ASCII escaping. Hashes bind fields and content. A portable subset from `wire ALIAS START COUNT` contains the full manifest and only the requested physical page payloads. The receiver can already know the card manifest even if earlier payloads are absent locally.

A device starts with a signed 32-bit parameter and no consumed pages. `apply DEVICE ALIAS PAGE` and `apply-wire DEVICE FILE PAGE` apply the actual pulse contents with checked intermediate bounds. A continuous page after page 0 requires a predecessor applied on the same device and card. Seekable pages may arrive independently. One device stays bound to one card. It applies each physical page once despite repeated requests or equivalent aliases. Existing applied work stays readable after restart. The operator can set the initial value before the first application with `stage-device`.

`export DEVICE` reports the persisted execution order in its `csv` field, followed by device totals in the enclosing JSON. A receipt has the device and card identity, applied page, signed pulses, serial, before/after readings and extrema along the executed trajectory. `receipt`, `history`, `applied-range`, `device-trace` and `audit-device` expose the underlying evidence. Half-open tick ranges include the starting tick and exclude the stop tick.

## HTTP interface

`GET /healthz` checks the ledger. `GET /routes` lists endpoints. Read the existing card or device with `GET /card/{alias}`, `GET /device/{id}`, or `GET /export/{id}`.

| POST route | Body fields |
|---|---|
| `/capture` | `name`, `ticks`, `width`, `fragments_input` |
| `/compile` | `name`, `alias`, optional `profile` |
| `/wire` | `alias`, `start`, `count` |
| `/apply` | `device`, `alias`, `number` |
| `/apply-wire` | `device`, `bundle` (the `wire` member returned by `/wire`), `number` |
