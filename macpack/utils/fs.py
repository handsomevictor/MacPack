# macpack/utils/fs.py
#
# 职责：文件系统工具函数
# - 带过滤规则的目录复制（排除 glob 黑名单）
# - 递归删除匹配 glob 模式的文件/目录
# - 计算目录/文件体积（用于体积报告）
# - 检测可用磁盘空间（构建前预检，触发 MPF004）
# - 安全的临时目录创建与清理

from __future__ import annotations

import fnmatch
import shutil
import stat
from pathlib import Path

from macpack.utils.errors import BuildError, Errors, FatalError


# ---------------------------------------------------------------------------
# 内置过滤规则
# ---------------------------------------------------------------------------

# 始终排除（无论用户配置如何）
_ALWAYS_EXCLUDE: tuple[str, ...] = (
    "__pycache__",
    "*.pyc",
    "*.pyo",
    "*.pyi",
    ".git",
    ".svn",
    ".hg",
    "*.egg-info",
    "*.dist-info",
    ".macpack_build_tmp",   # macpack 自身的构建临时目录
    ".venv",                # 虚拟环境（不属于用户代码）
    "venv",
    "env",
)

# 始终保留（即使命中 exclude 规则也不删）
_ALWAYS_KEEP_SUFFIXES: frozenset[str] = frozenset({
    ".so",
    ".dylib",
})


def _matches_any(name: str, patterns: tuple[str, ...] | list[str]) -> bool:
    return any(fnmatch.fnmatch(name, p) for p in patterns)


def should_exclude(path: Path, extra_patterns: list[str] | None = None) -> bool:
    """
    判断 path 是否应当被排除。
    先检查 _ALWAYS_KEEP_SUFFIXES，再检查 _ALWAYS_EXCLUDE 和 extra_patterns。
    """
    # 二进制扩展永远保留
    if path.suffix in _ALWAYS_KEEP_SUFFIXES:
        return False

    name = path.name
    if _matches_any(name, _ALWAYS_EXCLUDE):
        return True
    if extra_patterns and _matches_any(name, extra_patterns):
        return True
    return False


# ---------------------------------------------------------------------------
# 目录复制（带过滤）
# ---------------------------------------------------------------------------

def copy_tree(
    src: Path,
    dst: Path,
    extra_exclude: list[str] | None = None,
    exclude_paths: set[Path] | None = None,
) -> list[Path]:
    """
    将 src 目录递归复制到 dst，跳过：
    - should_exclude() 返回 True 的路径（名称匹配）
    - exclude_paths 中列出的绝对路径（用于排除 output_dir 等防止无限递归）
    返回实际复制的文件列表（dst 下的绝对路径）。
    """
    dst.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []

    for item in src.iterdir():
        # 绝对路径排除（防止把 output_dir 复制进自身）
        if exclude_paths and item.resolve() in exclude_paths:
            continue

        if should_exclude(item, extra_exclude):
            continue

        target = dst / item.name
        if item.is_symlink():
            link_target = item.readlink()
            if target.exists() or target.is_symlink():
                target.unlink()
            target.symlink_to(link_target)
            copied.append(target)
        elif item.is_dir():
            copied.extend(copy_tree(item, target, extra_exclude, exclude_paths))
        else:
            shutil.copy2(item, target)
            copied.append(target)

    return copied


# ---------------------------------------------------------------------------
# glob 删除
# ---------------------------------------------------------------------------

def remove_matching(root: Path, patterns: list[str]) -> int:
    """
    在 root 下递归删除所有名称匹配 patterns 的文件或目录。
    返回删除数量。
    """
    removed = 0
    for pattern in patterns:
        for match in root.rglob(pattern):
            if match.exists() or match.is_symlink():
                if match.is_dir() and not match.is_symlink():
                    shutil.rmtree(match)
                else:
                    match.unlink()
                removed += 1
    return removed


# ---------------------------------------------------------------------------
# 体积计算
# ---------------------------------------------------------------------------

def dir_size(path: Path) -> int:
    """返回目录或文件的总字节数。"""
    if path.is_file():
        return path.stat().st_size
    total = 0
    for f in path.rglob("*"):
        if f.is_file() and not f.is_symlink():
            total += f.stat().st_size
    return total


# ---------------------------------------------------------------------------
# 磁盘空间检测
# ---------------------------------------------------------------------------

def check_free_space(path: Path, required_bytes: int) -> None:
    """
    检查 path 所在磁盘的可用空间是否满足 required_bytes。
    不足时抛出 FatalError(MPF004)。
    """
    usage = shutil.disk_usage(path)
    if usage.free < required_bytes:
        req_mb = required_bytes // 1024 // 1024
        free_mb = usage.free // 1024 // 1024
        raise FatalError(
            code=Errors.DISK_SPACE_LOW,
            message="磁盘空间不足",
            detail=f"需要约 {req_mb} MB，当前可用：{free_mb} MB",
            hint="清理磁盘后重试，或用 --output 指定到空间充足的磁盘",
        )


# ---------------------------------------------------------------------------
# 权限工具
# ---------------------------------------------------------------------------

def make_executable(path: Path) -> None:
    """为文件添加可执行权限（相当于 chmod +x）。"""
    current = path.stat().st_mode
    path.chmod(current | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


# ---------------------------------------------------------------------------
# 临时构建目录管理
# ---------------------------------------------------------------------------

def ensure_build_tmp(output_dir: Path) -> Path:
    """在 output_dir 下创建构建临时目录，返回其路径。"""
    tmp = output_dir / ".macpack_build_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    return tmp


def cleanup_build_tmp(output_dir: Path) -> None:
    """删除构建临时目录（构建成功后调用）。"""
    tmp = output_dir / ".macpack_build_tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
