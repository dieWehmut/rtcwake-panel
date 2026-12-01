# RTC 唤醒入门

本文写给第一次接触“定时开机”的 PVE/Linux 用户：先解释 RTC 和 `rtcwake` 在做什么，再给出可安全执行的验证步骤。它不重复安装面板的步骤；安装完成后想确认系统是否支持 RTC 唤醒，可以从这里开始。

## 1. RTC 是什么

RTC（Real-Time Clock，实时时钟）是主板上一个很小的、通常由纽扣电池供电的计时电路。它保存年月日、时分秒，主机断电后仍继续走时。常见 PC 平台上的驱动名是 `rtc_cmos`，设备节点通常是 `/dev/rtc0`。

RTC 和 Linux 的“系统时钟”不是同一个东西：

| | RTC（硬件时钟） | 系统时钟（软件时钟） |
|---|---|---|
| 位置 | 主板芯片/南桥/EC，带电池 | Linux 内核维护的内存时间 |
| 断电后 | 继续走时 | 消失，下次启动重新设置 |
| 谁更新 | `hwclock`、内核回写、固件 | NTP/chrony、手动改时间、启动时从 RTC 初始化 |
| 主要用途 | 保存墙上时间、产生 RTC alarm | 进程计时、日志时间、文件时间 |
| 典型精度 | 受晶振、温度和电池影响，可能每天漂移数秒 | 被 NTP 持续校正，通常更准 |

Linux 启动时可能从 RTC 读取一次时间作为系统时间（取决于内核配置和 `hctosys`），之后系统时间由内核维护，并由时间同步服务校正。不要把 `date` 显示的系统和 RTC 当成同一个可互换的对象。

RTC 的闹钟通路可以简化成：

```text
市电关闭，但主板仍有待机电/纽扣电池
              │
              ▼
      [ RTC 芯片持续走时 ]
              │  当前时间 == alarm 时间
              ▼
      [ 比较器产生 ALARM 事件 ]
              │
              ▼
      [ PCH / EC / ACPI 固件 ]
              │  固件允许从 S5 唤醒
              ▼
      [ 上电 → POST → Linux 启动 ]
```

图中任何一段被断开，闹钟都可能“写成功但不开机”。因此软件测试只能证明前半段，真实唤醒还必须验证主板固件和电源状态。

## 2. Linux 下的两个 sysfs 文件

Linux 把 RTC 信息暴露在 `/sys/class/rtc/rtc0/` 下。最常看的文件有：

| 文件 | 读写 | 含义 |
|---|---|---|
| `name` | 只读 | RTC 驱动和设备名，例如 `rtc_cmos rtc_cmos` |
| `date`、`time` | 只读 | RTC 当前的日期和时间 |
| `since_epoch` | 只读 | RTC 当前时间换算成 Unix 秒 |
| `wakealarm` | 通常 root 可读写 | 当前生效的唤醒闹钟；空文件表示没有生效闹钟 |
| `range` | 只读 | 驱动声明的 RTC 可表示时间范围（不是所有驱动都提供） |
| `device/power/wakeup` | 只读/可写 | 该 RTC 是否允许作为系统唤醒源，常见值为 `enabled` 或 `disabled` |

### `wakealarm`

`wakealarm` 接受“从 Unix epoch 起的秒数”作为默认格式。内核 ABI 还定义了两种简写：

```bash
# 绝对时间：写入一个未来的 Unix 秒
echo 1764600300 | sudo tee /sys/class/rtc/rtc0/wakealarm

# 相对时间：从现在起 120 秒
echo +120 | sudo tee /sys/class/rtc/rtc0/wakealarm

# 在当前闹钟基础上再推后 60 秒
echo +=60 | sudo tee /sys/class/rtc/rtc0/wakealarm

# 关闭闹钟
echo 0 | sudo tee /sys/class/rtc/rtc0/wakealarm
```

读取时通常得到一个绝对 epoch；没有生效闹钟时文件为空。它是**一次性**闹钟：触发后驱动会关闭它，若需要每天唤醒就必须每天重新设置。不要直接写 sysfs 来设置面板的正式计划，优先使用 `rtcwake`，因为它会处理 UTC/LOCAL、RTC 与系统时间的差值以及错误码。

### `since_epoch` 为什么是 UTC

Unix epoch 的起点是 `1970-01-01T00:00:00Z`，这里的 `Z` 就是 UTC。`since_epoch` 是“从该时刻起经过的秒数”，本质是一个绝对时间轴上的数字，不携带时区。Linux RTC 子系统把 RTC 的日历字段（年、月、日、时、分、秒）按 UTC 语义转换成这个数字，因此它可以直接和 `date +%s` 比较。

例如北京时间 `2026-12-01 12:00:00`（UTC+8）对应同一个 epoch，无论显示成北京时间还是 UTC 时间，秒数都不变。时区只影响“人类怎么显示这个秒数”，不影响 epoch 数值。

这里有一个实际例外：如果主板 RTC 被设置成本地时间（例如为了和 Windows 双启动兼容），`since_epoch` 的数字就会和真正的 UTC 相差一个时区偏移。`rtcwake` 默认会读取 `/etc/adjtime` 判断硬件时钟是 UTC 还是 LOCAL，也可以用 `-u`/`-l` 覆盖。Linux-only 的 PVE 通常应保持 RTC 为 UTC，不要为了显示方便把硬件时钟改成东八区。

可以这样比较：

```bash
rtc_now=$(cat /sys/class/rtc/rtc0/since_epoch)
sys_now=$(date +%s)
printf 'rtc=%s system=%s delta=%s seconds\n' "$rtc_now" "$sys_now" "$((rtc_now - sys_now))"
```

正常情况下差值应在几秒到几十秒内；如果稳定差 28800 秒（8 小时）或 3600 秒，优先怀疑 RTC 的 UTC/LOCAL 设置，而不是网络问题。

## 3. `rtcwake` 的三种常用模式

`rtcwake` 把“设置闹钟”和“进入睡眠/关机”拆成两个维度。新手最容易混淆的是下面三个 `-m` 值：

| 模式 | 是否写入新闹钟 | 是否改变电源 | 典型用途 |
|---|---|---|---|
| `-m off` | 是 | 是，关机到 ACPI S5 | 定时关机并定时开机，面板的正常计划 |
| `-m no` | 是 | 否，机器继续运行 | 只布防，或先验证 RTC 接口 |
| `-m disable` | 否，清除已有闹钟 | 否 | 取消已经设置的唤醒时间 |

### `-m off`

```bash
sudo /usr/sbin/rtcwake -m off -s 300
```

它的语义是“设置 300 秒后的 RTC alarm，然后关机”。util-linux 的实现会先设置 alarm，确认设置动作返回后再调用系统的关机路径（通常是 `shutdown -h -P now`，不同版本/系统可能是 `poweroff`）。顺序不能反过来：如果先把机器关掉，就没有进程能再把闹钟写进 RTC，主板也就不知道该在什么时候上电。

`-m off` 和普通 `poweroff` 的区别就在这里：普通关机只切断电源，不会写 RTC alarm；`-m off` 同时完成布防和关机。

### `-m no`

```bash
sudo /usr/sbin/rtcwake -m no -s 120
```

它只设置闹钟，不 suspend、不关机。命令返回后机器仍可用，适合检查 `/sys/class/rtc/rtc0/wakealarm` 是否可写、读数是否正确，以及驱动是否接受这个时间。验证完应清除闹钟：

```bash
sudo /usr/sbin/rtcwake -m disable
```

`-m no` 留下的 alarm 会在机器以后被其他方式关机时仍然存在（如果主板保持待机电），所以测试后不要忘记清理。

### `-m disable`

```bash
sudo /usr/sbin/rtcwake -m disable
```

它不设置新时间，只关闭之前写入的 RTC alarm。这是最直接的“取消闹钟”命令。面板的取消接口使用 `rtcwake -m no -t <当前时间>` 的路径；两者都应以“读回 `wakealarm` 为空”为最终判据，而不是只看命令退出码。

### 其他相关模式

`-m on` 会留在前台读取 RTC 事件，主要用于调试；`-m mem`、`-m disk`、`-m standby` 分别进入 S3、S4、S1 等睡眠状态，不是本面板的关机场景。面板只暴露 `off` 和 `no`，避免误把“睡眠”当成“关机”。

## 4. `-s` 和 `-t` 的区别

`-m` 决定“设置闹钟后做什么”，`-s`/`-t` 决定“闹钟定在什么时候”。二者不能混用：

| 选项 | 形式 | 计算方式 | 适合 |
|---|---|---|---|
| `-s N` | 相对秒数 | 从现在起 N 秒 | “5 分钟后”“30 分钟后” |
| `-t EPOCH` | 绝对 Unix 秒 | 指定某个 epoch 时刻 | “今晚 23:30”“某个确定日期” |

```bash
# 相对：120 秒后
sudo /usr/sbin/rtcwake -m no -s 120

# 绝对：先计算目标 epoch，再交给 rtcwake
target=$(( $(date +%s) + 300 ))
sudo /usr/sbin/rtcwake -m no -t "$target"

# 查看 epoch 对应的本地时间
date --date="@$target" --iso-8601=seconds
```

`-s` 不涉及时区换算，适合短时间测试；`-t` 要求目标 epoch 已经正确计算，适合跨小时或指定日期。`-t` 的 epoch 仍是 UTC 时间轴上的秒数，显示成本地时间只是 `date` 的工作。

注意：`-t` 必须指向未来。若目标时间已经过去，`rtcwake` 会报错；`-s` 也不能用负数。面板在 API 层会把秒数限制在 60 到 2,592,000 秒（30 天），但这只是应用层限制，不保证主板能保存 30 天后的闹钟。

## 5. 为什么 BIOS/UEFI 里要开启 RTC Alarm

Linux 能把 alarm 写进 RTC 芯片，但“芯片发出事件后，主板是否真的给整机上电”由固件和电源管理决定。很多主板默认关闭 S5（软关机）状态下的 RTC 唤醒，即使 `rtcwake -m no` 能成功写值，真正关机后也不会开机。

在 BIOS/UEFI 中查找这些名称（不同厂商叫法不同）：

- `RTC Alarm`、`Resume by RTC Alarm`
- `Wake on RTC`、`RTC Wake`
- `Power On by RTC`、`Wake Up Event by RTC`
- `Automatic Power On` 中的 RTC 子项

同时检查会切断待机电的选项，例如 `ErP`、`EuP`、`Deep Sleep`、`Power Off Energy Saving`。它们省电，但可能让 RTC 的唤醒电路失去供电。若主板支持，还要确认 `Wake on LAN`/`PCIe Wake` 没有被误关，但这些不是 RTC 唤醒的必要条件。

有些主板把“定时开机”做成固件自己的功能，不依赖 Linux；那是另一条路径，不能用来证明 Linux 的 `rtcwake` 可用。

## 6. 常见陷阱

### 断电后闹钟丢失

RTC 的走时通常由纽扣电池维持，但 alarm 寄存器未必由电池维持，或者主板在完全断电/关闭待机电后会清空它。拔掉电源、关闭插排、启用 ErP 或雷击跳闸后，之前设置的闹钟可能消失。若机器必须保证定时上电，应使用 UPS，并避免在计划执行前切断市电；重新上电后要重新设置计划并读回 `wakealarm`。

### 电池没电导致 RTC 重置

纽扣电池电压不足时，RTC 可能停走或回到默认日期（常见是 2000 年或 1970 年）。症状包括开机时间明显错误、`since_epoch` 与系统时间相差多年、BIOS 报 CMOS checksum error。更换电池后要重新设置正确时间，再重新布防；仅重启 NTP 不能修复已经停走的硬件时钟。

### 主板只支持有限的唤醒范围

PC 兼容 RTC 常见限制是只能保存未来 24 小时内的 alarm；有些服务器/芯片组支持更远，有些只支持特定日期格式。内核文档也提醒不同 RTC 的 alarm 能力不同。面板允许 30 天是产品层限制，不代表硬件支持。计划时间较长时，先用 `cat /sys/class/rtc/rtc0/range` 查看范围，并做一次真实关机测试。

### `hwclock` 与系统时间不同步

`date` 是系统时钟，`hwclock --show` 是硬件时钟，两者可能相差几秒到几小时。常见原因：

- `/etc/adjtime` 的第三行是 `LOCAL`，但系统按 UTC 理解，导致固定时区偏移；
- RTC 晶振漂移，系统又被 NTP 校正；
- 刚开机时系统时间从 RTC 初始化，之后 NTP 才把系统时间拉回正确值；
- 双启动 Windows 把 RTC 当成本地时间，Linux 又按 UTC 解释。

在 PVE 上可以运行：

```bash
timedatectl
sudo hwclock --show
cat /etc/adjtime 2>/dev/null || true
```

Linux-only 主机通常应让 RTC 使用 UTC（`timedatectl set-local-rtc 0`），但双启动机器不要在不了解 Windows 设置时直接修改。`rtcwake` 默认读取 `/etc/adjtime`；如果文件缺失，它通常按 UTC 处理。系统时间同步稳定后，再设置闹钟；不要在关机前最后一分钟让 chrony 大幅校时。

### 残留闹钟导致 `Device or resource busy`

RTC alarm 是一次性的，但如果之前写入的闹钟还没触发，再设置新闹钟可能返回 `EBUSY`。先读并清除：

```bash
cat /sys/class/rtc/rtc0/wakealarm 2>/dev/null || true
sudo /usr/sbin/rtcwake -m disable
```

### 在虚拟机里测试

在 PVE 的 guest 内执行 `rtcwake`，操作的是 guest 看到的虚拟 RTC，不等于宿主机的 `/dev/rtc0`，也不能让宿主机的电源恢复。面板必须安装在 PVE 宿主机（或直接管理目标 Linux 主机）上。虚拟机自身的定时任务不能替代宿主机 RTC。

## 7. 在 PVE 上验证 RTC 是否可用

以下流程不会关机，适合先在维护窗口外做接口验证。用 root 执行：

```bash
pveversion
uname -r
cat /sys/class/rtc/rtc0/name
/usr/sbin/rtcwake --version
cat /sys/class/rtc/rtc0/device/power/wakeup 2>/dev/null || true
```

`device/power/wakeup` 为 `enabled` 是好迹象；如果文件不存在，可能是驱动没有暴露唤醒属性，或者设备不是 RTC 唤醒源。然后设置一个 120 秒后的闹钟，但不要关机：

```bash
date --iso-8601=seconds
date +%s
cat /sys/class/rtc/rtc0/since_epoch

sudo /usr/sbin/rtcwake -m no -s 120
```

成功的命令通常返回 0，并打印类似 `rtcwake: wakeup using /dev/rtc0 at ...` 的信息。立即读取并核对：

```bash
alarm=$(cat /sys/class/rtc/rtc0/wakealarm)
now=$(date +%s)
printf 'alarm=%s now=%s remaining=%s seconds\n' "$alarm" "$now" "$((alarm - now))"
```

`remaining` 应接近 120 秒（受读取和命令执行延迟影响）。最后清除并确认：

```bash
sudo /usr/sbin/rtcwake -m disable
if [ -z "$(cat /sys/class/rtc/rtc0/wakealarm)" ]; then
  echo 'wakealarm cleared'
else
  echo 'wakealarm still set'
fi
```

这套流程只验证“驱动接受 alarm、能读回、能清除”，**不验证 S5 真正上电**。要验证最后一段，需要在允许关机的主机上做一次真实测试：先清除旧 alarm，确认 BIOS 的 RTC Wake 已开启，设置 5 分钟后的 `-m off`，并准备好 IPMI/物理按键或现场人员作为兜底。面板的“关机并定时唤醒”就是这条路径。若机器没有按预期回来，记录 `journalctl --list-boots`、上一次 boot 的关机日志和当前 boot 的 ACPI/RTC 日志，再检查固件选项。

## 8. 本机实测数据

以下是一次 PVE 测试环境的只读/可逆验证结果，可作为兼容性参考，不代表所有主板：

| 项目 | 实测值 |
|---|---|
| PVE 版本 | PVE 9.1.7 |
| 内核 | `6.17.13-2-pve` |
| RTC 驱动 | `rtc_cmos` |
| `rtcwake` | `rtcwake from util-linux 2.41` |
| `rtcwake -m no -s 120` | 成功写入；从 `wakealarm` 读回目标 epoch，约比当前时间晚 120 秒 |
| `rtcwake -m disable` | 成功清除；`wakealarm` 读回为空 |

这组数据证明该环境的 RTC 接口、驱动和 `rtcwake` 版本可用，但测试本身没有执行一次 S5 关机后再上电，因此不能替代真实唤醒验证。

## 9. RTC 与 WoL（Wake on LAN）的区别

WoL 是网卡收到特定“魔法包”后请求主板开机；RTC 是主板上的时钟到达指定时刻后请求开机。两者都依赖待机电和固件允许唤醒，但触发条件不同：

| 维度 | RTC 唤醒 | WoL |
|---|---|---|
| 触发者 | 主板 RTC 的定时 alarm | 网络中的 magic packet |
| 是否需要网络 | 设置完成后不需要 | 需要网络路径和网卡待机供电 |
| 能否无人值守定时 | 可以，时间写在 RTC 中 | 不能自行产生包，需要另一台设备定时发送 |
| 是否可临时远程触发 | 只能按已设置时间 | 可随时从另一台机器发送 |
| 常见限制 | BIOS 必须开启 RTC Wake，alarm 可能受范围/断电影响 | 交换机/VLAN/防火墙需允许广播或定向包，BIOS 需开启 WoL |
| 适用场景 | 夜间维护后定时开机、每天固定时间启动 | 临时远程开机、按需唤醒工作站或服务器 |

两者可以组合：用 RTC 设置一个较晚的“保底开机”时间，同时保留 WoL 以便提前开机；机器启动后再清除不再需要的 RTC alarm。本面板只实现 RTC 路径，不发送 WoL 包。

## 参考资料

- [util-linux `rtcwake(8)` 手册](https://man7.org/linux/man-pages/man8/rtcwake.8.html)：`-m off`、`-m no`、`-m disable`、`-s`、`-t` 的官方定义。
- [Linux kernel RTC driver 文档](https://www.kernel.org/doc/html/latest/admin-guide/rtc.html)：RTC 与系统时钟、UTC 以及不同硬件 alarm 能力。
- [Linux sysfs RTC ABI](https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-class-rtc)：`wakealarm`、`since_epoch`、`range` 等属性的内核定义。