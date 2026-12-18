# Accessing the MicroTCA monitoring

Three entry points, all on the monitoring host and all bound to `127.0.0.1`:

| What | Where | Purpose |
|---|---|---|
| **Grafana** | <http://127.0.0.1:3000> | dashboards — the normal way to look at the crate |
| **Prometheus** | <http://127.0.0.1:9090> | raw queries, target health, history |
| **Exporter** | `http://127.0.0.1:9290/metrics` | the metrics of one crate as text |
| **Control** | <http://127.0.0.1:9390> | rescan / pause / resume from the dashboard |

Credentials are **not** in git: Grafana's admin user/password are in
`deploy/.env` (`GF_ADMIN_USER`, `GF_ADMIN_PASSWORD`).

From another machine, tunnel the ports first:

```sh
ssh -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 -L 9390:127.0.0.1:9390 $USER@monitoring-host
# then open the same URLs on your laptop
```

---

## 1. Grafana — the dashboards

Sign in at <http://127.0.0.1:3000>. Two dashboards, linked to each other:

### MicroTCA crates - summary — `/d/mtca-overview`

| Panel | Shows |
|---|---|
| **Sweep OK - all crates** | one tile per crate, green `OK` / red `DOWN` |
| **Current (A) - PM total** | `Current(Sum)` per PM |
| **Current (A) - PM channels** | per-channel current, named after the load it feeds — `FEC23/CD0-AMC12 (PM2 CH16) Current` |
| **Temperatures (C)** | every temperature sensor |
| **Cooling unit fans (RPM)** | fan tachometers |
| **MCH access** | `pause` / `resume` links for the exporter |

Variables: **Crate** (all configured crates), **AMC slot** (`All` or one slot).

### MicroTCA crates - AMC details — `/d/mtca-amc`

One rail across every FEC: voltage on the left, current on the right, plus two
tables.

| Panel | Shows |
|---|---|
| **Voltage (V) - \$rail, every FEC** | one curve per AMC, legend `FEC12 (CD0-AMC12)` |
| **Current (A) - \$rail, every FEC** | the matching currents |
| **Rails in this crate** | which rails exist: `V + I`, `V only` or `I only` |
| **AMC slot → FEC** | FEC, crate, slot, FRU_ID, M-state, numeric sensors exposed |

Variables: **Crate**, **Rail** (from the rails the crate actually reports).

The AMC page is the quickest way to answer *"what is the voltage of AMC12?"* —
Crate `CD0`, Rail `IO 3.3V`, read the `FEC12` row. A board that is **not
activated (M1)** has no data — see [Activate a board](#4-activate-a-board).

### Reading the tables

* **M-state** — `M4` active, `M1` deactivated, `M3` activating, `M6` quiesced.
* **numeric sensors exposed** — number of readable sensors; `0` means the board
  answers but publishes nothing (FRU not present / MMC not provisioned).
* **FRU_ID** — the crate's FRU device id; equals `slot + 4`.
* Legend style on every chart: table, `Last / Max / Mean / Min`, single tooltip.

---

## 2. Prometheus — raw queries

<http://127.0.0.1:9090> → *Status → Targets* for scrape health; *Graph* for
ad-hoc queries.

```promql
up{job=~"mtca.*"}                                   # crate reachable (per target)
mch_sweep_success                                   # did the last sweep complete
mch_sensors_reported                                # sensors in the last sweep
mch_sensor_value{crate="CD0", kind="voltage"}       # all voltages
mch_sensor_value{crate="CD0", kind="voltage", amc="12"}   # AMC12's rails
mch_sensor_value{crate="CD0", orig="Current(Sum)"}  # PM totals
mch_sensor_state_info{name=~".*HS 0.*AMC.*"}        # M-state text per AMC
mch_sum_mismatch                                    # mis-scaled Current(Sum)
```

Every series carries `crate`, `amc`, `entity`, `kind`, `name`, `orig`, `pair`
(rail), `display` (legend text) and `fec`. Useful label filters:

| Want | Filter |
|---|---|
| one rail | `pair="IO 3.3V"` |
| rail + its current | `pair="RTM 12V"`, both voltage and current |
| one board | `amc="12"` or `fec="FEC12"` |
| shelf only (no AMCs) | `amc="0"` |
| one sensor type | `kind="temperature"` `voltage` `current` `fan` |

The exporter's HTTP port is derived from the crate name: `9290 + trailing
number`, so `CD0 → 9290`. It is in `crates/<name>/env` as `MCH_PORT`.

---

## 3. Command line — operations

```sh
cd <project root>

make status                 # units + containers
make scan   CRATE=CD0       # stop exporter → inventory the crate → start it again
make restart CRATE=CD0
make logs   CRATE=CD0       # follow the exporter log
make render                 # both dashboards → docs/screenshots/
make check                  # compile + show the crate table
```

```sh
systemctl --user status  mch-exporter@CD0
journalctl --user -u mch-exporter@CD0 -f      # live sweep log
journalctl --user -u mch-exporter@CD0 --since "-30min" | grep -E "failed|WARNING"
```

The control endpoint is what the dashboard buttons call:

| Route | Effect |
|---|---|
| `GET /health` | liveness + crate list |
| `GET /status` | last rescan job per crate |
| `GET /rescan?crate=CD0` | stop → scan → start (also via the FEC link in the AMC table) |
| `GET /pause?crate=CD0` | stop the exporter — **frees the MCH's session table** |
| `GET /resume?crate=CD0` | start it again |

```sh
curl http://127.0.0.1:9390/rescan?crate=CD0
```

**Rule: one consumer per MCH.** The MCH has a small IPMI session table. Do not
run `ipmitool` while the exporter is sweeping — or pause the exporter first.

---

## 4. Activate a board

A board can be seated yet powered off. Check its state, then power it:

```sh
ipmitool -I lan -H 192.168.1.41 -A none sdr elist | grep "HS 016 AMC12"
#   HS 016 AMC12 | A8h | ok | 193.108 | Transition to M1   <- not activated

ipmitool -I lan -H 192.168.1.41 -A none picmg activate 16
```

`16` is the FRU id = slot + 4 (AMC12 → FRU 16). Deactivate with the same
command `deactivate 16`. After activating, the exporter picks the slot up on
its next sweep — no rescan needed, the config already lists it.

## 5. Read one sensor directly (no dashboard)

Bridged to the AMC's own MMC: address `0x70 + 2 × slot` (AMC12 → `0x88`).
`-S` uses the SDR cache, otherwise every call walks the repository.

```sh
# all voltages of AMC12
ipmitool -I lan -H 192.168.1.41 -A none -T 0x82 -B 0 -t 0x88 -b 0 \
         -S crates/CD0/crate.sdr sdr elist | grep -i volts

# one sensor
ipmitool -I lan -H 192.168.1.41 -A none -T 0x82 -B 0 -t 0x88 -b 0 \
         -S crates/CD0/crate.sdr sdr get "IO +3.3V"
```

Shelf (all targets, includes the AMC mirror): drop the `-T/-B/-t/-b` and use
the same `-H … -A none sdr elist`.

---

## 6. When something looks wrong

| Symptom | Check | Fix |
|---|---|---|
| `CD0 DOWN`, exporter not answering | `systemctl --user is-active mch-exporter@CD0`; `curl -s localhost:9290/metrics \| head` | `systemctl --user start mch-exporter@CD0` (or `curl :9390/resume?crate=CD0`) |
| tile red but exporter up | `curl -s localhost:9290/metrics \| grep mch_sweep_success`; `journalctl … \| grep failed` | `curl :9390/rescan?crate=CD0` |
| `Get Session Challenge … Node busy` | another `ipmitool` is running (`pgrep -af ipmitool`) | stop the other client, or `curl :9390/pause` during its work |
| `Get Device ID … 0xd3 Destination unavailable` | `sdr elist \| grep "HS 0.. AMC"` | board at M1 → `picmg activate` |
| `WARNING: SDR repository is N records but the config was built from M` | `ipmitool … sdr info` | rescan |
| Prometheus target `down` | host→container reach: `docker compose exec prometheus wget -qO- http://mch-exporter:9290/metrics` | if empty mounts → `docker compose up -d --force-recreate` |
| Grafana `Dashboard not found` | `docker compose exec grafana ls /etc/grafana/provisioning` | same `--force-recreate` |
| "No data" on the AMC page only | Rail dropdown — pick an existing rail | variable defaults to `IO 3.3V` |
| "No data" on PM total | crate has no power modules | expected (CD0) |

Quick health one-liner:

```sh
systemctl --user is-active mch-exporter@CD0 mch-control; \
curl -s -m5 localhost:9290/metrics | grep -E "^mch_sweep_success|^mch_sensors_reported"; \
curl -s -m5 http://127.0.0.1:9090/api/v1/targets?state=active | grep -o '"health":"[a-z]*"' | head -3
```

---

## 7. Behind the scenes (one paragraph)

`src/scan_mch.py` writes `crates/<name>/config.json` + `crate.sdr` (what exists
on the crate). `src/mch_exporter.py` runs as one systemd user unit per crate,
sweeps via `ipmitool` and serves `/metrics` from memory. Prometheus scrapes it
every 180 s (90 s for a crate marked `"fast": true`), Grafana reads Prometheus.
Full detail is in [README.md](../README.md).
