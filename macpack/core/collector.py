# macpack/core/collector.py
#
# 职责：Phase 2 — 文件收集
# - 调用 utils/python_standalone.py 下载/缓存 python-build-standalone (aarch64)
# - 收集用户代码（项目目录，排除 exclude.patterns 及固定黑名单）
# - 收集 site-packages（来自 venv 或 uv 临时安装）
# - 根据 analyzer 的结果裁剪标准库（调用 builders/stdlib_pruner.py）
# - 过滤规则：始终排除 __pycache__ / *.pyc / *.pyi / .dist-info 等；
#             始终保留 *.so / *.dylib 等二进制文件
# - 将所有文件复制到构建临时目录，返回文件清单

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from macpack.builders.stdlib_pruner import get_removable_dirs
from macpack.core.analyzer import AnalysisResult
from macpack.utils.errors import FatalError, Errors
from macpack.utils.fs import (
    check_free_space,
    cleanup_build_tmp,
    copy_tree,
    dir_size,
    ensure_build_tmp,
    remove_matching,
)
from macpack.utils.logger import info, warn
from macpack.utils.python_standalone import ensure_python


# 构建时预估磁盘需求（依赖 + Python 解释器 + 用户代码 + 压缩余量）
_REQUIRED_DISK_BYTES = 1 * 1024 * 1024 * 1024  # 1 GB 保守估计


@dataclass
class CollectResult:
    build_tmp: Path         # 构建临时目录根
    app_src: Path           # 用户代码目录（未编译）
    site_packages_dst: Path # 收集到的 site-packages 副本
    python_dir: Path        # python-build-standalone 根目录
    stdlib_lib_dir: Path    # lib/python3.x/ 路径


def collect(result: AnalysisResult) -> CollectResult:
    """
    执行 Phase 2 文件收集，返回 CollectResult。
    所有文件复制到 build_tmp 下，不修改用户项目目录。
    """
    output_dir = result.build.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    # 磁盘空间预检
    check_free_space(output_dir, _REQUIRED_DISK_BYTES)

    # 每次构建前清空 build_tmp，避免残留文件（上次失败时保留的）干扰本次构建
    raw_build_tmp = output_dir / ".macpack_build_tmp"
    if raw_build_tmp.exists():
        shutil.rmtree(raw_build_tmp)

    build_tmp = ensure_build_tmp(output_dir)

    # ------------------------------------------------------------------
    # 1. 下载 / 缓存 python-build-standalone，复制到 build_tmp
    # ------------------------------------------------------------------
    info("准备 Python 解释器…")
    python_cache = ensure_python(result.python_version)

    # 把 Python 解释器复制到 build_tmp，后续裁剪只操作副本，缓存永远不被修改
    python_dir = build_tmp / "python"
    if python_dir.exists():
        shutil.rmtree(python_dir)
    shutil.copytree(python_cache, python_dir, symlinks=True)

    # 定位标准库目录（lib/pythonX.Y/）——指向 build_tmp 副本
    stdlib_lib_dir = _find_stdlib_lib_dir(python_dir, result.python_version)

    # ------------------------------------------------------------------
    # 2. 收集用户代码
    # ------------------------------------------------------------------
    info("收集用户代码…")
    app_src = build_tmp / "app_src"
    project_src = result.app.entry.parent  # 入口文件所在目录

    # 排除 output_dir（防止 dist/ 在项目内时无限递归），以及 build_tmp 自身
    exclude_abs: set[Path] = {
        output_dir.resolve(),
        build_tmp.resolve(),
    }
    copy_tree(
        project_src,
        app_src,
        extra_exclude=result.exclude.patterns,
        exclude_paths=exclude_abs,
    )

    # ------------------------------------------------------------------
    # 3. 收集 site-packages
    # ------------------------------------------------------------------
    site_packages_dst = build_tmp / "site_packages"

    if result.site_packages_dir and result.site_packages_dir.exists():
        info(f"收集 site-packages（共 {len(result.dep_packages)} 个包）…")
        _collect_site_packages(
            result.site_packages_dir,
            site_packages_dst,
            result.build.exclude_packages,
            result.build.strip_tests,
        )
    else:
        warn("未找到 site-packages，跳过依赖收集（无第三方依赖）")
        site_packages_dst.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # 4. 裁剪标准库
    # ------------------------------------------------------------------
    if result.build.strip_stdlib and not result.has_dynamic_imports:
        info("裁剪标准库…")
        removable = get_removable_dirs(stdlib_lib_dir, result.all_imports)
        removed_count = len(removable)
        for path in removable:
            if path.exists():
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
        info(f"标准库裁剪完成，移除 {removed_count} 个模块/目录")
    elif result.has_dynamic_imports:
        warn("检测到动态 import，跳过标准库裁剪（保守策略）")

    total_files = _count_files(app_src) + _count_files(site_packages_dst)
    info(f"收集完成：共 {total_files} 个文件")

    return CollectResult(
        build_tmp=build_tmp,
        app_src=app_src,
        site_packages_dst=site_packages_dst,
        python_dir=python_dir,
        stdlib_lib_dir=stdlib_lib_dir,
    )


# ---------------------------------------------------------------------------
# 内部工具
# ---------------------------------------------------------------------------

def _find_stdlib_lib_dir(python_dir: Path, python_version: str) -> Path:
    """
    在 python_dir 下定位标准库目录（lib/python3.x/）。
    python_version 格式 "3.13.2" → 搜索 "python3.13"。
    """
    lib_root = python_dir / "lib"
    if not lib_root.exists():
        raise FatalError(
            code=Errors.PYTHON_DOWNLOAD_FAILED,
            message="python-build-standalone 结构异常，找不到 lib/ 目录",
            detail=f"期望路径：{lib_root}",
            hint="请运行 `macpack cache clean` 后重试",
        )

    # 优先精确匹配版本号
    major_minor = ".".join(python_version.split(".")[:2])  # "3.13"
    exact = lib_root / f"python{major_minor}"
    if exact.is_dir():
        return exact

    # 回退：找任意 pythonX.Y 目录
    for item in lib_root.iterdir():
        if item.is_dir() and item.name.startswith("python3."):
            return item

    raise FatalError(
        code=Errors.PYTHON_DOWNLOAD_FAILED,
        message=f"找不到 Python {python_version} 标准库目录",
        detail=f"在 {lib_root} 中未找到 python3.x 目录",
        hint="请运行 `macpack cache clean` 后重试",
    )


def _collect_site_packages(
    src: Path,
    dst: Path,
    exclude_packages: list[str],
    strip_tests: bool,
) -> None:
    """将 src（site-packages）复制到 dst，跳过 exclude_packages 和内部元数据目录。"""
    dst.mkdir(parents=True, exist_ok=True)

    # 把 exclude_packages 转为小写集合，做大小写不敏感匹配
    excluded_lower = {p.lower() for p in exclude_packages}

    for item in src.iterdir():
        name = item.name

        # 跳过元数据目录
        if name.endswith((".dist-info", ".egg-info", ".egg-link")):
            continue

        # 跳过用户显式排除的包（通过包目录名匹配）
        if name.lower().split("-")[0] in excluded_lower:
            continue
        if name.lower() in excluded_lower:
            continue

        target = dst / name
        if item.is_symlink():
            target.symlink_to(item.readlink())
        elif item.is_dir():
            shutil.copytree(
                item, target,
                symlinks=True,
                ignore=shutil.ignore_patterns(
                    "__pycache__", "*.pyc", "*.pyo", "*.pyi",
                    *(["test", "tests"] if strip_tests else []),
                ),
            )
        else:
            shutil.copy2(item, target)


def _count_files(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for _ in path.rglob("*") if _.is_file())
