# Antigravity 中文界面补丁 (`antigravity-zh`)

将 **Google Antigravity 桌面端（macOS）** 的英文界面汉化为简体中文的轻量级项目。

- **零外部依赖**：仅使用 macOS 自带 `python3`，无需安装 Node.js 或任何第三方包。
- **高覆盖率**：基于当前版本（`2.35.2`）前端代码直接提取并翻译 **2,459 条界面词条** + **65 条动态文本规则**（如 `5m ago` → `5 分钟前`、`Thought for 12s` → `思考了 12 秒`、`3 files changed` → `3 个文件已更改` 等）。
- **无侵入 & 可一键还原**：不修改任何业务逻辑与后端二进制，只向渲染进程 `preload.js` 注入轻量 DOM 翻译器；安装前自动按版本号备份原始 `app.asar` 与 `Info.plist`。
- **安全保护**：自动跳过代码块、终端、输入框、富文本编辑器与对话 Markdown 正文，避免误翻译代码或聊天内容。

---

## 目录结构

```text
antigravity-zh/
├── agzh.py                  # 主控命令行工具（安装 / 还原 / 构建 / 提取 / 合并）
├── src/
│   └── translator.js        # 注入到渲染进程的轻量 MutationObserver 翻译运行时
├── locales/
│   ├── zh-CN.json           # 简体中文词典（2,459 条）
│   └── patterns.json        # 动态数字/时间/状态文本正则规则（65 条）
├── tools/
│   ├── asar.py              # 纯 Python ASAR 读写与完整性校验库
│   └── extract_strings.py   # 从 Antigravity 前端 bundle 提取候选界面字符串
├── backups/                 # 自动生成：按版本存放原始 app.asar 与 Info.plist
└── build/                   # 自动生成：build / extract 的输出目录
```

---

## 快速使用

### 1. 查看当前状态

```bash
cd antigravity-zh
python3 agzh.py status
```

### 2. 安装中文补丁

> 请先完全退出 Antigravity（`⌘Q`）。

```bash
python3 agzh.py install --resign
```

- 首次安装会自动将官方原始文件备份到 `backups/<版本号>/`。
- **关于 `--resign`**：Antigravity 开启了 Electron 的 `ElectronAsarIntegrity` 校验；`agzh.py` 会同步更新 `Info.plist` 中的 ASAR 哈希，加上 `--resign` 会对应用做本地 ad-hoc 重签名以通过 macOS 完整性检查。首次打开若弹出钥匙串访问提示，选择“始终允许”即可。
- **若提示权限不足（`PermissionError`）**：macOS 会保护 `/Applications/` 下的签名应用。请前往：
  **系统设置 → 隐私与安全性 → App 管理（App Management）**，为正在使用的终端（Terminal / iTerm2）开启权限后重试。

### 3. 还原为官方英文版

退出 Antigravity 后执行：

```bash
python3 agzh.py restore --resign
```

---

## 应用内快捷键

安装补丁并打开 Antigravity 后，可使用以下快捷键：

| 快捷键 | 功能 |
| :--- | :--- |
| `Ctrl + Option + Shift + L` (`⌃⌥⇧L`) | 一键切换 中文 / 英文 界面（自动刷新） |
| `Ctrl + Option + Shift + C` (`⌃⌥⇧C`) | 将当前会话中遇到的**未翻译英文文本**以 JSON 格式复制到剪贴板，便于补充词典 |

---

## 升级版本与补充词典

当 Antigravity 官方更新版本后，原始 `app.asar` 会被覆盖，只需重新执行：

```bash
# 1. 提取新版本中新增的未翻译字符串 → 生成 locales/untranslated.json
python3 agzh.py extract

# 2. 填写 locales/untranslated.json 中的中文翻译，然后合并进主词典
python3 agzh.py merge

# 3. 重新打补丁
python3 agzh.py install --resign
```

如果只想测试打包结果而不修改 `/Applications/Antigravity.app`，可以运行：

```bash
python3 agzh.py build
```

会在 `build/app.asar` 生成打好补丁的归档文件。

---

## 工作原理

1. **前端界面位置**：Antigravity 的主窗口加载本地 `language_server` 提供的 Web UI，但每个窗口都会先加载 `app.asar` 内的 `dist/preload.js`。
2. **运行时汉化**：`agzh.py` 通过纯 Python 的 `tools/asar.py` 将 `src/translator.js` 连同 `locales/zh-CN.json`、`locales/patterns.json` 打包并追加到 `dist/preload.js` 末尾，并重新计算 ASAR 块级 SHA-256 与头部哈希，写入 `Info.plist` 的 `ElectronAsarIntegrity`。
3. **DOM 翻译策略**：`translator.js` 在页面加载后使用 `TreeWalker` 与 `MutationObserver` 对文本节点和 `placeholder` / `title` / `aria-label` 做精确词典匹配与正则匹配，保留首尾空白，并跳过 `<code>`、`<pre>`、`<textarea>`、`.monaco-editor`、`.xterm`、`.prose` 等区域。
