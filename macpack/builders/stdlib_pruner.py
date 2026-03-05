# macpack/builders/stdlib_pruner.py
#
# 职责：标准库裁剪
# - 维护"永远删除"列表（test/ idlelib/ tkinter/ lib2to3/ ensurepip/ turtle 等）
# - 维护"永远保留"白名单（Python 启动强依赖：encodings/ importlib/ os/ re 等）
# - 根据 analyzer 提供的 import 集合，决定保留哪些标准库模块
# - 返回待删除的标准库路径列表，由 collector 执行实际删除

from __future__ import annotations

from pathlib import Path

# ---------------------------------------------------------------------------
# 永远删除（节省约 25MB，运行时完全不需要）
# ---------------------------------------------------------------------------

ALWAYS_REMOVE: frozenset[str] = frozenset({
    "test",          # Python 自带测试套件 ~5.0MB
    "tests",         # 同上（部分版本用此名）
    "idlelib",       # IDLE 编辑器 ~3.8MB
    "tkinter",       # Tk GUI 库 ~2.9MB
    "lib2to3",       # Python 2→3 转换工具 ~1.9MB
    "ensurepip",     # pip 安装器 ~1.8MB
    "turtle",        # 海龟绘图 ~0.5MB
    "turtledemo",    # 海龟示例 ~0.4MB
    "distutils",     # 已废弃构建工具（Python 3.12 已移除，3.11 仍存在）
    "venv",          # venv 创建工具（打包后不需要）
    "pydoc_data",    # pydoc HTML 模板
})

# ---------------------------------------------------------------------------
# 永远保留（Python 启动强依赖，删除会导致解释器无法启动）
# ---------------------------------------------------------------------------

ALWAYS_KEEP: frozenset[str] = frozenset({
    "_collections_abc",
    "_weakrefset",
    "abc",
    "codecs",
    "encodings",     # 完整保留（字符编码，启动必须）
    "functools",
    "genericpath",
    "importlib",     # 完整保留（import 系统核心）
    "io",
    "linecache",
    "os",
    "posix",
    "posixpath",
    "re",
    "site",
    "stat",
    "tokenize",
    "types",
    "typing",
    "warnings",
    "_frozen_importlib",
    "_frozen_importlib_external",
    # zipimport 支持（deps.zip 加载需要）
    "zipimport",
    "zipfile",
    "zlib",
    # 基础数据结构
    "collections",
    "operator",
    "keyword",
    "heapq",
    "bisect",
    "weakref",
    "_weakref",
    # 错误处理
    "traceback",
    "linecache",
    # 文件系统
    "pathlib",
    "ntpath",
    "fnmatch",
    "glob",
    "shutil",
    "tempfile",
    # 字符串处理
    "string",
    "struct",
    "enum",
    # 系统接口
    "signal",
    "subprocess",
    "threading",
    "queue",
    "contextlib",
    "copy",
    "copyreg",
    "pickle",
})

# ---------------------------------------------------------------------------
# 公共 API
# ---------------------------------------------------------------------------

def get_removable_dirs(stdlib_lib_dir: Path, user_imports: set[str]) -> list[Path]:
    """
    返回 stdlib_lib_dir（即 lib/python3.x/）下可安全删除的子目录/文件列表。

    策略：只删 ALWAYS_REMOVE 中明确列出的大块垃圾目录（test/idlelib/tkinter 等）。
    不基于用户 import 来删除普通模块——因为标准库内部有大量传递依赖
    （例如 collections 依赖 reprlib，ssl 依赖 hashlib/socket 等），
    静态分析无法可靠追踪这些隐式依赖，激进裁剪会导致运行时 ModuleNotFoundError。
    """
    removable: list[Path] = []

    for item in stdlib_lib_dir.iterdir():
        name = item.stem if item.is_file() else item.name
        if name in ALWAYS_REMOVE:
            removable.append(item)

    return removable


def estimate_savings(removable: list[Path]) -> int:
    """粗略估算删除 removable 列表可节省的字节数。"""
    total = 0
    for path in removable:
        if path.is_file():
            total += path.stat().st_size
        elif path.is_dir():
            total += sum(
                f.stat().st_size
                for f in path.rglob("*")
                if f.is_file()
            )
    return total
