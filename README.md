# MacPack

**版本：0.1.0** · Apple Silicon (arm64) · Python 3.11+

> 将任意 Python 项目一键打包为可在 Apple Silicon Mac 上直接运行的 `.app` / `.dmg`，无需目标机器安装 Python。

---

## 为什么选 MacPack？

| 特性 | MacPack | PyInstaller | py2app | Nuitka |
|------|:-------:|:-----------:|:------:|:------:|
| 零配置上手（两行 toml 即可打包） | ✅ | ❌ 需要 spec 文件 | ❌ 需要 setup.py | ❌ 编译参数复杂 |
| 输出标准 `.dmg`（双击安装） | ✅ | ❌ 仅 `.app` | ❌ 仅 `.app` | ❌ 仅可执行文件 |
| Apple Silicon (arm64) 原生支持 | ✅ 专为 arm64 设计 | ⚠️ 需要手动指定 | ⚠️ 需要手动指定 | ✅ |
| 嵌入独立 Python 解释器（不依赖系统 Python） | ✅ python-build-standalone | ✅ | ✅ | ✅（编译为机器码）|
| 打包后可热更新密钥（无需重新打包） | ✅ `macpack env set` | ❌ | ❌ | ❌ |
| Flask/FastAPI 服务器一键打包（自动打开 Terminal+浏览器） | ✅ | ⚠️ 手动配置 | ❌ | ⚠️ 手动配置 |
| 崩溃时自动弹窗显示错误（Finder 双击启动） | ✅ | ❌ | ❌ | ❌ |
| 打包前一键体检（`macpack check all`） | ✅ | ❌ | ❌ | ❌ |
| 依赖自动排除开发工具（pytest/ruff/mypy 等） | ✅ | ⚠️ 手动配置 | ⚠️ 手动配置 | ✅ |
| DMG 压缩率 | ~65% | — | — | — |

> MacPack 专注于一件事：**让 Python 开发者以最低摩擦把项目交付给 Mac 用户**，而不是让用户去安装 Python。

---

## 目录

- [设计思路](#设计思路)
- [项目结构](#项目结构)
- [快速开始](#快速开始)
- [配置文件详解](#配置文件详解)
- [各模块说明](#各模块说明)
- [错误处理规范](#错误处理规范)
- [体积优化策略](#体积优化策略)
- [内存管理](#内存管理)
- [已知限制](#已知限制)
- [开发指南](#开发指南)

---

## 快速上手

### 1. 安装 macpack

```bash
pip install macpack
```

安装后，如果提示 `command not found: macpack`，需要将 pip 用户安装路径加入 PATH：

```bash
# macOS 通常是这个路径（根据你的 Python 版本调整）
export PATH="$HOME/Library/Python/3.12/bin:$PATH"

# 添加到 ~/.zshrc 使其永久生效
echo 'export PATH="$HOME/Library/Python/3.12/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
```

---

### 2. 在项目中创建 macpack.toml

在你的 Python 项目根目录创建 `macpack.toml`：

```toml
[app]
name = "MyApp"       # 打包后的 .app 名称
entry = "main.py"    # 入口文件

[build]
output_dir = "./dist"
```

---

### 3. 管理密钥和环境变量

macpack 提供两种方式注入环境变量，推荐将密钥**完全放在代码库之外**。

#### 方式 A：`.env` 文件（推荐，密钥不进代码库）

在项目根目录创建 `.env` 文件（**已自动被 `.gitignore` 排除**）：

```bash
# .env（不要提交到 git）
MY_API_KEY=your-secret-key-here
DATABASE_URL=postgresql://localhost/mydb
```

macpack 在打包时会自动读取此文件，将变量注入 bundle。

> **如果变量不存在会怎样？** 如果你的代码中用了 `os.environ["MY_API_KEY"]`，
> 而打包时忘记设置，程序启动时会报 `KeyError: 'MY_API_KEY'`。
> 建议在代码中提供明确的错误提示：
> ```python
> import os
> api_key = os.environ.get("MY_API_KEY")
> if not api_key:
>     raise RuntimeError(
>         "缺少环境变量 MY_API_KEY。\n"
>         "请运行：macpack env set MY_API_KEY <your-key> --app /path/to/MyApp.app"
>     )
> ```

#### 方式 B：打包后手动注入（给用户使用）

如果你要把 `.app` 分发给别人，对方可以自己设置密钥，**无需重新打包**：

```bash
# 查看当前注入的变量
macpack env show --app /path/to/MyApp.app

# 设置一个变量
macpack env set MY_API_KEY "your-secret-key" --app /path/to/MyApp.app
```

也可以直接编辑 bundle 内的文件：
```
MyApp.app/Contents/Resources/.env.sh
```

#### 方式 C：macOS 系统环境变量

对于已部署的应用，也可以通过 macOS 系统级环境变量传入（`launchctl setenv` 或 `~/.zshrc`）。但此方式对普通用户门槛较高，建议配合 **方式 B** 提供明确的操作指引。

---

### 4. 打包

```bash
cd your-python-project/
macpack build
```

输出文件在 `./dist/MyApp.dmg`，双击即可安装。

> **首次运行提示：** macOS 对未签名的 app 会弹出安全提示。
> 用户需右键点击 app → "打开" → 在弹窗中点击"打开"，之后不再提示。

---

### 5. Flask / FastAPI / 服务器类应用

如果你的项目启动一个 HTTP 服务（Flask、FastAPI、Django 等），在 `macpack.toml` 中声明：

```toml
[app]
name = "MyWebApp"
entry = "app.py"
type = "server"    # 告知 macpack 这是一个服务器应用
port = 5000        # 自动打开浏览器的端口（默认 5000）
```

macpack 生成的启动脚本会：
1. **从 Finder 双击启动时**：自动打开 Terminal.app 窗口运行服务器
2. **服务器启动约 2 秒后**：自动在浏览器打开 `http://localhost:5000`

用户双击 `.app` 文件，Terminal 自动弹出，浏览器自动打开，零操作。

---

### 6. 其他常见项目类型

| 项目类型 | macpack 表现 | 备注 |
|----------|-------------|------|
| 脚本（无界面，执行完退出） | `type = "script"`（默认） | 双击后无界面，看不到输出 |
| 数据处理 / 定时任务 | `type = "script"` | 建议配合 macOS 日志查看输出 |
| Flask / FastAPI | `type = "server"` | 自动打开 Terminal + 浏览器 |
| 命令行工具（需要终端） | `type = "server"` | 借用 server 模式打开 Terminal |

> **注意：** GUI 框架（Tkinter、PyQt、wxPython 等）目前不在支持范围内。

---

## macpack.toml 配置完整参考

在项目根目录创建 `macpack.toml`，这是 macpack 的唯一配置文件。以下列出所有支持的参数。

> **校验提示：** macpack 在打包前会完整校验配置文件。如果有任何参数填写错误，会立即输出清晰的报错信息，并告诉你应该怎么写，不会在打包途中才失败。

---

### `[app]` — 应用基本信息

```toml
[app]
name    = "MyApp"          # 必填：应用名称，出现在 Finder、Dock、标题栏
version = "1.0.0"          # 可选：版本号，默认 "1.0.0"
entry   = "main.py"        # 可选：入口文件，默认 "main.py"，相对于项目根目录
icon    = "assets/icon.icns"  # 可选：应用图标，支持 .icns 或正方形 .png
bundle_id = "com.example.myapp"  # 可选：Bundle ID，默认 com.macpack.{name}
type    = "script"         # 可选："script"（默认）或 "server"（Flask/FastAPI 等）
port    = 5000             # 可选：server 模式自动打开浏览器的端口，默认 5000
```

**逐项说明：**

| 参数 | 必填 | 默认值 | 说明 |
|------|------|--------|------|
| `name` | **是** | 无 | 应用名称。只能含字母、数字、空格和连字符。 |
| `version` | 否 | `"1.0.0"` | 遵循 `X.Y.Z` 格式，写入 Info.plist。 |
| `entry` | 否 | `"main.py"` | 入口文件，相对于项目根目录。 |
| `icon` | 否 | 自动生成 | 支持 `.icns`（推荐）/ `.png`（正方形，建议 1024×1024px）/ `.ico`，macpack 自动转换。 |
| `bundle_id` | 否 | `com.macpack.{name}` | 反向域名格式，例如 `com.yourname.appname`。 |
| `type` | 否 | `"script"` | `"script"` = 执行完即退出；`"server"` = 启动 HTTP 服务（自动打开 Terminal + 浏览器）。 |
| `port` | 否 | `5000` | 仅 `type = "server"` 时生效。 |
| `show_terminal` | 否 | `false` | 双击启动时是否打开 Terminal 窗口实时显示输出。`true` 适合长时间运行或有进度输出的脚本；`false` 适合快速静默脚本。 |

**图标准备方法（如果你没有图标）：**

推荐使用 **[favicon.io/favicon-generator](https://favicon.io/favicon-generator/)** 免费生成：
1. 打开网站 → 输入文字或上传图片 → 点击 "Generate"
2. 下载生成的文件包，解压后取出 `favicon.ico`（或下载 PNG）
3. 保存到项目目录，例如 `assets/icon.ico` 或 `assets/icon.png`
4. 在 `macpack.toml` 中填写：`icon = "assets/icon.ico"`

**支持的图标格式：**

| 格式 | 说明 |
|------|------|
| `.ico` | Windows 图标格式，macpack 自动转换为 .icns |
| `.png` | 必须是正方形，建议 1024×1024px，macpack 自动转换为 .icns |
| `.icns` | macOS 原生格式，直接使用，无需转换 |

如果 PNG 不是正方形，macpack 会报错并告诉你用哪条命令裁剪：
```
[FATAL] MPF010  图标必须是正方形，当前尺寸：1200×800px
                建议操作：sips -z 800 800 "icon.png"
```

---

### `[build]` — 构建选项

```toml
[build]
python_version    = "3.12.8"  # 必填：要打包的 Python 版本（三段式）
output_dir        = "./dist"  # 可选：输出目录，默认 "./dist"
optimize_level    = 2         # 可选：.pyc 优化级别（0/1/2），默认 2
zip_site_packages = true      # 可选：打包依赖为 deps.zip，默认 true
strip_stdlib      = true      # 可选：裁剪标准库，默认 true
strip_tests       = true      # 可选：删除依赖内的 test/ 目录，默认 true
exclude_packages  = ["pytest", "ruff", "mypy"]  # 可选：不打包进去的依赖
```

**逐项说明：**

| 参数 | 必填 | 默认值 | 说明 |
|------|------|--------|------|
| `python_version` | **是** | 无 | 打包用的 Python 版本，三段式如 `"3.12.8"`。不知道版本？运行 `python3 --version`。 |
| `output_dir` | 否 | `"./dist"` | `.app` 和 `.dmg` 的输出目录，相对于项目根目录。 |
| `optimize_level` | 否 | `2` | `0`=保留全部；`1`=去掉 docstring；`2`=去掉 docstring+assert（最小体积）。 |
| `zip_site_packages` | 否 | `true` | 把依赖打包为单个 `deps.zip`，显著提升启动速度。含 `.so` 文件的包自动回退为目录格式。 |
| `strip_stdlib` | 否 | `true` | 自动移除项目未用到的标准库模块（节省 ~15MB）。检测到动态 `import` 时自动禁用。 |
| `strip_tests` | 否 | `true` | 删除第三方包内的 `test/`、`tests/` 目录（节省数MB）。 |
| `exclude_packages` | 否 | `[]` | 仅开发用的包（pytest、ruff、mypy 等），不需要打包进去。 |

**`python_version` 为什么是必填？**

macpack 下载的是与版本严格对应的独立 Python 解释器，版本不同则下载的文件不同。如果不指定，macpack 无法知道该下载哪个版本。

```toml
# 错误示例 — 缺少 python_version 会立即报错：
# [FATAL] MPF008  macpack.toml 未指定 Python 版本（python_version 是必填项）
#                 建议操作：在 [build] 中添加 python_version = "3.12.8"

# 正确示例：
[build]
python_version = "3.12.8"
```

---

### `[permissions]` — macOS 系统权限

```toml
[permissions]
camera               = false  # 摄像头
microphone           = false  # 麦克风
location             = false  # 定位
files_user_selected  = false  # 文件选择对话框（NSOpenPanel）
files_downloads_read = false  # 读取 ~/Downloads 文件夹
```

如果你的代码访问了某权限但没有在这里声明，macOS 会直接终止进程（不弹窗，直接崩溃）。macpack 会在分析阶段检测并警告。

所有参数默认 `false`，按需设置为 `true`。

---

### `[env]` — 注入环境变量

```toml
[env]
# 非敏感配置可以直接写这里
APP_ENV  = "production"
LOG_LEVEL = "INFO"

# 敏感信息（API Key、密码）建议放在项目根目录的 .env 文件里
# .env 文件会被 .gitignore 排除，不会进代码库
# macpack 自动读取 .env 并与此处合并（此处优先级更高）
```

**`.env` 文件格式**（放在项目根目录，已被 .gitignore 排除）：
```bash
# .env
MY_API_KEY=your-secret-key-here
DATABASE_URL=postgresql://localhost/mydb
```

**打包后更新变量（无需重新打包）：**
```bash
macpack env set MY_API_KEY "new-key-value" --app dist/MyApp.app
macpack env show --app dist/MyApp.app
```

变量存储在 `MyApp.app/Contents/Resources/.env.sh`，权限为 `600`（仅你可读）。

---

### `[exclude]` — 排除文件

```toml
[exclude]
patterns = [
    "**/*.md",       # 所有 Markdown 文件
    "**/docs",       # docs 目录
    "**/examples",   # examples 目录
    "**/.DS_Store",  # macOS 系统文件
]
```

glob 格式，相对于项目根目录。macpack 已内置排除 `__pycache__/`、`*.pyc`、`.git/`、`*.dist-info/` 等，不需要重复写。

---

### requirements.txt — 依赖清单（必须存在且必须完整）

`requirements.txt` 必须存在于项目根目录。如果缺少，macpack 会立即报错：

```
[FATAL] MPF009  找不到 requirements.txt 文件
                期望路径：/path/to/your-project/requirements.txt
                建议操作：pip freeze > requirements.txt
```

> **重要：`requirements.txt` 必须包含代码里用到的所有非内置库。**
>
> macpack 依靠它来定位和打包依赖。如果某个库被代码 `import` 了，但没有在 `requirements.txt` 中列出，打包后的 app 在运行时会报 `ModuleNotFoundError`。
>
> **检查方法（运行前必做）：**
> ```bash
> # 激活 venv 后，用 pip 列出所有已安装的包
> source .venv/bin/activate
> pip list
>
> # 对比代码里的 import，确认每个非标准库都在 requirements.txt 里有对应条目
> # 快速检查：把 requirements.txt 安装到一个干净环境里测试运行
> python -m venv /tmp/test_venv
> /tmp/test_venv/bin/pip install -r requirements.txt
> /tmp/test_venv/bin/python main.py
> ```

生成方法（在激活的 venv 中运行）：
```bash
pip freeze > requirements.txt
```

> **注意：** `pip freeze` 会包含所有已安装的包（包括开发工具 pytest/ruff/mypy 等）。
> 这些开发工具不需要打包进去，用 `macpack.toml` 的 `exclude_packages` 排除即可：
> ```toml
> [build]
> exclude_packages = ["pytest", "ruff", "mypy", "black"]
> ```

---

### 最简配置示例

```toml
[app]
name  = "MyApp"

[build]
python_version = "3.12.8"
```

### 完整配置示例

```toml
[app]
name      = "KaikoFOBMonitor"
version   = "1.0.0"
entry     = "main.py"
icon      = "assets/icon.png"   # 1024×1024px 正方形 PNG，macpack 自动转 .icns
type      = "script"
bundle_id = "com.example.kaiko-fob"

[build]
python_version    = "3.12.8"
output_dir        = "./dist"
optimize_level    = 2
zip_site_packages = true
strip_stdlib      = true
strip_tests       = true
exclude_packages  = ["pytest", "ruff", "mypy", "black"]

[permissions]
camera               = false
microphone           = false
location             = false
files_user_selected  = false
files_downloads_read = false

[env]
APP_ENV   = "production"
LOG_LEVEL = "INFO"
# 敏感 key 请放在项目根目录的 .env 文件中（不进 git）

[exclude]
patterns = [
    "**/*.md",
    "**/.git",
    "**/docs",
    "**/examples",
    "**/.DS_Store",
]
```

---

## 设计思路

### 目标

```
输入：任意 Python 项目目录（含 venv 或 pyproject.toml）
输出：单个 .dmg 文件，复制给任意 Apple Silicon Mac 用户即可直接运行
约束：目标机器无需安装 Python，无需任何前置操作
```

### 核心流程

```
┌─────────────────────────────────────────────────────────────────┐
│                        macpack build                            │
└──────────────────────────────┬──────────────────────────────────┘
                               │
           ┌───────────────────▼───────────────────┐
           │  Phase 1: ANALYZE                      │
           │  - 读取 macpack.toml / pyproject.toml  │
           │  - 扫描项目依赖（venv / uv.lock）       │
           │  - 静态 import 分析（AST）              │
           │  - 检测 C 扩展依赖                      │
           └───────────────────┬───────────────────┘
                               │
           ┌───────────────────▼───────────────────┐
           │  Phase 2: COLLECT                      │
           │  - 下载 python-build-standalone (arm64) │
           │  - 收集用户代码                         │
           │  - 收集 site-packages（过滤无用文件）   │
           │  - 裁剪标准库（仅保留实际使用的模块）   │
           └───────────────────┬───────────────────┘
                               │
           ┌───────────────────▼───────────────────┐
           │  Phase 3: OPTIMIZE                     │
           │  - .py → .pyc（optimize=2）            │
           │  - 打包 site-packages → deps.zip        │
           │  - 修复 C 扩展的 @rpath 动态库路径      │
           │  - 删除 __pycache__ / .dist-info 等     │
           └───────────────────┬───────────────────┘
                               │
           ┌───────────────────▼───────────────────┐
           │  Phase 4: BUNDLE                       │
           │  - 生成标准 .app bundle 目录结构        │
           │  - 写入 Info.plist                      │
           │  - 写入启动脚本（launcher shell）       │
           │  - 设置文件权限（chmod +x）             │
           └───────────────────┬───────────────────┘
                               │
           ┌───────────────────▼───────────────────┐
           │  Phase 5: PACK                         │
           │  - hdiutil 创建压缩 .dmg               │
           │  - 输出最终文件 + 体积报告              │
           └───────────────────────────────────────┘
```

### 体积优化策略

| 策略 | 节省体积 | 说明 |
|------|---------|------|
| 裁剪标准库（仅保留 import 到的模块） | ~15MB | AST 静态分析 + 保守白名单 |
| 删除 test/ idlelib/ lib2to3/ tkinter/ ensurepip/ | ~12MB | 运行时完全用不到 |
| `.py` 编译为 `.pyc`（optimize=2）并删除源码 | ~10-20% 代码体积 | 顺带提升启动速度 |
| site-packages 打包为单个 `deps.zip` | ~5-15% | 大量小文件 → 1 次 IO |
| 删除 `.dist-info` / `__pycache__` / `*.pyi` | ~2-5MB | 纯元信息，运行时不需要 |
| hdiutil zlib 压缩 DMG | ~30-40% 传输体积 | 解压后体积不变，启动不受影响 |

**预期最终体积：**
```
纯 Python 项目（无 C 扩展）：  20 - 40 MB
含 numpy/pandas 等：           60 - 120 MB
含 torch 等大型库：            400MB+（不建议用此工具）
```

### 启动速度设计

```
不做运行时解压（DMG 解压由 macOS 完成，不影响 .app 启动）
deps.zip 用 zipimport 直接导入（大量小文件 → 单文件 IO）
.pyc 替代 .py（跳过编译步骤）
macOS dyld 缓存：第 2 次起动显著快于第 1 次（系统行为，无需干预）

冷启动预期：1.5 - 3s（Python 天花板，无法绕过）
热启动预期：0.5 - 1s
```

---

## 项目结构

```
macpack/
│
├── macpack/                        # 核心包
│   ├── __init__.py
│   ├── cli.py                      # CLI 入口（click）
│   │
│   ├── core/                       # 核心逻辑
│   │   ├── __init__.py
│   │   ├── analyzer.py             # Phase 1：项目分析
│   │   ├── collector.py            # Phase 2：文件收集
│   │   ├── optimizer.py            # Phase 3：体积优化
│   │   ├── bundler.py              # Phase 4：.app bundle 生成
│   │   └── packer.py               # Phase 5：.dmg 打包
│   │
│   ├── builders/                   # 构建产物生成器
│   │   ├── __init__.py
│   │   ├── plist.py                # Info.plist 生成
│   │   ├── launcher.py             # 启动脚本生成
│   │   └── stdlib_pruner.py        # 标准库裁剪
│   │
│   └── utils/                      # 工具函数
│       ├── __init__.py
│       ├── python_standalone.py    # python-build-standalone 下载/缓存
│       ├── rpath_fixer.py          # C 扩展 @rpath 修复
│       ├── fs.py                   # 文件系统工具
│       ├── logger.py               # 统一日志/进度条
│       └── errors.py               # 错误类型定义
│
├── tests/
│   ├── unit/
│   │   ├── test_analyzer.py
│   │   ├── test_optimizer.py
│   │   └── test_plist.py
│   └── integration/
│       ├── test_pure_python_app.py
│       └── test_c_extension_app.py
│
├── docs/
│   ├── error-codes.md              # 所有错误码说明
│   └── faq.md
│
├── scripts/
│   └── download_python.sh          # 手动下载 python-build-standalone
│
├── pyproject.toml                  # macpack 自身的依赖
├── macpack.toml.example            # 用户项目配置示例
└── README.md
```

---

## 快速开始

### 安装

```bash
# 要求：Python 3.13+，uv，macOS（Apple Silicon）
pip install macpack
# 或
uv tool install macpack
```

### 最简使用

```bash
cd your-python-project/

# macpack 会自动检测入口文件和依赖
macpack build

# 指定入口和应用名
macpack build --entry main.py --name "MyApp"

# 输出
# ✓ 分析完成：32 个依赖，纯 Python（无 C 扩展）
# ✓ Python 3.13.2 (arm64) 已缓存
# ✓ 收集完成：文件 1,204 个
# ✓ 优化完成：143MB → 38MB
# ✓ Bundle 生成完成
# ✓ DMG 打包完成：MyApp.dmg (41MB)
```

### 配置文件

> **单一来源：** 以下模板与 `macpack config template` 命令的输出完全一致。
> 如需修改模板，先改 `macpack/_template.py`，再同步这里。

在项目根目录创建 `macpack.toml`（**必填只有两项：`name` 和 `python_version`**，其余均有默认值）：

```toml
# macpack.toml — 完整配置模板（所有支持的参数）
# 复制此文件到项目根目录并重命名为 macpack.toml，按需修改
#
# 必填项只有两个：[app] name  和  [build] python_version
# 其余均有合理默认值，按需取消注释即可
# ─────────────────────────────────────────────────────────────────────────────

[app]
name      = "MyApp"              # 必填：应用名称，出现在 Finder 和标题栏
version   = "1.0.0"             # 可选：版本号（默认 "1.0.0"）
entry     = "main.py"           # 可选：入口文件，相对项目根目录（默认 "main.py"）
icon      = "assets/icon.png"   # 可选：.icns 或正方形 .png，不填则自动生成默认图标
bundle_id = "com.example.myapp" # 可选：Bundle ID（默认 com.macpack.{name}）
type           = "script"       # 可选："script"（默认）或 "server"（Flask/FastAPI 等）
port           = 5000           # 可选：server 模式自动打开浏览器的端口（默认 5000）
show_terminal  = false          # 可选：双击启动时是否打开 Terminal 显示实时输出（默认 false）
                                #   false — 静默运行，崩溃时弹窗显示错误（适合快速脚本）
                                #   true  — 打开 Terminal 窗口，实时显示所有 print 输出
                                #           适合长时间运行、有进度输出的脚本

[build]
python_version    = "3.12.8"   # 必填：打包用的 Python 版本（三段式，如 "3.12.8"）
output_dir        = "./dist"   # 可选：输出目录，相对项目根目录（默认 "./dist"）
optimize_level    = 2          # 可选：.pyc 优化级别 0/1/2（默认 2，最小体积）
zip_site_packages = true       # 可选：依赖打包为 deps.zip 加快启动（默认 true）
strip_stdlib      = true       # 可选：裁剪未使用的标准库，节省 ~15MB（默认 true）
strip_tests       = true       # 可选：删除依赖包内的 test/ 目录（默认 true）
exclude_packages  = [          # 可选：不打包进去的仅开发依赖
    "pytest",
    "ruff",
    "mypy",
    "black",
]

[permissions]
# 代码访问了某权限但未在此声明 → macOS 直接终止进程（静默崩溃，不弹窗）
camera               = false   # 摄像头
microphone           = false   # 麦克风
location             = false   # 定位（使用期间）
files_user_selected  = false   # 文件选择对话框（NSOpenPanel / NSSavePanel）
files_downloads_read = false   # 读取 ~/Downloads 文件夹

[env]
# 非敏感配置直接写这里，打包时写入 bundle
APP_ENV   = "production"
LOG_LEVEL = "INFO"
# 敏感信息（API Key 等）→ 放在项目根目录的 .env 文件（被 .gitignore 排除，不进代码库）
# .env 格式：MY_API_KEY=your-secret-key
# 打包后更新密钥（无需重新打包）：
#   macpack env set MY_API_KEY "new-key" --app dist/MyApp.app

[exclude]
# macpack 已内置排除：__pycache__/ *.pyc .git/ *.dist-info/ .venv/ 等
# 在此添加项目特有的额外排除（glob 格式，相对项目根目录）
patterns = [
    "**/*.md",
    "**/docs",
    "**/examples",
    "**/.DS_Store",
]
```

**示例 A — 数据处理脚本（script 类型）：**

```toml
# 特点：执行完直接退出；崩溃时自动弹窗显示错误信息

[app]
name  = "DataProcessor"
entry = "process.py"
type  = "script"        # 可省略，script 是默认值

[build]
python_version   = "3.12.8"
exclude_packages = ["pytest", "ruff", "mypy"]

[env]
# API Key 放在项目根目录的 .env 文件（不提交到 git）
DATABASE_URL = "postgresql://localhost/mydb"
```

**示例 B — Flask Web 应用（server 类型）：**

```toml
# 特点：双击 .app 自动打开 Terminal 窗口运行服务器
#       服务启动约 2 秒后自动在浏览器打开 http://localhost:8080

[app]
name  = "MyFlaskApp"
entry = "app.py"
type  = "server"
port  = 8080            # 自动打开浏览器的端口（与 Flask 配置一致）

[build]
python_version   = "3.12.8"
exclude_packages = ["pytest", "ruff", "mypy"]

[permissions]
files_user_selected = true   # 如果有文件上传功能则取消注释

[env]
SECRET_KEY = "change-me-in-env-file"
# 真实 SECRET_KEY 放在 .env 文件：SECRET_KEY=your-real-secret
```

> 直接在终端生成配置文件：`macpack config template > macpack.toml`

---

## 各模块说明

### `core/analyzer.py` — 项目分析

**职责：**
- 读取 `macpack.toml` 或自动检测配置
- 扫描项目 venv 或 `uv.lock` / `requirements.txt` 获取依赖列表
- AST 静态扫描收集所有 import，生成最小依赖集
- 检测是否含 C 扩展（`.so` / `.dylib`），提前告知用户

**关键实现：**

```python
# import 扫描核心逻辑
import ast, pathlib

def collect_imports(src_dir: Path) -> set[str]:
    """递归扫描所有 .py 文件，提取顶级 import 名"""
    imports = set()
    for py_file in src_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(errors="ignore"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.add(node.module.split(".")[0])
    return imports
```

**动态 import 处理：**

AST 无法捕获 `__import__(var)` / `importlib.import_module(var)` 等动态导入。
遇到这类模式时 analyzer 会：
1. 打印 `[WARN] MP003` 警告（见错误处理章节）
2. 保留整个 `site-packages` 不做裁剪（保守策略，避免运行时崩溃）

---

### `core/collector.py` — 文件收集

**职责：**
- 下载并缓存 `python-build-standalone` (aarch64-apple-darwin)
- 收集用户代码（项目目录，排除 `exclude.patterns`）
- 收集 `site-packages`（来自 venv 或 uv 临时安装）
- 收集标准库（根据 analyzer 结果裁剪）

**Python 解释器来源：**

```
优先级：
1. ~/.macpack/cache/python/{version}/  （本地缓存）
2. 从 GitHub releases 下载
   https://github.com/astral-sh/python-build-standalone/releases
   文件名模板：
   cpython-{version}+{date}-aarch64-apple-darwin-install_only.tar.gz

缓存目录：~/.macpack/cache/python/
下载后校验 SHA256，避免损坏文件被使用
```

**文件收集过滤规则：**

```
始终排除：
  __pycache__/      编译缓存（重新生成）
  *.pyc             旧缓存（重新生成）
  *.pyo             同上
  *.pyi             类型存根（运行时不需要）
  .git/ .svn/       版本控制
  *.egg-info/       构建元信息
  *.dist-info/      包元信息（运行时不需要）
  tests/ test/      依赖包的测试
  docs/ doc/        文档
  examples/         示例代码

始终保留：
  *.so              C 扩展（关键）
  *.dylib           动态库
  py.typed          PEP 561 标记（某些包需要）
  METADATA          部分包运行时读取（保守保留）
```

---

### `core/optimizer.py` — 体积优化

**职责：**
- 将 `.py` 编译为 `.pyc`（optimize=2：去掉 assert 和 docstring）
- 删除 `.py` 源文件（减少体积，顺带一定程度保护代码）
- 将 `site-packages` 打包为 `deps.zip`（zipimport 兼容格式）
- 删除标准库中的无用子模块

**zipimport 兼容性处理：**

并非所有包都能从 zip 导入（含数据文件的包会失败）。
optimizer 会检测以下情况，并将问题包移出 zip 保持目录形式：

```python
def is_zip_compatible(package_dir: Path) -> bool:
    """判断包是否可以 zipimport"""
    for f in package_dir.rglob("*"):
        # 含非 .py/.pyc 数据文件的包不能 zip 导入
        if f.is_file() and f.suffix not in {
            ".py", ".pyc", ".pyo", ".pyi", ".typed", ""
        }:
            return False
    return True
```

**标准库裁剪白名单（永远保留）：**

```
_collections_abc, _weakrefset, abc, codecs, encodings,
functools, io, os, posix, re, site, stat, types,
typing, warnings, genericpath, posixpath, linecache,
tokenize, importlib（完整），_frozen_importlib
```

这些是 Python 启动时强依赖的模块，无论项目是否显式 import 都必须保留。

---

### `core/bundler.py` — .app Bundle 生成

**职责：**
- 创建标准 macOS `.app` bundle 目录结构
- 生成 `Info.plist`
- 写入启动脚本
- 设置正确文件权限

**Bundle 目录结构：**

```
{AppName}.app/
└── Contents/
    ├── Info.plist
    ├── MacOS/
    │   └── {AppName}          ← 启动脚本（chmod +x）
    ├── Resources/
    │   ├── app/               ← 用户代码（.pyc）
    │   ├── deps.zip           ← 第三方依赖（zipimport）
    │   ├── deps_native/       ← 无法 zip 的包（含 .so 等）
    │   └── python/            ← python-build-standalone
    └── Frameworks/            ← C 扩展依赖的 .dylib（如有）
```

**启动脚本（`MacOS/{AppName}`）：**

```bash
#!/bin/bash
# MacPack generated launcher
set -euo pipefail

# 定位自身目录（处理符号链接）
DIR="$(cd "$(dirname "$(readlink -f "$0" 2>/dev/null || echo "$0")")" && pwd)"
CONTENTS="$DIR/.."
RESOURCES="$CONTENTS/Resources"

PYTHON="$RESOURCES/python/bin/python3"
APP_DIR="$RESOURCES/app"
DEPS_ZIP="$RESOURCES/deps.zip"
DEPS_NATIVE="$RESOURCES/deps_native"

# 设置 Python 路径
export PYTHONPATH="$DEPS_ZIP:$DEPS_NATIVE:$APP_DIR"

# 禁止写入 .pyc 到只读位置
export PYTHONDONTWRITEBYTECODE=1

# 禁止用户级 site-packages 污染环境
export PYTHONNOUSERSITE=1

exec "$PYTHON" "$APP_DIR/main.pyc" "$@"
```

---

### `core/packer.py` — DMG 打包

**职责：**
- 调用 macOS 原生 `hdiutil` 创建压缩 DMG
- 输出体积报告

**DMG 创建命令：**

```bash
# 创建临时 DMG
hdiutil create \
    -volname "{AppName}" \
    -srcfolder "{AppName}.app" \
    -ov \
    -format UDRW \
    /tmp/{appname}_temp.dmg

# 压缩为最终 DMG（zlib，平衡压缩率和速度）
hdiutil convert /tmp/{appname}_temp.dmg \
    -format UDZO \
    -imagekey zlib-level=6 \
    -o dist/{AppName}.dmg
```

**为什么不用 ULFO（lzfse）：**
macOS 12+ 才完整支持 ULFO 格式，UDZO（zlib）兼容性更好，压缩率差异在 5% 以内。

---

### `utils/rpath_fixer.py` — C 扩展路径修复

**职责：**
修复 `.so` / `.dylib` 文件中硬编码的动态库路径，使其在 bundle 内可以正确加载。

**原理：**

C 扩展（如 `numpy` 的 `_multiarray_umath.so`）内部记录了依赖的 `.dylib` 路径，
打包后路径变化，需要用 `install_name_tool` 修改。

```python
import subprocess, re

def get_dependencies(binary: Path) -> list[str]:
    """用 otool -L 列出动态库依赖"""
    result = subprocess.run(
        ["otool", "-L", str(binary)],
        capture_output=True, text=True, check=True
    )
    deps = []
    for line in result.stdout.splitlines()[1:]:
        path = line.strip().split()[0]
        deps.append(path)
    return deps

def fix_rpath(binary: Path, old_path: str, new_path: str) -> None:
    """替换动态库路径"""
    subprocess.run(
        ["install_name_tool", "-change", old_path, new_path, str(binary)],
        check=True
    )
```

**注意：** `install_name_tool` 修改文件后会破坏代码签名（若有）。
macpack 默认**不做 code signing**，用户第一次运行时 macOS 会提示，
右键 → 打开 即可，之后不再提示。

---

### `utils/python_standalone.py` — 解释器管理

**职责：**
- 管理 `~/.macpack/cache/python/` 下的解释器缓存
- 下载、校验、解压 python-build-standalone

**版本与文件名映射：**

```python
# python-build-standalone release URL 模板
BASE_URL = "https://github.com/astral-sh/python-build-standalone/releases/download"

def get_download_url(python_version: str, build_date: str) -> str:
    filename = (
        f"cpython-{python_version}+{build_date}"
        f"-aarch64-apple-darwin-install_only.tar.gz"
    )
    return f"{BASE_URL}/{build_date}/{filename}"
```

**缓存机制：**

```
~/.macpack/cache/
└── python/
    └── 3.13.2/
        ├── python/          ← 解压后的解释器
        └── .sha256          ← 校验记录
```

首次构建自动下载，后续复用缓存。`macpack cache clean` 可清理。

---

## 错误处理规范

### 错误级别

| 级别 | 前缀 | 说明 | 行为 |
|------|------|------|------|
| FATAL | `[FATAL] MPF` | 无法继续，立即退出 | 打印原因 + 建议操作，exit(1) |
| ERROR | `[ERROR] MPE` | 当前步骤失败，可能可恢复 | 打印原因 + 建议操作，询问是否继续 |
| WARN  | `[WARN] MPW`  | 可能影响结果但不阻断 | 打印警告，继续执行 |
| INFO  | `[INFO]`      | 正常进度信息 | 打印，继续 |

### 错误码列表

**FATAL 级（MPF）**

| 错误码 | 触发条件 | 用户提示 |
|--------|---------|---------|
| MPF001 | 非 Apple Silicon Mac | `MacPack 仅支持 Apple Silicon Mac (arm64)。当前架构：{arch}` |
| MPF002 | 入口文件不存在 | `找不到入口文件：{path}。请检查 macpack.toml 中的 entry 配置` |
| MPF003 | uv 未安装 | `需要 uv 来解析依赖。安装：curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| MPF004 | 磁盘空间不足 | `磁盘空间不足。构建需要约 {required}MB，当前可用：{available}MB` |
| MPF005 | Python 解释器下载失败（重试3次后） | `无法下载 Python {version}。请检查网络或手动下载：{url}` |
| MPF006 | 找不到 venv 也找不到 requirements.txt | `找不到项目依赖。请先激活 venv 或创建 requirements.txt` |
| MPF007 | hdiutil 不可用 | `hdiutil 不可用（仅 macOS 支持）` |

**ERROR 级（MPE）**

| 错误码 | 触发条件 | 用户提示 |
|--------|---------|---------|
| MPE001 | C 扩展 @rpath 修复失败 | `无法修复动态库路径：{lib}。打包可能在目标机器上崩溃。跳过？[y/N]` |
| MPE002 | 某个包不兼容 zipimport 且无法回退 | `{package} 无法打包为 zip（含二进制数据文件）。将保留为目录格式，体积略增` |
| MPE003 | SHA256 校验失败 | `下载的 Python 解释器校验失败，文件可能损坏。正在重新下载...` |
| MPE004 | AST 解析某文件失败 | `无法解析 {file}（可能含语法错误）。将保留完整依赖，跳过裁剪` |

**WARN 级（MPW）**

| 错误码 | 触发条件 | 用户提示 |
|--------|---------|---------|
| MPW001 | 检测到动态 import（`__import__` / `importlib`） | `检测到动态 import，无法静态分析完整依赖。将保留全部 site-packages` |
| MPW002 | 依赖体积超过 200MB | `依赖体积较大（{size}MB），建议检查是否有不必要的依赖` |
| MPW003 | 包含大型库（torch / tensorflow） | `检测到 {package}（{size}MB）。建议考虑是否真的需要完整安装` |
| MPW004 | Info.plist 未声明摄像头/麦克风但代码中引用了相关 API | `代码中使用了 {api}，但 macpack.toml 未声明 {permission} 权限。运行时可能崩溃` |

### 错误输出格式

```
[FATAL] MPF002  找不到入口文件
        文件路径：/Users/user/myproject/mian.py
        可能原因：文件名拼写错误，或路径相对于项目根目录不正确
        建议操作：检查 macpack.toml 中的 entry = "mian.py" 配置
                  或运行 macpack build --entry main.py 覆盖配置
```

### 构建失败时的 Debug 信息

```bash
# 构建失败时自动保存 debug 包
~/.macpack/debug/{timestamp}/
├── build.log        ← 完整构建日志（含所有命令输出）
├── config.toml      ← 实际使用的配置
├── imports.json     ← AST 扫描到的所有 import
└── file_list.txt    ← 收集到的所有文件（含体积）

# 查看最近一次失败
macpack debug show
```

---

## 体积优化策略

### 标准库裁剪详情

以下子模块会被**自动删除**（除非项目中有显式 import）：

```
lib/python3.x/
├── test/           ~5.0MB  Python 自带测试套件
├── idlelib/        ~3.8MB  IDLE 编辑器
├── tkinter/        ~2.9MB  Tk GUI 库
├── lib2to3/        ~1.9MB  Python 2→3 转换工具
├── ensurepip/      ~1.8MB  pip 安装器
├── turtle.py       ~0.5MB  海龟绘图
├── turtledemo/     ~0.4MB  海龟示例
└── ...
```

### 手动排除依赖

如果某个依赖只在开发时需要（测试、文档生成等），在 `macpack.toml` 中排除：

```toml
[build]
exclude_packages = [
    "pytest",
    "black",
    "mypy",
    "sphinx",
    "ipython",
]
```

### 体积报告

构建完成后自动输出：

```
┌─────────────────────────────────────────┐
│          MacPack 体积报告                │
├─────────────────────┬───────────────────┤
│ 组件                │ 体积              │
├─────────────────────┼───────────────────┤
│ Python 解释器       │ 14.2 MB           │
│ 标准库（裁剪后）    │  5.8 MB           │
│ 第三方依赖          │ 18.4 MB           │
│ 用户代码            │  0.3 MB           │
├─────────────────────┼───────────────────┤
│ .app bundle 总计    │ 38.7 MB           │
│ .dmg（压缩后）      │ 26.1 MB ↓ 32.6%  │
└─────────────────────┴───────────────────┘
```

---

## 内存管理

### 构建过程内存消耗

| 阶段 | 内存消耗 | 说明 |
|------|---------|------|
| Analyze | ~50MB | AST 解析（逐文件处理，不全量加载） |
| Collect | ~200MB | 文件复制操作 |
| Optimize | ~300MB | zipimport 打包（全量加载到内存） |
| Bundle | ~100MB | 目录操作 |
| Pack | ~500MB | hdiutil 内部行为，macpack 无法控制 |

**峰值：约 500-800MB**（主要来自 hdiutil）

### 大型依赖的处理

当 `deps.zip` 超过 500MB 时，optimizer 自动切换为分块处理：

```python
# optimizer.py 内部逻辑
CHUNK_SIZE = 100  # 每次处理 100 个包
if total_packages > CHUNK_SIZE:
    # 分批写入 zip，避免全量加载到内存
    with ZipFile(deps_zip, "w", ZIP_DEFLATED) as zf:
        for chunk in chunked(packages, CHUNK_SIZE):
            for pkg in chunk:
                add_package_to_zip(zf, pkg)
```

### 临时文件清理

构建过程产生的临时文件位于 `{output_dir}/.macpack_build_tmp/`，
构建成功后自动清理。构建失败时保留，用于 debug。

手动清理：

```bash
macpack clean          # 清理输出目录的临时文件
macpack cache clean    # 清理 Python 解释器缓存（释放 ~300MB）
```

---

## 已知限制

| 限制 | 说明 | 计划 |
|------|------|------|
| 仅支持 Apple Silicon (arm64) | 不支持 Intel Mac | 暂无计划 |
| 不支持 GUI 应用（Tkinter/PyQt） | .app bundle 生成的是命令行应用 | v2.0 考虑 |
| torch/tensorflow 等超大依赖体积无法有效压缩 | 已是最小安装体积 | 无解 |
| 动态 import 无法静态分析，会跳过裁剪 | 保守策略，不会崩溃但体积偏大 | 持续优化 |
| 目标用户第一次运行需右键→打开（Gatekeeper）| 未 codesign 的必要步骤 | v1.x 加入 codesign 支持 |

---

## 开发指南

### 环境搭建

```bash
git clone https://github.com/yourname/macpack
cd macpack
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
```

### 运行测试

```bash
# 单元测试
pytest tests/unit/ -v

# 集成测试（会实际执行构建，较慢）
pytest tests/integration/ -v --timeout=120
```

### 添加新的标准库裁剪规则

编辑 `macpack/builders/stdlib_pruner.py` 中的 `SAFE_TO_REMOVE` 列表，
并在 `tests/unit/test_optimizer.py` 中添加对应测试。

### 提交规范

```
feat: 添加新功能
fix: 修复 bug
perf: 性能优化
docs: 文档更新
test: 测试相关

示例：
feat: 支持 macpack.toml 中的 exclude_packages 配置
fix: MPE001 修复 numpy .so 的 @rpath 处理逻辑
```

---

## 路线图

### v0.2.0 — 签名与分发
| 功能 | 说明 |
|------|------|
| `macpack sign` | 调用 `codesign` 对 `.app` 进行代码签名，告别 Gatekeeper 右键打开 |
| `macpack notarize` | Apple Notarization 全流程自动化（需要 Apple Developer 账号） |
| DMG 自定义背景图 | 支持设置 DMG 窗口背景、图标布局（仿 Homebrew Cask 风格） |

### v0.3.0 — 更多平台与打包格式
| 功能 | 说明 |
|------|------|
| Intel Mac (x86_64) 支持 | 扩展到 Intel Mac，生成通用 `.dmg` |
| Universal Binary | 同时打包 arm64 + x86_64，生成 fat binary |
| `.pkg` 格式输出 | 面向企业分发，支持 MDM 静默安装 |

### v0.4.0 — GUI 框架支持
| 功能 | 说明 |
|------|------|
| Tkinter 应用支持 | 移除 tkinter 裁剪限制，支持 Tkinter GUI 应用打包 |
| PyQt / PySide 支持 | 自动检测 Qt 依赖，处理 `.dylib` 和 Qt 插件目录 |
| `macpack run` 本地预览 | 打包前直接以 bundle 模式运行，快速验证效果 |

### v1.0.0 — 正式发布
| 功能 | 说明 |
|------|------|
| 自动增量构建 | 仅重新打包变更文件，跳过未修改的依赖（加速 90%+）|
| `macpack watch` | 监听文件变化，自动触发重新打包（适合开发调试）|
| GitHub Actions 集成 | 官方 `macpack-action`，CI/CD 一行接入 |
| macOS Menu Bar 工具 | 可选的图形化前端（基于 rumps），无需命令行 |