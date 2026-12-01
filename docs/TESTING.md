# 测试与真机唤醒验证

本文覆盖三个验证层级，从静态检查到真实硬件写入。前两层不会主动改变 RTC alarm，第三层会写入并随后清除 RTC alarm。

## 状态影响

| 验证层级 | 是否改变系统状态 | 主要风险 |
|---|---|---|
| 本机单元级检查 | 否 | 只编译 Python 文件并读取 HTTP 接口 |
| 默认 e2e | 否 | 登录会建立会话 Cookie，接口不应写 RTC |
| `--destructive` e2e | 是 | 写入 600 秒后的 alarm，验证后尝试 cancel，不关机，并新增一条历史记录 |
| 真机关机唤醒 | 是 | 写入 RTC alarm，随后关机，主机将在目标时间开机 |

`e2e_check.py` 不会执行 `action=off`，因此不会让主机关机。销毁性检查会覆盖当前已有的 RTC alarm，执行前应先记录或确认没有重要 alarm。测试结束时应确认 `rtc.alarm_epoch` 已回到 `null`。

## 前置条件

- 主机时间与操作端时间已同步。Unix epoch 本身不含时区，但 RTC 与固件对 UTC/LOCAL 的解释错误会造成固定偏差。
- 面板后端正在运行，操作端可以访问 `http://HOST:PORT/api/health`。
- 已从 `/etc/rtcwake-panel/config.json` 取得面板 token。
- 目标 Linux/PVE 主机有 `/dev/rtc0` 和 `rtcwake`，后端以 root 权限运行。
- 真机测试已在 BIOS/UEFI 中启用 RTC alarm、RTC wake 或 Wake on RTC，并关闭会阻止 S5 唤醒的快速启动选项。

## 第一层，本机单元级与接口冒烟

### Windows PowerShell

后端在一个终端运行。Windows 适合编译和访问远端面板，不能代替目标 PVE 上的 RTC 硬件检查。

```powershell
Set-Location 'D:\project\rtcwake-panel'
python -m py_compile .\server\rtcwake_panel.py .\scripts\e2e_check.py

$BaseUrl = 'http://192.168.10.2:8787'
$SecureToken = Read-Host 'Panel token' -AsSecureString
$Token = [System.Net.NetworkCredential]::new('', $SecureToken).Password

$health = Invoke-RestMethod -Uri "$BaseUrl/api/health" -Method Get
if (-not $health.ok) { throw 'health endpoint returned ok=false' }

$loginBody = @{ token = $Token } | ConvertTo-Json -Compress
$login = Invoke-WebRequest -Uri "$BaseUrl/api/login" -Method Post -ContentType 'application/json' -Body $loginBody -SessionVariable panelSession
if ($login.StatusCode -ne 204) { throw "login returned HTTP $($login.StatusCode)" }

$state = Invoke-RestMethod -Uri "$BaseUrl/api/state" -Method Get -WebSession $panelSession
if ([string]::IsNullOrWhiteSpace($state.host.name)) { throw 'state.host.name is empty' }
"health ok, host=$($state.host.name)"
```

### Linux bash

在项目中执行编译，然后在一个终端启动服务。启动参数和权限以实际部署为准。

```bash
cd /path/to/rtcwake-panel
python3 -m py_compile server/rtcwake_panel.py scripts/e2e_check.py
sudo python3 server/rtcwake_panel.py
```

在另一个终端读取接口。token 放在自定义请求头中，避免把它写进 shell 历史或输出。

```bash
read -rsp 'Panel token: ' PANEL_TOKEN; echo
BASE_URL='http://127.0.0.1:8787'

curl -fsS "$BASE_URL/api/health" | python3 -m json.tool
curl -sS -o /dev/null -w 'unauthenticated state HTTP %{http_code}\n' "$BASE_URL/api/state"
curl -fsS -H "X-Panel-Token: $PANEL_TOKEN" "$BASE_URL/api/state" | python3 -m json.tool
unset PANEL_TOKEN
```

接口冒烟至少应看到 health 的 `ok=true`、未认证 state 的 HTTP 401，以及认证 state 中非空的 `host.name`。

## 第二层，非破坏性 e2e

默认模式检查 7 项契约。它覆盖 health、未认证响应、登录成功与失败、state 结构、非法调度参数以及 Content-Type。非法调度请求按契约应被拒绝，脚本不会发送合法的 RTC 写请求。这一层不负责校验构建产物，运行前应先完成前端 `npm run build`。

### Windows PowerShell

```powershell
Set-Location 'D:\project\rtcwake-panel'
$BaseUrl = 'http://192.168.10.2:8787'
$SecureToken = Read-Host 'Panel token' -AsSecureString
$Token = [System.Net.NetworkCredential]::new('', $SecureToken).Password

.\scripts\e2e_check.ps1 -BaseUrl $BaseUrl -Token $Token
$exitCode = $LASTEXITCODE
$exitCode
```

也可以直接调用 Python，便于确认跨平台脚本本身的行为。

```powershell
Set-Location 'D:\project\rtcwake-panel'
python .\scripts\e2e_check.py --base-url 'http://192.168.10.2:8787' --token '<replace-with-token>'
$LASTEXITCODE
```

### Linux bash

```bash
cd /path/to/rtcwake-panel
read -rsp 'Panel token: ' PANEL_TOKEN; echo

python3 scripts/e2e_check.py \
  --base-url 'http://192.168.10.2:8787' \
  --token "$PANEL_TOKEN"
exit_code=$?
unset PANEL_TOKEN
echo "e2e exit code: $exit_code"
```

默认模式应有 7 条 `[PASS]`，汇总行形如 `7 passed, 0 failed`。任一检查失败都会返回退出码 1。脚本单次 HTTP 请求超时是 8 秒，token 输出只保留前 4 个字符和省略号。

## 第三层，带 `--destructive` 的 RTC 写入验证

这一层追加 3 项检查。

1. 使用 `{"mode":"delay","seconds":600,"action":"no"}` 写入 600 秒后的 alarm。
2. 调用 `/api/cancel` 清除 alarm。
3. 确认 state 的历史记录里新增了 `action=no`。

`action=no` 只写 alarm，不关主机。测试仍会覆盖测试前的 alarm，并会新增审计历史。不要在没有维护窗口和告警抑制的共享主机上直接执行。

### Windows PowerShell

```powershell
Set-Location 'D:\project\rtcwake-panel'
$BaseUrl = 'http://192.168.10.2:8787'
$SecureToken = Read-Host 'Panel token' -AsSecureString
$Token = [System.Net.NetworkCredential]::new('', $SecureToken).Password

.\scripts\e2e_check.ps1 -BaseUrl $BaseUrl -Token $Token -Destructive
$exitCode = $LASTEXITCODE
$exitCode
```

### Linux bash

```bash
cd /path/to/rtcwake-panel
read -rsp 'Panel token: ' PANEL_TOKEN; echo

python3 scripts/e2e_check.py \
  --base-url 'http://192.168.10.2:8787' \
  --token "$PANEL_TOKEN" \
  --destructive
exit_code=$?
unset PANEL_TOKEN
echo "destructive e2e exit code: $exit_code"
```

全部通过时应看到 10 条 `[PASS]` 和 `10 passed, 0 failed`。如果第 8 项已经可能写入 alarm，脚本会继续尝试第 9 项 cancel。清理失败或清理后 alarm 仍非空时会显示 `[FAIL]`，此时要按下文直接清理，不能把这次失败当成无状态变更。

## 真机关机并定时开机

推荐第一次使用 5 分钟，先排除配置错误。写入和取消已经过 e2e 验证后，再逐步延长到 10 或 15 分钟。

### 测试前记录

在 PVE 目标机执行并保存输出。

```bash
proxmox_host="$(hostname -s)"
test_start_iso="$(date --iso-8601=seconds)"
test_start_epoch="$(date +%s)"
target_epoch=$((test_start_epoch + 300))
target_iso="$(date --date="@$target_epoch" --iso-8601=seconds)"

printf 'host=%s\nstart=%s (%s)\ntarget=%s (%s)\n' \
  "$proxmox_host" "$test_start_iso" "$test_start_epoch" "$target_iso" "$target_epoch"

timedatectl
cat /etc/adjtime 2>/dev/null || true
ls -l /dev/rtc0
which rtcwake
cat /proc/driver/rtc 2>/dev/null || true
cat /sys/class/rtc/rtc0/wakealarm 2>/dev/null || true
cat /sys/class/rtc/rtc0/device/power/wakeup 2>/dev/null || true
systemctl status rtcwake-panel --no-pager
```

确认主板或服务器固件中的 `RTC Alarm`、`Wake on RTC` 或等价选项已启用。`/sys/class/rtc/rtc0/wakealarm` 在未布防时通常为空，非空时需要记录其 epoch 值。`/proc/driver/rtc` 中 alarm 相关字段和 `alarm_IRQ=yes` 也是有用证据，但不同平台的字段可能不同。

同时确认 `/etc/adjtime` 的 UTC/LOCAL 设置与固件一致。时间同步应先稳定，不要在关机前一分钟让 chrony 大幅校时。

### 布防并关机

从 Windows 操作端调用 5 分钟后的 `action=off`。后端会先返回 202，再延迟约 1.5 秒关机。

```powershell
$BaseUrl = 'http://192.168.10.2:8787'
$SecureToken = Read-Host 'Panel token' -AsSecureString
$Token = [System.Net.NetworkCredential]::new('', $SecureToken).Password
$TargetEpoch = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() + 300
"target_epoch=$TargetEpoch target_utc=$([DateTimeOffset]::FromUnixTimeSeconds($TargetEpoch).UtcDateTime.ToString('o'))"

$body = @{ mode = 'delay'; seconds = 300; action = 'off' } | ConvertTo-Json -Compress
$response = Invoke-WebRequest -Uri "$BaseUrl/api/schedule" -Method Post -ContentType 'application/json' -Body $body -Headers @{ 'X-Panel-Token' = $Token }
$response.StatusCode
$response.Content
```

也可以从目标机上的 Linux shell 发出同一请求。请求成功响应后，主机将自动关机。

```bash
read -rsp 'Panel token: ' PANEL_TOKEN; echo
BASE_URL='http://127.0.0.1:8787'
INTENDED_START="$(date --iso-8601=seconds)"
TARGET_EPOCH=$(( $(date +%s) + 300 ))
printf 'intended_start=%s target_epoch=%s target=%s\n' \
  "$INTENDED_START" "$TARGET_EPOCH" "$(date --date="@$TARGET_EPOCH" --iso-8601=seconds)"

curl -fsS -H "X-Panel-Token: $PANEL_TOKEN" \
  -H 'Content-Type: application/json' \
  --data '{"mode":"delay","seconds":300,"action":"off"}' \
  "$BASE_URL/api/schedule"
unset PANEL_TOKEN
```

脚本自身的销毁性 e2e 只执行 `action=no`。真机测试中的 `action=off` 是改变电源状态的一步，必须单独确认目标主机和 300 秒目标值。

销毁性 e2e 发生清理失败时，先在 PVE 上读取 alarm 是否仍存在。

```bash
cat /sys/class/rtc/rtc0/wakealarm 2>/dev/null || true
cat /proc/driver/rtc 2>/dev/null || true
```

如果 `wakealarm` 仍有测试目标 epoch，先用面板 `POST /api/cancel`。接口不可用时，可直接执行 `rtcwake -m no -t "$(date +%s)"` 清除。写入或清除 RTC 都需要 root，执行后再次确认 `wakealarm` 为空。

```bash
sudo rtcwake -m no -t "$(date +%s)"
cat /sys/class/rtc/rtc0/wakealarm 2>/dev/null || true
```

### 记录点火时间

主机重新上线后立即执行。

```bash
wake_observed="$(date --iso-8601=seconds)"
wake_epoch="$(date +%s)"
boot_time="$(uptime -s)"
who -b
printf 'observed=%s (%s)\nboot_time=%s\n' "$wake_observed" "$wake_epoch" "$boot_time"
cat /proc/driver/rtc 2>/dev/null || true
cat /sys/class/rtc/rtc0/wakealarm 2>/dev/null || true
```

`boot_time` 比人工看到登录界面更接近真实内核启动时间。将它与测试前记录的目标 epoch 比较，5 分钟测试建议允许 60 到 120 秒误差，固件、关机阶段和电源自检都会引入延迟。偏差持续固定时，先检查 RTC 时区和固件时间含义。

### 从 PVE 日志判断 RTC 唤醒

按顺序查看当前 boot、前一个 boot 和内核日志。

```bash
journalctl --list-boots --no-pager
journalctl -b 0 --no-pager | grep -Ei 'rtcwake|rtc.*alarm|alarm.*rtc|ACPI.*wake|wake.*ACPI|wakeup'
journalctl -b -1 --no-pager | grep -Ei 'rtcwake|rtc.*alarm|alarm.*rtc|shutdown|power down'
journalctl -b 0 -k --no-pager | grep -Ei 'rtcwake|rtc|alarm|wake|ACPI'
dmesg -T | grep -Ei 'rtc|alarm|wake|ACPI' | tail -n 100
```

有用的证据包括前一次 boot 中服务记录的 `rtcwake` alarm 与目标 epoch、关闭阶段成功布防的记录，以及当前 boot 中 ACPI/RTC 或 wakeup 相关内核消息。不同主板对“本次为何上电”的日志表述差异很大，不能只依赖一条厂商日志。

如果 `journalctl -b -1` 没有数据，先确认 journal 是持久化保存的。PVE 常见的路径是 `/var/log/journal`。

```bash
ls -ld /var/log/journal 2>/dev/null || true
journalctl --disk-usage
```

### 确认不是手动开机

RTC 唤醒应同时满足这些条件。

- 内核 boot 时间与测试记录的目标 epoch 在合理误差内。
- 前一次 boot 能看到 alarm 已布防，或服务历史中的 `target_epoch` 与记录一致。
- 当前 boot 的 RTC、ACPI 或 wakeup 日志与电源事件相容。
- BMC/IPMI、智能 PDU 或 UPS 事件记录没有对应时刻的 Power Button、Chassis Power On 等人工操作。

有 BMC/IPMI 时可以查看 SEL。

```bash
ipmitool sel list 2>/dev/null | grep -Ei 'power|button|chassis|rtc|wake' || true
ipmitool chassis status 2>/dev/null || true
```

如果没有 BMC/IPMI、智能 PDU、UPS 事件，也没有现场人员在旁观察，Linux 日志只能证明“时间吻合且曾布防 alarm”，不能绝对排除有人在目标时刻按下电源键。主机断电时按键不会形成 guest OS 内的日志，可靠的排除证据必须来自带外管理系统或现场见证。

## 失败时的排查顺序

1. 先看网络和端口。用 `/api/health` 排除 DNS、路由、防火墙和进程未启动。
2. 看服务状态和日志。PVE 上执行 `systemctl status rtcwake-panel --no-pager` 和 `journalctl -u rtcwake-panel -b --no-pager -n 200`。
3. 检查 HTTP 契约。401 先核对 token、Cookie 路径与过期时间，400 核对整数、范围和模式，409 核对 `/dev/rtc0` 与 root 权限。
4. 检查时间和时区。运行 `timedatectl`、`chronyc tracking`、`date +%s`，并核对 `/etc/adjtime` 与固件 UTC/LOCAL 设置。
5. 检查 state 和静态首页。state 字段类型必须符合 `docs/API.md`，health 应为 `application/json`，首页应为 `text/html`。
6. 检查 RTC 设备和权限。确认 `/dev/rtc0` 存在、后端进程是 root、`rtcwake` 路径可执行，并查看 `/proc/driver/rtc`。
7. 用服务日志核对实际 `rtcwake` 参数。重点检查秒数、目标 epoch、`-m no`/`-m off`、退出码和 stderr。
8. 如果 alarm 已写入但无法唤醒，进入固件层排查 RTC Alarm、Wake on RTC、ACPI S5 唤醒、深度睡眠和快速启动设置。
9. 如果目标时间准确但始终不点火，检查主板电池、RTC 走时精度、BMC 电源策略、PSU 待机电和断电策略。
10. 如果偶发成功，记录连续多轮的目标 epoch、实际 boot 时间、固件版本和 BMC 事件，再判断是精度问题还是固件兼容问题。