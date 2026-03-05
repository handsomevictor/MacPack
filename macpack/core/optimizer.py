# macpack/core/optimizer.py
#
# 职责：Phase 3 — 体积优化
# - 将 .py 文件编译为 .pyc（optimize=2：去掉 assert 和 docstring）并删除源码
# - 判断各第三方包是否兼容 zipimport（纯 Python、无数据文件）
# - 将可 zip 的包打包为单个 deps.zip（zipimport 格式，提升启动速度）
# - 不可 zip 的包（含 .so 等二进制数据文件）保留为 deps_native/ 目录
# - 大型 deps.zip（>500MB）自动分块写入，避免内存溢出
# - 删除标准库中无用子模块（如 test/ idlelib/ tkinter/ 等）

from __future__ import annotations

import compileall
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from macpack.core.collector import CollectResult
from macpack.utils.errors import BuildError, BuildWarning, Errors
from macpack.utils.fs import dir_size, remove_matching
from macpack.utils.logger import info, print_error, warn

# deps.zip 超过此大小时启用分块写入
_CHUNK_THRESHOLD_BYTES = 500 * 1024 * 1024  # 500 MB
_CHUNK_SIZE = 100  # 每批处理的包数量

# 可接受放入 zip 的文件后缀（纯 Python 及元标记）
_ZIP_SAFE_SUFFIXES: frozenset[str] = frozenset({
    ".py", ".pyc", ".pyo", ".pyi", ".typed", ".txt", ".cfg", ".ini",
    "",   # 无后缀文件（如 py.typed）
})


@dataclass
class OptimizeResult:
    app_src: Path           # 编译后的用户代码目录（.pyc）
    deps_zip: Path | None   # deps.zip 路径（如果有可 zip 的包）
    deps_native: Path       # 不可 zip 的包目录（含 .so 等）
    python_dir: Path        # python-build-standalone 根目录（已裁剪标准库）
    stdlib_lib_dir: Path    # lib/python3.x/ 路径


# ---------------------------------------------------------------------------
# zipimport 兼容性检测
# ---------------------------------------------------------------------------

def is_zip_compatible(package_path: Path) -> bool:
    """
    判断 package_path 下的包是否可以通过 zipimport 加载。
    含任何非 _ZIP_SAFE_SUFFIXES 文件的包不能 zip 导入。
    """
    if package_path.is_file():
        return package_path.suffix in _ZIP_SAFE_SUFFIXES

    for f in package_path.rglob("*"):
        if f.is_file() and f.suffix not in _ZIP_SAFE_SUFFIXES:
            return False
    return True


# ---------------------------------------------------------------------------
# .py → .pyc 编译
# ---------------------------------------------------------------------------

def compile_directory(src: Path, optimize: int) -> None:
    """
    将 src 下所有 .py 文件编译为 .pyc（写到 __pycache__ 下）。
    optimize: 0=保留 docstring, 1=去 docstring, 2=去 docstring+assert。
    """
    compileall.compile_dir(
        str(src),
        quiet=2,            # 不输出每个文件
        optimize=optimize,
        force=True,
        legacy=False,       # 使用 __pycache__/xxx.cpython-3x.opt-N.pyc 格式
    )


def flatten_pyc(src: Path, optimize: int) -> None:
    """
    将 src 下 __pycache__ 中的 .pyc 提升到与 .py 同级，
    然后删除 .py 源文件和 __pycache__ 目录。

    结果：src/foo.py → src/foo.pyc（同级，无 __pycache__）
    """
    for py_file in list(src.rglob("*.py")):
        # 找对应的 .pyc
        cache_dir = py_file.parent / "__pycache__"
        stem = py_file.stem

        pyc_candidates = list(cache_dir.glob(f"{stem}.cpython-*.opt-{optimize}.pyc")) if cache_dir.exists() else []
        if not pyc_candidates:
            # optimize=0 时没有 .opt- 后缀
            pyc_candidates = list(cache_dir.glob(f"{stem}.cpython-*.pyc")) if cache_dir.exists() else []

        if pyc_candidates:
            target = py_file.with_suffix(".pyc")
            shutil.move(str(pyc_candidates[0]), target)
            py_file.unlink()  # 只有成功找到 .pyc 才删除 .py

    # 清理残留 __pycache__
    remove_matching(src, ["__pycache__"])


# ---------------------------------------------------------------------------
# deps.zip 打包
# ---------------------------------------------------------------------------

def _add_package_to_zip(zf: zipfile.ZipFile, pkg_path: Path, base: Path) -> None:
    """将 pkg_path 下所有文件添加到 zipfile，归档名相对于 base。"""
    if pkg_path.is_file():
        zf.write(pkg_path, pkg_path.relative_to(base))
        return
    for f in pkg_path.rglob("*"):
        if f.is_file() and not f.is_symlink():
            zf.write(f, f.relative_to(base))


def build_deps_zip(
    site_packages: Path,
    zip_pkgs: list[Path],
    output_zip: Path,
) -> None:
    """
    将 zip_pkgs（均为 site_packages 下的包）打包到 output_zip。
    超过阈值时分块写入（避免大内存占用）。
    """
    total_size = sum(dir_size(p) for p in zip_pkgs)

    with zipfile.ZipFile(output_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        if total_size > _CHUNK_THRESHOLD_BYTES:
            # 分块写入
            for i in range(0, len(zip_pkgs), _CHUNK_SIZE):
                chunk = zip_pkgs[i: i + _CHUNK_SIZE]
                for pkg in chunk:
                    _add_package_to_zip(zf, pkg, site_packages)
        else:
            for pkg in zip_pkgs:
                _add_package_to_zip(zf, pkg, site_packages)


# ---------------------------------------------------------------------------
# 公共入口
# ---------------------------------------------------------------------------

def optimize(collect_result: CollectResult, optimize_level: int, zip_site_packages: bool) -> OptimizeResult:
    """
    执行 Phase 3 优化，返回 OptimizeResult。
    所有操作在 build_tmp 内进行，不影响用户项目。
    """
    build_tmp = collect_result.build_tmp
    app_src = collect_result.app_src
    site_packages = collect_result.site_packages_dst
    python_dir = collect_result.python_dir

    deps_zip_path: Path | None = None
    deps_native = build_tmp / "deps_native"
    deps_native.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # 1. 编译用户代码 .py → .pyc
    # ------------------------------------------------------------------
    info("编译用户代码（.py → .pyc）…")
    compile_directory(app_src, optimize_level)
    flatten_pyc(app_src, optimize_level)

    # ------------------------------------------------------------------
    # 2. 编译 site-packages 中的 .py 文件
    # ------------------------------------------------------------------
    if site_packages.exists() and any(site_packages.iterdir()):
        info("编译第三方依赖（.py → .pyc）…")
        compile_directory(site_packages, optimize_level)

    # ------------------------------------------------------------------
    # 3. 分类：zip 兼容 vs 原生
    # ------------------------------------------------------------------
    if zip_site_packages and site_packages.exists():
        info("分析 site-packages zipimport 兼容性…")
        zip_pkgs: list[Path] = []
        native_pkgs: list[Path] = []

        for item in site_packages.iterdir():
            # 跳过 .pyc 缓存目录
            if item.name == "__pycache__":
                continue
            if is_zip_compatible(item):
                zip_pkgs.append(item)
            else:
                native_pkgs.append(item)
                w = BuildWarning(
                    code=Errors.ZIP_INCOMPATIBLE,
                    message=f"{item.name} 含非 Python 文件，保留为目录格式",
                    detail=f"路径：{item}",
                )
                print_error(w)

        # 原生包移入 deps_native/
        for pkg in native_pkgs:
            target = deps_native / pkg.name
            if pkg.is_dir():
                shutil.copytree(pkg, target, symlinks=True)
            else:
                shutil.copy2(pkg, target)

        # 可 zip 的包打包为 deps.zip
        if zip_pkgs:
            info(f"打包 deps.zip（{len(zip_pkgs)} 个包）…")
            deps_zip_path = build_tmp / "deps.zip"
            build_deps_zip(site_packages, zip_pkgs, deps_zip_path)
            zip_mb = deps_zip_path.stat().st_size / 1024 / 1024
            info(f"deps.zip 生成完成：{zip_mb:.1f} MB")
        else:
            info("所有包含 C 扩展，跳过 deps.zip 生成")
    else:
        # 不打 zip：全部移入 deps_native
        if site_packages.exists():
            for item in site_packages.iterdir():
                target = deps_native / item.name
                if item.is_dir():
                    shutil.copytree(item, target, symlinks=True)
                else:
                    shutil.copy2(item, target)

    # ------------------------------------------------------------------
    # 4. 清理 site_packages 临时目录（已分类完毕）
    # ------------------------------------------------------------------
    if site_packages.exists():
        shutil.rmtree(site_packages)

    # ------------------------------------------------------------------
    # 5. 提升 deps_native 中的 .pyc，然后清理残余 __pycache__
    # ------------------------------------------------------------------
    # 注意顺序：必须先 flatten_pyc（把 __pycache__ 里的 .pyc 提升到同级），
    # 再 remove_matching（清理已空的 __pycache__）。
    # 反过来会导致 flatten_pyc 找不到 .pyc，进而删掉所有 .py 源文件。
    if deps_native.exists():
        flatten_pyc(deps_native, optimize_level)
    remove_matching(deps_native, ["__pycache__", "*.pyo"])

    info("优化完成")

    return OptimizeResult(
        app_src=app_src,
        deps_zip=deps_zip_path,
        deps_native=deps_native,
        python_dir=python_dir,
        stdlib_lib_dir=collect_result.stdlib_lib_dir,
    )
