# LAN Transfer

> 在同一局域网内用浏览器收发文件和消息。Windows 和 macOS 提供独立桌面版，也可联网连接 QQ 机器人，在手机 QQ 和电脑之间双向收发。

## 下载桌面应用

打开 [GitHub Releases](https://github.com/2257413537/LAN-Transfer/releases/latest)，按电脑架构选择文件。桌面应用内置局域网服务，无需另外安装 Python。

| 系统 | 下载文件 | 启动方式 |
| --- | --- | --- |
| Windows 64 位（Intel / AMD） | `LAN-Transfer-windows-x64.exe` | 直接双击。 |
| macOS（Apple 芯片） | `LAN-Transfer-macos-arm64.zip` | 解压后打开 `LAN Transfer.app`。 |
| macOS（Intel 芯片） | `LAN-Transfer-macos-x64.zip` | 解压后打开 `LAN Transfer.app`。 |

发布页的 `SHA256SUMS.txt` 可用于核对下载文件。macOS 发布包使用临时签名，尚未经过 Apple 公证。

如果 macOS 首次打开时提示「Apple 无法验证」，请在核对下载来源和 SHA-256 后点「完成」，到「系统设置 → 隐私与安全性」找到 LAN Transfer，点「仍要打开」并确认。macOS 会为这个 App 保存例外。 [Apple 官方说明](https://support.apple.com/zh-cn/102445)

## v1.3.0 更新

- 在主机界面点「连接QQ」，按向导创建机器人、验证凭证并绑定 QQ 私聊。首次配置无需手动编辑文件或重启应用。
- 手机 QQ 和电脑可以双向收发文字和附件。QQ 收件箱仅在运行 LAN Transfer 的电脑上可见。
- QQ 收件需要电脑联网并保持服务运行。电脑发往 QQ 的单个文件上限为 4 MiB，从 QQ 接收的单个附件上限为 100 MiB。

## 快速上手

### 环境要求

- 从源码运行或自行打包需要 Python 3.10+。

### 安装

```bash
# 克隆仓库
git clone https://github.com/2257413537/LAN-Transfer.git
cd LAN-Transfer

# 安装依赖
pip install -r requirements.txt
```

### 启动

```bash
python server.py
```

在运行服务的电脑上打开 `http://localhost:8080`，点击右上角的「连接设备」。手机窄屏上显示为二维码图标。在另一台尚未配对的设备上，可以扫码自动配对，也可以在浏览器输入「手动连接」下显示的局域网地址，再在网页的「配对码」输入框里填写 8 位数字。配对码 5 分钟内有效，每个码可配对一台设备。已配对的浏览器会直接进入应用。

「全部设备」是所有已配对设备共用的频道。选择单台设备时，只有发送方和接收方能查看对应的消息或下载附件。发送方可以删除自己发出的内容，主机也可以清理共享频道。附件可用容量取决于主机磁盘剩余空间。局域网访问使用 HTTP，请在可信网络上使用。

在电脑上，可以将多个文件和文件夹一起拖进窗口，也可以通过输入框旁的「选文件」和「选文件夹」添加附件。附件会先出现在当前会话的待发送区，点击发送或按 Enter 才开始上传。接收方点击文件夹卡片后可下载 ZIP。要保留空目录，请拖入文件夹，或使用桌面应用的「选文件夹」。上传失败后，可在待发送区重试。

升级前可备份 `data/` 和 `uploads/`。旧设备 ID 曾随设备列表公开，因此其他设备需要重新配对。升级前的共享记录和附件继续可用，旧定向记录保留在原数据目录，其访问仍绑定到原设备 ID。若主机在同一个浏览器和地址保留了旧设备 ID，升级时会恢复该主机身份。

### 桌面应用模式

除了浏览器模式，还可以启动为原生桌面窗口：

```bash
python desktop.py
```

桌面模式会打开一个独立窗口（基于系统 WebView），同时保持局域网内其他设备通过浏览器访问的能力。

重复打开桌面版时，应用会显示已有窗口。在 Mac 上，关闭窗口或按 ⌘Q 时，可选择停止服务并退出，或保留服务在后台运行。应用运行期间，Mac 菜单栏的 LAN Transfer 图标可用来打开窗口或停止服务。将普通文件拖到图标上，会打开桌面窗口并加入当前会话的待发送区。也可以在「设置 → 关闭与退出」修改默认选择。

如果已单独启动新版后台服务，桌面窗口会接入该服务。Mac 版仍会应用退出偏好。如果服务由外部工具管理并自动重启，需要在该工具中停止它。应用版本、GitHub 仓库和下载入口可在「设置 → 关于我们」查看。

### QQ 收件箱

在运行 LAN Transfer 的电脑上点右上角「连接QQ」。按向导打开 [QQ 开放平台](https://q.qq.com/qqbot/openclaw/login.html)，扫码创建机器人，复制 AppID 和 AppSecret，再回 LAN Transfer 点「验证并连接」。连接后，把向导显示的绑定命令发给机器人私聊。界面会在绑定完成后自动更新。

也可以在 LAN Transfer 的 `data` 目录创建 `qq-bot.json`，填入机器人凭证并重启服务。

```json
{"app_id": "你的 AppID", "app_secret": "你的 AppSecret"}
```

源码运行时使用项目里的 `data` 目录。Mac 打包版默认使用 `~/Library/Application Support/LAN Transfer/data`，Windows 打包版使用应用旁边的 `data`。请限制配置文件的访问权限并在本机保存密钥。

绑定成功后，向机器人私聊发送图片或附件，单个附件上限为 100 MiB。电脑需要联网并保持服务运行。浏览器模式下，请在主机用 `localhost` 打开 LAN Transfer，访问「连接QQ」和「QQ 收件箱」。

绑定后，手机 QQ 和电脑的「QQ 收件箱」可以互发文字。QQ 对主动发送有限制。如果电脑端提示 QQ 拒绝发送，先用手机给机器人发一条消息，然后回电脑重试。电脑上发送的文字会出现在同一个机器人私聊中。

从电脑发文件时，在「QQ 收件箱」点「选文件」或拖入文件，再点发送。电脑向 QQ 发送的单个文件暂限 4 MiB，文件夹可以先压缩成 ZIP。文件由 QQ 机器人发到已绑定的私聊。

## 从源码打包

### macOS

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-build.txt
./build-macos.sh
```

生成的 `dist/LAN Transfer.app` 与构建机器的处理器架构一致。macOS 打包版把数据保存到 `~/Library/Application Support/LAN Transfer/`。如果此前是从源码运行，可先退出应用，再把项目中的 `data/` 和 `uploads/` 复制到该目录。

### Windows

```bash
python -m pip install -r requirements.txt -r requirements-build.txt
# 一键打包（首次会自动生成图标）
build.bat
```

可执行文件位于 `dist/LAN Transfer.exe`，数据保存在可执行文件旁的 `data/` 和 `uploads/`。升级前关闭旧版，将新文件放入同一目录。

向 `main` 推送新的 `VERSION` 后，GitHub Actions 会分别构建 Windows x64、macOS Apple 芯片和 macOS Intel 芯片版本。三个构建全部通过后，工作流会创建对应的 Git 标签和 GitHub Release，并上传应用包与 SHA-256 校验文件。

## 功能特性

- **多设备互联** — 支持 Windows、Android、iPad 等任意设备通过浏览器接入
- **实时消息** — 支持共享频道和指定设备发送，接收方实时收到消息和附件
- **QQ 收件箱** — 通过绑定的机器人私聊，在不同网络下双向收发文字和文件
- **附件传输** — 支持批量拖拽、按会话暂存附件、直接发送文件夹及逐项重试。文件大小取决于主机可用空间
- **QR 码连接** — 一键生成二维码，手机扫码即可加入
- **文件管理** — 按日期日历视图浏览，支持按类型筛选
- **批量操作** — 多选后一键复制、批量下载、批量删除
- **Emoji 支持** — 内置 Emoji 选择器，消息更生动
- **全文搜索** — 快速检索历史消息和文件
- **桌面应用** — 提供 Windows 可执行文件和 macOS 应用包
- **零配置** — 自动检测局域网 IP，无需手动填写地址
- **无需安装客户端** — 任何现代浏览器均可使用

## 项目结构

```
.
├── desktop.py          # 桌面应用入口（pywebview）
├── server.py           # 后端服务（aiohttp + WebSocket）
├── qq_bot.py           # QQ 机器人连接与消息收发
├── build.bat           # Windows 打包脚本
├── build-macos.sh      # macOS 打包脚本
├── generate_icon.py    # 应用图标生成工具
├── requirements.txt    # Python 依赖
├── public/
│   ├── index.html      # 前端页面
│   ├── app.ico         # 应用图标
│   ├── app.js          # 前端逻辑
│   ├── icons.svg       # 本地图标
│   └── style.css       # 样式
└── data/               # 运行时数据（设备列表、消息记录）
```

## 技术栈

- **后端**: Python / aiohttp / WebSocket / pywebview
- **前端**: 原生 HTML + CSS + JavaScript
- **打包**: PyInstaller
- **界面**: Material 3 Expressive、本地 SVG 图标

## 贡献指南

欢迎提交 Issue 和 Pull Request！

### 提交 PR

1. Fork 本仓库
2. 创建特性分支：`git checkout -b feature/your-feature`
3. 提交更改：`git commit -m "feat: add your feature"`
4. 推送分支：`git push origin feature/your-feature`
5. 创建 Pull Request

### 提交规范

使用 [Conventional Commits](https://www.conventionalcommits.org/) 风格：

- `feat:` 新功能
- `fix:` 修复 Bug
- `docs:` 文档更新
- `style:` 代码格式调整（不影响逻辑）
- `refactor:` 重构

### 测试要求

- 提交前确保 `python server.py` 能正常启动，并运行 `python -m unittest discover -s tests -v`
- 新功能请在 PR 描述中说明测试步骤
- 如修复 Bug，请描述复现方法和修复方案

## 许可证

本项目基于 [MIT License](LICENSE) 开源。
