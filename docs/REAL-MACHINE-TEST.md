# Real-Machine Test Record

This page records an end-to-end verification performed on a physical Proxmox VE host,
including a full power-off and automatic RTC wake-up.

## Test environment

| Item | Value |
|---|---|
| Host | Proxmox VE `9.1.7` (hostname `dieSehnsucht`) |
| Kernel | `6.17.13-2-pve` |
| Distribution | Debian GNU/Linux 13 (trixie) |
| Python | `3.13` |
| `rtcwake` | util-linux `2.41` (`/usr/sbin/rtcwake`) |
| RTC device | `/dev/rtc0` (`rtc_cmos`), sysfs `wakealarm` present |
| Panel | `rtcwake-panel` `1.0.0` on port `8787`, systemd unit `active`/`enabled` |
| Timezone | `Asia/Shanghai` (CST, UTC+08:00), RTC clock in UTC |

## 1. Installation

The repository archive was downloaded from GitHub, extracted to `/tmp/rtcwake-src`,
and installed with the documented one-click path:

```bash
bash -n install.sh && bash install.sh
```

The installer generated an access token, installed the systemd unit, started the
service, and the health probe succeeded on the first attempt.

## 2. Service and API verification

```text
$ systemctl is-active rtcwake-panel
active

$ curl -fsS http://127.0.0.1:8787/api/health
{"ok":true,"version":"1.0.0","rtc":true,"root":true}

$ curl -fsS http://192.168.10.2:8787/api/health
{"ok":true,"version":"1.0.0","rtc":true,"root":true}
```

`GET /api/state` returned `permission.can_schedule: true`, `rtc.present: true`
and `rtcwake.available: true`.

## 3. Arm-only round trip

Arming without shutting down proved the RTC write path and the cancel path:

```text
POST /api/schedule {"mode":"delay","seconds":300,"action":"no"}
-> {"id":"9b6af8","message":"...","target_epoch":1796123622}

$ cat /sys/class/rtc/rtc0/wakealarm
1796123623

POST /api/cancel {}
-> {"message":"..."}

$ cat /sys/class/rtc/rtc0/wakealarm
(empty)
```

The one-second difference between `target_epoch` and the sysfs value comes from
`rtcwake` rounding the alarm to the next whole second.

## 4. Full power-off and wake-up test

The WebUI quick action `standby then wake` issues the same request as:

```bash
rtcwake -m off -s 300
```

Request and result:

```text
POST /api/schedule {"mode":"delay","seconds":300,"action":"off"}
-> {"id":"a96db0","message":"...","target_epoch":1796123664}
```

Recorded history entry:

```json
{
  "id": "a96db0",
  "created_at": 1796123364,
  "mode": "delay",
  "action": "off",
  "requested_seconds": 300,
  "target_epoch": 1796123664,
  "target_iso": "2026-12-01T19:14:24+08:00",
  "status": "armed",
  "detail": "/usr/sbin/rtcwake -m off -s 300"
}
```

Observed timeline from the host itself:

```text
$ last -x shutdown reboot | head -3
reboot   system boot  6.17.13-2-pve    Tue Dec  1 19:14 - still running
reboot   system boot  6.17.13-2-pve    Sun Nov 22 16:35 - 19:09 (9+02:34)
shutdown system down  6.17.13-2-pve    Tue Dec  1 19:09 - 19:14  (00:05)
```

`journalctl --list-boots` confirmed a new boot id at `19:14:49`, and `uptime -s`
reported `2026-12-01 19:14:43`.

| Event | Time (CST) |
|---|---|
| API call accepted | 19:09:24 |
| Power off | 19:09:59 |
| RTC alarm target | 19:14:24 |
| Kernel boot | 19:14:43 |
| Service healthy again | 19:15 |

The host stayed off for the full five minutes and powered itself back on from the
RTC alarm. After boot the systemd unit came up automatically and `/api/health`
returned `ok: true` without manual intervention.

## 5. What this proves and what it does not

Proven on this host:

- the panel reaches `rtcwake` as root through the systemd unit
- `-m no` writes and `-m disable` clears the alarm correctly
- `-m off -s 300` powers the machine off and the RTC alarm powers it back on
- the service recovers automatically after a full power cycle

Not covered by this run:

- wake from S3 suspend (`-m mem`) on this board
- BIOS settings other than the ones present on this machine
- machines whose firmware disables RTC wake in S5

If a host fails to wake, check for a BIOS/UEFI option such as `RTC Alarm Power On`,
`Wake on RTC`, or `Resume by Alarm`, and verify the RTC runs in UTC.