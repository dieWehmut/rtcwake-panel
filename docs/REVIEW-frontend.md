# rtcwake-panel 前端代码审查报告

- 审查时间：2026-12-01 18:30:00 +08:00（Asia/Shanghai）
- 审查方式：只读静态审查；未修改源码，未执行任何 Git 命令。
- 审查基线：2026-12-01 18:25:44 +08:00 的工作区快照。`src` 文件此后复核至 18:27:59 未发生变化；若主代理继续改动，请以新版本重新核对行号。
- 工具结果：
  - `vue-tsc --noEmit`：通过（exit 0，18:26:42 复跑）。
  - `npm run build`：失败（18:11 执行）。`vue-tsc` 阶段通过，Vite 在加载 CSS 时因 `package.json` 的 UTF-8 BOM 报 `SyntaxError: Unexpected token '﻿'`。
  - 未能完成 Vite/CSS 的完整构建验证，因为构建在 PostCSS 配置解析阶段即中止；CSS 结论仅来自静态审查。

## 覆盖文件清单

| 文件 | 状态 | 备注 |
|---|---|---|
| `docs/API.md` | 已审查 | 后端契约对照基准，138 行 |
| `src/api.ts` | 已审查 | 接口类型与请求封装，137 行 |
| `src/main.ts` | 已审查 | 应用入口 |
| `src/App.vue` | 已审查 | 审查期间出现，已纳入当前版本 |
| `src/components/HistoryTable.vue` | 已审查 | 历史记录 |
| `src/components/HostInfo.vue` | 已审查 | 当前未被 `App.vue` 引用 |
| `src/components/LoginGate.vue` | 已审查 | 登录页 |
| `src/components/QuickActions.vue` | 已审查 | 当前未被 `App.vue` 引用，页面不会渲染 |
| `src/components/ScheduleForm.vue` | 已审查 | 新建计划表单 |
| `src/components/StatusPanel.vue` | 已审查 | 当前计划状态 |
| `src/composables/useNow.ts` | 已审查 | 秒级时钟 composable |
| `src/utils/validation.ts` | 已审查 | 已实现但尚未被组件使用 |
| `src/styles/main.css` | 已审查 | 639 行，静态检查 |
| `index.html` | 已审查 | 入口 HTML 与主题初始化 |
| `package.json` | 已审查 | 构建脚本与依赖 |
| `vite.config.ts` | 已审查 | Vite 构建与代理配置 |
| `tsconfig.json` | 已审查 | TypeScript 严格模式配置 |

## 结论摘要

- **严重：3 项**，其中 1 项当前已实际阻断 `npm run build`。
- **建议：12 项**，涉及接口契约精度、异步状态、表单校验、无障碍、移动端布局和对比度。
- **已确认正确：9 项**。

---

## 严重（会导致构建或运行失败）

### S1. `package.json` 带 UTF-8 BOM，完整构建被阻断

- 位置：`package.json:1`（文件头字节为 `EF BB BF`，即 BOM）。
- 现象：`npm run build` 中 `vue-tsc --noEmit` 已通过，但 Vite 读取 CSS 时搜索 PostCSS 配置，将 `package.json` 当作 JSON 解析并失败：

  ```text
  [vite:css] Failed to load PostCSS config (searchPath: D:/project/rtcwake-panel):
  [SyntaxError] Unexpected token '﻿', "﻿{
    "name"... is not valid JSON
  ```

  因此当前无法生成 `web/` 构建产物，安装后的页面也没有可部署的新构建。
- 修改建议：将 `package.json` 另存为 **UTF-8 无 BOM**，JSON 内容无需变化。可用以下 PowerShell 命令一次性去除 BOM：

  ```powershell
  $path = Join-Path $PWD 'package.json'
  $json = [IO.File]::ReadAllText($path) -replace "^\uFEFF", ""
  [IO.File]::WriteAllText($path, $json, [Text.UTF8Encoding]::new($false))
  ```

  修复后重新执行 `npm run build`，确认 `web/index.html` 与 `web/assets/` 正常生成。

### S2. 轮询请求与登出请求存在竞态，旧响应会覆盖新状态或把用户重新“登录”

- 位置：`src/App.vue:54-67`（`refresh` 无请求代次）、`src/App.vue:107-115`（`onLogout` 在请求完成后才清状态）、`src/App.vue:118-122`（每 5 秒启动新的 `refresh`）。
- 问题：
  1. 上一次 `/api/state` 尚未返回时，下一次轮询可再次发起。若旧请求后返回，它会把较新的 `state` 覆盖成旧数据，倒计时、唤醒计划和历史记录都会回退。
  2. 用户点击退出时，可能仍有一个已带 Cookie 的 `/api/state` 在途；该请求在 `onLogout` 清空 `state` 后成功返回，`refresh` 又会执行 `state.value = ...; authed.value = true`，把登录页重新切回旧数据。若 `/api/logout` 网络失败，问题更稳定复现。
  3. `refresh` 收到 401 时只清 `authed/state`，没有调用 `stopPolling()`，登录页会在后台继续每 5 秒请求 401。
- 修改建议：为刷新加单调递增序号，并在登出时使所有在途请求失效；401 时停止轮询。

  ```ts
  // src/App.vue
  let refreshSeq = 0
  let sessionSeq = 0

  async function refresh() {
    const seq = ++refreshSeq
    const session = sessionSeq
    try {
      const next = await fetchState()
      if (seq !== refreshSeq || session !== sessionSeq) return
      state.value = next
      authed.value = true
    } catch (error) {
      if (seq !== refreshSeq || session !== sessionSeq) return
      if (error instanceof RequestError && error.status === 401) {
        stopPolling()
        authed.value = false
        state.value = null
      } else {
        pushToast('无法读取面板状态', 'error')
      }
    } finally {
      if (seq === refreshSeq) loading.value = false
    }
  }

  async function onLogout() {
    sessionSeq++
    refreshSeq++
    stopPolling()
    authed.value = false
    state.value = null
    try {
      await logout()
    } catch {
      // 本地已退出；不要因为登出接口失败恢复旧会话视图
    }
  }
  ```

### S3. 卸载后仍可能由未完成的刷新重新启动轮询定时器

- 位置：`src/App.vue:132-144`。
- 问题：`onMounted` 和 `onAuthed` 都使用 `refresh().then(startPolling)`。`onBeforeUnmount(stopPolling)` 只能清除**当时已存在**的 interval；若组件在 `refresh()` 完成前卸载，Promise 随后仍会执行 `startPolling()`，新建一个永远没有组件负责清理的定时器，继续请求 `/api/state`。
- 修改建议：增加 `disposed` 标志，并把“刷新后再启动轮询”收敛到一个受保护的函数：

  ```ts
  // src/App.vue（与 S2 的 refreshSeq 配合使用）
  let disposed = false

  async function refreshThenPoll() {
    await refresh()
    if (!disposed && authed.value) startPolling()
  }

  function onAuthed() {
    void refreshThenPoll()
  }

  onMounted(() => {
    const saved = document.documentElement.getAttribute('data-theme')
    theme.value = saved === 'light' ? 'light' : 'dark'
    void refreshThenPoll()
  })

  onBeforeUnmount(() => {
    disposed = true
    refreshSeq++
    stopPolling()
  })
  ```

---

## 建议（改善质量）

### G1. “指定时刻”模式未校验 60 秒至 30 天范围，合法输入框可提交必然被后端拒绝的时间

- 位置：`src/components/ScheduleForm.vue:19-23`、`:40-43`；现有校验工具在 `src/utils/validation.ts:13-19`、`:30-44`，但未被引用。
- 问题：`canSubmit` 对 `mode === 'at'` 只判断 `Boolean(atValue.value)`。用户选择过去时间、当前时间或 30 天后的时间，按钮仍可点击；服务端按 `docs/API.md:88-92` 返回 `BAD_REQUEST`，用户只能看到失败 toast。
- 修改建议：复用已有工具，并用秒级时钟让校验随时间更新：

  ```ts
  import { fromLocalInputValue, validateAt } from '../utils/validation'
  import { useNow } from '../composables/useNow'

  const { now } = useNow(1000)
  const atEpoch = computed(() => fromLocalInputValue(atValue.value))
  const atError = computed(() => {
    if (!atValue.value) return ''
    if (atEpoch.value === null) return '请输入有效的开机时刻'
    return validateAt(atEpoch.value, now.value) ?? ''
  })

  const canSubmit = computed(() => {
    if (props.disabled || props.busy) return false
    if (mode.value === 'delay') return seconds.value >= 60 && seconds.value <= 2592000
    return atError.value === ''
  })
  ```

  在模板的 `datetime-local` 输入下显示 `atError`，并增加 `:aria-invalid="Boolean(atError)"`、`:aria-describedby="'at-error'"`；`buildPayload` 中使用 `atEpoch.value`，为空或 `atError.value` 非空时返回 `null`。

### G2. `ApiError.code` 被定义为可选字符串，没有体现契约中的固定错误码集合

- 位置：`src/api.ts:56-59`；契约错误码表在 `docs/API.md:121-130`。
- 问题：契约列出的 `AUTH_REQUIRED`、`AUTH_INVALID`、`BAD_REQUEST`、`RTC_UNAVAILABLE`、`RTCWAKE_FAILED`、`NOT_FOUND` 均带 `code`，但类型允许省略且允许任意字符串，组件无法获得编译期约束。
- 修改建议：定义联合类型并让 `RequestError` 保留“未知错误”兜底：

  ```ts
  export type ApiErrorCode =
    | 'AUTH_REQUIRED'
    | 'AUTH_INVALID'
    | 'BAD_REQUEST'
    | 'RTC_UNAVAILABLE'
    | 'RTCWAKE_FAILED'
    | 'NOT_FOUND'

  export interface ApiError {
    error: string
    code: ApiErrorCode
  }

  export class RequestError extends Error {
    code: ApiErrorCode | 'UNKNOWN'
    status: number
    constructor(message: string, status: number, code: ApiErrorCode | 'UNKNOWN' = 'UNKNOWN') {
      super(message)
      this.name = 'RequestError'
      this.status = status
      this.code = code
    }
  }
  ```

### G3. 非 JSON 错误响应会让 `JSON.parse` 抛出 `SyntaxError`，丢失 HTTP 状态和错误码

- 位置：`src/api.ts:84-92`。
- 问题：反向代理返回 HTML 502、网关登录页或空响应时，`JSON.parse(text)` 直接抛错，调用方只能显示“请求失败”，无法区分 401/502/超时。这也使 `RequestError` 的契约失效。
- 修改建议：安全解析并保留 HTTP 状态：

  ```ts
  let payload: unknown = {}
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      if (!response.ok) {
        throw new RequestError(`HTTP ${response.status}`, response.status)
      }
      throw new RequestError('服务返回了非 JSON 数据', response.status)
    }
  }

  if (!response.ok) {
    const body = payload as Partial<ApiError>
    throw new RequestError(body.error || `HTTP ${response.status}`, response.status, body.code)
  }
  ```

### G4. 轮询失败时保留旧状态但没有任何“数据已过期”提示，用户仍可基于旧状态操作

- 位置：`src/App.vue:54-64`；模板 `src/App.vue:190-209` 仍直接渲染 `state`，操作按钮仍启用。
- 问题：网络短暂中断时 `refresh` 只弹一次 toast，`state` 保留；五秒后用户看到的是旧倒计时，可能误判闹钟仍生效并执行取消或新建操作。
- 修改建议：记录同步失败状态，显示持久提示并在失败期间禁用有副作用的操作：

  ```ts
  const syncError = ref(false)
  // refresh 成功分支：syncError.value = false
  // 非 401 失败分支：syncError.value = true

  // 模板
  <p v-if="syncError" role="status" class="muted">
    状态更新失败，当前显示的是上次成功获取的数据；操作已暂停。
  </p>
  <ScheduleForm :disabled="!canSchedule || syncError" :busy="busy" @schedule="onSchedule" />
  ```

### G5. `QuickActions.vue` 的关机快捷按钮没有二次确认（当前未接入 App）

- 位置：`src/components/QuickActions.vue:13-17`、`:24-38`；`App.vue:1-15` 未导入该组件，因此当前不会渲染。
- 问题：两个 `action: 'off'` 按钮单击即发出关机计划，和 `ScheduleForm.vue:51-60`、`:126-136` 已有的二次确认行为不一致。若后续接入，误触代价是主机立即关机。
- 修改建议：接入前加入确认状态，仅对 `action === 'off'` 二次确认：

  ```ts
  import { ref } from 'vue'
  const pending = ref<ScheduleRequest | null>(null)

  function run(request: ScheduleRequest) {
    if (request.action === 'off') {
      pending.value = request
      return
    }
    emit('quick', request)
  }

  function confirm() {
    if (pending.value) emit('quick', pending.value)
    pending.value = null
  }
  ```

  模板中用确认区替换直接 emit，并给确认按钮明确的“确认关机”文本。

### G6. 登录错误和 toast 不是 live region，屏幕阅读器可能听不到动态反馈

- 位置：`src/components/LoginGate.vue:41-45`；`src/App.vue:215-218`。
- 问题：Token 错误只是普通 `<p>`，没有与输入框关联；toast 也没有 `aria-live`，动态出现和消失不会被可靠播报。
- 修改建议：

  ```html
  <!-- LoginGate.vue -->
  <input
    id="login-token"
    v-model="token"
    class="input"
    type="password"
    autocomplete="current-password"
    autofocus
    :aria-invalid="Boolean(error)"
    aria-describedby="login-error"
  />
  <p v-if="error" id="login-error" class="muted" role="alert" style="color: var(--danger); font-size: 13px">
    {{ error }}
  </p>

  <!-- App.vue -->
  <div class="toast-layer" aria-live="polite" aria-atomic="true">
    <div v-for="toast in toasts" :key="toast.id" class="toast" :class="`toast--${toast.kind}`">
      {{ toast.text }}
    </div>
  </div>
  ```

### G7. 关机确认区没有对话框语义，也没有把焦点移入确认区

- 位置：`src/components/ScheduleForm.vue:126-136`。
- 问题：确认区出现后焦点仍停在“关机并定时唤醒”按钮，键盘用户要再次 Tab 经过“仅设置闹钟”才到确认按钮；屏幕阅读器也不会获知出现了一个需要确认的危险操作。当前没有焦点陷阱或 Escape 关闭，长表单中容易迷失。
- 修改建议：使用 `alertdialog` 语义，出现时聚焦“取消”按钮，关闭后把焦点还给触发按钮：

  ```html
  <div
    v-if="confirming"
    ref="confirmBox"
    class="card"
    role="alertdialog"
    aria-labelledby="confirm-title"
    aria-describedby="confirm-desc"
    tabindex="-1"
    style="margin-top: 16px; border-color: var(--site-accent)"
  >
    <p id="confirm-title" style="margin: 0 0 14px">
      <strong>确认现在关机？</strong>
    </p>
    <p id="confirm-desc" class="muted">
      机器会在 {{ mode === 'delay' ? `${minutes} 分钟后` : atValue }} 自动开机；关机后本页面会断开。
    </p>
    <div class="actions" style="max-width: 420px">
      <button ref="cancelButton" class="btn" type="button" @click="closeConfirm">取消</button>
      <button class="btn btn--primary" type="button" :disabled="busy || disabled" @click="confirmShutdown">
        确认关机
      </button>
    </div>
  </div>
  ```

  `askShutdown()` 后使用 `await nextTick()` 聚焦 `cancelButton`；`closeConfirm()` 关闭后聚焦原触发按钮；在确认区根节点监听 `keydown.esc` 调用 `closeConfirm()`。

### G8. 历史记录使用无语义的 `div` 网格，屏幕阅读器无法获知列标题与单元格关系

- 位置：`src/components/HistoryTable.vue:30-45`。
- 问题：视觉上是四列表格，但没有 `<table>`、`role="table"`、`columnheader` 或 `cell`。读屏时会连续读出“创建时间 目标 唤醒时刻 状态 2026...”而无法建立列关联；移动端还隐藏第三列，语义进一步缺失。
- 修改建议：最小改动是补 ARIA 表格角色；若允许重构，优先使用原生 `<table>`：

  ```html
  <div class="history" role="table" aria-label="操作记录">
    <div class="history__row history__row--head" role="row">
      <span role="columnheader">创建时间</span>
      <span role="columnheader">目标</span>
      <span role="columnheader">唤醒时刻</span>
      <span role="columnheader">状态</span>
    </div>
    <div v-for="entry in items" :key="entry.id" class="history__row" role="row">
      <span role="cell">{{ formatDateTime(entry.created_at) }}</span>
      <span role="cell">...</span>
      <span role="cell">{{ formatDateTime(entry.target_epoch) }}</span>
      <span role="cell">{{ statusLabel(entry) }}</span>
    </div>
  </div>
  ```

### G9. 900px 以下侧栏不换行，手机宽度会发生横向溢出

- 位置：`src/styles/main.css:592-617`。
- 问题：`.sidebar` 改为 `flex-direction: row`，但品牌、三个导航项、两个按钮和主机名都没有 `flex-wrap`；`.nav` 也强制单行。按现有字号估算，总宽度明显超过 375px/414px 视口，页面会横向滚动，导航可能被裁切。
- 修改建议：在移动断点允许换行，导航独占一行并允许横向滚动：

  ```css
  @media (max-width: 900px) {
    .sidebar {
      flex-wrap: wrap;
      gap: 10px 16px;
    }

    .nav {
      order: 3;
      flex: 1 1 100%;
      overflow-x: auto;
      white-space: nowrap;
    }

    .sidebar__foot {
      margin-left: auto;
      flex-wrap: wrap;
      justify-content: flex-end;
    }
  }

  @media (max-width: 560px) {
    .brand__sub { display: none; }
    .nav__item { white-space: nowrap; }
  }
  ```

### G10. 移动端直接隐藏历史记录的“唤醒时刻”，且剩余三列在双列网格中错位

- 位置：`src/styles/main.css:632-638`；对应结构 `src/components/HistoryTable.vue:31-44`。
- 问题：`nth-child(3)` 同时命中表头“唤醒时刻”和数据行时间，移动端完全看不到目标唤醒时间；隐藏后每行只剩三个子项，却仍使用 `grid-template-columns: 1fr 1fr`，状态会落到第二行左侧，阅读顺序不清晰。
- 修改建议：保留第三列，并把“目标”说明改为整行：

  ```css
  @media (max-width: 900px) {
    .history__row {
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 4px 12px;
      align-items: start;
    }

    .history__row > :nth-child(2) {
      grid-column: 1 / -1;
    }

    .history__row > :nth-child(3) {
      display: block;
    }

    .history__mono {
      min-width: 0;
      overflow-wrap: anywhere;
    }
  }
  ```

### G11. 浅色主题的绿色状态文字和表单边框对比度不足

- 位置：`src/styles/main.css:7`、`:16`、`:26`、`:34`、`:387`、`:395-400`。
- 问题：
  - 浅色主题 `--ok: #1a9e1a` 在白底上的对比度约为 **3.5:1**；`.badge--ok` 使用 11px 常规字重（`:465-478`），低于 WCAG AA 对普通文本 4.5:1 的要求。
  - 浅色主题 `--site-border: rgba(0, 0, 0, 0.1)` 合成为约 `#e6e6e6`，与白底约 **1.25:1**；输入框背景也是白色，仅靠这条边框辨识控件边界，低于非文本控件 3:1 的建议值。深色主题的边框同样偏弱。
  - `.input:focus` 用 18% 透明度的 accent 光晕，视觉上很淡；边框只有 1px。
- 修改建议：为控件单独定义边框色，加深浅色绿色，并增强焦点环：

  ```css
  :root,
  [data-theme="dark"] {
    --site-control-border: #737373;
  }

  :root[data-theme="light"] {
    --ok: #0f7a0f;
    --site-control-border: #767676;
  }

  .input,
  .select,
  .theme-toggle {
    border-color: var(--site-control-border);
  }

  .input:focus,
  .select:focus {
    outline: 2px solid var(--site-accent);
    outline-offset: 2px;
    box-shadow: none;
  }
  ```

### G12. `HostInfo.vue` 对服务端 `timezone` 直接调用 `Intl`，缺少无效时区兜底

- 位置：`src/components/HostInfo.vue:31-46`；服务端 `server/rtcwake_panel.py:119-130` 在 `/etc/timezone` 不存在且无 `TZ` 时可能返回 `datetime.tzname()`（如缩写）。
- 问题：`Intl.DateTimeFormat` 的 `timeZone` 期望 IANA 名称；若服务端返回非标准缩写或空值，构造器可能抛 `RangeError`，使整个主机信息卡渲染失败。该组件当前尚未被 `App.vue` 引用，但接入后会影响主面板。
- 修改建议：先验证时区，失败时回退到浏览器时区，并在界面显示回退说明：

  ```ts
  function safeTimeZone(zone: string): string | undefined {
    try {
      new Intl.DateTimeFormat('zh-CN', { timeZone: zone }).format()
      return zone
    } catch {
      return undefined
    }
  }

  const formatter = new Intl.DateTimeFormat('zh-CN', {
    timeZone: safeTimeZone(state.host.timezone),
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  })
  ```

---

## 已确认正确

### V1. `/api/state` 的核心字段名与可空性一致

- `docs/API.md:21-63` 与 `src/api.ts:1-50` 对照：`host.name/kernel/pve_version/uptime_seconds/now/now_iso/timezone`、`rtc.device/present/alarm_epoch/alarm_iso/alarm_in_seconds/rtc_now`、`rtcwake.path/available`、`permission.root/can_schedule/reason`、`history` 的 `id/created_at/created_iso/mode/action/requested_seconds/target_epoch/target_iso/status/detail` 均同名。`pve_version`、`alarm_epoch`、`alarm_iso`、`alarm_in_seconds`、`rtc_now`、`requested_seconds`、`reason` 均允许 `null`，与契约示例及无闹钟语义一致。

### V2. 请求方法、路径与请求体符合契约

- `src/api.ts:95-113`：`login` 为 `POST /api/login` 且 body `{token}`，`logout` 为 `POST /api/logout`，`fetchState` 为 `GET /api/state`，`schedule` 为 `POST /api/schedule`，`cancel` 为 `POST /api/cancel`；`ScheduleRequest` 在 `src/api.ts:52-54` 正确区分 `delay.seconds` 与 `at.at`，对应 `docs/API.md:10-16`、`:69-112`。

### V3. 无唤醒闹钟时的空值渲染不会产生 `NaN`

- `src/api.ts:14-17` 将相关字段声明为可空；`src/api.ts:115-116` 的 `formatDuration` 对 `null` 返回 `--`；`src/components/StatusPanel.vue:7` 用 `Boolean(alarm_epoch)` 判断活动状态，`:34` 仅在活动时调用 `formatDuration`，`:20` 对 `null` 使用“未设置”。该路径正确。

### V4. 401 错误可被识别并回到登录页

- `src/api.ts:87-90` 将 HTTP 状态和 `code` 放入 `RequestError`；`src/App.vue:58-62` 对 `status === 401` 清空 `authed/state`；`src/components/LoginGate.vue:18-23` 将 401 显示为“Token 不正确”。虽然轮询停止逻辑仍应补上（见 S2），但登录失败的主路径是正确的。

### V5. 表单控件有可访问名称，按钮有可辨识文本

- `src/components/LoginGate.vue:39-42` 使用包裹式 `<label>` 包裹 Token 输入；`src/components/ScheduleForm.vue:81-87`、`:89-100`、`:102-105` 均以 `<label>` 包裹 `select`/`input`；`:117-124`、`:133-134` 的按钮都有明确中文文本，且危险操作有独立确认按钮。`src/App.vue:169-172` 的主题/退出按钮也有可辨识文本。

### V6. 已创建的轮询定时器在正常卸载时会清理

- `src/App.vue:118-129` 的 `stopPolling` 正确判断 `undefined` 并调用 `clearInterval`，`src/App.vue:144` 在 `onBeforeUnmount` 注册了清理；`src/composables/useNow.ts:7-15` 也分别在 `onMounted` 创建、`onBeforeUnmount` 清除秒级时钟。缺口仅在“刷新完成前卸载”这一竞态（见 S3），不是定时器 API 使用错误。

### V7. 未发现会导致 `vue-tsc` 失败的未使用导入或组件类型错误

- 2026-12-01 18:26:42 执行 `node_modules/.bin/vue-tsc.cmd --noEmit`，退出码为 0。
- 抽查 `src/App.vue:2-15`、`src/components/ScheduleForm.vue:2-3`、`src/components/StatusPanel.vue:2-3`、`src/components/HostInfo.vue:2-4`、`src/components/HistoryTable.vue:2`、`src/components/LoginGate.vue:2-3`，导入均被使用；`src/components/QuickActions.vue:2` 的类型导入也用于 `ScheduleRequest` 数组声明。

### V8. 现有 CSS 未发现拼写错误或明显无效属性（静态结论）

- `src/styles/main.css:1-639` 的类名与组件模板使用一致（如 `.shell`、`.card`、`.history__row`、`.field`、`.btn`）；`color-mix()`、`rgb(... / alpha)`、`backdrop-filter` 属于现代浏览器支持的特性，未发现缺少冒号、括号不配对或选择器拼写错误。由于 `package.json` BOM 使 Vite 在 PostCSS 配置阶段中止，未完成实际样式编译，因此本项不能替代修复 S1 后的构建验证。

### V9. 入口、Vite 代理和 TypeScript 严格配置基本合理

- `index.html:2-6` 设置 `lang="zh-CN"`、viewport 和 color-scheme；`index.html:8-17` 在首屏渲染前恢复主题，避免闪烁；`vite.config.ts:4-20` 配置 Vue 插件、`web` 输出目录和 `/api` 到 `127.0.0.1:8787` 的开发代理；`tsconfig.json:2-16` 启用 `strict`、`noEmit` 并包含 Vue 文件，适合 `vue-tsc` 检查。

---

## 最紧急建议

先修复 **S1 `package.json` 的 UTF-8 BOM**：这是当前唯一已通过命令复现、且直接阻断发布构建的问题。修复后重新执行 `npm run build`，再处理 S2/S3 的异步竞态；否则即使类型检查通过，也无法生成可部署的 `web/` 产物。