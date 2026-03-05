# MacPack 开发进度

## 变更日志

### 初始化阶段（骨架搭建）

**完成的事情：**

1. **读取设计文档**
   - 阅读 README.md、STRUCTURE.md、pyproject.toml、macpack.toml.example

2. **创建完整目录骨架**
   - `macpack/`（核心包）、`macpack/core/`、`macpack/builders/`、`macpack/utils/`
   - `tests/unit/`、`tests/integration/`、`docs/`、`scripts/`

3. **创建所有 .py 文件骨架（含职责注释）**
   - `macpack/__init__.py` — 版本号
   - `macpack/cli.py` — CLI 入口（click）
   - `macpack/core/analyzer.py` — Phase 1：项目分析 + python_version 自动检测
   - `macpack/core/collector.py` — Phase 2：文件收集
   - `macpack/core/optimizer.py` — Phase 3：体积优化
   - `macpack/core/bundler.py` — Phase 4：.app bundle 生成
   - `macpack/core/packer.py` — Phase 5：DMG 打包
   - `macpack/builders/plist.py` — Info.plist 生成
   - `macpack/builders/launcher.py` — 启动脚本生成
   - `macpack/builders/stdlib_pruner.py` — 标准库裁剪
   - `macpack/utils/python_standalone.py` — 解释器下载/缓存
   - `macpack/utils/rpath_fixer.py` — C 扩展 @rpath 修复
   - `macpack/utils/fs.py` — 文件系统工具
   - `macpack/utils/logger.py` — 日志/进度条
   - `macpack/utils/errors.py` — 错误类型定义
   - `tests/unit/test_analyzer.py`、`test_optimizer.py`、`test_plist.py`
   - `tests/integration/test_pure_python_app.py`、`test_c_extension_app.py`
   - `scripts/download_python.sh`

4. **配置文件更新**
   - `pyproject.toml`：
     - 移除 `tomllib`（Python 3.11+ 标准库，无需安装）
     - `requires-python` 改为 `>=3.11`（工具本身兼容 3.11+）
     - 新增 `tox` 开发依赖
     - 新增 `[tool.tox]` 配置（py311 / py312 / py313 三版本测试矩阵）
     - 新增 `[tool.pytest.ini_options]` 和 `[tool.ruff.lint]`
   - `macpack.toml.example`：重写为专业完整版，所有字段含详细注释
   - `macpack/core/analyzer.py`：注释中加入 python_version 检测优先级说明

5. **虚拟环境**
   - 用 `python3 -m venv .venv` 创建（uv 未安装）
   - 用 `.venv/bin/pip install --ignore-requires-python -e ".[dev]"` 安装依赖
   - 安装了：click / rich / httpx / packaging / pytest / ruff / mypy / tox

---

## 开发计划

开发顺序按依赖关系从底层到顶层：

| 序号 | 文件 | 状态 |
|------|------|------|
| 1 | `utils/errors.py` | ✅ 完成 |
| 2 | `utils/logger.py` | ✅ 完成 |
| 3 | `utils/fs.py` | ✅ 完成 |
| 4 | `core/analyzer.py` | ✅ 完成 |
| 5 | `utils/python_standalone.py` | ✅ 完成 |
| 6 | `builders/stdlib_pruner.py` | ✅ 完成 |
| 7 | `core/collector.py` | ✅ 完成 |
| 8 | `core/optimizer.py` | ✅ 完成 |
| 9 | `builders/plist.py` | ✅ 完成 |
| 10 | `builders/launcher.py` | ✅ 完成 |
| 11 | `utils/rpath_fixer.py` | ✅ 完成 |
| 12 | `core/bundler.py` | ✅ 完成 |
| 13 | `core/packer.py` | ✅ 完成 |
| 14 | `cli.py` | ✅ 完成 |

## 新功能：[env] section 支持

- `macpack.toml` 新增 `[env]` section，支持注入任意环境变量到打包的 app
- 打包时写入 `Contents/Resources/.env.sh`（shell-sourceable，chmod 600）
- launcher 脚本在启动时自动 `source "$RESOURCES/.env.sh"`
- 最佳实践：sidecar 文件模式，env var 不直接嵌入 launcher 脚本本身

## Bug 修复

- **analyzer.py**：`collect_imports()` 的 `rglob("*.py")` 改为手动递归遍历，排除 `.venv/`、`venv/`、`__pycache__/` 等非用户代码目录。症状：扫描 site-packages 导致误报 MPW001 动态 import 警告，并污染 import 集合。
- **analyzer.py**：rich markup 转义，`[env]` 在 info() 中被当作 tag 吞掉。
- **fs.py + collector.py**：`copy_tree` 新增 `exclude_paths` 参数（绝对路径排除），`_ALWAYS_EXCLUDE` 加入 `.macpack_build_tmp` / `.venv` / `venv`。`collector.py` 传入 `output_dir` 绝对路径，防止 output_dir 在项目内时无限递归复制。
- **真实项目验证**：kaiko-fob-monitor-v1 完整打包成功，输出 `KaikoFOBMonitor.dmg` 32.0 MB（bundle 93.6 MB，压缩率 65.8%）

## 新功能：default icon

- `macpack/resources/icon.py`：纯 Python 生成 macpack 品牌 PNG（深色背景 + 菱形，无第三方依赖）
- `macpack/resources/__init__.py`：package init
- `bundler.py`：当 `analysis.app.icon is None` 时，调用 `get_or_create_default_icns(cache_dir)` 生成默认图标（缓存于 `~/.macpack/cache/default_icon.icns`）
- 默认图标也会正确写入 `Info.plist` 的 `CFBundleIconFile`
- 生成图标先于 `build_plist()` 调用，所以 plist 能引用正确的图标文件名

## 新功能：`.env` 文件支持

- `analyzer.py`：新增 `_load_dotenv(project_root)` 函数，读取项目根目录的 `.env` 文件
- 合并策略：`dotenv_vars` 作为基础，`[env]` section 覆盖同名键（toml 优先级更高）
- 适合将密钥放在 `.env`（gitignored）而非 `macpack.toml`，密钥不进代码库

## 新功能：`[app] type` 和 `port`

- `AppConfig` 新增 `app_type: str = "script"` 和 `port: int = 5000`
- `macpack.toml` 支持：`[app] type = "server"` / `port = 5000`
- `launcher.py`：server 类型生成不同的启动脚本：
  - Finder 启动时：通过 `osascript` 自动打开 Terminal.app 并在其中运行
  - 服务启动后 2 秒自动打开浏览器（`open http://localhost:{port}`）
  - 通过 `MACPACK_IN_TERMINAL` 环境变量防止无限递归打开

## 新功能：`macpack env` 子命令

- `macpack env show --app /path/to/App.app`：显示 bundle 内已注入的环境变量
- `macpack env set KEY VALUE --app /path/to/App.app`：设置/更新环境变量（无需重新打包）
- 读写 `Contents/Resources/.env.sh`，正确处理单引号转义

## 文档更新

- `README.md`：在"设计思路"前新增完整"快速上手"章节：
  - 安装 + PATH 配置
  - 密钥管理三种方式（.env 文件 / macpack env set / macOS 系统变量）
  - Flask/FastAPI server 类型使用说明
  - 常见项目类型对照表
- `macpack.toml.example`：新增 `type`/`port` 字段说明，更新 `[env]` 注释

## 新功能：配置校验加强 + 必填项

- `python_version` 改为**必填**（`[build] python_version = "3.12.8"`），移除自动检测逻辑
- `requirements.txt` 改为**必须存在**于项目根目录，缺失时 MPF009 报错并给出生成命令
- 图标文件严格校验（MPF010）：不存在 / 不是正方形 PNG / 不支持的格式都会给出清晰报错和修复建议
- `errors.py` 新增：`PYTHON_VERSION_REQUIRED (MPF008)` / `REQUIREMENTS_NOT_FOUND (MPF009)` / `INVALID_ICON (MPF010)` / `INVALID_CONFIG (MPF011)`
- PNG 图标自动转换为 `.icns`（bundler.py，使用 sips + iconutil）

## 新功能：崩溃时显示错误（Finder 启动）

- `script` 类型 launcher 分两条路径：
  - **终端运行**：`exec "$PYTHON"`（保留实时输出 + 退出码传播）
  - **Finder 双击**：捕获输出到 `~/Library/Logs/{AppName}.log`，崩溃时弹窗显示最近 60 行错误，可选"查看完整日志"（Console.app）
- `server` 类型不受影响（已有 Terminal.app 窗口）

## 文档更新（Round 2）

- `README.md`：新增完整 `macpack.toml` 配置参考章节，逐参数说明+示例+错误消息示例
- `macpack.toml.example`：新增 `type`/`port` 说明，更新 `[env]` 注释最佳实践
- `kaiko-fob-monitor-v1/macpack.toml`：重写为完整模板，所有参数均列出并注释说明

## 测试结果

- 单元测试：**45/45 通过**（Python 3.12，新增 4 个 `_require_python_version` 测试）
- CLI `macpack --help` / `macpack build --help` 正常输出
- 真实项目分析（kaiko-fob-monitor-v1）：Phase 1 正常，正确识别 C 扩展和 Python 版本

---

## 环境说明

- **本地开发**：Python 3.12（当前系统版本，3.13 暂未安装）
- **测试矩阵**：Python 3.11 / 3.12 / 3.13（通过 tox 运行单元测试）
- **venv**：`.venv/`（python3 -m venv，因 uv 未安装）
- **激活**：`source .venv/bin/activate`
