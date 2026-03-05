# tests/unit/test_analyzer.py
#
# 单元测试：core/analyzer.py
# - 测试 AST import 扫描的正确性（普通 import / from import / 嵌套包）
# - 测试动态 import 检测（__import__ / importlib.import_module）
# - 测试 macpack.toml 读取与自动检测逻辑
# - 测试 C 扩展检测（.so 文件识别）

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from macpack.core.analyzer import (
    _require_python_version,
    _find_site_packages,
    _find_venv,
    collect_imports,
    detect_c_extensions,
)


def write_py(tmp_path: Path, filename: str, content: str) -> Path:
    f = tmp_path / filename
    f.write_text(textwrap.dedent(content))
    return f


# ---------------------------------------------------------------------------
# collect_imports
# ---------------------------------------------------------------------------

class TestCollectImports:
    def test_simple_import(self, tmp_path):
        write_py(tmp_path, "a.py", """\
            import os
            import sys
        """)
        imports, dynamic = collect_imports(tmp_path)
        assert "os" in imports
        assert "sys" in imports
        assert not dynamic

    def test_from_import(self, tmp_path):
        write_py(tmp_path, "a.py", """\
            from pathlib import Path
            from collections.abc import Mapping
        """)
        imports, dynamic = collect_imports(tmp_path)
        assert "pathlib" in imports
        assert "collections" in imports

    def test_nested_package(self, tmp_path):
        write_py(tmp_path, "a.py", "import xml.etree.ElementTree")
        imports, _ = collect_imports(tmp_path)
        assert "xml" in imports  # 只取顶级名

    def test_dynamic_import_builtin(self, tmp_path):
        write_py(tmp_path, "a.py", '__import__("json")')
        _, dynamic = collect_imports(tmp_path)
        assert dynamic

    def test_dynamic_import_importlib(self, tmp_path):
        write_py(tmp_path, "a.py", """\
            import importlib
            mod = importlib.import_module("json")
        """)
        _, dynamic = collect_imports(tmp_path)
        assert dynamic

    def test_syntax_error_file_skipped(self, tmp_path):
        write_py(tmp_path, "bad.py", "def foo(: pass")  # 语法错误
        write_py(tmp_path, "good.py", "import os")
        imports, _ = collect_imports(tmp_path)
        # good.py 仍然被扫描
        assert "os" in imports

    def test_empty_directory(self, tmp_path):
        imports, dynamic = collect_imports(tmp_path)
        assert imports == set()
        assert not dynamic

    def test_recursive_scan(self, tmp_path):
        sub = tmp_path / "sub"
        sub.mkdir()
        write_py(sub, "b.py", "import json")
        imports, _ = collect_imports(tmp_path)
        assert "json" in imports


# ---------------------------------------------------------------------------
# detect_c_extensions
# ---------------------------------------------------------------------------

class TestDetectCExtensions:
    def test_no_extensions(self, tmp_path):
        assert not detect_c_extensions(tmp_path)

    def test_detects_so(self, tmp_path):
        (tmp_path / "foo.so").touch()
        assert detect_c_extensions(tmp_path)

    def test_detects_dylib(self, tmp_path):
        (tmp_path / "bar.dylib").touch()
        assert detect_c_extensions(tmp_path)

    def test_none_input(self):
        assert not detect_c_extensions(None)


# ---------------------------------------------------------------------------
# _require_python_version
# ---------------------------------------------------------------------------

class TestRequirePythonVersion:
    def test_explicit_version_accepted(self):
        version = _require_python_version("3.12.8")
        assert version == "3.12.8"

    def test_strips_whitespace(self):
        version = _require_python_version("  3.13.2  ")
        assert version == "3.13.2"

    def test_none_raises_fatal_error(self):
        from macpack.utils.errors import FatalError
        with pytest.raises(FatalError) as exc_info:
            _require_python_version(None)
        assert exc_info.value.code == "MPF008"

    def test_empty_string_raises_fatal_error(self):
        from macpack.utils.errors import FatalError
        with pytest.raises(FatalError):
            _require_python_version("")
