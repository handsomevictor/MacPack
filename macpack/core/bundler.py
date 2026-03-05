# macpack/core/bundler.py
#
# 职责：Phase 4 — .app Bundle 生成
# - 创建标准 macOS .app bundle 目录结构（Contents/MacOS、Resources、Frameworks）
# - 调用 builders/plist.py 生成 Info.plist（含权限声明）
# - 调用 builders/launcher.py 生成启动脚本并写入 MacOS/{AppName}
# - 将用户代码、deps.zip、deps_native/、python 解释器复制到 Resources/
# - 调用 utils/rpath_fixer.py 修复 C 扩展的 @rpath 动态库路径
# - 设置所有可执行文件的权限（chmod +x）

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from macpack.builders.launcher import write_env_sh, write_launcher
from macpack.builders.plist import build_plist, write_plist
from macpack.core.analyzer import AnalysisResult
from macpack.core.optimizer import OptimizeResult
from macpack.utils.fs import make_executable
from macpack.utils.logger import info
from macpack.utils.rpath_fixer import fix_all_extensions


@dataclass
class BundleResult:
    app_bundle: Path    # {output_dir}/{AppName}.app
    dmg_name: str       # 期望的 dmg 文件名（{AppName}.dmg）


def bundle(
    analysis: AnalysisResult,
    opt_result: OptimizeResult,
) -> BundleResult:
    """
    执行 Phase 4，在 output_dir 下创建 {AppName}.app bundle。
    返回 BundleResult。
    """
    app_name = analysis.app.name
    output_dir = analysis.build.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    app_bundle = output_dir / f"{app_name}.app"

    # 如果已存在旧 bundle，先清理（避免残留文件干扰）
    if app_bundle.exists():
        shutil.rmtree(app_bundle)

    # ------------------------------------------------------------------
    # 创建标准 .app 目录结构
    # ------------------------------------------------------------------
    #
    #  {AppName}.app/
    #  └── Contents/
    #      ├── Info.plist
    #      ├── MacOS/
    #      │   └── {AppName}          ← 启动脚本（chmod +x）
    #      ├── Resources/
    #      │   ├── app/               ← 用户代码（.pyc）
    #      │   ├── deps.zip           ← 第三方依赖（zipimport）
    #      │   ├── deps_native/       ← 无法 zip 的包（含 .so 等）
    #      │   └── python/            ← python-build-standalone
    #      └── Frameworks/            ← C 扩展依赖的 .dylib（如有）
    #
    contents = app_bundle / "Contents"
    macos_dir = contents / "MacOS"
    resources_dir = contents / "Resources"
    frameworks_dir = contents / "Frameworks"

    for d in (macos_dir, resources_dir, frameworks_dir):
        d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # 图标（先确定图标路径，Info.plist 需引用图标文件名）
    # ------------------------------------------------------------------
    if not (analysis.app.icon and analysis.app.icon.exists()):
        info("使用默认图标…")
        from macpack.resources.icon import get_or_create_default_icns
        cache_dir = Path.home() / ".macpack" / "cache"
        analysis.app.icon = get_or_create_default_icns(cache_dir)
    elif analysis.app.icon.suffix.lower() in (".png", ".ico"):
        # 用户提供了 PNG 或 ICO 图标，自动转换为 ICNS
        import subprocess
        import tempfile
        from macpack.resources.icon import _ICONSET_SIZES
        suffix = analysis.app.icon.suffix.lower()
        info(f"将 {suffix.upper()} 图标转换为 .icns 格式…")
        converted = analysis.build.output_dir / ".macpack_build_tmp" / "user_icon.icns"
        converted.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="macpack_icon_conv_") as tmp_str:
            tmp = Path(tmp_str)
            # ICO 先转换为 PNG，再走 PNG→ICNS 流程
            if suffix == ".ico":
                png_converted = tmp / "from_ico.png"
                subprocess.run(
                    ["sips", "-s", "format", "png", str(analysis.app.icon),
                     "--out", str(png_converted)],
                    check=True, capture_output=True,
                )
                png_src = png_converted
            else:
                png_src = analysis.app.icon
            iconset = tmp / "icon.iconset"
            iconset.mkdir()
            for filename, size in _ICONSET_SIZES:
                subprocess.run(
                    ["sips", "-z", str(size), str(size), str(png_src),
                     "--out", str(iconset / filename)],
                    check=True, capture_output=True,
                )
            subprocess.run(
                ["iconutil", "-c", "icns", str(iconset), "-o", str(converted)],
                check=True, capture_output=True,
            )
        analysis.app.icon = converted

    # ------------------------------------------------------------------
    # Info.plist
    # ------------------------------------------------------------------
    info("生成 Info.plist…")
    plist_dict = build_plist(analysis.app, analysis.permissions, analysis.python_version)
    write_plist(plist_dict, contents / "Info.plist")

    # ------------------------------------------------------------------
    # 用户代码 → Resources/app/
    # ------------------------------------------------------------------
    info("复制用户代码…")
    app_resources = resources_dir / "app"
    shutil.copytree(opt_result.app_src, app_resources, symlinks=True)

    # ------------------------------------------------------------------
    # deps.zip → Resources/deps.zip
    # ------------------------------------------------------------------
    if opt_result.deps_zip and opt_result.deps_zip.exists():
        info("复制 deps.zip…")
        shutil.copy2(opt_result.deps_zip, resources_dir / "deps.zip")

    # ------------------------------------------------------------------
    # deps_native/ → Resources/deps_native/
    # ------------------------------------------------------------------
    if opt_result.deps_native.exists() and any(opt_result.deps_native.iterdir()):
        info("复制 deps_native/…")
        shutil.copytree(
            opt_result.deps_native,
            resources_dir / "deps_native",
            symlinks=True,
        )
    else:
        # 始终创建空目录（启动脚本引用了它）
        (resources_dir / "deps_native").mkdir()

    # ------------------------------------------------------------------
    # Python 解释器 → Resources/python/
    # ------------------------------------------------------------------
    info("复制 Python 解释器…")
    shutil.copytree(
        opt_result.python_dir,
        resources_dir / "python",
        symlinks=True,
    )

    # ------------------------------------------------------------------
    # 图标 → Resources/
    # ------------------------------------------------------------------
    shutil.copy2(analysis.app.icon, resources_dir / analysis.app.icon.name)

    # ------------------------------------------------------------------
    # @rpath 修复（C 扩展）
    # ------------------------------------------------------------------
    if analysis.has_c_extensions:
        info("修复 C 扩展 @rpath…")
        fix_all_extensions(
            search_dirs=[
                resources_dir / "deps_native",
                resources_dir / "python",
            ],
            frameworks_dir=frameworks_dir,
        )

    # ------------------------------------------------------------------
    # 环境变量文件 → Resources/.env.sh
    # ------------------------------------------------------------------
    has_env_file = bool(analysis.env.vars)
    if has_env_file:
        info(f"写入环境变量文件（{len(analysis.env.vars)} 个变量）…")
        write_env_sh(analysis.env.vars, resources_dir / ".env.sh")

    # ------------------------------------------------------------------
    # 启动脚本 → MacOS/{AppName}
    # ------------------------------------------------------------------
    info("生成启动脚本…")
    launcher_path = macos_dir / app_name
    entry_stem = analysis.app.entry.stem  # e.g. "main"
    has_deps_zip = (resources_dir / "deps.zip").exists()
    write_launcher(
        app_name, entry_stem, has_deps_zip, launcher_path,
        has_env_file=has_env_file,
        app_type=analysis.app.app_type,
        port=analysis.app.port,
        show_terminal=analysis.app.show_terminal,
    )

    # ------------------------------------------------------------------
    # 确保 python3 可执行
    # ------------------------------------------------------------------
    python_bin = resources_dir / "python" / "bin" / "python3"
    if python_bin.exists():
        make_executable(python_bin)

    info(f"Bundle 生成完成：{app_bundle}")

    return BundleResult(
        app_bundle=app_bundle,
        dmg_name=f"{app_name}.dmg",
    )
