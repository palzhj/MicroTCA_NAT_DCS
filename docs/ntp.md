# MCH time synchronisation (NTP/SNTP)

The NAT-MCH keeps the clock that stamps the SEL and its console heartbeat
lines. It has no battery-backed RTC: after every reboot it starts at
`1970/01/01 + uptime` until a time client sets it, which is why
`mch_log_decode.py` treats a 1970 stamp as "clock never set".

Two clients exist (UM v1.41 §5.4.9): `rdate` (RFC 868 Time Protocol, TCP/UDP
37) and `ntpdate` (NTP/SNTP, RFC 5905). The NTP client is `ntpdate`, so
"SNTP" and "NTP" are the same thing here — the MCH keeps no state between
polls. The config is stored in the MCH's I²C EEPROM and survives power
cycles; it is *applied* at the next MCH reboot.

| Option | Meaning |
|---|---|
| Time server IP | dot notation; `0.0.0.0` = unset |
| 'Check for Time' delay | poll period, minutes **plus** hours |
| local time offset | integer −12…+12 h, **added to the retrieved UTC** |
| protocol | SNTP (`ntpdate`) or Time Protocol (`rdate`) |
| Time client | enabled/disabled |

Two consequences of "offset is added":

* the MCH clock holds **local** time, not UTC. `date` prints the same value
  as `local time` and `system time`.
* `ipmitool … sel time get` and `sel elist` display that local value as if it
  were UTC and add the host's offset again, so with `+8` the SEL reads
  **8 h ahead**. Timestamps inside the MCH (console, SEL) are correct local
  time; only IPMI consumers over-convert. Set the offset to `0` if the SEL
  must be spec-correct UTC.

Because the shelf manager has a single IPMB serialiser, keep the poll period
in hours — an NTP poll costs nothing on the bus, but the client is a task on
the same MCU that serves IPMI.

## CD0 — 192.168.1.41 (`NAT-MCH-PHYS M4`, FW V2.23.6)

Done 2026-12-03. The MCH had never been time-synced (`1970/01/10`), client
`disabled`, protocol `Time Protocol`, server `0.0.0.0`.

| Option | Before | After |
|---|---|---|
| Time client | disabled | **enabled** |
| protocol | Time Protocol (rdate) | **SNTP** |
| Time server IP | 0.0.0.0 | **192.168.1.1** |
| 'Check for Time' delay | 0 min + 0 h | **0 min + 1 h** |
| local time offset | 0 h | **+8 h** (CST) |

`192.168.1.1` is the site gateway and the only host on the MCH's own subnet
answering UDP 123 (stratum 3). The MCH has **no default gateway**
(`0.0.0.0`), so a server outside `192.168.1.0/24` would also require an `ip`
change, not just the NTP menu.

Applied with the telnet CLI and committed to EEPROM with `q` →
`MCH CFG: configuration updated`. A full `mch` dump before/after differs in
exactly those five lines; RMCP/telnet/web/ssh access, ShM and CM flags, PCIe
and DHCP are unchanged. The web UI (`http://192.168.1.41`, `root`/`nat`)
shows the same values.

Then the clock was set immediately (`ntpdate -s 192.168.1.1`) and the MCH
rebooted to activate the offset and the polling task. After the reboot:

```
local time:  2026/12/03 09:47:44
system time: 2026/12/03 09:47:44     # host: 09:47:34 CST
```

The first poll runs **at boot**, then every 1 h — a reboot does not leave the
clock at 1970 for an hour. The reboot cleared the RAM-only SEL, so its
entries read `Pre-Init` until new events arrive.

## Doing it again (another MCH)

Telnet (port 23) or the USB console, then:

```
mch                 # current config, incl. "Time Protocol/SNTP parameter"
mchcfg              # menu; [10] NTP, then answer the prompts
```

Line-editor notes, learned the hard way:

* send **`\r` only** inside `mchcfg`. A trailing `\n` is an extra empty line
  and silently accepts the *next* prompt's default, which shifts every
  following answer.
* the IP prompt is **pre-filled** with the current value (`0.0.0.0`); the
  buffer really contains it, so clear it with backspaces (`\x08`) before
  typing the new address — otherwise you get `invalid ip address
  '0.0.0.0…'` and stay on the same prompt.
* `[q] quit and save` is the only way out of `mchcfg`; `[0]` just re-prints
  the mode prompt. Leaving the menu mid-way keeps the pending prompt and the
  edited RAM copy alive for the next session.
* changes land in RAM immediately; `mch` prints the EEPROM copy, so it does
  not show them until `q`.

Verify, then set the clock once so the SEL is sane before the next reboot:

```
mch                                    # EEPROM copy, NTP block
ntpdate -p 192.168.1.1                 # print only
ntpdate -s 192.168.1.1                 # set now
date                                   # local == system == CST
ipmitool -I lan -H <mch> -A none sel time get
reboot                                 # applies offset + starts the poller
```

Rollback: `mchcfg` `[10]`, set client `n`, `[q]`; or
`[2] reset to defaults` (resets *everything*, not just NTP).

## Note on the README

`README.md` still says the crate at `192.168.1.41` is parked because its IPMI
session layer is wedged. That is stale: on 2026-12-03 IPMI answered normally
and the exporter on `:9290` completed a sweep of 355 sensors in ~15.5 s.
