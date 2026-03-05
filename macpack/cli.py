# macpack/cli.py
#
# 职责：CLI 入口（基于 click）
# - macpack build    — 5 阶段打包流水线
# - macpack check    — 打包前项目检查（config / icon / python / deps / entry / all）
# - macpack config   — 配置工具（template）
# - macpack env      — 管理已打包 app 的环境变量
# - macpack cache    — 管理 Python 解释器缓存
# - macpack clean    — 清理临时构建文件
# - macpack debug    — 查看构建调试信息

from __future__ import annotations

import ast
import platform
import re
import shutil
import sys
import tomllib
from pathlib import Path

import click

from macpack.utils.errors import Errors, FatalError, MacPackError
from macpack.utils.logger import console, info, phase, print_error

# 已知会启动 HTTP 服务的包——如果 requirements.txt 含这些但 type != "server"，给出提示
_SERVER_PACKAGES = {
    "flask", "fastapi", "django", "starlette", "tornado",
    "aiohttp", "bottle", "falcon", "quart", "sanic",
    "uvicorn", "gunicorn", "hypercorn", "waitress",
    "cherrypy", "hug",
}


# ---------------------------------------------------------------------------
# 架构检测
# ---------------------------------------------------------------------------

def _assert_apple_silicon() -> None:
    machine = platform.machine()
    if machine != "arm64":
        raise FatalError(
            code=Errors.NOT_APPLE_SILICON,
            message=f"MacPack 仅支持 Apple Silicon Mac (arm64)。当前架构：{machine}",
            hint="请在 Apple Silicon Mac 上运行 macpack",
        )


# ---------------------------------------------------------------------------
# CLI 主组
# ---------------------------------------------------------------------------

_EPILOG = (
    "常用命令：\n\n"
    "  macpack check all       — 打包前检查项目配置\n"
    "  macpack build           — 打包项目为 .app + .dmg\n"
    "  macpack config template — 查看 macpack.toml 完整模板\n"
    "  macpack env set KEY VAL --app MyApp.app  — 打包后更新密钥\n\n"
    "项目根目录必须包含：\n\n"
    "  macpack.toml      — 配置文件（运行 macpack config template 查看模板）\n"
    "  requirements.txt  — 依赖清单（pip freeze > requirements.txt）\n\n"
    "GitHub: https://github.com/yourname/macpack"
)


@click.group(
    context_settings={"help_option_names": ["--help", "-h"]},
    epilog=_EPILOG,
)
@click.version_option(package_name="macpack")
def main() -> None:
    """MacPack — 将 Python 项目一键打包为 Apple Silicon Mac 可运行的 .dmg

    目标机器无需安装 Python，双击 .dmg 即可运行。
    """


# ---------------------------------------------------------------------------
# macpack build
# ---------------------------------------------------------------------------

@main.command()
@click.option("--entry",   "-e", default=None, help="入口文件（覆盖 macpack.toml）")
@click.option("--name",    "-n", default=None, help="应用名称（覆盖 macpack.toml）")
@click.option("--output",  "-o", default=None, help="输出目录（覆盖 macpack.toml）")
@click.option("--python",  "-p", default=None, help="Python 版本，如 3.12.8（覆盖 macpack.toml）")
@click.option("--no-zip",  is_flag=True, default=False, help="不打包 site-packages 为 deps.zip")
@click.option("--no-strip",is_flag=True, default=False, help="不裁剪标准库")
@click.option("--project", default=".", show_default=True, help="项目根目录")
def build(
    entry: str | None,
    name: str | None,
    output: str | None,
    python: str | None,
    no_zip: bool,
    no_strip: bool,
    project: str,
) -> None:
    """将 Python 项目打包为 .app + .dmg"""
    _assert_apple_silicon()

    project_root = Path(project).resolve()

    cli_overrides: dict = {}
    if entry or name:
        cli_overrides["app"] = {}
        if entry:
            cli_overrides["app"]["entry"] = entry
        if name:
            cli_overrides["app"]["name"] = name
    if output or python or no_zip or no_strip:
        cli_overrides["build"] = {}
        if output:
            cli_overrides["build"]["output_dir"] = output
        if python:
            cli_overrides["build"]["python_version"] = python
        if no_zip:
            cli_overrides["build"]["zip_site_packages"] = False
        if no_strip:
            cli_overrides["build"]["strip_stdlib"] = False

    build_tmp = None

    try:
        with phase(1):
            from macpack.core.analyzer import analyze
            analysis = analyze(project_root, cli_overrides or None)
            build_tmp = analysis.build.output_dir / ".macpack_build_tmp"

        with phase(2):
            from macpack.core.collector import collect
            collect_result = collect(analysis)

        with phase(3):
            from macpack.core.optimizer import optimize
            opt_result = optimize(
                collect_result,
                optimize_level=analysis.build.optimize_level,
                zip_site_packages=analysis.build.zip_site_packages,
            )

        with phase(4):
            from macpack.core.bundler import bundle
            bundle_result = bundle(analysis, opt_result)

        with phase(5):
            from macpack.core.packer import pack
            dmg_path = pack(
                bundle_result,
                output_dir=analysis.build.output_dir,
                build_tmp=collect_result.build_tmp,
            )

        console.print(f"\n[bold green]完成！[/]  {dmg_path}\n")

    except FatalError as err:
        print_error(err)
        sys.exit(1)
    except MacPackError as err:
        print_error(err)
        sys.exit(1)
    except KeyboardInterrupt:
        console.print("\n[yellow]已取消[/]")
        sys.exit(130)
    except Exception as err:
        console.print(f"[bold red][FATAL][/]  未预期的错误：{err}")
        if build_tmp and build_tmp.exists():
            console.print(f"[dim]临时文件保留在 {build_tmp}[/]")
        raise


# ---------------------------------------------------------------------------
# macpack check — 打包前项目检查
# ---------------------------------------------------------------------------

@main.group()
def check() -> None:
    """打包前检查项目配置是否就绪（建议每次打包前先运行 macpack check all）"""


# ── 内部：各项检查的核心逻辑 ────────────────────────────────────────────────

class _Issue:
    """单条检查问题记录。"""
    def __init__(self, kind: str, title: str, detail: str, hint: str = "") -> None:
        self.kind  = kind   # "error" | "warn"
        self.title = title
        self.detail = detail
        self.hint  = hint


def _run_check_config(project_root: Path) -> list[_Issue]:
    """检查 macpack.toml 的内容合法性。"""
    issues: list[_Issue] = []
    toml_path = project_root / "macpack.toml"

    if not toml_path.exists():
        issues.append(_Issue(
            "error", "macpack.toml 不存在",
            f"期望路径：{toml_path}",
            "运行 macpack config template 查看完整模板，复制后保存为 macpack.toml",
        ))
        return issues  # 后续检查无意义

    try:
        with open(toml_path, "rb") as f:
            raw = tomllib.load(f)
    except Exception as e:
        issues.append(_Issue(
            "error", "macpack.toml 语法错误",
            str(e),
            "请检查 TOML 格式（常见问题：字符串未用引号，列表逗号缺失）",
        ))
        return issues

    app = raw.get("app", {})
    build = raw.get("build", {})

    # [app] name
    if not app.get("name"):
        issues.append(_Issue(
            "error", "[app] name 是必填项",
            "当前：未设置",
            '[app]\nname = "MyApp"',
        ))

    # [build] python_version
    pv = build.get("python_version", "")
    if not pv:
        issues.append(_Issue(
            "error", "[build] python_version 是必填项",
            "当前：未设置",
            '[build]\npython_version = "3.12.8"    # 运行 python3 --version 查看版本',
        ))
    elif not re.fullmatch(r"\d+\.\d+\.\d+", str(pv).strip()):
        issues.append(_Issue(
            "error", f"[build] python_version 格式错误：{pv!r}",
            "必须是三段式版本号",
            f'python_version = "3.12.8"    # 不是 "{pv}"',
        ))

    # [app] entry 文件存在性
    entry_rel = app.get("entry", "main.py")
    entry_path = (project_root / entry_rel).resolve()
    if not entry_path.exists():
        issues.append(_Issue(
            "error", f"入口文件不存在：{entry_rel}",
            f"期望路径：{entry_path}",
            f'[app]\nentry = "{entry_rel}"    # 请确认文件名正确',
        ))

    # [app] icon 存在性 + 格式
    icon_rel = app.get("icon")
    if icon_rel:
        icon_path = (project_root / icon_rel).resolve()
        if not icon_path.exists():
            issues.append(_Issue(
                "error", f"图标文件不存在：{icon_rel}",
                f"期望路径：{icon_path}",
                "请确认 icon 路径正确，或删除该行让 macpack 自动生成默认图标",
            ))
        elif icon_path.suffix.lower() == ".png":
            try:
                data = icon_path.read_bytes()
                w = int.from_bytes(data[16:20], "big")
                h = int.from_bytes(data[20:24], "big")
                if w != h:
                    issues.append(_Issue(
                        "error", f"图标不是正方形：{w}×{h}px",
                        f"文件：{icon_path}",
                        f'sips -z {min(w,h)} {min(w,h)} "{icon_rel}"  # 裁剪为正方形',
                    ))
                elif w < 512:
                    issues.append(_Issue(
                        "warn", f"图标尺寸偏小（{w}×{h}px），建议至少 512×512px",
                        f"文件：{icon_path}",
                        "Retina 屏幕下可能模糊。推荐 1024×1024px。",
                    ))
            except Exception:
                issues.append(_Issue(
                    "warn", f"无法读取图标尺寸：{icon_rel}",
                    "文件可能损坏",
                    "请确认文件是有效的 .png 或 .icns",
                ))
        elif icon_path.suffix.lower() not in (".icns", ".png", ".ico"):
            issues.append(_Issue(
                "error", f"不支持的图标格式：{icon_path.suffix}",
                f"文件：{icon_path}",
                "支持格式：.icns / .png（正方形）/ .ico\n"
                "免费生成：https://favicon.io/favicon-generator/",
            ))

    # [app] type 值合法性
    app_type = app.get("type")
    if app_type and app_type not in ("script", "server"):
        issues.append(_Issue(
            "error", f'[app] type 值无效：{app_type!r}',
            "只支持 \"script\" 或 \"server\"",
            'type = "script"   # 数据脚本\n    type = "server"   # Flask/FastAPI 等',
        ))

    # server 包检测
    req_file = project_root / "requirements.txt"
    if req_file.exists():
        req_text = req_file.read_text(errors="ignore").lower()
        found_server_pkgs = [p for p in _SERVER_PACKAGES if re.search(rf"^\s*{p}[=<>!\[]", req_text, re.MULTILINE)]
        current_type = app.get("type", "script")
        if found_server_pkgs and current_type != "server":
            issues.append(_Issue(
                "warn",
                f"requirements.txt 含 HTTP 服务包：{', '.join(found_server_pkgs)}",
                "但 [app] type 不是 \"server\"",
                '如果这是一个 Web 应用，建议设置：\n    [app]\n    type = "server"\n    port = 5000',
            ))

    return issues


def _run_check_icon(icon_path: Path) -> list[_Issue]:
    """检查图标文件。"""
    issues: list[_Issue] = []
    if not icon_path.exists():
        issues.append(_Issue("error", f"找不到图标文件：{icon_path.name}", str(icon_path)))
        return issues

    suffix = icon_path.suffix.lower()
    if suffix == ".icns":
        return []  # icns 格式信任其内容

    if suffix == ".ico":
        return []  # ico 格式，bundler 自动转换，不做尺寸检查

    if suffix != ".png":
        issues.append(_Issue(
            "error", f"不支持的图标格式：{suffix}",
            str(icon_path),
            "支持格式：.icns / .png（正方形，建议 1024×1024px）/ .ico\n"
            "免费生成：https://favicon.io/favicon-generator/",
        ))
        return issues

    try:
        data = icon_path.read_bytes()
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError("不是有效的 PNG 文件")
        w = int.from_bytes(data[16:20], "big")
        h = int.from_bytes(data[20:24], "big")
    except Exception as e:
        issues.append(_Issue("error", "无法读取 PNG 文件", str(e)))
        return issues

    if w != h:
        issues.append(_Issue(
            "error", f"图标不是正方形：{w}×{h}px",
            str(icon_path),
            f'快速裁剪：sips -z {min(w,h)} {min(w,h)} "{icon_path.name}"',
        ))
    elif w < 512:
        issues.append(_Issue(
            "warn", f"图标尺寸偏小（{w}×{h}px），建议 1024×1024px",
            str(icon_path),
            "Retina 屏幕下可能模糊",
        ))
    return issues


def _run_check_python(project_root: Path) -> list[_Issue]:
    """检查 python_version 字段。"""
    issues: list[_Issue] = []
    toml_path = project_root / "macpack.toml"
    if not toml_path.exists():
        issues.append(_Issue("error", "macpack.toml 不存在，无法检查 python_version", ""))
        return issues
    try:
        with open(toml_path, "rb") as f:
            raw = tomllib.load(f)
    except Exception as e:
        issues.append(_Issue("error", "macpack.toml 语法错误", str(e)))
        return issues

    pv = raw.get("build", {}).get("python_version", "")
    if not pv:
        issues.append(_Issue(
            "error", "[build] python_version 未设置",
            "",
            '[build]\npython_version = "3.12.8"    # 运行 python3 --version 查看',
        ))
    elif not re.fullmatch(r"\d+\.\d+\.\d+", str(pv).strip()):
        issues.append(_Issue(
            "error", f"python_version 格式错误：{pv!r}",
            "必须是三段式，例如 3.12.8",
            f'python_version = "3.12.8"',
        ))
    return issues


def _run_check_deps(project_root: Path) -> list[_Issue]:
    """检查 requirements.txt。"""
    issues: list[_Issue] = []
    req = project_root / "requirements.txt"
    if not req.exists():
        issues.append(_Issue(
            "error", "requirements.txt 不存在",
            str(req),
            "pip freeze > requirements.txt",
        ))
    elif req.stat().st_size == 0:
        issues.append(_Issue(
            "warn", "requirements.txt 是空文件",
            str(req),
            "如果项目有第三方依赖，运行：pip freeze > requirements.txt",
        ))
    return issues


def _run_check_entry(project_root: Path) -> list[_Issue]:
    """检查入口文件存在且语法正确。"""
    issues: list[_Issue] = []
    toml_path = project_root / "macpack.toml"
    entry_rel = "main.py"
    if toml_path.exists():
        try:
            with open(toml_path, "rb") as f:
                raw = tomllib.load(f)
            entry_rel = raw.get("app", {}).get("entry", "main.py")
        except Exception:
            pass

    entry_path = (project_root / entry_rel).resolve()
    if not entry_path.exists():
        issues.append(_Issue(
            "error", f"入口文件不存在：{entry_rel}",
            str(entry_path),
            f'[app]\nentry = "{entry_rel}"    # 确认文件名拼写',
        ))
        return issues

    try:
        source = entry_path.read_text(encoding="utf-8", errors="ignore")
        ast.parse(source)
    except SyntaxError as e:
        issues.append(_Issue(
            "error", f"入口文件 {entry_rel} 有语法错误",
            f"行 {e.lineno}：{e.msg}",
            "修复语法错误后重试",
        ))
    return issues


def _print_issues(issues: list[_Issue], section: str) -> None:
    """打印一组检查结果。"""
    if not issues:
        console.print(f"  [green]✓[/]  {section}")
        return
    errors = [i for i in issues if i.kind == "error"]
    warns  = [i for i in issues if i.kind == "warn"]
    if errors:
        console.print(f"  [red]✗[/]  {section}")
    else:
        console.print(f"  [yellow]⚠[/]  {section}")
    for issue in issues:
        icon = "[red]✗[/]" if issue.kind == "error" else "[yellow]⚠[/]"
        console.print(f"       {icon}  {issue.title}")
        if issue.detail:
            console.print(f"           [dim]{issue.detail}[/]")
        if issue.hint:
            for line in issue.hint.splitlines():
                console.print(f"           [cyan]→[/] {line}")


# ── check config ─────────────────────────────────────────────────────────────

@check.command("config")
@click.option("--project", default=".", show_default=True, help="项目根目录")
def check_config(project: str) -> None:
    """检查 macpack.toml 配置文件是否合法"""
    root = Path(project).resolve()
    issues = _run_check_config(root)
    _print_issues(issues, "macpack.toml")
    if any(i.kind == "error" for i in issues):
        sys.exit(1)


# ── check icon ───────────────────────────────────────────────────────────────

@check.command("icon")
@click.option("--icon", "-i", default=None, help="图标文件路径（优先于 macpack.toml 中的 icon）")
@click.option("--project", default=".", show_default=True, help="项目根目录")
def check_icon(icon: str | None, project: str) -> None:
    """检查图标文件格式和尺寸（必须是正方形 .png 或 .icns）"""
    root = Path(project).resolve()

    if icon:
        icon_path = Path(icon).resolve()
    else:
        toml_path = root / "macpack.toml"
        if not toml_path.exists():
            console.print("[yellow]⚠[/]  macpack.toml 不存在，无法读取 icon 路径")
            console.print("    用法：macpack check icon --icon assets/icon.png")
            sys.exit(1)
        try:
            with open(toml_path, "rb") as f:
                raw = tomllib.load(f)
        except Exception as e:
            console.print(f"[red]✗[/]  macpack.toml 语法错误：{e}")
            sys.exit(1)
        icon_rel = raw.get("app", {}).get("icon")
        if not icon_rel:
            console.print("  [yellow]⚠[/]  macpack.toml 未设置 icon，将使用 macpack 默认图标")
            console.print("         如需自定义图标，在 macpack.toml [app] 中添加 icon = \"assets/icon.png\"")
            console.print("         免费制作：https://www.canva.com（1024×1024px 正方形 PNG）")
            return
        icon_path = (root / icon_rel).resolve()

    issues = _run_check_icon(icon_path)
    _print_issues(issues, f"icon: {icon_path.name}")
    if any(i.kind == "error" for i in issues):
        sys.exit(1)


# ── check python ─────────────────────────────────────────────────────────────

@check.command("python")
@click.option("--project", default=".", show_default=True, help="项目根目录")
def check_python(project: str) -> None:
    """检查 macpack.toml 中 python_version 格式是否正确"""
    root = Path(project).resolve()
    issues = _run_check_python(root)
    _print_issues(issues, "python_version")
    if any(i.kind == "error" for i in issues):
        sys.exit(1)


# ── check deps ───────────────────────────────────────────────────────────────

@check.command("deps")
@click.option("--project", default=".", show_default=True, help="项目根目录")
def check_deps(project: str) -> None:
    """检查 requirements.txt 是否存在"""
    root = Path(project).resolve()
    issues = _run_check_deps(root)
    _print_issues(issues, "requirements.txt")
    if any(i.kind == "error" for i in issues):
        sys.exit(1)


# ── check entry ──────────────────────────────────────────────────────────────

@check.command("entry")
@click.option("--project", default=".", show_default=True, help="项目根目录")
def check_entry(project: str) -> None:
    """检查入口文件是否存在且语法正确"""
    root = Path(project).resolve()
    issues = _run_check_entry(root)
    _print_issues(issues, "entry file")
    if any(i.kind == "error" for i in issues):
        sys.exit(1)


# ── check all ────────────────────────────────────────────────────────────────

@check.command("all")
@click.option("--project", default=".", show_default=True, help="项目根目录")
def check_all(project: str) -> None:
    """运行所有检查并输出汇总（推荐每次打包前执行）"""
    root = Path(project).resolve()
    console.print(f"\n[bold]macpack check[/]  项目：{root}\n")

    checks: list[tuple[str, list[_Issue]]] = [
        ("macpack.toml", _run_check_config(root)),
        ("python_version", _run_check_python(root)),
        ("requirements.txt", _run_check_deps(root)),
        ("entry file", _run_check_entry(root)),
    ]

    # icon 单独处理（可能未配置，不算错误）
    toml_path = root / "macpack.toml"
    icon_issues: list[_Issue] = []
    try:
        with open(toml_path, "rb") as f:
            raw = tomllib.load(f)
        icon_rel = raw.get("app", {}).get("icon")
        if icon_rel:
            icon_issues = _run_check_icon((root / icon_rel).resolve())
            checks.append((f"icon ({icon_rel})", icon_issues))
        else:
            console.print("  [dim]-[/]  icon              未设置（将使用默认图标）")
    except Exception:
        pass

    for section, issues in checks:
        _print_issues(issues, section)

    total_errors = sum(1 for _, issues in checks for i in issues if i.kind == "error")
    total_warns  = sum(1 for _, issues in checks for i in issues if i.kind == "warn")

    console.print()
    if total_errors == 0 and total_warns == 0:
        console.print("[bold green]所有检查通过，可以运行 macpack build[/]")
    elif total_errors == 0:
        console.print(f"[bold yellow]{total_warns} 个警告（不影响打包，建议修复）[/]")
        console.print("[green]无错误，可以运行 macpack build[/]")
    else:
        console.print(f"[bold red]{total_errors} 个错误[/]，{total_warns} 个警告，请修复后再打包")
        sys.exit(1)


# ---------------------------------------------------------------------------
# macpack config
# ---------------------------------------------------------------------------

@main.group()
def config() -> None:
    """配置工具（查看模板、验证配置等）"""


@config.command("template")
@click.option("--type", "app_type", default=None,
              type=click.Choice(["script", "server"]),
              help="显示特定类型的简短示例（script 或 server）")
def config_template(app_type: str | None) -> None:
    """打印 macpack.toml 完整模板（可直接复制使用）

    示例：

      macpack config template > macpack.toml        # 生成配置文件

      macpack config template --type server         # 查看 server 类型示例

    注意：模板与 README.md 中的内容保持一致。
    """
    from macpack._template import FULL_TEMPLATE, SCRIPT_EXAMPLE, SERVER_EXAMPLE

    if app_type == "script":
        console.print(SCRIPT_EXAMPLE)
    elif app_type == "server":
        console.print(SERVER_EXAMPLE)
    else:
        console.print(FULL_TEMPLATE)
        console.print("─" * 72)
        console.print("\n[dim]具体示例：[/]")
        console.print("\n[bold]# 示例 A — script 类型（数据脚本、定时任务）[/]")
        console.print(SCRIPT_EXAMPLE)
        console.print("\n[bold]# 示例 B — server 类型（Flask / FastAPI）[/]")
        console.print(SERVER_EXAMPLE)


# ---------------------------------------------------------------------------
# macpack clean
# ---------------------------------------------------------------------------

@main.command()
@click.option("--output", "-o", default="./dist", show_default=True, help="输出目录")
def clean(output: str) -> None:
    """清理输出目录中的临时构建文件"""
    tmp = Path(output) / ".macpack_build_tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
        info(f"已清理：{tmp}")
    else:
        info("没有临时文件需要清理")


# ---------------------------------------------------------------------------
# macpack cache
# ---------------------------------------------------------------------------

@main.group()
def cache() -> None:
    """管理 Python 解释器缓存"""


@cache.command("show")
def cache_show() -> None:
    """显示缓存目录及各版本占用空间"""
    from macpack.utils.fs import dir_size
    cache_root = Path.home() / ".macpack" / "cache" / "python"
    if not cache_root.exists() or not any(cache_root.iterdir()):
        info("缓存为空")
        return
    for version_dir in sorted(cache_root.iterdir()):
        size_mb = dir_size(version_dir) / 1024 / 1024
        info(f"Python {version_dir.name}  {size_mb:.1f} MB  ({version_dir})")


@cache.command("clean")
@click.option("--version", "-v", default=None, help="仅清理指定版本，不指定则清理全部")
def cache_clean(version: str | None) -> None:
    """清理 Python 解释器缓存"""
    cache_root = Path.home() / ".macpack" / "cache" / "python"
    if not cache_root.exists():
        info("缓存为空")
        return

    if version:
        target = cache_root / version
        if target.exists():
            shutil.rmtree(target)
            info(f"已清理 Python {version} 缓存")
        else:
            info(f"未找到 Python {version} 缓存")
    else:
        shutil.rmtree(cache_root)
        info("已清理全部 Python 解释器缓存")


# ---------------------------------------------------------------------------
# macpack env
# ---------------------------------------------------------------------------

@main.group()
def env() -> None:
    """管理已打包 app 的环境变量（无需重新打包）"""


def _parse_env_sh(content: str) -> dict[str, str]:
    """解析 .env.sh 文件，返回 {KEY: VALUE} 字典。"""
    result: dict[str, str] = {}
    for line in content.splitlines():
        if not line.startswith("export "):
            continue
        rest = line[len("export "):]
        if "=" not in rest:
            continue
        key, _, raw_value = rest.partition("=")
        key = key.strip()
        value = raw_value.strip()
        if value.startswith("'") and value.endswith("'"):
            value = value[1:-1].replace("'\\''", "'")
        result[key] = value
    return result


@env.command("show")
@click.option("--app", "-a", required=True, help=".app bundle 路径")
def env_show(app: str) -> None:
    """显示 app bundle 中已注入的环境变量"""
    env_file = Path(app) / "Contents" / "Resources" / ".env.sh"
    if not env_file.exists():
        info("此 app 没有注入任何环境变量（.env.sh 不存在）")
        return
    vars_found = _parse_env_sh(env_file.read_text(encoding="utf-8"))
    if not vars_found:
        info("没有找到任何环境变量")
        return
    for k, v in vars_found.items():
        console.print(f"  [cyan]{k}[/] = {v!r}")


@env.command("set")
@click.argument("key")
@click.argument("value")
@click.option("--app", "-a", required=True, help=".app bundle 路径")
def env_set(key: str, value: str, app: str) -> None:
    """设置 app bundle 中的环境变量（无需重新打包）"""
    from macpack.builders.launcher import write_env_sh
    env_file = Path(app) / "Contents" / "Resources" / ".env.sh"

    existing: dict[str, str] = {}
    if env_file.exists():
        existing = _parse_env_sh(env_file.read_text(encoding="utf-8"))

    existing[key] = value
    write_env_sh(existing, env_file)
    info(f"已设置 {key}")
    info(f"文件路径：{env_file}")


# ---------------------------------------------------------------------------
# macpack debug
# ---------------------------------------------------------------------------

@main.group()
def debug() -> None:
    """查看构建调试信息"""


@debug.command("show")
def debug_show() -> None:
    """显示最近一次失败的 debug 信息"""
    debug_root = Path.home() / ".macpack" / "debug"
    if not debug_root.exists():
        info("没有 debug 记录")
        return
    sessions = sorted(debug_root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
    if not sessions:
        info("没有 debug 记录")
        return
    latest = sessions[0]
    info(f"最近一次失败：{latest}")
    for f in sorted(latest.iterdir()):
        size_kb = f.stat().st_size // 1024
        console.print(f"  {f.name}  ({size_kb} KB)")
