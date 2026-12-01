# rtcwake-panel

通过 RTC 闹钟让 Linux/PVE 宿主机定时开机的 Web 面板。

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Debian%20%7C%20Ubuntu%20%7C%20PVE-lightgrey.svg)](https://github.com/dieWehmut/rtcwake-panel)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)
[![Vue](https://img.shields.io/badge/Vue-3-42b883.svg)](https://vuejs.org/)

## 解决什么问题

机器关机后，远程桌面和 SSH 都无法使用。支持 RTC wake 的主板可以在指定时刻自动开机。

这个面板调用 `rtcwake` 设置主板闹钟。例如，`rtcwake -m off -s 300` 会设置 300 秒后的闹钟并关机。到时间后，主板尝试唤醒机器。

## 特性

- 一条命令安装，自动配置 systemd 服务和访问 token。
- Web 面板查看宿主机、RTC 和当前闹钟状态。
- 支持延迟唤醒和指定时刻唤醒。
- 支持仅设置闹钟，不关闭机器。
- 保存唤醒计划历史。
- 支持深色和浅色主题。

## 安装

### 一键安装

在 Debian、Ubuntu 或 PVE 宿主机上执行：

```bash
curl -fsSL https://raw.githubusercontent.com/dieWehmut/rtcwake-panel/main/install.sh | sudo bash
```

### 本地安装

在包含 `install.sh`、`server/`、`web/` 和 `systemd/` 的目录中执行：

```bash
sudo ./install.sh
```

安装脚本完成后会打印访问地址和 token。默认地址类似 `http://192.168.1.10:8787`。

如果遗失 token，可以读取配置文件：

```bash
sudo cat /etc/rtcwake-panel/config.json
```

## 快速上手

1. 在浏览器打开安装脚本打印的地址，输入 token 登录。
2. 点击「5 分钟后唤醒并关机」，再确认关机。它等价于 `rtcwake -m off -s 300`。
3. 观察机器关机。约 5 分钟后检查它是否自动开机。

第一次使用前，建议先按[部署清单](docs/DEPLOY.md)做不关机预演。

## 支持的平台与前置条件

| 项目 | 要求 |
|---|---|
| 系统 | Debian/Ubuntu 系，使用 systemd |
| PVE | PVE 8/9 已验证，安装在宿主机 |
| Python | Python 3.9 或更高版本 |
| RTC | `/dev/rtc0` 和 `/sys/class/rtc/rtc0/wakealarm` 可用 |
| 主板/BIOS | 支持 RTC wake，并已开启 RTC Alarm |
| 权限 | 安装和服务运行需要 root |
| 前端构建 | 从源码构建时需要 Node.js 20 和 npm |

安装脚本会在缺少时安装 `python3`、`util-linux` 和 `curl`；远程安装还会补齐 `tar` 与 `ca-certificates`。生产运行不需要 Node.js，仓库中的 `web/` 是已构建的前端。

检查 RTC 和 `rtcwake`：

```bash
ls -l /dev/rtc0 /sys/class/rtc/rtc0/wakealarm
/usr/sbin/rtcwake --version
```

## 配置

配置文件位于 `/etc/rtcwake-panel/config.json`。安装脚本生成的 token 权限为 `0600`。

```json
{
  "listen_host": "0.0.0.0",
  "listen_port": 8787,
  "token": "替换为随机生成的长 token",
  "history_limit": 200
}
```

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `listen_host` | 字符串 | `0.0.0.0` | HTTP 监听地址。`0.0.0.0` 表示所有网卡。 |
| `listen_port` | 整数 | `8787` | HTTP 监听端口，范围 1–65535。 |
| `token` | 字符串 | 安装时生成 | 登录和 API 鉴权凭据。使用随机长字符串。 |
| `history_limit` | 整数 | `200` | 保留的历史记录上限，最小为 1。 |

历史记录保存在 `/var/lib/rtcwake-panel/history.json`。状态接口最多返回最近 50 条记录。

修改配置后重启服务：

```bash
sudo systemctl restart rtcwake-panel
```

环境变量用于覆盖文件路径，不替代 JSON 中的监听和 token 字段。

| 环境变量 | 默认路径 | 用途 |
|---|---|---|
| `RTCWAKE_PANEL_CONFIG` | `/etc/rtcwake-panel/config.json` | 配置文件路径 |
| `RTCWAKE_PANEL_STATE` | `/var/lib/rtcwake-panel/history.json` | 历史记录路径 |
| `RTCWAKE_PANEL_ROOT` | 后端文件上一级的 `web/` | 前端构建产物目录 |
| `TZ` | 未设置 | Python 进程时区。显式设置可改变面板显示的本地时间，例如 `Asia/Shanghai`。 |

安装后的默认前端目录是 `/opt/rtcwake-panel/web/`。开发运行后端时，默认读取仓库根目录下的 `web/`。

需要设置环境变量时，使用 systemd override。修改后执行 `sudo systemctl daemon-reload`，再重启服务。

## 从源码构建

仓库根目录已包含 `package.json` 和 Vite 配置。构建结果写入 `web/`，该目录应提交到仓库。

```bash
npm install && npm run build
sudo ./install.sh
```

已生成 `package-lock.json` 的检出可用 `npm ci` 替代 `npm install`。

## 服务管理与卸载

```bash
sudo systemctl status rtcwake-panel
sudo journalctl -u rtcwake-panel -n 100 --no-pager
```

保留配置和历史记录的卸载：

```bash
sudo ./install.sh --uninstall
```

同时删除配置和历史记录：

```bash
sudo ./install.sh --uninstall --purge
```

`--purge` 不能单独使用。两种卸载方式都会停止并禁用服务，删除 `/opt/rtcwake-panel/` 和 systemd 单元。

## 文档

- [真机测试记录](docs/REAL-MACHINE-TEST.md)：2026-12-01 在 Proxmox VE 9.1.7 实测 `rtcwake -m off -s 300`，关机 5 分钟后自动唤醒
- [快速上手](docs/QUICKSTART.md)：60 秒装好并跑通第一个计划
- [部署清单](docs/DEPLOY.md)：安装、验证、回滚
- [架构说明](docs/ARCHITECTURE.md)：后端线程模型、鉴权、关机时序
- [RTC 原理](docs/RTC-PRIMER.md)：RTC、BIOS 与 `rtcwake` 的关系
- [HTTP API](docs/API.md)：接口契约与错误码
- [安全模型](docs/SECURITY.md)：令牌、Cookie 与监听面
- [测试说明](docs/TESTING.md)：单元测试与端到端检查
- [发布流程](docs/RELEASING.md)：打标签与产物校验

## 目录结构

```text
rtcwake-panel/
├── .github/workflows/
│   └── release.yml          # 标签发布与前端构建
├── docs/
│   ├── API.md               # HTTP API 契约
│   ├── DEPLOY.md            # 部署、验证和回滚
│   ├── ARCHITECTURE.md      # 架构与代码导览
│   ├── RTC-PRIMER.md        # RTC 与 rtcwake 原理
│   ├── REAL-MACHINE-TEST.md # 真机开关机测试记录
│   ├── EDGE-CASES.md        # 边界场景
│   ├── SECURITY.md          # 安全模型
│   ├── TESTING.md           # 测试说明
│   └── RELEASING.md         # 发布流程
├── scripts/
│   └── e2e_check.py         # 端到端检查
├── server/
│   └── rtcwake_panel.py     # Python 标准库 HTTP 服务
├── src/                     # Vue 3 前端源码
├── systemd/
│   └── rtcwake-panel.service
├── tests/                     # Python 回归测试
├── public/                    # 前端静态资源
├── web/                       # 已构建前端，需提交
├── CONTRIBUTING.md
├── package-lock.json
├── install.sh               # 安装、升级与卸载入口
├── index.html
├── package.json
├── tsconfig.json
├── vite.config.ts
├── LICENSE
└── README.md
```

## 常见问题

### 面板提示 RTC 不可用

确认设备节点和内核接口存在：

```bash
ls -l /dev/rtc0 /sys/class/rtc/rtc0/wakealarm
cat /sys/class/rtc/rtc0/name
```

缺少这些文件时，检查主板是否提供 RTC、内核是否加载 RTC 驱动。虚拟机或容器中的 RTC 状态不代表 PVE 宿主机的状态。

### BIOS 需要设置什么

在 BIOS/UEFI 中开启 `RTC Alarm`、`Resume by RTC Alarm` 或 `Wake on RTC`。名称因主板而异。

部分主板还有 `ErP`、深度睡眠或节能选项。这些选项可能切断 RTC 唤醒电路。调整后做一次真实关机测试。

### `rtcwake` 报 `Device or resource busy`

检查并清除残留闹钟，然后先做不关机测试：

```bash
cat /sys/class/rtc/rtc0/wakealarm
sudo sh -c 'echo 0 > /sys/class/rtc/rtc0/wakealarm'
sudo /usr/sbin/rtcwake -m no -s 300
```

如果仍然失败，检查是否有其他定时任务或进程同时使用 RTC：

```bash
sudo journalctl -u rtcwake-panel -n 100 --no-pager
systemctl list-timers --all
```

### 完全断电后闹钟失效

部分主板在断电、清空 CMOS 或纽扣电池电量不足后会丢失 RTC 闹钟。恢复供电后检查：

```bash
cat /sys/class/rtc/rtc0/wakealarm
```

输出为空或 `0` 表示当前没有闹钟。重新设置计划，并检查主板纽扣电池。

### 面板时间和 RTC 时间不一致

RTC 闹钟接口使用 Unix 时间戳，不直接使用时区名称。面板按 Python 进程时区显示时间，硬件时钟则可能使用 UTC 或本地时间。需要特定显示时区时，为服务设置 `TZ=Asia/Shanghai`。

```bash
timedatectl status
```

需要修改系统时区时执行：

```bash
sudo timedatectl set-timezone Asia/Shanghai
```

修改后重新打开面板，核对目标时刻再提交计划。部署文档提供了闹钟时间戳的换算命令。

## 安全说明

面板以 root 运行，默认监听 `0.0.0.0:8787`。它能够设置 RTC 并关闭宿主机。

仅在可信局域网内使用。用防火墙限制可访问 TCP 8787 的管理网段，保留随机生成的长 token，不要将配置文件提交到仓库。

内置 HTTP 服务没有 TLS。需要跨不可信网络访问时，使用可信的加密通道，并限制来源地址。不要把端口直接暴露到公网。

## License

[MIT License](LICENSE)。Copyright (c) 2026 dieWehmut。
