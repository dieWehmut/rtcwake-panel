# rtcwake-panel 快速上手

这份指南帮助你在 Linux 主机上完成安装、登录并设置第一个 RTC 唤醒计划。

## 60 秒上手

1. 克隆仓库并运行安装脚本：

```bash
git clone https://github.com/dieWehmut/rtcwake-panel.git
cd rtcwake-panel
sudo bash install.sh
```

2. 安装成功后，终端会打印访问地址和 token，例如：

```text
Access URL: http://192.168.1.10:8787
Token: <安装时生成的 token>
```

3. 浏览器打开 `http://<host>:8787`，输入上一步打印的 token 登录。

如果遗失 token，可执行 `sudo cat /etc/rtcwake-panel/config.json` 找回。

## 前置条件

| 项目 | 检查命令 | 要求 |
|---|---|---|
| Linux | `uname -s` | 支持 Debian、Ubuntu 和 Proxmox VE |
| `/dev/rtc0` | `ls -l /dev/rtc0` | 内核已暴露 RTC 0，且应存在 `/sys/class/rtc/rtc0/wakealarm` |
| `rtcwake` | `command -v rtcwake` | 已安装 util-linux，并提供 `/usr/sbin/rtcwake` |
| root 权限 | `id -u` | 输出 `0`；安装、卸载和布防需要 root |
| Python 3.11+ | `python3 -V` | 运行面板后端，安装脚本会检查依赖 |
| 8787 端口 | `sudo ss -lntp \| grep ':8787'` | 无输出表示端口空闲；默认监听 `0.0.0.0:8787` |

可一次完成主要检查：

```bash
uname -s
ls -l /dev/rtc0
command -v rtcwake
id -u
python3 -V
sudo ss -lntp | grep ':8787'
```

缺少 `rtcwake` 时，Debian/Ubuntu/PVE 可安装 `util-linux`。

## 三种模式

| 模式 | 行为 | 面板操作与等价命令 |
|---|---|---|
| `delay` | 从现在起 N 秒后关机，并在到点唤醒 | 输入分钟数并选择「关机并定时唤醒」；等价于 `rtcwake -m off -s <秒数>` |
| `at` | 在指定时刻关机，并在到点唤醒 | 选择「指定时刻」并输入本地日期时间；面板转换为 Unix 时间戳后调用 `rtcwake -m off -t <epoch>` |
| `no` | 只布防 RTC 闹钟，当前系统不关机 | 选定 `delay` 或 `at` 目标后点击「仅设置闹钟」；等价于 `rtcwake -m no -s <秒数>` 或 `rtcwake -m no -t <epoch>` |

操作提示：

- `delay` 的时长以秒传入 API，浏览器通常用分钟输入并自动换算。
- `at` 使用浏览器中的本地时间，提交时转换为 Unix 秒。
- `no` 是仅布防动作，可配合两种时间模式使用，适合首次验证 RTC。

首次使用建议先用 `no` 布防并检查结果，再尝试真正的关机唤醒。

## 常见问题

### 关机后没有自动开机

进入 BIOS/UEFI，启用 `RTC Alarm Power On`、`Wake on RTC` 或
`Resume by Alarm`。软件写入了闹钟，但主板固件也必须允许 RTC 唤醒。

### 时间差了数小时

RTC 通常使用 UTC。用 `sudo hwclock --show --utc` 核对硬件时钟，并用
`timedatectl` 检查系统时区。保持 RTC 为 UTC，可避免切换时区后的唤醒偏移。

### 服务或闹钟设置失败

持续查看服务日志：

```bash
sudo journalctl -u rtcwake-panel -f
```

## 卸载

保留配置和历史记录：

```bash
sudo bash install.sh --uninstall
```

同时删除配置、历史记录和所有安装数据：

```bash
sudo bash install.sh --uninstall --purge
```