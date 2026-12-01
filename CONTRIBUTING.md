# 贡献指南

## 环境准备

- Node.js 20 或更高版本
- Python 3.9 或更高版本

## 开发命令

在项目根目录执行以下命令：

```bash
npm install
npm run dev
```

`npm run dev` 启动前端开发服务器并支持热更新。另开终端启动后端：

```bash
python3 server/rtcwake_panel.py
```

构建前端生产文件到 `web/`：

```bash
npm run build
```

## 提交规范

提交信息使用 `feat:`、`fix:`、`docs:` 或 `test:` 前缀，并简要说明变更。一个 commit 只做一件事，避免混入无关修改。

## PR 流程

1. 从最新主分支创建功能分支，并完成必要的本地验证。
2. 按提交规范拆分 commit，推送分支并创建 Pull Request。
3. 在 PR 中说明变更内容、影响范围和验证方式，根据 review 意见更新。

## 报告 Bug

请通过 GitHub Issue 报告问题，描述复现步骤、预期行为和实际行为，并附上：

- PVE 版本（可执行 `pveversion -v`）
- 内核版本（可执行 `uname -a`）
- `/sys/class/rtc/rtc0/wakealarm` 的状态（可执行 `cat /sys/class/rtc/rtc0/wakealarm`）

请同时提供相关日志，并在提交前移除 token 等敏感信息。
