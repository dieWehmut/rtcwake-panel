# 安全说明

## 报告漏洞

请通过 GitHub Security Advisory 提交私密报告，或发送邮件至 [diesehnsucht0@gmail.com](mailto:diesehnsucht0@gmail.com)。请不要在公开 issue 中披露尚未修复的漏洞。

## 部署安全建议

- 面板以 root 运行，具有较高系统权限，应放在内网或 VPN 后，仅允许受信任的客户端访问。
- token 应通过 HTTPS 传输，推荐使用反向代理配置 TLS，避免通过明文 HTTP 发送 token。
- `rtcwake -m off` 会真正关机，不要将面板暴露给不受信任的网络，以免被恶意触发关机。

## Token 轮换

1. 修改 `/etc/rtcwake-panel/config.json` 中的 token。
2. 执行 `systemctl restart rtcwake-panel` 使新配置生效。
3. 更新所有客户端保存的 token。

## 会话失效

`POST /api/logout` 除了让浏览器删除 Cookie，还会把当前会话签名写入服务端内存吊销表。
之后即使重放旧的 Cookie，接口也会返回 401。

吊销表随服务重启清空，旧 Cookie 仍受 12 小时有效期约束。轮换 token 会让所有已有
会话立即失效，因为签名密钥就是 token 本身。
