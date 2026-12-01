# 面板截图

截图用于 README 的界面预览，帮助部署前确认登录页、主面板、唤醒计划和操作记录。`03-schedule.png` 和 `04-history.png` 会滚动到对应区域后截取当前视口。脚本只登录和读取页面，不提交唤醒计划或执行关机操作。

## 生成截图

面板需要已经运行并可从本机访问。在仓库根目录执行：

```powershell
$SecureToken = Read-Host 'Panel token' -AsSecureString
$Token = [System.Net.NetworkCredential]::new('', $SecureToken).Password
.\scripts\screenshot.ps1 -Url 'http://192.168.10.2:8787' -Token $Token
Remove-Variable Token, SecureToken
```

也可以直接调用 Python：

```powershell
python scripts/screenshot.py --url 'http://192.168.10.2:8787' --token $Token --out docs/screenshots/
```

输出目录默认是 `docs/screenshots`，会自动创建。PowerShell 封装可通过 `-Out` 指定其他目录，Python 对应参数为 `--out`。

| 文件 | 内容 | 生成条件 |
|---|---|---|
| `01-login.png` | 登录页 | 始终生成 |
| `02-dashboard.png` | 登录后的主面板 | 提供 token |
| `03-schedule.png` | 新建唤醒计划区域 | 提供 token |
| `04-history.png` | 操作记录区域 | 提供 token |

仅生成登录页：

```powershell
.\scripts\screenshot.ps1 -Url 'http://192.168.10.2:8787'
```

所有截图使用 1440×900 CSS 像素视口、2 倍设备像素比，PNG 实际尺寸为 2880×1800。

## 浏览器依赖

脚本优先使用 Playwright，其次使用 Selenium。两者都未安装时会退出并提示：

```text
请安装 playwright：pip install playwright && playwright install chromium
```

脚本不会自动安装 Python 包或浏览器。手动准备 Playwright：

```powershell
pip install playwright
playwright install chromium
```

Selenium 模式需要本机已有可用的 Chrome/Chromium 与 ChromeDriver 环境。

## 在 README 中引用

将确认可公开的图片保留在 `docs/screenshots` 后，可在 README 使用相对链接：

```markdown
![定时开机面板主界面](docs/screenshots/02-dashboard.png)

<details>
<summary>更多界面截图</summary>

![登录页](docs/screenshots/01-login.png)
![新建唤醒计划](docs/screenshots/03-schedule.png)
![操作记录](docs/screenshots/04-history.png)

</details>
```

## 敏感信息检查

登录页截图应在输入 token 之前生成，其他截图通过登录后的会话 Cookie 获取。正常页面不会显示 token，但仍需检查截图中的主机名、IP、计划时间和操作记录，避免公开内部信息。

- 优先使用 `Read-Host -AsSecureString`，不要把真实 token 写入文档、命令行或 PowerShell 历史。
- 不要提交包含真实 token 的终端截图、命令记录、调试日志或浏览器存储导出。
- 发布前逐张检查最终 PNG。已有截图被覆盖前也应确认其内容是否适合公开。
- 如果 token 曾出现在截图、日志或提交历史中，应立即更换 token，并清理公开产物。
- 仅截登录页可不提供 token，脚本不会发起登录请求。