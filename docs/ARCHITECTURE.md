# 架构说明

本文面向需要阅读、维护或二次开发 rtCWake Panel 的人。它解释代码为什么这样组织，以及一次网页操作怎样落到主板 RTC。安装、升级和卸载步骤不在这里重复，请参阅 `README.md` 与 `docs/DEPLOY.md`。

## 1. 系统由哪些部分组成

```mermaid
flowchart LR
    B["浏览器<br/>Vue 3 单页应用"]
    S["Python HTTP 服务<br/>server/rtcwake_panel.py"]
    SD["systemd<br/>rtcwake-panel.service"]
    FS["静态文件<br/>web/"]
    SYS["sysfs 状态<br/>/sys/class/rtc/rtc0/*"]
    W["rtcwake<br/>util-linux"]
    D["/dev/rtc0"]
    R["主板 RTC 芯片<br/>纽扣电池供电"]
    F["BIOS/UEFI / ACPI"]
    P["主机定时上电"]

    SD -.->|"启动 / 守护"| S
    B -->|"GET 页面与 assets"| S
    S -->|"读取文件"| FS
    B -->|"JSON API + 会话 Cookie"| S
    S -->|"只读查询"| SYS
    S -->|"启动子进程"| W
    W -->|"ioctl 设置 RTC_WKALM_SET"| D
    D --> R
    R -->|"到点产生 ALARM 事件"| F
    F -->|"S5 上电"| P
```

浏览器只负责展示状态和提交“多久后/几点”的意图。真正的时间换算、参数校验、权限检查和历史落盘都在 Python 服务中完成。`rtcwake` 是 util-linux 提供的命令行适配层，它把用户的相对秒数或绝对时间转换成 RTC 驱动能接受的闹钟。

`/sys/class/rtc/rtc0/wakealarm` 用来读取当前闹钟，`/sys/class/rtc/rtc0/since_epoch` 用来读取 RTC 当前时间；设置闹钟则通过 `rtcwake` 打开 `/dev/rtc0` 并调用 RTC ioctl。`rtcwake -m off` 还会在闹钟写入成功后调用系统的关机流程，因此一条命令同时完成“布防”和“关机”。

一次请求的基本路径是：

1. `GET /` 返回 `web/index.html`，`GET /assets/*` 返回带哈希的 JS/CSS。
2. `GET /api/state` 读取 sysfs、主机信息和内存中的历史记录，生成页面状态。
3. `POST /api/schedule` 校验参数，调用 `rtcwake`，并返回 `202`。
4. `POST /api/cancel` 清除 RTC 闹钟。
5. 浏览器定时刷新状态。页面显示的是 RTC 的实时读取结果，不是把历史记录当成当前闹钟。

代码位置：后端是 `server/rtcwake_panel.py` 中的 `main()`、`PanelHTTPServer`、`PanelRequestHandler` 和 `PanelApplication`；前端是 `src/main.ts`、`src/App.vue` 和 `src/api.ts`。

## 2. 为什么后端是单文件 Python 标准库服务

PVE 宿主机通常已经带有 `/usr/bin/python3`，但不保证有 Node.js，也不应该为了一个管理面板引入 pip 虚拟环境和第三方 Web 框架。这个项目只使用 Python 标准库：

- `http.server.ThreadingHTTPServer` 和 `BaseHTTPRequestHandler` 提供 HTTP 服务；
- `json`、`pathlib`、`tempfile` 处理配置和历史文件；
- `subprocess` 调用 `rtcwake`；
- `hmac`、`hashlib`、`secrets` 处理鉴权和临时标识；
- `logging` 把日志写到 stderr，由 systemd/journal 收集。

因此安装依赖只需要 Python 3.9+、util-linux 和 systemd。没有 `pip install`、没有虚拟环境激活、没有 node_modules，也没有框架版本升级后需要迁移的模板或 ORM。单文件还意味着安装脚本只需复制一个后端文件，故障时可以直接在目标机阅读全部逻辑。

代价也要明确：这里没有成熟的 Web 框架、路由注册、请求解析中间件或自动生成的 API 文档；这些能力由约一千行显式代码承担。它适合低并发、可信局域网中的单机管理面板，不是通用 Web 平台。若要在公网部署，应在前面增加 HTTPS 反向代理、访问控制和请求限速，而不是把标准库服务器直接暴露出去。

代码位置：`server/rtcwake_panel.py` 顶部的 import 与常量、`PanelApplication`（业务状态）、`PanelHTTPServer`（服务器类）、`PanelRequestHandler`（HTTP 处理）、`load_config()`、`resolve_runtime_paths()` 和 `main()`。默认路径由 `DEFAULT_CONFIG_PATH`、`DEFAULT_STATE_PATH` 定义，也可以用 `RTCWAKE_PANEL_CONFIG`、`RTCWAKE_PANEL_STATE`、`RTCWAKE_PANEL_ROOT` 覆盖。

## 3. 为什么提交构建后的 `web/`

`vite.config.ts` 把生产构建输出目录设为 `web/`，`npm run build` 会先做 TypeScript 检查，再由 Vite 打包。`src/` 是可维护的源码，`web/` 是部署时直接使用的构建产物。

提交 `web/` 不是把源码和产物混在一起偷懒，而是安装模型的要求：`install.sh` 的远端模式只下载源码归档，然后检查 `web/index.html` 是否存在，并直接 `cp -a` 到 `/opt/rtcwake-panel/web/`。目标 PVE 上不需要 Node.js、npm 或网络下载前端依赖。若 `web/` 不进入仓库，一键安装就必须在 PVE 上安装 Node 并执行构建，这会引入 node_modules、构建缓存和前端工具链版本问题。

修改前端时的正确流程是改 `src/`，重新执行 `npm run build`，把 `web/` 的变更和源码一起提交。不要直接编辑 `web/assets/` 中的哈希文件，它们是构建结果。发布工作流可以负责在发布前验证构建可重复，但生产安装仍然使用仓库中已有的 `web/`。

代码位置：`vite.config.ts` 的 `build.outDir`、`src/api.ts` 的请求封装、`src/App.vue` 的 `refresh()`、`onSchedule()`、`onCancel()` 和轮询逻辑；组件 `LoginGate.vue`、`StatusPanel.vue`、`ScheduleForm.vue`、`HistoryTable.vue`。安装侧对应 `install.sh` 的 `validate_source()` 和 `install_panel()`。

## 4. 鉴权模型：token 与 HMAC 签名 Cookie

配置文件中只有一个长期 token，安装时随机生成，配置文件权限由安装脚本收紧。登录请求把用户输入的 token 与配置 token 用 `hmac.compare_digest()` 做常量时间比较，避免简单的逐字节比较泄露时间差。

登录成功后，服务端不创建数据库会话，而是签发一个自包含 Cookie：

```text
rtw_session=<expires>.<signature>
signature = HMAC-SHA256(token, "rtcwake-panel-session:v1:" + expires)
```

`expires` 是 Unix 秒，`signature` 是十六进制摘要。校验时先拒绝过期时间，再重新计算 HMAC 并做常量时间比较。Cookie 带有 `HttpOnly`、`SameSite=Lax`、`Path=/` 和七天 `Max-Age`；JavaScript 读不到它；`SameSite=Lax` 会阻止大多数跨站子请求携带它，只有顶级导航的 GET 请求仍可能带上。除登录和健康检查外，API 都要求有效 Cookie，也允许自动化客户端使用 `X-Panel-Token` 请求头。

为什么用 HMAC 而不是 JWT：

- 这里只有“本服务签发、本服务验证”的一种会话，没有多服务互信、第三方身份提供者或需要交换的 claims。JWT 的标准化和互操作性在这里没有收益。
- JWT 需要解析 Base64URL 的头部和载荷，还要明确算法固定、密钥类型、时钟偏差等规则；实现和配置面更大。当前方案只有“过期时间 + 一个固定用途的 HMAC”两个字段。
- token 本身是签名密钥，服务端不需要保存会话表；改 token 会让所有旧 Cookie 立即失效。

HMAC 不是加密，Cookie 中的过期时间和签名都不是秘密。它的安全性来自 token 的熵、Cookie 不被窃取，以及服务端始终重新验证签名。当前 Cookie 没有 `Secure` 属性，因为内置服务是 HTTP；这符合“可信内网 + 防火墙”的部署假设。若要跨不可信网络访问，应在前面终止 TLS 并限制来源，不能只依赖这个 Cookie。

还有一个需要知道的边界：服务端没有会话撤销列表。退出登录只是让浏览器删除 Cookie；如果 Cookie 在退出前已经被复制，它在七天内仍然有效，直到 token 轮换。对单管理员面板这是可接受的简化，但不应把它当成完整的身份管理系统。

代码位置：`PanelRequestHandler._login()`、`_authenticated()`、`_session_signature()`、`_cookie_is_valid()`、`_new_session_cookie()` 和 `_cleared_session_cookie()`；配置读取在 `load_config()` 和 `PanelConfig`。

## 5. 关机动作的时序：为什么先返回 202，再延迟执行

`action=off` 的关键不是“调用一个命令”这么简单，而是要在机器电源被切断前让浏览器收到 HTTP 响应。实际时序如下：

```mermaid
sequenceDiagram
    participant B as 浏览器
    participant H as HTTP Handler
    participant A as PanelApplication
    participant C as detached 子进程
    participant W as rtcwake
    participant K as 内核/固件

    B->>H: POST /api/schedule {action:"off"}
    H->>H: 校验 mode、秒数/epoch、权限
    H->>A: schedule(...)
    A->>A: 先写入历史记录
    A->>A: 创建 pending 标记并 Popen
    A-->>H: 返回受理结果
    H-->>B: 202 Accepted（响应先发出）
    C->>C: sleep 1.5 秒
    C->>C: 再次确认 pending 标记仍在
    C->>W: execv rtcwake -m off ...
    W->>K: 先设置 RTC alarm
    W->>K: 再调用 shutdown/poweroff
    Note over B,K: 服务与网络随关机终止，主机随后断电
```

为什么必须这样：

1. `rtcwake -m off` 会先设置闹钟，然后执行关机。关机一旦开始，Python 进程、HTTP socket 和 TCP 栈都会被终止，尚未发送的 HTTP 响应可能永远到不了浏览器。如果直接在请求线程里执行 `subprocess.run()`，浏览器常常只看到连接重置，而不是“计划已受理”。
2. `Popen()` 只负责启动子进程，立即返回；`start_new_session=True` 让子进程脱离当前进程组和终端。随后 HTTP 处理函数可以把 `202` 写回 socket。
3. 子进程等待约 1.5 秒，给响应写出、网络传输和前端显示 toast 留出时间，再 `execv()` 成 `rtcwake`。`execv` 不创建新的 shell，参数不会被 shell 再次解释。
4. 先写历史再启动子进程，是为了保证关机后仍能从历史文件知道“谁在什么时候布防了什么”。历史条目的 `status: "armed"` 表示已受理的计划，不是硬件回执。

`202 Accepted` 的准确含义是“请求已接受，后台动作尚未完成”，不是“RTC 已经成功写入”。`off` 模式下，子进程的 stderr 和退出码只能进入 journal；如果 `execv` 失败，HTTP 响应已经发出，页面无法回滚这条历史。这是为了保证响应可达而接受的取舍。

代码还使用一个 `.pending-<id>` 标记来缩小“用户刚点了取消，但延迟子进程还没执行”的竞态：取消操作会先清除 alarm，再清除 pending 标记；子进程醒来后发现标记不存在就退出。这个机制降低误关机概率，但标记检查和 `execv` 之间仍存在极小的竞态窗口，不能被描述成分布式事务。

另外，`mode=delay` 时 HTTP 层用受理时刻计算 `target_epoch` 用于展示和历史，但真正传给 `rtcwake` 的是 `-s N`，它在延迟子进程启动后才按 RTC 当前时间计算。因此实际闹钟可能有几秒偏移。这个面板适合“几分钟后开机”，不适合硬实时计时。

代码位置：`PanelApplication.schedule()`、`_rtcwake_args()`、`_start_detached_rtcwake()`、`_pending_path()`、`_arm_pending_off()`、`_remove_pending_off()`、`_run_rtcwake()`；延迟脚本字符串是 `_DETACHED_RTCWAKE`。HTTP 的 `202` 在 `PanelRequestHandler._schedule()` 返回；`action=no` 则同步执行 `_run_rtcwake()` 后再返回。

## 6. 历史记录的存储与原子写入

历史记录默认保存在 `/var/lib/rtcwake-panel/history.json`。启动时 `_load_history()` 读取 JSON，兼容两种格式：顶层数组，或带 `history` 数组的对象；它会过滤非对象元素、按 `created_at` 倒序排序，并截断到配置的 `history_limit`（默认 200）。响应接口只返回最近 `HISTORY_RESPONSE_LIMIT` 条（50 条），避免页面一次拉取全部记录。

写入使用“同目录临时文件 + fsync + `os.replace`”：

1. `tempfile.mkstemp()` 在状态文件所在目录创建 `.history.json.*.tmp`，避免跨文件系统 rename；
2. 设置 `0600`，写入完整 JSON，`flush()` 后对文件描述符执行 `os.fsync()`；
3. 关闭文件后 `os.replace()` 原子替换目标文件；
4. 任一步失败就尝试删除临时文件，保留旧文件。

`os.replace()` 在同一文件系统上保证观察者看到的是旧文件或新文件，不会看到半个 JSON。锁是 `PanelApplication._history_lock`（`RLock`），保护内存列表和整个写盘过程，避免多个请求线程交错插入。历史是审计辅助，不是数据库：没有目录 fsync，极端掉电时 rename 的持久性不能像事务日志那样保证；如果多个独立服务进程指向同一个 state 文件，也没有跨进程文件锁，最后写入者会覆盖前者。当前 systemd 单元只运行一个服务进程，所以这个假设成立。

代码位置：`PanelApplication._load_history()`、`_write_history_locked()`、`_record_history()`、`history_for_response()`；上限常量 `DEFAULT_HISTORY_LIMIT`、`HISTORY_RESPONSE_LIMIT`；配置项在 `load_config()`。

## 7. 静态资源服务与安全考虑

静态文件只从 `web_root` 提供。`/` 和 `/index.html` 读取 `web/index.html`；`/assets/*` 读取 `web/assets/`；其他非 API 路径回落到 `index.html`，方便前端后续使用 history 路由。任何非 GET/HEAD 的非 API 路径返回 404。

路径穿越防护有三层：

- `_dispatch()` 先 `unquote()` URL，并拒绝包含 NUL 的路径；
- `_safe_candidate()` 用 `Path.resolve(strict=False)` 解析 `.`、`..` 和符号链接，然后检查结果是否仍在预期的 root 下；
- `path_is_within()` 只接受 `candidate == root` 或 root 是 candidate 的父目录，`/assets` 本身也先做边界检查。

因此 `%2e%2e/%2e%2e/etc/passwd` 或指向 `web_root` 外的符号链接不会读到目标文件。注意这是“静态根目录边界”，不是对 API 输入的业务校验；API 只暴露固定路由集合，未知 `/api/*` 直接 404。

缓存策略与 Vite 的哈希文件名配套：

| 资源 | `Cache-Control` | 原因 |
|---|---|---|
| `/`、`/index.html`、前端回落页 | `no-store` | 保证部署新版本后浏览器拿到新的 HTML，避免引用已删除的旧哈希资源 |
| `/assets/*` | `public, max-age=31536000, immutable` | Vite 产物名含内容哈希，可长期缓存；内容变化会产生新文件名 |
| API JSON / 错误响应 | `no-store` | 状态和鉴权信息不应被中间缓存 |

所有文件响应还设置 `X-Content-Type-Options: nosniff`，并用 `mimetypes.guess_type()` 生成 Content-Type。服务不提供目录列表、不执行脚本、不做 Range 请求；这些是简单静态服务器应有的最小边界。静态页面本身不需要登录，真正的保护边界是 API：页面可以公开加载，但没有有效 Cookie 或 `X-Panel-Token` 就不能读取状态、设置闹钟或关机。

代码位置：`PanelRequestHandler._dispatch()`、`_serve_static()`、`_safe_candidate()`、`_send_file()`、`_send_json()`、`_send_empty()`；路径判断辅助函数 `path_is_within()`。

## 8. 进程模型：ThreadingHTTPServer，而不是 asyncio

服务使用 `ThreadingHTTPServer`，每个 HTTP 请求由一个线程处理。`daemon_threads = True` 让工作线程不阻止进程退出，`allow_reuse_address = True` 方便服务重启后快速重新绑定端口，`protocol_version = "HTTP/1.1"` 配合显式 `Content-Length` 保持连接语义。

这里不采用 asyncio 的原因不是“异步不好”，而是收益不足以抵消复杂度：

- 请求量很低，真正耗时的操作是 `subprocess.run()` 等待 `rtcwake`，以及文件读写；线程模型让这些阻塞调用直接运行，不需要把 subprocess 包装成事件循环任务。
- 标准库的 `ThreadingHTTPServer` 已经提供了清晰的请求线程隔离；一个慢请求不会阻塞其他连接。历史文件由 `RLock` 串行化，临界区很短。
- asyncio 版本需要自己管理事件循环、线程池、子进程协议和优雅停机；对一个单管理员面板来说，代码量和出错面更大。
- GIL 不会成为瓶颈，因为工作负载主要是 I/O 和等待外部命令，而不是 CPU 密集计算。

线程模型的边界同样要说明：每个连接一个线程，恶意客户端可以制造大量并发连接；因此服务默认只应监听可信管理网络，并由防火墙限制。`action=off` 的子进程不是请求线程，它用 `start_new_session=True` 脱离会话，另有一个 daemon reaper 线程调用 `wait()` 回收退出码并清理 pending 标记。它仍处于 systemd 为该服务创建的 cgroup 中；若服务被 systemd 停止，默认 `KillMode=control-group` 可能一并结束这个子进程。正常关机路径由子进程主动执行，不依赖服务停止顺序。

代码位置：`PanelHTTPServer` 的 `daemon_threads`、`allow_reuse_address`，`PanelRequestHandler` 的 `protocol_version` 和 `_dispatch()`，`PanelApplication._start_detached_rtcwake()` 中的 `Popen`/`reap_child`，以及 `main()` 的 `serve_forever(poll_interval=0.5)`。

## 9. 与 systemd 的关系

`systemd/rtcwake-panel.service` 使用 `Type=simple`，因为 Python 服务在前台运行，不 fork 到后台；`ExecStart` 直接指向安装目录中的单文件。`After=network-online.target` 和 `Wants=network-online.target` 让服务在网络基本就绪后启动，主要服务于安装后的健康检查和远程访问。

关键设计：

- `User=root`、`Group=root`：设置 RTC alarm 需要访问 `/dev/rtc0`，关机也需要 root 权限。
- `Restart=always`、`RestartSec=3`：进程异常退出或正常退出后都重新拉起，符合常驻管理面板的预期；真正的关机由 `rtcwake` 调用系统关机流程，不会被该重启策略“救回来”。
- `TimeoutStopSec=10`：给服务进程和关闭流程留出有限时间，避免 stop 卡住。
- `StateDirectory=rtcwake-panel`、`StateDirectoryMode=0750`：systemd 创建并管理 `/var/lib/rtcwake-panel`；后端在独立运行或目录不存在时也会 `mkdir(parents=True)`。
- `UMask=0027`：新文件默认不向其他用户开放；历史临时文件还会显式 chmod `0600`。
- `PrivateTmp=yes`、`ProtectHome=read-only`、`ProtectSystem=full`：缩小可写范围；但服务仍需要读取 `/etc/rtcwake-panel/config.json`、访问 `/dev/rtc0` 并执行 `/usr/sbin/rtcwake`，因此加固项必须结合实际设备和关机路径逐项验证，不能直接套用可能切断设备或执行权限的严格模板。
- `StandardOutput=journal`、`StandardError=journal`、`SyslogIdentifier=rtcwake-panel`：请求日志和子进程错误进入 journal，可用 `journalctl -u rtcwake-panel` 查看。

systemd 不负责定时闹钟本身：RTC alarm 是硬件状态，服务退出后仍然存在；服务重启只影响 HTTP 接口和历史加载，不会自动清除已写入的 alarm。反过来，如果服务启动时历史文件损坏，`_load_history()` 会以空历史继续运行，但不会修复或覆盖损坏文件，直到下一次写入成功。

代码位置：`systemd/rtcwake-panel.service`；后端 `main()` 中的 `serve_forever()` 与 `server_close()`；安装/升级/卸载逻辑在 `install.sh` 的 `install_panel()`、`uninstall_panel()` 和 `wait_for_health()`（安装步骤请以部署文档为准）。

## 10. 二次开发时先看哪里

| 想改什么 | 先读 | 注意 |
|---|---|---|
| 页面布局或交互 | `src/App.vue`、`src/components/*` | 改完必须重新构建 `web/` |
| 新增 API 字段 | `PanelApplication.state()`、`src/api.ts` | 同步 API 文档和前端类型 |
| 修改调度校验 | `PanelRequestHandler._schedule()` | 保持 `delay`/`at` 的整数和范围约束一致 |
| 修改 rtcwake 参数 | `PanelApplication._rtcwake_args()`、`_run_rtcwake()` | 先确认 util-linux 版本支持的 mode/参数 |
| 改关机时序 | `_DETACHED_RTCWAKE`、`_start_detached_rtcwake()` | 不要在请求线程同步等待 `-m off` |
| 改历史格式 | `_load_history()`、`_write_history_locked()` | 保留旧格式读取和原子替换 |
| 改静态目录/缓存 | `_serve_static()`、`_send_file()` | 先验证路径边界和 Vite 哈希命名 |
| 改服务权限 | `systemd/rtcwake-panel.service` | 不要破坏 `/dev/rtc0` 和关机权限 |

需要验证真实 RTC 行为时，请按 `docs/TESTING.md` 的非破坏性检查、`--destructive` 写入检查和真机关机唤醒三层流程执行；架构文档只描述设计，不替代硬件验证。