# macpack/utils/rpath_fixer.py
#
# 职责：C 扩展 @rpath 动态库路径修复
# - 用 otool -L 列出 .so / .dylib 的所有动态库依赖
# - 用 install_name_tool -change 将硬编码路径替换为 bundle 内相对路径（@rpath）
# - 将依赖的 .dylib 复制到 Contents/Frameworks/ 并更新引用
# - 修复失败时发出 MPE001 错误，询问用户是否跳过
# - 注意：修复后代码签名失效（macpack 不做 code signing）

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from macpack.utils.errors import BuildError, Errors
from macpack.utils.logger import info, print_error, warn

# 不需要修复的系统库路径前缀（macOS 系统 dylib，目标机器上也存在）
_SYSTEM_PREFIXES: tuple[str, ...] = (
    "/usr/lib/",
    "/System/Library/",
    "/Library/Apple/",
)


def _is_system_lib(path: str) -> bool:
    return any(path.startswith(p) for p in _SYSTEM_PREFIXES)


def get_dependencies(binary: Path) -> list[str]:
    """用 otool -L 列出 binary 的动态库依赖路径（排除自身）。"""
    try:
        result = subprocess.run(
            ["otool", "-L", str(binary)],
            capture_output=True, text=True, check=True,
        )
    except subprocess.CalledProcessError as exc:
        raise BuildError(
            code=Errors.RPATH_FIX_FAILED,
            message=f"otool -L 执行失败：{binary.name}",
            detail=exc.stderr.strip(),
            hint="请确认 otool 已安装（Xcode Command Line Tools）",
        ) from exc

    deps: list[str] = []
    lines = result.stdout.splitlines()
    # 第一行是 binary 自身，从第二行开始
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped:
            continue
        # 格式：\t/path/to/lib (compatibility version x.y.z, current version x.y.z)
        path = stripped.split("(")[0].strip()
        if path and path != str(binary):
            deps.append(path)
    return deps


def fix_rpath(binary: Path, old_path: str, new_path: str) -> None:
    """用 install_name_tool 将 binary 中 old_path 替换为 new_path。"""
    try:
        subprocess.run(
            ["install_name_tool", "-change", old_path, new_path, str(binary)],
            check=True, capture_output=True, text=True,
        )
    except subprocess.CalledProcessError as exc:
        raise BuildError(
            code=Errors.RPATH_FIX_FAILED,
            message=f"无法修复动态库路径：{binary.name}",
            detail=f"{old_path} → {new_path}\n{exc.stderr.strip()}",
            hint="打包可能在目标机器上崩溃。可跳过继续，或检查 install_name_tool 是否可用",
        ) from exc


def fix_binary(
    binary: Path,
    frameworks_dir: Path,
    rpath_prefix: str = "@executable_path/../Frameworks",
) -> None:
    """
    修复单个 binary（.so 或 .dylib）的所有非系统动态库引用：
    1. 将引用的 .dylib 复制到 frameworks_dir
    2. 将 binary 中对应路径改为 @executable_path/../Frameworks/xxx.dylib
    """
    try:
        deps = get_dependencies(binary)
    except BuildError as err:
        print_error(err)
        return

    for dep_path in deps:
        if _is_system_lib(dep_path):
            continue
        if dep_path.startswith("@"):
            # 已经是相对路径，无需修改
            continue

        dep_file = Path(dep_path)
        target = frameworks_dir / dep_file.name
        new_ref = f"{rpath_prefix}/{dep_file.name}"

        # 复制 .dylib 到 Frameworks/
        if dep_file.exists() and not target.exists():
            frameworks_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dep_file, target)

        # 更新引用
        try:
            fix_rpath(binary, dep_path, new_ref)
        except BuildError as err:
            print_error(err)
            # 非致命：打印警告后继续


def fix_all_extensions(
    search_dirs: list[Path],
    frameworks_dir: Path,
) -> int:
    """
    扫描 search_dirs 下所有 .so / .dylib 文件并修复 @rpath。
    返回修复的文件数量。
    """
    fixed = 0
    for search_dir in search_dirs:
        if not search_dir.exists():
            continue
        for ext in ("*.so", "*.dylib"):
            for binary in search_dir.rglob(ext):
                if binary.is_symlink():
                    continue
                fix_binary(binary, frameworks_dir)
                fixed += 1

    if fixed:
        info(f"@rpath 修复完成：{fixed} 个二进制文件")
    return fixed
