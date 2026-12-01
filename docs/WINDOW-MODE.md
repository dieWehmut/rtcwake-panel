# 定点关机 + 定点开机

“定点关机 + 定点开机”会先在主板上布防 RTC 唤醒闹钟，再到指定时刻关机。本文以“今天 23:30 关机，明天 11:00 开机”为例。

## 为什么不能只跑一条 `rtcwake`

`rtcwake -m off -s N` 会立即进入软关机，并从命令执行时开始计算 N 秒后唤醒：

```bash
sudo rtcwake -m off -s 41400
```

上面的命令会马上关机，在 41400 秒后开机。把 N 改成“从现在到明天 11:00”的秒数，只会得到“现在关机、明天 11:00 开机”，无法让机器先运行到今天 23:30。

目标时间线是“现在继续运行 -> 今天 23:30 关机 -> RTC 睡眠 41400 秒 -> 明天 11:00 开机”。单条 `rtcwake -m off -s N` 只能覆盖后半段，所以项目把“布防唤醒”和“安排关机”拆成两步。

## 项目的两步实现

实现位于 `server/rtcwake_panel.py` 的 `schedule_window()` 和 `_start_scheduled_shutdown()`。

### 第一步，布防 RTC 唤醒

```bash
rtcwake -m no -t <wake_epoch>
```

`-m no` 只把目标开机时刻写入 RTC，不立即睡眠或关机。`<wake_epoch>` 是开机时刻的 Unix 时间戳。

### 第二步，安排关机时刻

```bash
systemd-run --on-active=<delta> --unit=rtcwake-panel-off shutdown -h now
```

项目中的调用还带有 `--quiet`、`--collect` 和描述参数，并先计算：

```python
delay = max(1, off_at - int(time.time()))
```

`systemd-run` 创建瞬态计时器 `rtcwake-panel-off.timer` 和 `rtcwake-panel-off.service`。到 `off_at` 时，服务执行 `shutdown -h now`。关机后 RTC 闹钟仍然有效，BIOS/UEFI 会在 `wake_at` 到达时上电。

## 在 WebUI 中操作

1. 打开并登录 rtcwake-panel WebUI。
2. 进入“新建计划”。
3. 选择“定点关机 + 定点开机”。
4. 在“关机时刻”填写 `2026-12-01 23:30`。
5. 在“开机时刻”填写 `2026-12-02 11:00`。
6. 点击“安排关机与开机”并确认。

提交后机器保持运行到 23:30，页面可以继续使用。关机时浏览器连接会中断，次日 11:00 应由 RTC 唤醒。

接口要求关机时间至少在当前时间 60 秒之后，开机时间至少比关机时间晚 60 秒，两个时刻都必须在提交后的 31 天内。

## 使用 curl 调用 API

API 需要登录。以下示例假设面板地址为 `http://127.0.0.1:8787`，并使用临时 Cookie 文件保存会话：

```bash
PANEL_URL='http://127.0.0.1:8787'
TOKEN='替换为面板登录令牌'
COOKIE_JAR="$(mktemp)"

curl -fsS -c "$COOKIE_JAR" \
  -H 'Content-Type: application/json' \
  --data "{\"token\":\"${TOKEN}\"}" \
  "$PANEL_URL/api/login"
```

换算关机与开机时刻的 Unix 时间戳：

```bash
OFF_AT="$(date -d '2026-12-01 23:30' +%s)"
WAKE_AT="$(date -d '2026-12-02 11:00' +%s)"
```

`date -d` 按命令执行机器的当前时区解释日期。确认时间后创建计划：

```bash
curl -fsS -b "$COOKIE_JAR" \
  -X POST \
  -H 'Content-Type: application/json' \
  --data "{\"mode\":\"window\",\"off_at\":${OFF_AT},\"wake_at\":${WAKE_AT}}" \
  "$PANEL_URL/api/schedule"
```

成功时返回 HTTP 202 和计划编号。请求体必须恰好包含 `mode`、`off_at`、`wake_at`，两个时间字段都是整数时间戳。

## 查看待执行任务

```bash
systemctl list-timers rtcwake-panel-off.timer
systemctl status rtcwake-panel-off.timer
```

`list-timers` 的 `NEXT` 应接近 23:30，`ACTIVATES` 应指向 `rtcwake-panel-off.service`。`status` 用于确认计时器处于活动状态并查看下次触发信息。

## 取消计划

在计划触发前，可从 WebUI 点击“清除唤醒计划”，同时撤销关机计时器和 RTC 唤醒闹钟。

也可以调用 API 取消：

```bash
curl -fsS -b "$COOKIE_JAR" -X POST "$PANEL_URL/api/cancel"
```

需要手工取消时，先停止关机计时器，再清除 RTC 闹钟：

```bash
sudo systemctl stop rtcwake-panel-off.timer
sudo /usr/sbin/rtcwake -m disable
```

请在 23:30 前完成取消。关机流程一旦开始，停止计时器已无法阻止本次关机。

## 注意事项

- BIOS/UEFI 必须开启 RTC 唤醒，选项可能叫 `RTC Alarm Power On`、`Wake on RTC` 或 `Power On by RTC`。
- 机器断电期间 RTC 必须继续供电，请检查主板 RTC 电池和电源开关是否满足要求。
- 浏览器、服务器、内核和 RTC 的时区应保持一致。WebUI 按浏览器时区换算 `datetime-local` 输入时间。
- 排定计划后避免大幅改时。NTP 校时或手工调整系统时间可能改变实际触发时刻，使 RTC 闹钟与预期不一致。
- 修改时间设置后，重新检查 `systemctl list-timers rtcwake-panel-off.timer`、`systemctl status rtcwake-panel-off.timer` 和 RTC 闹钟，再进行真实关机唤醒测试。