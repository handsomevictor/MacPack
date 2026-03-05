# macpack/core/analyzer.py
#
# 职责：Phase 1 — 项目分析
#
# 配置读取：
#   - 读取 macpack.toml 或自动检测配置（入口文件、依赖来源）
#
# Python 版本检测（python_version 未显式指定时）：
#   优先级：显式指定 → .python-version 文件 → 当前激活 venv 版本 → 最新稳定版
#
# 依赖分析：
#   - 扫描项目 venv / uv.lock / requirements.txt，获取完整依赖列表
#   - 通过 AST 静态扫描所有 .py 文件，提取 import，生成最小依赖集
#   - 检测是否含 C 扩展（.so / .dylib），提前告知用户
#   - 检测动态 import（__import__ / importlib.import_module），发出 MPW001 警告
#     → 动态 import 时跳过 site-packages 裁剪（保守策略，避免运行时崩溃）
#
# 输出：AnalysisResult 数据类，供 collector / optimizer 后续阶段使用

from __future__ import annotations

import ast
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from macpack.utils.errors import BuildError, BuildWarning, Errors, FatalError
from macpack.utils.logger import info, print_error, warn


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------

@dataclass
class AppConfig:
    name: str
    version: str
    entry: Path                         # 绝对路径
    icon: Path | None = None
    bundle_id: str | None = None
    app_type: str = "script"            # "script"（默认）或 "server"（Flask/FastAPI 等）
    port: int = 5000                    # server 模式的监听端口（type="server" 时使用）
    show_terminal: bool = False         # 双击启动时是否打开 Terminal 显示实时输出


@dataclass
class BuildConfig:
    python_version: str | None          # None = 自动检测
    output_dir: Path
    optimize_level: int = 2
    zip_site_packages: bool = True
    strip_stdlib: bool = True
    strip_tests: bool = True
    exclude_packages: list[str] = field(default_factory=list)


@dataclass
class PermissionsConfig:
    camera: bool = False
    microphone: bool = False
    location: bool = False
    files_user_selected: bool = False
    files_downloads_read: bool = False


@dataclass
class ExcludeConfig:
    patterns: list[str] = field(default_factory=list)


@dataclass
class EnvConfig:
    """[env] section：打包时注入到 bundle 的环境变量。"""
    vars: dict[str, str] = field(default_factory=dict)


@dataclass
class AnalysisResult:
    project_root: Path
    app: AppConfig
    build: BuildConfig
    permissions: PermissionsConfig
    exclude: ExcludeConfig

    env: EnvConfig                      # [env] section 中声明的环境变量

    # 依赖分析结果
    python_version: str                 # 最终确定的版本号（已解析）
    site_packages_dir: Path | None      # venv 的 site-packages 路径
    all_imports: set[str]               # AST 扫描到的所有顶级模块名
    has_c_extensions: bool              # 是否含 .so / .dylib
    has_dynamic_imports: bool           # 是否含动态 import（影响裁剪策略）
    dep_packages: list[str]             # site-packages 中实际存在的包名列表


# ---------------------------------------------------------------------------
# 配置读取
# ---------------------------------------------------------------------------

_DEFAULTS: dict = {
    "build": {
        "output_dir": "./dist",
        "optimize_level": 2,
        "zip_site_packages": True,
        "strip_stdlib": True,
        "strip_tests": True,
        "exclude_packages": [],
    },
    "permissions": {
        "camera": False,
        "microphone": False,
        "location": False,
        "files_user_selected": False,
        "files_downloads_read": False,
    },
    "exclude": {
        "patterns": [],
    },
    "env": {},
}


def _load_toml(project_root: Path) -> dict:
    toml_path = project_root / "macpack.toml"
    if not toml_path.exists():
        return {}
    with open(toml_path, "rb") as f:
        return tomllib.load(f)


def _merge(base: dict, override: dict) -> dict:
    """浅合并：override 中存在的键覆盖 base。"""
    result = base.copy()
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _merge(result[k], v)
        else:
            result[k] = v
    return result


def _load_dotenv(project_root: Path) -> dict[str, str]:
    """
    读取项目根目录的 .env 文件（KEY=VALUE 格式），忽略注释行和空行。
    适合存放不应提交到代码库的 API 密钥等敏感变量。
    """
    dotenv_path = project_root / ".env"
    if not dotenv_path.exists():
        return {}
    result: dict[str, str] = {}
    for line in dotenv_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        # 去除两端的引号（单引号或双引号），兼容常见 .env 格式
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        if key:
            result[key] = value
    return result


def _parse_config(project_root: Path, raw: dict) -> tuple[AppConfig, BuildConfig, PermissionsConfig, ExcludeConfig]:
    merged = _merge(_DEFAULTS, raw)

    # [app]
    app_raw = raw.get("app", {})
    if not app_raw.get("name"):
        raise FatalError(
            code=Errors.ENTRY_NOT_FOUND,
            message="macpack.toml 缺少 [app] name 字段",
            hint="在 macpack.toml 中添加 [app] name = \"YourAppName\"",
        )
    entry_rel = app_raw.get("entry", "main.py")
    entry_path = (project_root / entry_rel).resolve()
    if not entry_path.exists():
        raise FatalError(
            code=Errors.ENTRY_NOT_FOUND,
            message="找不到入口文件",
            detail=f"文件路径：{entry_path}",
            hint=f"检查 macpack.toml 中的 entry = \"{entry_rel}\" 配置",
        )

    icon_rel = app_raw.get("icon")
    icon_path: Path | None = None
    if icon_rel:
        icon_path = (project_root / icon_rel).resolve()
        _validate_icon(icon_path)

    app_type = app_raw.get("type", "script")
    if app_type not in ("script", "server"):
        raise FatalError(
            code=Errors.ENTRY_NOT_FOUND,
            message=f"macpack.toml [app] type 值无效：{app_type!r}",
            hint="type 只能是 \"script\"（默认）或 \"server\"（Flask/FastAPI 等）",
        )

    app = AppConfig(
        name=app_raw["name"],
        version=app_raw.get("version", "1.0.0"),
        entry=entry_path,
        icon=icon_path,
        bundle_id=app_raw.get("bundle_id"),
        app_type=app_type,
        port=int(app_raw.get("port", 5000)),
        show_terminal=bool(app_raw.get("show_terminal", False)),
    )

    # [build]
    b = merged["build"]
    build = BuildConfig(
        python_version=raw.get("build", {}).get("python_version"),  # None if not set
        output_dir=(project_root / b["output_dir"]).resolve(),
        optimize_level=int(b["optimize_level"]),
        zip_site_packages=bool(b["zip_site_packages"]),
        strip_stdlib=bool(b["strip_stdlib"]),
        strip_tests=bool(b["strip_tests"]),
        exclude_packages=list(b["exclude_packages"]),
    )

    # [permissions]
    p = merged["permissions"]
    permissions = PermissionsConfig(
        camera=bool(p["camera"]),
        microphone=bool(p["microphone"]),
        location=bool(p["location"]),
        files_user_selected=bool(p["files_user_selected"]),
        files_downloads_read=bool(p["files_downloads_read"]),
    )

    # [exclude]
    exclude = ExcludeConfig(patterns=list(merged["exclude"]["patterns"]))

    # [env] — 任意 key/value，值统一转为字符串
    raw_env = raw.get("env", {})
    env = EnvConfig(vars={k: str(v) for k, v in raw_env.items()})

    return app, build, permissions, exclude, env


# ---------------------------------------------------------------------------
# Python 版本检测（必须显式指定）
# ---------------------------------------------------------------------------

def _require_python_version(explicit: str | None) -> str:
    """
    python_version 是必填项，必须在 macpack.toml [build] 中显式指定。
    不再自动从 venv 检测，以确保构建结果可重复。
    """
    if not explicit or not explicit.strip():
        raise FatalError(
            code=Errors.PYTHON_VERSION_REQUIRED,
            message="macpack.toml 未指定 Python 版本（python_version 是必填项）",
            detail="macpack 需要明确知道要打包的 Python 版本，不自动猜测",
            hint='在 macpack.toml [build] 中添加（三段式版本号，例如）：\n\n'
                 '    [build]\n'
                 '    python_version = "3.12.8"\n\n'
                 '不确定版本？在项目目录运行：python3 --version',
        )
    return explicit.strip()


# ---------------------------------------------------------------------------
# 图标验证
# ---------------------------------------------------------------------------

def _validate_icon(icon_path: Path) -> None:
    """
    验证用户提供的图标文件：
    - 文件必须存在
    - 格式必须是 .icns / .png（正方形）/ .ico，macpack 自动转换为 .icns
    - PNG 必须是正方形，建议至少 512×512px
    """
    if not icon_path.exists():
        raise FatalError(
            code=Errors.INVALID_ICON,
            message=f"找不到图标文件：{icon_path.name}",
            detail=f"文件路径：{icon_path}",
            hint='检查 macpack.toml [app] 中的路径是否正确，例如：\n\n'
                 '    [app]\n'
                 '    icon = "assets/icon.png"\n\n'
                 '路径相对于项目根目录。',
        )

    suffix = icon_path.suffix.lower()

    if suffix == ".icns":
        return  # .icns 本身是多尺寸容器，直接接受

    if suffix == ".ico":
        return  # .ico 格式，bundler 会用 sips 自动转换

    if suffix == ".png":
        try:
            data = icon_path.read_bytes()
            if data[:8] != b"\x89PNG\r\n\x1a\n":
                raise ValueError("不是有效的 PNG 文件")
            width  = int.from_bytes(data[16:20], "big")
            height = int.from_bytes(data[20:24], "big")
        except Exception as e:
            raise FatalError(
                code=Errors.INVALID_ICON,
                message=f"无法读取图标文件：{icon_path.name}",
                detail=str(e),
                hint='请提供有效的正方形 .png 文件（建议 1024×1024px）或 .icns 文件。\n'
                     '免费生成图标：https://favicon.io/favicon-generator/',
            ) from e

        if width != height:
            raise FatalError(
                code=Errors.INVALID_ICON,
                message=f"图标必须是正方形，当前尺寸：{width}×{height}px",
                detail=f"文件路径：{icon_path}",
                hint=f'请将图标裁剪为正方形后重试。\n\n'
                     f'用 sips 快速裁剪（取较小边）：\n'
                     f'    sips -z {min(width, height)} {min(width, height)} "{icon_path.name}"\n\n'
                     f'或在 Preview.app 中打开 → 工具 → 调整大小，设置宽高相等。',
            )

        if width < 512:
            warn(
                f"图标尺寸偏小（{width}×{height}px），建议使用 1024×1024px，"
                f"否则在 Retina 屏幕上可能显示模糊"
            )
        return

    raise FatalError(
        code=Errors.INVALID_ICON,
        message=f"不支持的图标格式：{suffix!r}",
        detail=f"文件路径：{icon_path}",
        hint='icon 支持以下格式（macpack 自动转换为 .icns）：\n'
             '  .icns  — macOS 原生格式，直接使用\n'
             '  .png   — 正方形图片（建议 1024×1024px）\n'
             '  .ico   — Windows 图标格式，自动转换\n\n'
             '免费生成图标：\n'
             '  https://favicon.io/favicon-generator/  → 下载 .ico 或 .png\n'
             '  https://www.canva.com  → 导出 1024×1024px PNG',
    )


# ---------------------------------------------------------------------------
# venv / site-packages 检测
# ---------------------------------------------------------------------------

def _find_venv(project_root: Path) -> Path | None:
    """在项目根目录下查找 venv（.venv / venv）。"""
    for name in (".venv", "venv", "env"):
        candidate = project_root / name
        if (candidate / "pyvenv.cfg").exists():
            return candidate
    return None


def _find_site_packages(project_root: Path) -> Path | None:
    """返回 venv 中 site-packages 的路径，找不到返回 None。"""
    venv = _find_venv(project_root)
    if not venv:
        return None
    # site-packages 位于 lib/pythonX.Y/site-packages/
    lib = venv / "lib"
    if not lib.exists():
        return None
    for py_dir in lib.iterdir():
        sp = py_dir / "site-packages"
        if sp.is_dir():
            return sp
    return None


def _list_packages(site_packages: Path) -> list[str]:
    """返回 site-packages 中顶级包/模块名列表。"""
    names: list[str] = []
    for item in site_packages.iterdir():
        if item.suffix in {".dist-info", ".egg-info", ".egg-link"}:
            continue
        if item.name.startswith("_") and item.name != "_distutils_hack":
            # 跳过内部包（如 _distutils_hack 是例外），保留用户包
            pass
        names.append(item.name.split(".")[0])
    # 去重
    return list(dict.fromkeys(names))


# ---------------------------------------------------------------------------
# AST import 扫描
# ---------------------------------------------------------------------------

# 扫描时始终跳过这些目录（不是用户代码）
_SCAN_EXCLUDE_DIRS: frozenset[str] = frozenset({
    ".venv", "venv", "env",           # 虚拟环境
    "__pycache__",                    # 编译缓存
    ".git", ".svn", ".hg",            # 版本控制
    "dist", "build",                  # 构建产物
    "node_modules",                   # 前端依赖（偶有混合项目）
    ".tox", ".mypy_cache", ".ruff_cache",
})


def collect_imports(src_dir: Path) -> tuple[set[str], bool]:
    """
    递归扫描 src_dir 下所有 .py 文件（跳过 venv / __pycache__ 等），
    提取顶级 import 名。
    返回 (imports, has_dynamic_imports)。
    has_dynamic_imports=True 时说明存在无法静态分析的动态导入。
    """
    imports: set[str] = set()
    has_dynamic = False

    def _iter_py_files(directory: Path):
        for item in directory.iterdir():
            if item.is_dir():
                if item.name in _SCAN_EXCLUDE_DIRS:
                    continue
                yield from _iter_py_files(item)
            elif item.suffix == ".py":
                yield item

    for py_file in _iter_py_files(src_dir):
        try:
            tree = ast.parse(py_file.read_text(errors="ignore"))
        except SyntaxError:
            w = BuildWarning(
                code=Errors.AST_PARSE_FAILED,
                message=f"无法解析 {py_file.name}（语法错误），跳过该文件",
                detail=f"文件路径：{py_file}",
                hint="检查文件是否有语法错误",
            )
            print_error(w)
            continue

        for node in ast.walk(tree):
            # 普通 import / from import
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.add(node.module.split(".")[0])

            # 动态 import 检测
            elif isinstance(node, ast.Call):
                func = node.func
                # __import__("xxx")
                if isinstance(func, ast.Name) and func.id == "__import__":
                    has_dynamic = True
                # importlib.import_module("xxx")
                elif isinstance(func, ast.Attribute) and func.attr == "import_module":
                    has_dynamic = True

    return imports, has_dynamic


# ---------------------------------------------------------------------------
# C 扩展检测
# ---------------------------------------------------------------------------

def detect_c_extensions(site_packages: Path | None) -> bool:
    """检测 site-packages 中是否存在 .so / .dylib 文件。"""
    if site_packages is None or not site_packages.exists():
        return False
    for _ in site_packages.rglob("*.so"):
        return True
    for _ in site_packages.rglob("*.dylib"):
        return True
    return False


# ---------------------------------------------------------------------------
# 公共入口
# ---------------------------------------------------------------------------

def analyze(project_root: Path, cli_overrides: dict | None = None) -> AnalysisResult:
    """
    执行 Phase 1 分析，返回 AnalysisResult。

    cli_overrides: CLI 参数覆盖（如 --entry, --name），格式同 macpack.toml 的 raw dict。
    """
    raw = _load_toml(project_root)
    if cli_overrides:
        raw = _merge(raw, cli_overrides)

    app, build, permissions, exclude, env = _parse_config(project_root, raw)

    # 读取 .env 文件（适合存放密钥，不提交到代码库），[env] section 优先级更高
    dotenv_vars = _load_dotenv(project_root)
    if dotenv_vars:
        merged_env_vars = {**dotenv_vars, **env.vars}  # toml [env] 覆盖 .env 同名键
        env = EnvConfig(vars=merged_env_vars)
        info(f"从 .env 文件读取了 {len(dotenv_vars)} 个环境变量")

    # Python 版本（必须显式指定）
    python_version = _require_python_version(build.python_version)

    # requirements.txt（必须存在）
    req_file = project_root / "requirements.txt"
    if not req_file.exists():
        raise FatalError(
            code=Errors.REQUIREMENTS_NOT_FOUND,
            message="找不到 requirements.txt 文件",
            detail=f"期望路径：{req_file}",
            hint='请在项目根目录创建 requirements.txt，例如：\n\n'
                 '    pip freeze > requirements.txt\n\n'
                 '如果使用 venv，先激活再执行上面命令：\n'
                 '    source .venv/bin/activate\n'
                 '    pip freeze > requirements.txt',
        )

    # 依赖
    site_packages = _find_site_packages(project_root)
    if site_packages is None:
        # 没有 venv 时发出警告，后续 collector 会尝试 uv 临时安装
        warn("未找到 venv，将尝试通过 uv 安装依赖")
        dep_packages = []
    else:
        dep_packages = _list_packages(site_packages)

    # AST 扫描入口文件所在目录
    src_dir = app.entry.parent
    all_imports, has_dynamic = collect_imports(src_dir)

    if has_dynamic:
        w = BuildWarning(
            code=Errors.DYNAMIC_IMPORT,
            message="检测到动态 import，无法静态分析完整依赖",
            detail="将保留全部 site-packages，跳过裁剪",
            hint="如需减小体积，请检查 __import__() / importlib.import_module() 调用",
        )
        print_error(w)

    has_c_ext = detect_c_extensions(site_packages)
    if has_c_ext:
        info("检测到 C 扩展（.so 文件），将在 Phase 4 修复 @rpath")

    info(f"分析完成：{len(dep_packages)} 个依赖包，Python {python_version}")

    if env.vars:
        info(f"检测到 \\[env] 配置：{len(env.vars)} 个环境变量将注入 bundle")

    return AnalysisResult(
        project_root=project_root,
        app=app,
        build=build,
        permissions=permissions,
        exclude=exclude,
        env=env,
        python_version=python_version,
        site_packages_dir=site_packages,
        all_imports=all_imports,
        has_c_extensions=has_c_ext,
        has_dynamic_imports=has_dynamic,
        dep_packages=dep_packages,
    )
