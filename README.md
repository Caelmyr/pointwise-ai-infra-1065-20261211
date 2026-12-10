# PulseTape

PulseTape turns captured distillation residuals into fixed-point training replay cards. Distributed workers may send logical ticks out of order, with padding and retries. The receiving workbench records physical pages and feeds their signed pulses into a persisted device parameter. Operators can verify replay from the resulting receipts.

## Local Python

Use Python 3.11 with its standard library. Run from this directory.

```bash
export PYTHONPATH=src
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest -q
python3 -m pulsetape --db :memory: demo
python3 -m pulsetape bench --count 40
python3 -m pulsetape fuzz --seed 22 --cases 60
```

The following example makes an integral replay card, applies the first full page, then transfers the second page on its own. Use a fresh SQLite database when repeating the walkthrough.

```bash
python3 -m pulsetape --db replay.sqlite capture example 4 2 samples/capture-integer.json
python3 -m pulsetape --db replay.sqlite compile example card
python3 -m pulsetape --db replay.sqlite apply device card 0
python3 -m pulsetape --db replay.sqlite wire card 1 1 > page-delivery.json
python3 -m pulsetape --db replay.sqlite apply-wire device page-delivery.json 1
python3 -m pulsetape --db replay.sqlite export device
```

Use `page` to inspect signed pulses, `trace` to inspect the logical capture, and `readiness` to forecast device outcomes. `python3 -m pulsetape --help` lists operator commands. [Data contracts](docs/SPEC.md) describe input, wire and receipt shapes. [Engineering design](docs/DESIGN.md) summarizes component responsibilities.

```bash
python3 -m pulsetape --db replay.sqlite serve --port 21990
curl http://127.0.0.1:21990/healthz
curl http://127.0.0.1:21990/routes
```

## Optional Docker

```bash
docker compose up --build
```

The service listens on host port `21990`. The `replay-data` volume contains its SQLite ledger. A network-isolated build uses an already available Python 3.11 slim image.
