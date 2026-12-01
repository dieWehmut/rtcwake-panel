# rtCWake Panel 边界条件审计

- 审计日期：2026-12-01（Asia/Shanghai）
- 审计对象：`docs/API.md`、`server/rtcwake_panel.py`、`install.sh`、`systemd/rtcwake-panel.service`
- 审计基线：后端快照 `18:55:47`，33,888 字节，SHA-256 `0B8CDC826A3D6A5477A1507550EA5A172AD7D7431D9C5D3CD4A1E8C75DCDF817`；`docs/API.md` SHA-256 `6F925988FF92F03872F2173B5D67DB36676B6B683198B6DC9E8E23B91215AD30`；`install.sh` SHA-256 `3435CDC782A733DB316DE52CAC0AC07A18BDA345EFB67A54BDDDDED86668209F`
- 审计方式：静态代码审计。未在真实 PVE 主机上触发 RTC 写入或关机，因此 BIOS、RTC 硬件和固件行为属于代码路径判断。
- 约束：只创建本报告，不修改其他文件，不执行 git 命令。

总体结论：正常路径的 API 参数校验、RTC 设备缺失提示、历史截断和静态资源路径防护已经比较完整；但“关机并定时唤醒”存在假成功窗口，并发调度没有串行化，空 token 会 fail-open，Cookie 缺少 `Secure`。这些都属于高影响问题。

## 1. 并发与竞态

### 1.1 多个浏览器同时点“关机并定时唤醒”时没有串行化，旧请求可能先关机 [高]

**问题描述**

`PanelHTTPServer` 继承 `ThreadingHTTPServer`，每个请求由独立线程处理（`server/rtcwake_panel.py:558-564`）。`PanelApplication.schedule()` 只通过 `_history_lock` 保护历史列表，没有调度锁，也没有 RTC 写操作的全局序列化（`server/rtcwake_panel.py:492-532`）。

`action=off` 的每个请求都会：

1. 先写一条历史记录（`server/rtcwake_panel.py:519-520`）；
2. 创建独立的 `.pending-<id>` 文件并启动一个 detached 子进程（`server/rtcwake_panel.py:430-490`）；
3. 子进程各自等待 1.5 秒，然后执行自己的 `rtcwake -m off`（`server/rtcwake_panel.py:47-68`）。

`_arm_pending_off()` 只清理内存字典中时间戳过旧的条目，不会删除对应的 pending 文件（`server/rtcwake_panel.py:420-428`）。因此两个并发请求可能同时存在两个待执行子进程。哪一个先执行 `rtcwake -m off`、哪一个的 RTC 目标最终生效，取决于线程和进程调度；先执行关机的请求可能直接结束系统，后一个请求的目标不会再被写入。用户看到的是“最后一次点击”，实际可能是“最早一次点击”的关机时间。

同一秒内的两个请求都会保留在 `_pending_off` 中；较旧请求即使被过滤出字典，它的 pending 文件仍然存在，取消接口也无法通过 `_pending_off` 找到并删除它（`server/rtcwake_panel.py:538-555`）。这是并发场景下最危险的组合：旧请求先关机，且新请求无法可靠覆盖或取消。

历史记录方面，每个成功进入 `schedule()` 的请求都会插入一条记录，没有幂等键或请求去重（`server/rtcwake_panel.py:350-355`）。两个标签页重复点击、客户端重试或代理重放都会产生重复历史；状态还可能停留在 `armed`，与真实 RTC 状态不一致。

**影响程度：高**

**当前实现是否已处理**

部分处理。`_pending_off` 和 pending 文件提供了“取消”机制，但只覆盖内存中当前可见的条目，无法覆盖已经启动或已被过滤的旧子进程。`src/App.vue:70-72` 的 `busy` 只是单个浏览器实例内的防重复提交，不是服务端互斥。

**建议修复方案**

- 在 `PanelApplication` 增加 `_schedule_lock`，把“校验当前状态、写入/覆盖 RTC、记录历史、创建关机任务”整个临界区串行化；`cancel` 使用同一把锁。
- 维护全局活动任务 ID 或 generation 文件。新计划原子地更新 generation；旧子进程执行前必须再次检查 generation，不匹配则退出。新计划应删除旧 pending 文件，而不是只过滤内存字典。
- 为 `POST /api/schedule` 支持 `Idempotency-Key`（或请求 ID），重复请求返回第一次的 202 结果，避免重复历史和重复关机。
- `action=no` 也必须串行化，并在写入后读取 `wakealarm` 校验实际目标。
- 如果业务上允许重复点击产生多条审计记录，应至少把“计划请求”和“执行任务”分开建模，不能把每次请求都当成一次独立的关机任务。

## 2. 断电恢复

### 2.1 过期闹钟不会自动清理，历史状态也不会与 RTC 实际状态收敛 [中]

**问题描述**

`rtc_status()` 直接读取 `/sys/class/rtc/rtc0/wakealarm`，只把空值和 0 当作无闹钟，没有判断 `alarm_epoch <= now`（`server/rtcwake_panel.py:198-219`）。如果机器在闹钟触发前被手动开机，且驱动仍保留旧闹钟值，接口会继续返回该 `alarm_epoch`，`alarm_in_seconds` 甚至为负数；如果驱动已清空，接口返回 `null`，但历史记录仍然保留 `status: "armed"`。

前端 `StatusPanel.vue:7-8` 使用 `Boolean(alarm_epoch)` 判断“已布防”，`formatDuration` 对负数会截断为 0（`src/api.ts:115-127`），所以过期闹钟会显示成“已布防、0 秒后触发”，容易误导用户。历史加载只排序和截断，没有与当前 RTC 值核对（`server/rtcwake_panel.py:309-325`）。

**影响程度：中**

**当前实现是否已处理**

未处理。只能通过用户手动点击“清除唤醒闹钟”处理；没有启动时或 `/api/state` 时的过期清理，也没有历史状态收敛。

**建议修复方案**

- 在 `rtc_status` 中增加 `expired: alarm_epoch is not None and alarm_epoch <= now`，过期时不要把 `alarm_epoch` 当作活动闹钟；前端显示“已过期/未生效”，而不是“已布防”。
- 启动或定期读取时，将 `wakealarm` 与历史中的 `target_epoch` 对照：匹配则标记 `armed`，过期则标记 `expired`，不匹配则标记 `external/unknown`。
- 自动清理要谨慎：只清理面板自己写入且能通过历史确认的过期闹钟，不要无条件覆盖其他程序设置的 RTC alarm。清理前读取并记录原值，失败时不要影响面板启动。
- 手动开机后如果发现旧闹钟仍在，建议在 UI 提供明确的一键清除入口，并提示“可能在后续时刻再次触发”。

## 3. 时区与夏令时

### 3.1 epoch 传递本身正确，但输入时区和夏令时边界没有提示 [低]

**问题描述**

核心链路是正确的：

- 前端 `datetime-local` 的值在 `src/components/ScheduleForm.vue:41-43` 通过 `new Date(atValue.value).getTime()` 转成 Unix 秒；浏览器会把无时区后缀的 `datetime-local` 字符串解释为浏览器本地时间。
- 后端 `mode=at` 直接使用该整数作为 `target_epoch`，校验范围为未来 60 秒到 30 天（`server/rtcwake_panel.py:735-748`）。
- `mode=delay` 使用 `-s requested_seconds`，`mode=at` 使用 `-t target_epoch`，没有在服务端再次做时区转换（`server/rtcwake_panel.py:391-392, 503-505`）。

因此不存在“后端把 epoch 再按本地时区转换一次”的错误。仍需注意 `rtcwake` 会按系统 `/etc/adjtime` 的 UTC/local 模式处理 RTC；如果该配置错误，即使 epoch 正确，硬件闹钟也可能偏移。`rtc_status` 虽然暴露 `rtc_now`，但没有比较它与系统 `now`，无法提示 RTC 漂移。残余风险是输入语义不明确：

- 操作端浏览器时区与 PVE 主机时区不同时，用户可能以为输入的是主机时间，实际是浏览器本地时间。
- 夏令时“春季跳过”的不存在时间会被浏览器静默规范化；“秋季重复”的时间只能选择其中一个偏移，UI 没有提示。
- `datetime-local` 没有 `min`/`max`，也不显示最终 epoch 和主机时区；服务端只用自己的 `time.time()` 校验，客户端时钟偏差可能造成意外 400。

**影响程度：低**

**当前实现是否已处理**

核心 epoch 转换已处理；输入提示和夏令时边界未处理。

**建议修复方案**

- 在时间输入旁显示“按浏览器时区解释”以及浏览器时区名，并在提交前预览 `target_epoch` 对应的主机本地时间和 UTC 时间。
- 增加 `min`/`max`，并在前端提示服务端当前时间和允许范围。
- 对夏令时 gap/fold 做检测：如果 `new Date` 规范化后的本地时间与用户输入不一致，要求用户确认或改用带明确时区的选择方式。
- 后端继续只接受 epoch，不接收无时区的日期字符串；如果需要跨时区操作，可额外返回 `timezone` 并在 UI 展示。

## 4. RTC 不可用

### 4.1 没有 `/dev/rtc0`、非 root、缺少 `rtcwake` 已处理；BIOS 禁用 RTC Alarm 未处理 [高]

**问题描述**

以下情况当前实现基本正确：

- `rtc_present()` 要求 `/dev/rtc0` 和 `/sys/class/rtc/rtc0/wakealarm` 都存在（`server/rtcwake_panel.py:185-186`）。
- `permission_status()` 在设备缺失、非 root 或 `rtcwake` 不可执行时把 `can_schedule` 设为 false（`server/rtcwake_panel.py:222-238`）。
- `schedule()` 在 `can_schedule` 为 false 时抛出 `RTC_UNAVAILABLE` 409（`server/rtcwake_panel.py:499-501`）。
- 前端会根据 `permission.can_schedule` 禁用按钮（`src/App.vue:29, 195`），状态面板还会检查 `rtc.present` 和 `rtcwake.available`（`src/components/StatusPanel.vue:7-8`）。

但 BIOS/UEFI 禁用了 RTC Alarm 或 S5 唤醒时，`/dev/rtc0` 和 `wakealarm` 仍可能存在，`rtc_present()` 返回 true，`can_schedule` 仍为 true。`rtcwake -m off` 可能成功写入内核 alarm 并正常关机，但固件不会在上电时触发唤醒。此时面板仍返回 202，用户会认为已经设置成功，实际机器关机后不会自动开机。

`install.sh:365-366` 只在 `/sys/class/rtc/rtc0/wakealarm` 不存在时警告；即使存在也不会验证写权限、内核 alarm 是否可读回，更无法验证 BIOS 是否真的会在 S5 唤醒。`/api/health` 只返回 `rtc: rtc_present()`，不能表达“RTC 设备存在但唤醒能力未知”（`server/rtcwake_panel.py:382-387`）。

**影响程度：高**

**当前实现是否已处理**

部分处理：设备、root 和可执行文件检查已处理；BIOS/固件唤醒能力未处理。该能力无法仅靠文件存在性可靠判断，但面板至少应显示“未验证”，不能在未验证时把结果描述成必然成功。

**建议修复方案**

- 写入后读取 `/sys/class/rtc/rtc0/wakealarm` 校验目标值；写失败或读回不一致时返回 `RTCWAKE_FAILED`。
- 读取 `/sys/class/rtc/rtc0/device/power/wakeup`、`/proc/driver/rtc` 等能力信息，作为 `wake_capability: "verified"/"unknown"/"unsupported"` 暴露给前端；不要把它当成绝对可靠的 BIOS 结论。
- 安装时给出明确的前置条件提示：BIOS/UEFI 必须启用 RTC Alarm/Wake on RTC，关闭会阻止 S5 唤醒的快速启动；`docs/TESTING.md` 已有相关说明，但面板 UI 也应显示。
- 对 `action=off` 增加显式确认：“闹钟已写入，但固件唤醒能力无法由操作系统验证”；可选的首次部署自检应安排一次人工记录的真实关机/唤醒测试。

## 5. token 泄漏与 token 配置

### 5.1 空 token 会 fail-open，默认监听 `0.0.0.0` 时可被直接登录 [高]

**问题描述**

`PanelConfig` 的默认 token 是空字符串（`server/rtcwake_panel.py:91-97`）。配置文件不存在时 `load_config()` 直接返回默认配置（`server/rtcwake_panel.py:241-245`）；配置存在但 token 为空或类型错误时只记录 warning（`server/rtcwake_panel.py:268-285`），服务仍会启动。

`_login()` 对空字符串执行 `hmac.compare_digest(b"", b"")`，结果为 true，因此 `POST /api/login` 传入 `{"token": ""}` 会成功并拿到会话 Cookie（`server/rtcwake_panel.py:700-711`）。`_authenticated()` 对空的 `X-Panel-Token` 也会出现同样的比较结果（`server/rtcwake_panel.py:779-788`）。默认监听地址是 `0.0.0.0:8787`，如果部署时漏掉配置文件，任何能访问端口的客户端都可以获得关机权限。

**影响程度：高**

**当前实现是否已处理**

未处理。只有日志 warning，没有 fail-closed 保护。

**建议修复方案**

- 启动时如果 `token` 缺失、为空或长度不足，直接拒绝启动并返回非零退出码；不要用空 token 继续监听。
- 仅允许显式的开发模式（例如 `RTCWAKE_PANEL_DEV=1`）使用空 token，并且强制绑定 `127.0.0.1`，同时打印醒目警告。
- 安装脚本确保生成高熵 token（当前 `secrets.token_urlsafe(24)` 已满足），后端再次校验最小长度。
- 增加启动自检：配置缺失、token 为空、监听地址不是 loopback 且 token 为空时均失败。

### 5.2 安装过程会把 token 输出到 stdout，并通过命令行参数短暂暴露 [中]

**问题描述**

`install.sh:346-354` 的 `print_access_details()` 会把 token 明文打印到安装终端；如果安装命令被 CI、终端录制、远程运维平台或日志采集器捕获，token 会被持久化。`install.sh:209-211` 调用 `write_config` 时把 token 作为 Python 的命令行参数传入，在进程运行期间可能通过 `/proc/<pid>/cmdline` 被同机其他用户看到。

相对地，HTTP 请求路径和错误消息没有明显的 token 泄漏：

- `_safe_log_path()` 只记录 `urlsplit(...).path` 并映射到已知路径或 `<other>`，不会记录 query string（`server/rtcwake_panel.py:575-600`）。
- `log_request()` 只记录客户端、方法、脱敏路径和状态码（`server/rtcwake_panel.py:597-600`）。
- 登录失败返回固定的 `invalid token`，不会回显提交值（`server/rtcwake_panel.py:700-707`）。
- 前端把 token 放在登录请求体，不放在 URL；token 变量只保存在内存中（`src/components/LoginGate.vue:7-27`）。

**影响程度：中**

**当前实现是否已处理**

URL、服务日志和错误消息基本已处理；安装输出和 argv 暴露未处理。

**建议修复方案**

- `write_config` 改为从 stdin 读取 token，避免 token 出现在命令行参数和 `ps`/`/proc` 中。
- 默认不打印 token；提供显式的 `--show-token` 或 `--token-output` 选项，并提示不要保存到共享日志。若必须首次显示，使用一次性、仅 root 可读的输出。
- 安装日志脱敏，避免 `set -x` 或外层包装器记录 token。
- 保持 `/etc/rtcwake-panel/config.json` 权限为 `0600`（当前 `write_config` 已做 `chmod 0600`，见 `install.sh:257-271`）。

## 6. Cookie 安全

### 6.1 Cookie 有 `HttpOnly` 和 `SameSite=Lax`，但缺少 `Secure` [高]

**问题描述**

`_new_session_cookie()` 生成的 Set-Cookie 为：

`rtw_session=<hmac>; HttpOnly; SameSite=Lax; Path=/; Max-Age=604800`

没有 `Secure` 属性（`server/rtcwake_panel.py:814-820`）。`_cleared_session_cookie()` 同样没有 `Secure`（`server/rtcwake_panel.py:822-826`）。`docs/API.md:10-13` 的契约也没有要求 `Secure`，因此实现与文档一致，但安全属性不完整。

当面板通过 HTTPS 反向代理暴露时，如果后端或同主机 HTTP 端口仍可访问，缺少 `Secure` 的会话 Cookie 可能被浏览器通过明文 HTTP 发送，网络监听者可以获得 7 天有效的会话。该会话可直接调用关机接口，影响很高。

**影响程度：高**

**当前实现是否已处理**

`HttpOnly`、`SameSite=Lax`、`Path=/`、`Max-Age` 已处理；`Secure` 未处理，也没有 HTTPS/反向代理检测。

**建议修复方案**

- 增加配置项 `cookie_secure`，生产环境默认 `true`；或仅信任反向代理注入的 `X-Forwarded-Proto` 并据此设置 `Secure`。不要盲目信任任意客户端传入的该头。
- 使用 `__Host-rtw_session` 前缀（要求 `Secure`、`Path=/`、无 Domain），降低子域覆盖风险。
- 登出时使用与登录完全一致的 `Secure` 属性，否则部分浏览器可能拒绝删除 Secure Cookie。
- 更新 `docs/API.md` 的 Set-Cookie 契约，并在直接 HTTP 开发模式中明确只允许 loopback。

## 7. 关机延迟与 detached 子进程

### 7.1 `action=off` 在 RTC 闹钟真正写入前就返回 202，服务崩溃或 `rtcwake` 失败会造成假成功 [高]

**问题描述**

`schedule()` 的 `action=off` 分支先写历史，再启动 detached 子进程，然后立即返回结果（`server/rtcwake_panel.py:519-532`）。`_start_detached_rtcwake()` 只是 `Popen` 一个 Python 包装器（`server/rtcwake_panel.py:430-490`），包装器在 `_DETACHED_RTCWAKE` 中先 `time.sleep(1.5)`，之后才 `os.execv` 执行 `rtcwake`（`server/rtcwake_panel.py:47-68`）。HTTP 层随后才发送 202（`server/rtcwake_panel.py:750-756`）。

因此 202 只代表“子进程已创建”，不代表“RTC 闹钟已写入”。在 1.5 秒窗口内：

- 服务进程崩溃、被 systemd 重启或主机断电，子进程可能被终止，RTC 没有被写入；
- 子进程执行 `rtcwake` 失败（权限、设备写失败、参数错误）时，`reap_child()` 只记录 `LOGGER.error`（`server/rtcwake_panel.py:471-484`），API 已经返回成功；
- 历史记录已经是 `armed`，用户无法从响应区分“已布防”和“未执行”。

`systemd/rtcwake-panel.service` 没有显式 `KillMode`，默认 `control-group` 会在服务停止/重启时杀掉同一 cgroup 的子进程（`systemd/rtcwake-panel.service:7-16`）。`start_new_session=True` 不能保证子进程逃过 systemd 的 cgroup kill。`Restart=always` 还可能让服务在崩溃后快速重启，但重启前子进程已被清理。

**影响程度：高**

**当前实现是否已处理**

部分处理：有 pending 文件和 detached 子进程，但没有“先写 RTC、再返回 202”的事务顺序，也没有异步失败状态回传。

**建议修复方案**

- 采用两阶段流程：
  1. 先把目标时间转为绝对 epoch，同步执行 `rtcwake -m no -t <epoch>`（或等价的安全写入方式），读取 `/sys/class/rtc/rtc0/wakealarm` 校验；
  2. 校验成功后写入历史 `armed`；
  3. 返回 202；
  4. 延迟约 1.5 秒后由 detached 子进程执行 `systemctl poweroff`，不再让子进程执行 `rtcwake -m off`。
- 这样即使服务在关机前崩溃，RTC 已经写好；子进程失败最多导致机器不关机，不会出现“关机后无法唤醒”的不可恢复状态。
- 若必须使用 `rtcwake -m off`，至少把 RTC 写入放到同步阶段，并在子进程中只负责触发关机。
- 增加 `pending`/`armed`/`failed` 状态，子进程失败时通过持久化状态让 `/api/state` 和历史显示失败，而不是只写 journal。
- `mode=delay` 在进入延迟队列前就计算绝对目标，避免 1.5 秒延迟造成目标漂移。

## 8. 历史记录

### 8.1 截断逻辑正确，但历史文件写失败时服务会返回 500 且可能留下未持久化的“成功”操作 [中]

**问题描述**

截断逻辑本身是正确的：

- `_load_history()` 读取后按 `created_at` 倒序并截断到 `history_limit`（`server/rtcwake_panel.py:309-325`）。
- `_record_history()` 插入、排序并截断到 `history_limit`（`server/rtcwake_panel.py:350-355`）。
- `history_for_response()` 最多返回 50 条（`server/rtcwake_panel.py:357-359`，常量在 `server/rtcwake_panel.py:34`）。

问题在于 `_write_history_locked()` 的异常没有被 `_record_history()` 捕获（`server/rtcwake_panel.py:327-355`）。`action=no` 分支已经先执行了 `_run_rtcwake()`，然后才写历史（`server/rtcwake_panel.py:523-525`）。如果磁盘满、目录不可写或 `os.replace` 失败，RTC 闹钟已经写入，但 HTTP 返回 500 `INTERNAL_ERROR`；客户端重试可能再次写入并产生重复历史。此时内存中已经插入了记录，但文件没有持久化，服务重启后记录消失。

启动时历史文件损坏会直接返回空列表（`server/rtcwake_panel.py:312-316`），下一次成功调度会覆盖损坏文件，原历史没有备份。

**影响程度：中**

**当前实现是否已处理**

截断和正常写入已处理；写失败降级和损坏文件恢复未处理。

**建议修复方案**

- 在产生副作用前检查状态目录可写；历史写入采用 write-ahead 或先写临时文件再执行 RTC 写入，最后原子提交。
- `_record_history()` 捕获 `OSError`，记录结构化错误；至少不要让 `action=no` 在 RTC 已成功后被误报为整体失败，可返回 202 并附带 `history_warning`，或使用 journald 作为临时审计后备。
- 损坏历史文件先重命名为 `.corrupt-<timestamp>`，再以空列表启动，避免下一次写入静默覆盖。
- 对 `history_limit` 增加合理上限（例如 10,000），避免配置错误导致内存和解析开销；当前只校验 `>= 1`（`server/rtcwake_panel.py:274-281`）。
- 在 `os.replace` 后对父目录做 `fsync`，增强掉电后的持久性。

## 9. 静态资源

### 9.1 未发现可利用的路径穿越；`..`、URL 编码和符号链接均被阻断 [无发现]

**问题描述**

静态资源处理路径为：

- `_dispatch()` 只做一次 `unquote(parsed.path)`，并拒绝 NUL（`server/rtcwake_panel.py:630-641`）。
- `/assets/` 路径会解析 `assets_root` 并检查其在 `web_root` 内（`server/rtcwake_panel.py:828-848`）。
- `_safe_candidate()` 使用 `Path.resolve(strict=False)` 解析 `..` 和符号链接，再用 `path_is_within()` 检查最终路径（`server/rtcwake_panel.py:850-858`）。
- 测试覆盖了直接 `..` 和 `%2e%2e` 编码路径（`tests/test_api_contract.py:171-183`）。

因此，路径穿越、单次 URL 编码和符号链接指向外部文件都被阻断。双重编码不会被再次解码，只会被当作普通文件名；NUL 字节也会在解码后被拒绝。

**影响程度：无（残余风险低）**

**当前实现是否已处理**

已处理。剩余的理论风险是 `_safe_candidate()` 解析后到 `_send_file()` 打开文件之间存在 TOCTOU；但 Web 根目录由安装脚本以 root 创建（`install.sh:384-386`），普通远程用户无法写入或替换符号链接，因此不构成可利用问题。若要做防御性加固，可使用 `openat`/`O_NOFOLLOW` 或每次打开后再次 `fstat` 校验。

**建议修复方案**

无需修复。可选的加固措施：

- 对静态文件使用 `O_NOFOLLOW` 打开，并在打开后校验文件描述符对应的真实路径。
- 将 Web 根目录权限固定为 root 所有且不可被服务用户写入，安装脚本已基本做到。

## 10. systemd 单元

### 10.1 `Restart=always` 不会在正常关机时把服务拉起，但单元没有保证时间同步 [低]

**问题描述**

`systemd/rtcwake-panel.service:14-16` 使用 `Restart=always`。正常执行 `systemctl poweroff`/`systemctl stop` 时，systemd 的 stop job 会抑制自动重启，因此不会出现“关机过程中服务被不断拉起”的问题；这一点不需要修改。`After=network-online.target` 和 `Wants=network-online.target`（`systemd/rtcwake-panel.service:4-5`）在关机时按反向顺序处理，面板会在网络目标之前停止，通常也不会阻碍关机。

真正需要关注的是：

- `network-online.target` 不保证系统时间已同步。RTC 调度依赖系统时间计算 delay 和校验 `at`，如果主机刚唤醒、chrony/NTP 尚未同步，`now` 可能错误，导致闹钟目标偏差。
- 默认 `KillMode=control-group` 会杀掉 detached 子进程，这与第 7 节的服务崩溃窗口叠加；这不是 `Restart=always` 本身的问题，但会影响“关机延迟”的可靠性。
- `Wants=network-online.target` 可能增加启动等待时间，且不是所有 PVE 环境都配置了有意义的 `network-online` 状态。

**影响程度：低**

**当前实现是否已处理**

`Restart=always` 的正常关机行为没有发现错误；时间同步和 detached 子进程的生命周期没有专门处理。

**建议修复方案**

- 增加 `After=network-online.target time-sync.target`，并按发行版启用 `systemd-time-wait-sync.service` 或在服务启动前等待 chrony 同步；至少不要假设 `network-online` 等于时间已同步。
- 如果保留延迟关机子进程，考虑显式 `KillMode=process` 并配合持久化任务状态；更推荐按第 7 节改成“先同步写 RTC，再异步关机”，这样不依赖子进程存活。
- 可评估将 `Restart=always` 改为 `Restart=on-failure`，避免对明确正常退出产生无意义重启；但这不是当前的主要风险。
- 保持 `StateDirectory=rtcwake-panel`、`ProtectSystem=full`、`PrivateTmp=yes`；这些设置没有阻止 `/dev/rtc0` 和 `/sys` 的访问，当前路径可用。

## 汇总

| 级别 | 编号 | 维度 | 问题摘要 | 代码位置 | 当前状态 |
|---|---|---|---|---|---|
| 高 | 1.1 | 并发与竞态 | 并发 `off` 请求无串行化，旧请求可能先关机，RTC 目标不确定，历史重复 | `server/rtcwake_panel.py:492-555`、`430-490` | 部分处理 |
| 高 | 4.1 | RTC 不可用 | BIOS 禁用 RTC Alarm 时仍显示可调度，可能关机后不唤醒 | `server/rtcwake_panel.py:185-238`、`install.sh:365-366` | 部分处理 |
| 高 | 5.1 | token 泄漏 | 空 token fail-open，默认 `0.0.0.0` 可被空 token 登录 | `server/rtcwake_panel.py:241-285`、`700-711` | 未处理 |
| 高 | 6.1 | Cookie 安全 | 会话 Cookie 缺少 `Secure` | `server/rtcwake_panel.py:814-826` | 未处理 |
| 高 | 7.1 | 关机延迟 | 202 早于 RTC 写入，服务崩溃或 rtcwake 失败造成假成功 | `server/rtcwake_panel.py:47-68`、`519-532`、`750-756` | 部分处理 |
| 中 | 2.1 | 断电恢复 | 过期 `alarm_epoch` 不清理，历史一直显示 `armed` | `server/rtcwake_panel.py:198-219`、`309-325` | 未处理 |
| 中 | 5.2 | token 泄漏 | 安装 stdout 打印 token，`write_config` 通过 argv 传递 token | `install.sh:209-211`、`346-354` | 部分处理 |
| 中 | 8.1 | 历史记录 | 历史写失败时 `action=no` 已写 RTC 却返回 500，内存/文件不一致 | `server/rtcwake_panel.py:327-355`、`523-525` | 部分处理 |
| 低 | 3.1 | 时区与夏令时 | epoch 正确，但浏览器/主机时区和 DST gap/fold 无提示 | `src/components/ScheduleForm.vue:41-43`、`server/rtcwake_panel.py:735-748` | 部分处理 |
| 低 | 10.1 | systemd 单元 | `network-online` 不保证时间同步；默认 KillMode 影响 detached 子进程 | `systemd/rtcwake-panel.service:4-16` | 部分处理 |

**统计：高 5 条，中 3 条，低 2 条，共 10 条。** 第 9 维静态资源未发现需要修复的问题。

**最紧急的一条：7.1。** `action=off` 在 RTC 闹钟真正写入之前就返回 202；如果服务在 1.5 秒窗口内崩溃、被 systemd 重启，或 detached 的 `rtcwake` 执行失败，用户已经看到“设置成功”，但机器关机后可能永远不会自动开机。建议优先改为“同步写 RTC 并读回校验，成功后再返回 202，最后异步执行 `systemctl poweroff`”。