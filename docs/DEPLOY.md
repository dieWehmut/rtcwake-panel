# PVE 部署、验证与回滚

本文面向 PVE 宿主机。命令也在使用 systemd 的 Debian/Ubuntu 上适用。

## 前置检查

在 PVE 宿主机执行，不要在虚拟机或容器里检查 RTC。

```bash
id -u
systemctl --version | head -n 1
python3 --version
ls -l /dev/rtc0 /sys/class/rtc/rtc0/wakealarm
cat /sys/class/rtc/rtc0/name
/usr/sbin/rtcwake --version
timedatectl status
```

`id -u` 应为 `0`。RTC 文件应存在，`rtcwake --version` 应正常返回。

## BIOS/UEFI 设置

1. 关闭宿主机，进入 BIOS/UEFI 设置。
2. 开启 `RTC Alarm`、`Resume by RTC Alarm` 或 `Wake on RTC`。选项名称取决于主板。
3. 检查 `ErP`、深度睡眠或节能选项是否禁用 RTC 唤醒。按主板手册调整。
4. 保存设置，启动 PVE。
5. 先完成下文的不关机预演，再做真实关机测试。

主板不实现 RTC wake 时，Linux 可以显示 RTC 设备，却不能在关机后唤醒。最终要以真实关机测试为准。

## 安装

在包含 `install.sh`、`server/`、`web/` 和 `systemd/` 的目录执行：

```bash
sudo ./install.sh
```

也可以在宿主机使用一键安装：

```bash
curl -fsSL https://raw.githubusercontent.com/dieWehmut/rtcwake-panel/main/install.sh | sudo bash
```

保存安装脚本最后打印的访问地址和 token。服务默认监听 `0.0.0.0:8787`。

检查服务和 HTTP 健康状态：

```bash
systemctl is-enabled rtcwake-panel
systemctl is-active rtcwake-panel
curl -fsS http://127.0.0.1:8787/api/health
```

健康响应应包含 `"ok":true`、`"rtc":true` 和 `"root":true`。

### 安装验证清单

- [ ] `systemctl is-enabled rtcwake-panel` 输出 `enabled`。
- [ ] `systemctl is-active rtcwake-panel` 输出 `active`。
- [ ] `/api/health` 返回 `"ok":true`、`"rtc":true`、`"root":true`。
- [ ] `sudo stat -c '%a %U:%G %n' /etc/rtcwake-panel/config.json` 输出 `600 root:root`。
- [ ] 浏览器可以用安装脚本打印的 token 登录。
- [ ] 面板显示 RTC 设备 `/dev/rtc0`，且允许创建计划。
- [ ] 面板的「当前唤醒计划」能显示已写入的闹钟时间。

## 不关机预演

`rtcwake -m no -s 300` 设置 300 秒后的闹钟，并让系统继续运行。`-m no` 不执行关机，也不会让正在运行的系统在 5 分钟后自动重启。

### 1. 清除旧闹钟

已有闹钟时，`rtcwake` 可能报 `Device or resource busy`。确认旧闹钟不再需要后清除：

```bash
sudo sh -c 'echo 0 > /sys/class/rtc/rtc0/wakealarm'
cat /sys/class/rtc/rtc0/wakealarm
```

空输出或 `0` 表示没有生效的闹钟。有非零时间戳时不要直接清除，先确认该计划不再需要。

### 2. 设置测试闹钟

```bash
existing="$(cat /sys/class/rtc/rtc0/wakealarm)"
if [[ -n "$existing" && "$existing" != "0" ]]; then
  printf '已有闹钟: %s，取消后再测试\n' "$existing" >&2
  exit 1
fi
before="$(date +%s)"
sudo /usr/sbin/rtcwake -m no -s 300
alarm="$(cat /sys/class/rtc/rtc0/wakealarm)"
printf '命令前 Unix 时间: %s\n闹钟 Unix 时间:   %s\n差值:              %s 秒\n' "$before" "$alarm" "$((alarm - before))"
date -d "@$alarm" '+%F %T %Z'
```

`wakealarm` 应是一个大于当前时间的 Unix 秒数，差值通常接近 300。`date` 输出的是按系统时区换算的目标时刻。

再次读取以确认它有值：

```bash
test -n "$(cat /sys/class/rtc/rtc0/wakealarm)" && cat /sys/class/rtc/rtc0/wakealarm
```

面板登录后的「当前唤醒计划」也应显示这个目标时刻。

### 3. 清理预演闹钟

不关机预演完成后清除闹钟：

```bash
sudo sh -c 'echo 0 > /sys/class/rtc/rtc0/wakealarm'
```

也可以测试面板的「仅设置闹钟」和「取消唤醒」操作，再读取同一个 `wakealarm` 文件核对结果。

## 真实唤醒测试

先确认已保存虚拟机、容器和宿主机上的工作。关机前记下宿主机名、IP 和计划唤醒时刻。

在面板点击「5 分钟后唤醒并关机」，再确认。面板执行：

```bash
/usr/sbin/rtcwake -m off -s 300
```

页面会在提交后收到响应，随后机器关机。SSH、面板和 PVE Web 界面都会断开。

- [ ] 机器正常关机，没有停在关机流程中。
- [ ] 约 5 分钟后自动开机。
- [ ] `systemctl is-active rtcwake-panel` 返回 `active`。
- [ ] 登录面板，历史记录中有本次计划。
- [ ] `/sys/class/rtc/rtc0/wakealarm` 已清空或归零。

## 定时关机与唤醒语义

### 面板

面板的「关机并定时唤醒」调用 `rtcwake -m off`。延迟模式使用 `-s N`，指定时刻模式使用 `-t <Unix秒>`。指定时刻模式填写的是希望开机的本地时间；点击确认后机器立即关机，目标时刻不是关机时刻。

- `rtcwake -m off -s N`：设置从现在起 N 秒后的闹钟，然后关闭机器。到时间后，由主板 RTC 尝试唤醒。
- `rtcwake -m off -t <Unix秒>`：设置绝对时间闹钟，然后关闭机器。
- `rtcwake -m no -s N`：只设置闹钟，不关机。正在运行的系统不会因此定时重启。

`off` 是 `rtcwake` 的关机动作，不是取消闹钟。已经设置闹钟后需要取消时，使用面板「取消唤醒」，或执行：

```bash
sudo sh -c 'echo 0 > /sys/class/rtc/rtc0/wakealarm'
```

### systemd timer

只有希望在同一周期内「自动关机并定时唤醒」时，才把 `rtcwake -m off` 放入服务。下面示例每天 23:30 设置 8 小时后的闹钟并关机。

```ini
# /etc/systemd/system/rtcwake-cycle.service
[Unit]
Description=Power off and schedule RTC wake

[Service]
Type=oneshot
ExecStart=/usr/sbin/rtcwake -m off -s 28800
```

```ini
# /etc/systemd/system/rtcwake-cycle.timer
[Unit]
Description=Daily power-off and RTC wake cycle

[Timer]
OnCalendar=*-*-* 23:30:00
Persistent=true

[Install]
WantedBy=timers.target
```

启用并检查：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now rtcwake-cycle.timer
systemctl list-timers rtcwake-cycle.timer
systemctl cat rtcwake-cycle.service rtcwake-cycle.timer
```

`Persistent=true` 会在错过触发时间后补执行。开机补执行这个单元会立即关机。不需要补执行时删除这一行。

使用面板创建的闹钟不会自动创建 systemd timer。面板适合手动计划，timer 适合固定的重复计划。避免让两者同时写 RTC。

停止固定周期并清除已写入的闹钟：

```bash
sudo systemctl disable --now rtcwake-cycle.timer
sudo sh -c 'echo 0 > /sys/class/rtc/rtc0/wakealarm'
```

## 时区检查

`wakealarm` 存储 Unix 秒数，不存储时区。面板用 Python 进程时区展示本地时间；未设置 `TZ` 时使用宿主机默认时区。

```bash
timedatectl status
date '+%F %T %Z %z'
date -d "@$(cat /sys/class/rtc/rtc0/wakealarm)" '+%F %T %Z %z'
```

没有闹钟时最后一条命令会把 `0` 当作 1970 年的时间戳。先确认 `wakealarm` 非空且不为 `0`。

## 防火墙

默认端口是 TCP 8787。限制为管理网段访问。PVE 使用自身防火墙时，在对应 host 的防火墙中添加入站规则。

如果只想在宿主机本机访问，把 `/etc/rtcwake-panel/config.json` 中的 `listen_host` 改为 `127.0.0.1`，然后重启服务。这样无法从其他管理机直接打开面板。

## 故障排查

### 面板打不开

现象：浏览器无法访问 `http://<宿主机IP>:8787`。

检查命令：

```bash
systemctl status rtcwake-panel --no-pager
sudo journalctl -u rtcwake-panel -n 100 --no-pager
ss -lntp | grep ':8787'
curl -v http://127.0.0.1:8787/api/health
```

处置：本机健康检查失败时，先修复服务启动错误。监听正常但远程失败时，检查 `listen_host`、宿主机 IP、路由和防火墙。修改配置后执行 `sudo systemctl restart rtcwake-panel`。

### 登录失败

现象：token 无效，或页面提示需要鉴权。

检查命令：

```bash
sudo cat /etc/rtcwake-panel/config.json
curl -fsS http://127.0.0.1:8787/api/health
```

处置：复制配置文件中的完整 token，去掉首尾空格。健康检查成功但 token 无效时，确认连接到的是正确的宿主机。

### 面板提示 RTC 不可用

现象：状态接口的 `rtc` 为 `false`，或创建计划返回 `RTC_UNAVAILABLE`。

检查命令：

```bash
ls -l /dev/rtc0 /sys/class/rtc/rtc0/wakealarm
cat /sys/class/rtc/rtc0/name
id -u
ls -l /usr/sbin/rtcwake
```

处置：先确认是在宿主机执行。缺少设备节点时检查主板和内核 RTC 驱动。缺少 `rtcwake` 时重新运行安装脚本，或安装 Debian/Ubuntu 的 `util-linux` 包。

### `rtcwake` 报 `Device or resource busy`

现象：设置预演或正式计划时返回该错误。

检查命令：

```bash
cat /sys/class/rtc/rtc0/wakealarm
systemctl list-timers --all
sudo journalctl -u rtcwake-panel -n 100 --no-pager
```

处置：记录已有闹钟的目标时刻。确认可取消后，执行 `sudo sh -c 'echo 0 > /sys/class/rtc/rtc0/wakealarm'`，再运行 `sudo /usr/sbin/rtcwake -m no -s 300`。检查是否有其他脚本或 timer 重复写闹钟。

### 设置了闹钟但机器没有开机

现象：机器已经关机，超过目标时刻仍未唤醒。

检查命令：

```bash
sudo journalctl -u rtcwake-panel --since '1 hour ago' --no-pager
cat /sys/class/rtc/rtc0/wakealarm
```

处置：先检查提交计划时的历史记录与目标时刻。再检查 BIOS 的 RTC Alarm 设置，按主板说明调整 ErP 或深度睡眠选项。对另一台宿主机复测可区分系统配置和主板能力问题。

### 断电后闹钟丢失

现象：宿主机拔电或完全断电后不再按计划唤醒。

检查命令：

```bash
cat /sys/class/rtc/rtc0/wakealarm
timedatectl status
```

处置：恢复供电后检查闹钟是否还存在。重新设置计划，并检查主板纽扣电池和 RTC 时间。部分主板断电后会清除闹钟。

### 闹钟时间与预期不同

现象：目标时刻出现时区偏差。

检查命令：

```bash
timedatectl status
alarm="$(cat /sys/class/rtc/rtc0/wakealarm)"
date -d "@$alarm" '+%F %T %Z %z'
```

处置：以面板的本地时间和 Unix 时间戳共同核对计划。需要调整系统时区时执行 `sudo timedatectl set-timezone Asia/Shanghai`，再重新创建计划。

### 历史记录没有保留

现象：重启或升级后历史记录为空。

检查命令：

```bash
ls -l /var/lib/rtcwake-panel/history.json
sudo journalctl -u rtcwake-panel -n 100 --no-pager
```

处置：检查 `RTCWAKE_PANEL_STATE` 是否指向其他路径，确认 systemd 服务能写入 `/var/lib/rtcwake-panel/`。升级前备份历史文件。`--uninstall --purge` 会删除历史记录。

## 升级

### 保留配置备份

```bash
sudo install -d -m 0700 /root/rtcwake-panel-backup
sudo cp -a /etc/rtcwake-panel/config.json /root/rtcwake-panel-backup/config.json
sudo cp -a /var/lib/rtcwake-panel/history.json /root/rtcwake-panel-backup/history.json
sudo systemctl cat rtcwake-panel | sudo tee /root/rtcwake-panel-backup/service.txt >/dev/null
```

记录当前来源和版本。升级来自 Release 压缩包时，保存旧压缩包；来自源码检出时，记录当前提交或标签。

### 执行升级

在新版本的完整发布目录中运行：

```bash
sudo ./install.sh
```

安装脚本会保留现有 token 和其他配置字段，替换 `/opt/rtcwake-panel/` 下的程序与前端，重启服务并检查健康状态。

升级后验证：

```bash
systemctl is-active rtcwake-panel
curl -fsS http://127.0.0.1:8787/api/health
sudo journalctl -u rtcwake-panel -n 50 --no-pager
```

登录面板，确认历史记录仍在。按上文的不关机预演重新验证 RTC。

## 回滚

先停止固定周期 timer，避免回滚期间触发关机。没有使用该 timer 时跳过对应命令。

```bash
sudo systemctl disable --now rtcwake-cycle.timer 2>/dev/null || true
sudo sh -c 'echo 0 > /sys/class/rtc/rtc0/wakealarm'
```

在旧版本的完整发布目录中重新安装：

```bash
sudo ./install.sh
```

如果配置文件需要恢复，先停止服务，再恢复备份：

```bash
sudo systemctl stop rtcwake-panel
sudo cp -a /root/rtcwake-panel-backup/config.json /etc/rtcwake-panel/config.json
sudo chmod 0600 /etc/rtcwake-panel/config.json
sudo systemctl start rtcwake-panel
```

恢复历史记录会替换升级后产生的新记录。只有需要回到旧历史时执行：

```bash
sudo systemctl stop rtcwake-panel
sudo cp -a /root/rtcwake-panel-backup/history.json /var/lib/rtcwake-panel/history.json
sudo chown root:root /var/lib/rtcwake-panel/history.json
sudo chmod 0600 /var/lib/rtcwake-panel/history.json
sudo systemctl start rtcwake-panel
```

回滚后再次检查健康状态和面板登录。先运行 `sudo /usr/sbin/rtcwake -m no -s 300`，确认 `wakealarm` 有值，再清除预演闹钟。

## 卸载

保留配置和历史：

```bash
sudo ./install.sh --uninstall
```

删除程序、配置和历史：

```bash
sudo ./install.sh --uninstall --purge
```

卸载程序不会替代 RTC 闹钟清理。卸载前在面板取消唤醒，或手动写入 `0`：

```bash
sudo sh -c 'echo 0 > /sys/class/rtc/rtc0/wakealarm'
```
