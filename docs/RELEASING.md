# 发布与回滚

本文说明 rtcwake-panel 的版本号规范、打 tag、GitHub Actions 发布流程、产物内容、校验和与回滚步骤。发布工作流位于 `.github/workflows/release.yml`。

## 版本号规范

采用 [Semantic Versioning 2.0.0](https://semver.org/lang/zh-CN/)：

| 类型 | 格式 | 示例 |
|---|---|---|
| 正式版 | `vMAJOR.MINOR.PATCH` | `v1.2.3` |
| 预发布 | `vMAJOR.MINOR.PATCH-<prerelease>` | `v1.2.3-rc.1` |

- tag 必须带 `v` 前缀；工作流只接受 `vMAJOR.MINOR.PATCH` 或 `vMAJOR.MINOR.PATCH-<prerelease>`。
- MAJOR：不兼容变更，例如配置格式、API 语义或安装目录布局变化。
- MINOR：向后兼容的新功能。
- PATCH：向后兼容的缺陷修复。
- 预发布后缀建议使用 `rc.N` 或 `beta.N`，不要包含空格、斜杠等字符。带 `-` 的 tag 会被自动标记为 GitHub prerelease。
- `package.json` 中的 `version` 应与 tag 去掉 `v` 后的值一致，避免包版本与 Release 版本漂移。
- 已发布的 tag 和 Release 资产不应删除、移动或覆盖；需要修复时发布新的 PATCH 版本。

## 发布前检查

1. `main` 分支的 CI 已通过（前端构建、Python 语法、安装脚本检查）。
2. 本地工作区干净，并与远端同步。
3. `package.json` 的 `version` 与计划发布的版本一致。
4. 确认目标 tag 尚不存在。

```bash
git switch main
git pull --ff-only
git status --short
git tag --list 'v1.2.3'
```

`git status --short` 应无输出，`git tag --list` 不应显示同名 tag。

## 打 tag 并触发发布

```bash
git tag -a v1.2.3 -m "rtcwake-panel v1.2.3"
git push origin v1.2.3
```

推送 `v*` tag 会触发 `.github/workflows/release.yml`。也可以在 Actions 页面手动运行 `Release` 工作流，并填写一个已存在的 tag：

```bash
gh workflow run release.yml --ref main -f tag=v1.2.3
```

手动触发时 tag 必须已经存在，工作流会按该 tag 检出源码。

## 工作流执行内容

1. 校验 tag 格式。
2. 检出 tag 对应的源码。
3. 使用 Node.js 20 执行 `npm ci` 和 `npm run build`，前端输出到 `web/`。
4. 检查 `server/`、`web/`、`install.sh`、`systemd/`、`README.md`、`LICENSE` 均存在。
5. 生成 `rtcwake-panel-<tag>.tar.gz` 和对应的 `.sha256` 校验文件。
6. 通过 `softprops/action-gh-release` 创建或更新 GitHub Release，并上传两个资产。

工作流使用仓库内置的 `GITHUB_TOKEN`（`permissions: contents: write`），无需额外 secret。若组织禁用了 Actions 写权限，需要在仓库 Settings → Actions → General 中允许工作流读写仓库内容。

## 产物内容

每次发布包含两个资产：

- `rtcwake-panel-v1.2.3.tar.gz`
- `rtcwake-panel-v1.2.3.tar.gz.sha256`

压缩包内有一个与 tag 同名的顶层目录：

```text
rtcwake-panel-v1.2.3/
├── server/
│   └── rtcwake_panel.py
├── web/
│   ├── index.html
│   ├── favicon.svg
│   ├── robots.txt
│   └── assets/
├── install.sh
├── systemd/
│   └── rtcwake-panel.service
├── README.md
└── LICENSE
```

`web/` 是 `npm run build` 生成的静态前端，`server/` 是 Python 后端。`install.sh` 会从当前目录读取这些内容并安装到 `/opt/rtcwake-panel`。

## 校验和

每个 Release 同时提供 sha256 校验文件。下载后在同一目录执行：

```bash
VERSION=v1.2.3
BASE_URL="https://github.com/dieWehmut/rtcwake-panel/releases/download/${VERSION}"
curl -fLO "${BASE_URL}/rtcwake-panel-${VERSION}.tar.gz"
curl -fLO "${BASE_URL}/rtcwake-panel-${VERSION}.tar.gz.sha256"
sha256sum -c "rtcwake-panel-${VERSION}.tar.gz.sha256"
```

预期输出：

```text
rtcwake-panel-v1.2.3.tar.gz: OK
```

也可以手动比对：

```bash
sha256sum "rtcwake-panel-${VERSION}.tar.gz"
cat "rtcwake-panel-${VERSION}.tar.gz.sha256"
```

两行中的哈希必须一致。校验失败时不要解压或安装，应重新下载并检查下载来源。

macOS 本地校验可用：

```bash
shasum -a 256 -c "rtcwake-panel-${VERSION}.tar.gz.sha256"
```

## 安装发布包

```bash
tar -xzf "rtcwake-panel-${VERSION}.tar.gz"
cd "rtcwake-panel-${VERSION}"
sudo ./install.sh
```

安装后验证：

```bash
systemctl is-active rtcwake-panel
curl -fsS http://127.0.0.1:8787/api/health
```

## 回滚

发布资产不可变，回滚就是把上一版发布包重新安装到主机，而不是移动 tag 或覆盖 Release。

### 1. 准备回滚版本

```bash
ROLLBACK=v1.2.2
BASE_URL="https://github.com/dieWehmut/rtcwake-panel/releases/download/${ROLLBACK}"
curl -fLO "${BASE_URL}/rtcwake-panel-${ROLLBACK}.tar.gz"
curl -fLO "${BASE_URL}/rtcwake-panel-${ROLLBACK}.tar.gz.sha256"
sha256sum -c "rtcwake-panel-${ROLLBACK}.tar.gz.sha256"
```

### 2. 暂停可能自动关机的任务

如果使用了固定周期 timer，先停掉，避免回滚过程中触发关机：

```bash
sudo systemctl disable --now rtcwake-cycle.timer 2>/dev/null || true
sudo sh -c 'echo 0 > /sys/class/rtc/rtc0/wakealarm'
```

### 3. 重新安装旧版本

```bash
tar -xzf "rtcwake-panel-${ROLLBACK}.tar.gz"
cd "rtcwake-panel-${ROLLBACK}"
sudo ./install.sh
```

`install.sh` 会保留 `/etc/rtcwake-panel/config.json` 中的 token 与配置，并重启服务。安装后验证：

```bash
systemctl is-active rtcwake-panel
curl -fsS http://127.0.0.1:8787/api/health
```

### 4. 恢复配置与历史（按需）

如果新版本修改了配置格式或历史文件，需要恢复升级前的备份。备份与恢复步骤见 [DEPLOY.md](DEPLOY.md) 的「升级」和「回滚」章节。关键文件：

- `/etc/rtcwake-panel/config.json`
- `/var/lib/rtcwake-panel/history.json`

恢复前先执行 `sudo systemctl stop rtcwake-panel`，恢复后检查文件权限（`600 root:root`）再启动服务。

### 5. 发布层面的回滚

如果某个 Release 本身有问题：

- 不要删除或移动已发布的 tag。
- 在 GitHub Release 页面标注问题，并尽快发布新的 PATCH 版本。
- 如果资产上传不完整，可在 Actions 中重新运行失败的 Release 工作流；它会更新同一个 Release 并重新上传资产。

## 常见问题

### 工作流报 “Invalid release tag”

tag 不符合 `vMAJOR.MINOR.PATCH` 或 `vMAJOR.MINOR.PATCH-<prerelease>`。仅在尚未发布 Release 时，可以删除错误 tag 后重新打 tag：

```bash
git tag -d v1.2.3
git push origin :refs/tags/v1.2.3
```

### Release 已存在但资产缺失

重新运行对应 tag 的 Release 工作流。`softprops/action-gh-release` 会更新已有 Release 并上传缺失资产。

### `npm ci` 失败

确认 `package-lock.json` 已提交且与 `package.json` 一致。本地可执行 `npm ci` 复现；不要用 `npm install` 生成的新 lockfile 直接发布。