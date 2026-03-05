# tests/unit/test_optimizer.py
#
# 单元测试：core/optimizer.py 及 builders/stdlib_pruner.py
# - 测试 is_zip_compatible() 对各类包的判断（纯 Python vs 含数据文件）
# - 测试 .py → .pyc 编译逻辑
# - 测试标准库裁剪：SAFE_TO_REMOVE 列表中的模块是否正确删除
# - 测试白名单模块（encodings/ importlib/ 等）不被误删

from __future__ import annotations

from pathlib import Path

import pytest

from macpack.builders.stdlib_pruner import (
    ALWAYS_KEEP,
    ALWAYS_REMOVE,
    get_removable_dirs,
)
from macpack.core.optimizer import compile_directory, flatten_pyc, is_zip_compatible


# ---------------------------------------------------------------------------
# is_zip_compatible
# ---------------------------------------------------------------------------

class TestIsZipCompatible:
    def test_pure_python_package(self, tmp_path):
        pkg = tmp_path / "mypkg"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("x = 1")
        (pkg / "utils.py").write_text("pass")
        assert is_zip_compatible(pkg)

    def test_package_with_so(self, tmp_path):
        pkg = tmp_path / "mypkg"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("")
        (pkg / "_fast.so").touch()
        assert not is_zip_compatible(pkg)

    def test_package_with_data_file(self, tmp_path):
        pkg = tmp_path / "mypkg"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("")
        (pkg / "data.json").touch()
        assert not is_zip_compatible(pkg)

    def test_single_py_file(self, tmp_path):
        f = tmp_path / "mod.py"
        f.write_text("pass")
        assert is_zip_compatible(f)

    def test_pyc_file(self, tmp_path):
        f = tmp_path / "mod.pyc"
        f.write_text("")
        assert is_zip_compatible(f)

    def test_py_typed_marker(self, tmp_path):
        pkg = tmp_path / "mypkg"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("")
        (pkg / "py.typed").touch()  # 无后缀，空文件，应兼容
        assert is_zip_compatible(pkg)


# ---------------------------------------------------------------------------
# compile_directory + flatten_pyc
# ---------------------------------------------------------------------------

class TestCompileAndFlatten:
    def test_compile_creates_pyc(self, tmp_path):
        (tmp_path / "hello.py").write_text("print('hello')")
        compile_directory(tmp_path, optimize=2)
        # __pycache__ 下应有 .pyc
        cache = tmp_path / "__pycache__"
        assert cache.exists()
        pyc_files = list(cache.glob("hello.cpython-*.pyc"))
        assert pyc_files, "未生成 .pyc 文件"

    def test_flatten_removes_py(self, tmp_path):
        py_file = tmp_path / "hello.py"
        py_file.write_text("print('hello')")
        compile_directory(tmp_path, optimize=2)
        flatten_pyc(tmp_path, optimize=2)
        assert not py_file.exists(), ".py 文件应已删除"
        pyc_files = list(tmp_path.glob("*.pyc"))
        assert pyc_files, "应在原目录生成 .pyc"

    def test_flatten_cleans_cache_dir(self, tmp_path):
        (tmp_path / "mod.py").write_text("x = 1")
        compile_directory(tmp_path, optimize=2)
        flatten_pyc(tmp_path, optimize=2)
        assert not (tmp_path / "__pycache__").exists()


# ---------------------------------------------------------------------------
# stdlib_pruner
# ---------------------------------------------------------------------------

class TestStdlibPruner:
    def _make_stdlib(self, tmp_path: Path, names: list[str]) -> Path:
        """在 tmp_path 下模拟 lib/python3.x/ 结构。"""
        lib = tmp_path / "lib" / "python3.13"
        lib.mkdir(parents=True)
        for name in names:
            d = lib / name
            d.mkdir()
            (d / "__init__.py").touch()
        return lib

    def test_always_remove_in_removable(self, tmp_path):
        lib = self._make_stdlib(tmp_path, ["tkinter", "idlelib", "os"])
        removable = get_removable_dirs(lib, user_imports={"os"})
        names = {p.name for p in removable}
        assert "tkinter" in names
        assert "idlelib" in names

    def test_always_keep_not_removable(self, tmp_path):
        # encodings 和 importlib 在 ALWAYS_KEEP，不应被删
        lib = self._make_stdlib(tmp_path, ["encodings", "importlib", "tkinter"])
        removable = get_removable_dirs(lib, user_imports=set())
        names = {p.name for p in removable}
        assert "encodings" not in names
        assert "importlib" not in names

    def test_user_imported_module_kept(self, tmp_path):
        lib = self._make_stdlib(tmp_path, ["json", "csv"])
        removable = get_removable_dirs(lib, user_imports={"json"})
        names = {p.name for p in removable}
        assert "json" not in names   # 用户使用了，保留
        assert "csv" in names        # 用户未使用，删除

    def test_always_remove_set_nonempty(self):
        assert len(ALWAYS_REMOVE) > 0

    def test_always_keep_set_nonempty(self):
        assert len(ALWAYS_KEEP) > 0

    def test_no_overlap_between_keep_and_remove(self):
        overlap = ALWAYS_KEEP & ALWAYS_REMOVE
        assert not overlap, f"白名单与删除列表有重叠：{overlap}"
