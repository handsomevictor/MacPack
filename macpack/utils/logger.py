# macpack/utils/logger.py
#
# 职责：统一日志与进度条
# - 基于 rich 提供带颜色的 INFO / WARN / ERROR / FATAL 日志输出
# - 提供阶段进度条（Phase 1/5 … Phase 5/5）
# - 提供文件下载进度条（配合 httpx 流式下载）
# - 构建结束后渲染体积报告表格（rich.table）
# - 构建失败时将完整日志写入 ~/.macpack/debug/{timestamp}/build.log

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from rich.console import Console
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    SpinnerColumn,
    TaskID,
    TextColumn,
    TimeElapsedColumn,
    TransferSpeedColumn,
)
from rich.table import Table
from rich.text import Text

from macpack.utils.errors import BuildWarning, FatalError, MacPackError, format_error

# 全局 console 实例，stderr 用于日志（不污染 stdout）
console = Console(stderr=True)


# ---------------------------------------------------------------------------
# 基础日志
# ---------------------------------------------------------------------------

def info(message: str) -> None:
    console.print(f"[bold green]✓[/] {message}")


def warn(message: str, code: str = "") -> None:
    prefix = f"[bold yellow][WARN] {code}[/]  " if code else "[bold yellow][WARN][/]  "
    console.print(f"{prefix}{message}")


def error(message: str, code: str = "") -> None:
    prefix = f"[bold red][ERROR] {code}[/]  " if code else "[bold red][ERROR][/]  "
    console.print(f"{prefix}{message}", file=sys.stderr)


def fatal(message: str, code: str = "") -> None:
    prefix = f"[bold red][FATAL] {code}[/]  " if code else "[bold red][FATAL][/]  "
    console.print(f"{prefix}{message}", file=sys.stderr)


def print_error(err: MacPackError) -> None:
    """将 MacPackError 以标准格式打印到 stderr。"""
    if isinstance(err, FatalError):
        style = "bold red"
        level = "FATAL"
    elif isinstance(err, BuildWarning):
        style = "bold yellow"
        level = "WARN"
    else:
        style = "bold red"
        level = "ERROR"

    console.print(
        f"[{style}][{level}] {err.code}[/]  {err.message}",
        highlight=False,
    )
    if err.detail:
        console.print(f"        {err.detail}")
    if err.hint:
        console.print(f"        建议操作：{err.hint}")


# ---------------------------------------------------------------------------
# 阶段进度（Phase 1/5 … 5/5）
# ---------------------------------------------------------------------------

PHASE_NAMES = [
    "分析项目",
    "收集文件",
    "优化体积",
    "生成 Bundle",
    "打包 DMG",
]


@contextmanager
def phase(n: int, total: int = 5) -> Generator[None, None, None]:
    """
    用法：
        with phase(1):
            ...  # Phase 1 工作
    """
    name = PHASE_NAMES[n - 1] if 1 <= n <= len(PHASE_NAMES) else f"Phase {n}"
    console.rule(f"[bold]Phase {n}/{total}  {name}[/]")
    yield
    # 成功时不打印额外内容；失败由调用方处理异常


# ---------------------------------------------------------------------------
# 文件下载进度条
# ---------------------------------------------------------------------------

def make_download_progress() -> Progress:
    """返回适合显示文件下载进度的 Progress 对象。"""
    return Progress(
        TextColumn("[bold blue]{task.description}"),
        BarColumn(),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeElapsedColumn(),
        console=console,
    )


# ---------------------------------------------------------------------------
# 通用 spinner（用于"正在..."类操作）
# ---------------------------------------------------------------------------

def make_spinner(description: str) -> Progress:
    return Progress(
        SpinnerColumn(),
        TextColumn(f"[bold]{description}[/]"),
        TimeElapsedColumn(),
        console=console,
    )


@contextmanager
def spinning(description: str) -> Generator[None, None, None]:
    """上下文管理器：在块执行期间显示 spinner。"""
    with make_spinner(description) as p:
        p.add_task(description)
        yield


# ---------------------------------------------------------------------------
# 体积报告表格
# ---------------------------------------------------------------------------

def _fmt_size(size_bytes: int) -> str:
    mb = size_bytes / 1024 / 1024
    return f"{mb:.1f} MB"


def _compression_ratio(before: int, after: int) -> str:
    if before == 0:
        return "—"
    ratio = (before - after) / before * 100
    return f"↓ {ratio:.1f}%"


def print_size_report(
    python_size: int,
    stdlib_size: int,
    deps_size: int,
    app_size: int,
    bundle_size: int,
    dmg_size: int,
) -> None:
    """渲染构建完成后的体积报告表格。"""
    table = Table(title="MacPack 体积报告", show_header=True, header_style="bold cyan")
    table.add_column("组件", style="", min_width=20)
    table.add_column("体积", justify="right", min_width=12)

    table.add_row("Python 解释器", _fmt_size(python_size))
    table.add_row("标准库（裁剪后）", _fmt_size(stdlib_size))
    table.add_row("第三方依赖", _fmt_size(deps_size))
    table.add_row("用户代码", _fmt_size(app_size))
    table.add_section()
    table.add_row(
        "[bold].app bundle 总计[/]",
        f"[bold]{_fmt_size(bundle_size)}[/]",
    )
    table.add_row(
        "[bold].dmg（压缩后）[/]",
        f"[bold]{_fmt_size(dmg_size)}  {_compression_ratio(bundle_size, dmg_size)}[/]",
    )

    console.print(table)


# ---------------------------------------------------------------------------
# Debug 日志落盘
# ---------------------------------------------------------------------------

def save_debug_log(debug_dir: Path, log_lines: list[str]) -> None:
    """将构建日志写入 debug_dir/build.log。"""
    debug_dir.mkdir(parents=True, exist_ok=True)
    log_path = debug_dir / "build.log"
    log_path.write_text("\n".join(log_lines), encoding="utf-8")
    console.print(f"[dim]Debug 日志已保存到 {log_path}[/]")
