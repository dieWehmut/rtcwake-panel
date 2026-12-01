# 快速上手

从零到跑通第一个定时开机计划，大约 60 秒。

## 1. 前置检查

| 要求 | 验证命令 | 说明 |
|---|---|---|
| Linux 主机 | `uname -s` | Debian / Ubuntu / Proxmox VE 均可 |
| root 权限 | `id -u` | 输出 `0` 才行 |
| RTC 设备 | `ls /dev/rtc0` | 没有设备说明主板未暴露 RTC |
| wakealarm 接口 | `ls /sys/class/rtc/rtc0/wakealarm` | 内核 RTC 驱动提供 |
| `rtcwake` | `command -v rtcwake` | 来自 util-linux |
| Python 3.11+ | `python3 -V` | 全标准库实现，无需 pip |
| 端口 8787 | `ss -lntp \| grep 8787` | 无输出表示空闲 |

缺 `rtcwake` 时执行 `apt install util-linux`。

## 2. 安装

```bash
git clone https://github.com/dieWehmut/rtcwake-panel.git
cd rtcwake-panel
sudo bash install.sh
```

安装脚本会完成这些事：

1. 校验 root 与依赖，缺失时自动安装
2. 把程序装到 `/opt/rtcwake-panel`
3. 首次安装时生成随机访问令牌，写入 `/etc/rtcwake-panel/config.json`（权限 `0600`）
4. 安装并启用 `rtcwake-panel.service`
5. 等待健康检查通过

结束时终端会打印访问地址和令牌，例如：

```text
Access URL: http://192.168.10.2:8787
Token: <一次性显示的随机令牌>
```

令牌只显示这一次。请立刻保存，丢了可以执行
`sudo python3 -c "import json;print(json.load(open('/etc/rtcwake-panel/config.json'))['token'])"` 找回。

## 3. 打开面板

浏览器访问 `http://<主机IP>:8787`，输入令牌登录。

登录成功后看到三块内容：

- **运行状态**：主机名、内核、PVE 版本、运行时长、RTC 是否可用
- **RTC 闹钟**：当前闹钟时间、剩余秒数、`/dev/rtc0` 设备状态
- **新建计划**：延迟唤醒、指定时刻唤醒、快捷按钮

会话使用 HttpOnly + SameSite=Strict 的 HMAC 签名 Cookie，默认有效期 12 小时。

## 4. 三种模式

| 模式 | 参数 | 行为 |
|---|---|---|
| `delay` | `seconds` | 从现在起 N 秒后唤醒。选择"关机"会执行 `rtcwake -m off -s N` |
| `at` | `at`（Unix 时间戳） | 在指定时刻唤醒，等价于 `rtcwake -m off -t <epoch>` |
| `no` | 同上 | 只写 RTC 闹钟**不关机**，适合第一次验证 |

第一次接触一台新机器，建议先用 `no` 模式：

```bash
# 布防 5 分钟但不关机
curl -b cookie.txt -X POST http://127.0.0.1:8787/api/schedule \
  -H 'Content-Type: application/json' \
  -d '{"mode":"delay","seconds":300,"action":"no"}'

# 确认内核真的收到了闹钟
cat /sys/class/rtc/rtc0/wakealarm

# 取消
curl -b cookie.txt -X POST http://127.0.0.1:8787/api/cancel \
  -H 'Content-Type: application/json' -d '{}'
```

确认无误后，再点面板上的「5 分钟后唤醒并关机」。

## 5. 常见问题

**关机后没有自动开机**

进 BIOS/UEFI 找 `RTC Alarm Power On`、`Wake on RTC` 或 `Resume by Alarm` 并启用。
软件层能写闹钟，固件层不认就醒不过来。

**时间差了 8 小时**

RTC 时钟按 UTC 保存，系统按本地时区显示。用 `hwclock --show --utc` 核对。

**服务起不来**

```bash
systemctl status rtcwake-panel --no-pager
journalctl -u rtcwake-panel -n 50 --no-pager
```

**端口冲突**

编辑 `/etc/rtcwake-panel/config.json` 的监听地址，然后 `sudo systemctl restart rtcwake-panel`。

## 6. 卸载

```bash
# 保留配置与历史
sudo bash install.sh --uninstall

# 连配置和历史一起删除
sudo bash install.sh --uninstall --purge
```

## 7. 安全提醒

面板默认监听 `0.0.0.0:8787`，且以 root 运行以便调用 `rtcwake`。
暴露到公网前请放到带 TLS 的反向代理后面（Caddy / Nginx），并在防火墙层限制来源 IP。