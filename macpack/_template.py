# macpack/_template.py
#
# 单一来源：macpack.toml 配置模板字符串
#
# CLI 命令 `macpack config template` 直接打印这里的内容。
# README.md 中的模板也来自这里（手动同步）。
#
# !! 修改这里时，同步更新 README.md 中"配置文件"一节 !!

FULL_TEMPLATE = """\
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
icon      = "assets/icon.png"   # 可选：.icns / 正方形 .png / .ico，不填则自动生成默认图标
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
"""

SCRIPT_EXAMPLE = """\
# 示例 A — 数据处理脚本（script 类型）
# 特点：执行完直接退出，从 Finder 双击后看不到输出窗口
#       崩溃时自动弹窗显示错误信息，可点击"查看完整日志"排查问题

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
"""

SERVER_EXAMPLE = """\
# 示例 B — Flask Web 应用（server 类型）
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
"""
