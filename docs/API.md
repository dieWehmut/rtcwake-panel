# rtCWake Panel API 契约 v1

服务端为单文件 Python 3 标准库 HTTP 服务，默认监听 `0.0.0.0:8787`。
所有响应为 `application/json; charset=utf-8`，时间戳统一使用 Unix 秒。

## 鉴权

服务启动时从 `/etc/rtcwake-panel/config.json` 读取 `token`。

- `POST /api/login` 请求体 `{"token": "<token>"}`
  - 成功 204，并在响应头写入
    `Set-Cookie: rtw_session=<hmac>; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800`
  - 失败 401 `{"error":"invalid token","code":"AUTH_INVALID"}`
- `POST /api/logout` 清除 Cookie 并在服务端吊销当前会话签名，204
  - 吊销记录保存在内存中，服务重启后清空；轮换 token 会让所有旧会话立即失效
- 除 `/api/login`、`/api/health` 与静态资源外，其余接口都要求有效 Cookie，
  或请求头 `X-Panel-Token: <token>`。
- 未通过鉴权返回 401 `{"error":"unauthorized","code":"AUTH_REQUIRED"}`

## GET /api/state

```json
{
  "host": {
    "name": "pve",
    "kernel": "6.17.13-2-pve",
    "pve_version": "pve-manager/9.1.7",
    "uptime_seconds": 3600,
    "now": 1764600000,
    "now_iso": "2026-12-01T16:00:00+08:00",
    "timezone": "Asia/Shanghai"
  },
  "rtc": {
    "device": "/dev/rtc0",
    "present": true,
    "alarm_epoch": 1764600300,
    "alarm_iso": "2026-12-01T16:05:00+08:00",
    "alarm_in_seconds": 300,
    "rtc_now": 1764600000
  },
  "rtcwake": {
    "path": "/usr/sbin/rtcwake",
    "available": true
  },
  "permission": {
    "root": true,
    "can_schedule": true,
    "reason": null
  },
  "history": [
    {
      "id": "6f1c2a",
      "created_at": 1764600000,
      "created_iso": "2026-12-01T16:00:00+08:00",
      "mode": "delay",
      "action": "off",
      "requested_seconds": 300,
      "target_epoch": 1764600300,
      "target_iso": "2026-12-01T16:05:00+08:00",
      "status": "armed",
      "detail": "rtcwake -m off -s 300"
    }
  ]
}
```

`alarm_epoch` 为 `null` 表示当前没有生效的唤醒闹钟。
`history` 最多返回最近 50 条，按 `created_at` 倒序。

## POST /api/schedule

请求体

```json
{ "mode": "delay", "seconds": 300, "action": "off" }
```

或

```json
{ "mode": "at", "at": 1764603600, "action": "off" }
```

- `mode=delay` 时使用 `rtcwake -m <action> -s <seconds>`
- `mode=at` 时使用 `rtcwake -m <action> -t <epoch>`
- `action=off` 表示写入闹钟后立即关机
- `action=no` 表示只写闹钟，机器继续运行

校验规则

- `seconds` 为整数，范围 60 到 2 592 000（30 天）
- `at` 必须大于当前时间 60 秒且不超过 30 天
- 缺少 RTC 设备或非 root 时返回 409 `{"error":"...","code":"RTC_UNAVAILABLE"}`

成功返回 202

```json
{ "id": "6f1c2a", "message": "已设置 300 秒后唤醒并关机", "target_epoch": 1764600300 }
```

`action=off` 时服务端先返回 202，再延迟约 1.5 秒执行关机，
让浏览器能收到响应并展示"正在关机"状态。

失败返回 500 `{"error":"rtcwake 失败: ...","code":"RTCWAKE_FAILED"}`

## POST /api/cancel

清除唤醒闹钟，等价于 `rtcwake -m no -t <now>`。

```json
{ "message": "已清除唤醒闹钟" }
```

## GET /api/history

需要鉴权。返回最近 50 条调度记录，按时间倒序，便于脚本或外部系统直接读取。
`GET /api/state` 也会内嵌同一份 `history` 数组。

```json
{
  "items": [
    {
      "id": "a96db0",
      "created_at": 1796123364,
      "created_iso": "2026-12-01T19:09:24+08:00",
      "mode": "delay",
      "action": "off",
      "requested_seconds": 300,
      "target_epoch": 1796123664,
      "target_iso": "2026-12-01T19:14:24+08:00",
      "status": "armed",
      "detail": "/usr/sbin/rtcwake -m off -s 300"
    }
  ],
  "count": 1
}
```

## GET /api/health

无需鉴权，用于安装脚本自检。

```json
{ "ok": true, "version": "1.0.0", "rtc": true, "root": true }
```

## 错误码约定

| code | HTTP | 含义 |
|---|---|---|
| AUTH_REQUIRED | 401 | 未登录 |
| AUTH_INVALID | 401 | token 错误 |
| BAD_REQUEST | 400 | 参数校验失败 |
| RTC_UNAVAILABLE | 409 | 没有 RTC 设备或权限不足 |
| RTCWAKE_FAILED | 500 | rtcwake 执行失败 |
| NOT_FOUND | 404 | 路由不存在 |

## 静态资源

- `/` 与 `/index.html` 返回构建产物 `web/index.html`
- `/assets/*` 返回 `web/assets/*`
- 未匹配且不带 `/api/` 前缀的路径回落到 `index.html`，支持前端路由
