# macpack/core/packer.py
#
# 职责：Phase 5 — DMG 打包
# - 调用 macOS 原生 hdiutil 将 .app bundle 打包为压缩 DMG（UDZO/zlib）
# - 先创建可读写临时 DMG（UDRW），再转换为只读压缩格式（UDZO）
# - 输出体积报告（Python 解释器 / 标准库 / 第三方依赖 / 用户代码 / 总计）
# - 构建成功后清理临时文件；失败时保留临时目录供 debug

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from macpack.core.bundler import BundleResult
from macpack.utils.errors import Errors, FatalError
from macpack.utils.fs import cleanup_build_tmp, dir_size
from macpack.utils.logger import info, print_size_report


def _check_hdiutil() -> None:
    """确认 hdiutil 可用（仅 macOS 存在）。"""
    if shutil.which("hdiutil") is None:
        raise FatalError(
            code=Errors.HDIUTIL_UNAVAILABLE,
            message="hdiutil 不可用（仅 macOS 支持）",
            hint="macpack 只能在 macOS 上运行",
        )


def _create_dmg(app_bundle: Path, output_dmg: Path, app_name: str) -> None:
    """
    用 hdiutil 将 app_bundle 打包为压缩 DMG：
    1. 创建临时可读写 DMG（UDRW）
    2. 转换为只读压缩格式（UDZO，zlib-level=6）
    """
    with tempfile.TemporaryDirectory(prefix="macpack_dmg_") as tmpdir:
        tmp_dmg = Path(tmpdir) / f"{app_name}_rw.dmg"

        # Step 1: 创建临时 UDRW DMG
        subprocess.run(
            [
                "hdiutil", "create",
                "-volname", app_name,
                "-srcfolder", str(app_bundle),
                "-ov",
                "-format", "UDRW",
                str(tmp_dmg),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        # Step 2: 转换为压缩 UDZO（-ov 允许覆盖已存在的 DMG）
        output_dmg.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "hdiutil", "convert",
                str(tmp_dmg),
                "-format", "UDZO",
                "-imagekey", "zlib-level=6",
                "-ov",
                "-o", str(output_dmg),
            ],
            check=True,
            capture_output=True,
            text=True,
        )


def _measure_bundle(app_bundle: Path) -> dict[str, int]:
    """
    测量 bundle 内各组件体积（bytes）。
    返回 {python, stdlib, deps, app, total}。
    """
    resources = app_bundle / "Contents" / "Resources"

    python_dir = resources / "python"
    stdlib_size = 0
    python_bin_size = 0

    if python_dir.exists():
        # 标准库在 python/lib/python3.x/
        lib = python_dir / "lib"
        for item in lib.iterdir() if lib.exists() else []:
            if item.name.startswith("python3."):
                stdlib_size = dir_size(item)
                break
        # Python 解释器本身（bin/ + lib/ 其余部分）
        python_bin_size = dir_size(python_dir) - stdlib_size

    deps_zip = resources / "deps.zip"
    deps_native = resources / "deps_native"
    deps_size = (
        (deps_zip.stat().st_size if deps_zip.exists() else 0)
        + (dir_size(deps_native) if deps_native.exists() else 0)
    )

    app_dir = resources / "app"
    app_size = dir_size(app_dir) if app_dir.exists() else 0

    total = dir_size(app_bundle)

    return {
        "python": python_bin_size,
        "stdlib": stdlib_size,
        "deps": deps_size,
        "app": app_size,
        "total": total,
    }


def pack(
    bundle_result: BundleResult,
    output_dir: Path,
    build_tmp: Path,
) -> Path:
    """
    执行 Phase 5：将 bundle_result.app_bundle 打包为 .dmg。
    成功后清理 build_tmp，返回 dmg 路径。
    """
    _check_hdiutil()

    app_bundle = bundle_result.app_bundle
    app_name = app_bundle.stem  # "{AppName}" (去掉 .app)
    output_dmg = output_dir / bundle_result.dmg_name

    info(f"创建 DMG：{output_dmg.name}…")

    try:
        _create_dmg(app_bundle, output_dmg, app_name)
    except subprocess.CalledProcessError as exc:
        raise FatalError(
            code=Errors.HDIUTIL_UNAVAILABLE,
            message="hdiutil 创建 DMG 失败",
            detail=exc.stderr.strip() if exc.stderr else str(exc),
            hint=f"临时文件保留在 {build_tmp}，可用于排查问题",
        ) from exc

    # 体积报告
    sizes = _measure_bundle(app_bundle)
    dmg_size = output_dmg.stat().st_size
    print_size_report(
        python_size=sizes["python"],
        stdlib_size=sizes["stdlib"],
        deps_size=sizes["deps"],
        app_size=sizes["app"],
        bundle_size=sizes["total"],
        dmg_size=dmg_size,
    )

    # 构建成功，清理临时目录
    cleanup_build_tmp(output_dir)
    info(f"DMG 打包完成：{output_dmg}")

    return output_dmg
