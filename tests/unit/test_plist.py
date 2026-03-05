# tests/unit/test_plist.py
#
# 单元测试：builders/plist.py
# - 测试 Info.plist 必填字段生成（CFBundleName / CFBundleVersion 等）
# - 测试权限声明转换（camera=true → NSCameraUsageDescription 等）
# - 测试输出为合法的 plistlib 可解析格式

from __future__ import annotations

import plistlib
from pathlib import Path

import pytest

from macpack.builders.plist import build_plist, write_plist
from macpack.core.analyzer import AppConfig, PermissionsConfig


def _make_app(tmp_path: Path, name: str = "TestApp", version: str = "1.0.0") -> AppConfig:
    entry = tmp_path / "main.py"
    entry.touch()
    return AppConfig(name=name, version=version, entry=entry)


def _no_permissions() -> PermissionsConfig:
    return PermissionsConfig()


# ---------------------------------------------------------------------------
# build_plist
# ---------------------------------------------------------------------------

class TestBuildPlist:
    def test_required_fields_present(self, tmp_path):
        plist = build_plist(_make_app(tmp_path), _no_permissions(), "3.13.2")
        assert plist["CFBundleName"] == "TestApp"
        assert plist["CFBundleVersion"] == "1.0.0"
        assert plist["CFBundleShortVersionString"] == "1.0.0"
        assert plist["CFBundleExecutable"] == "TestApp"
        assert plist["CFBundlePackageType"] == "APPL"

    def test_bundle_id_default(self, tmp_path):
        plist = build_plist(_make_app(tmp_path, name="My App"), _no_permissions(), "3.13.2")
        assert "com.macpack.my-app" == plist["CFBundleIdentifier"]

    def test_bundle_id_explicit(self, tmp_path):
        app = _make_app(tmp_path)
        app.bundle_id = "com.example.myapp"
        plist = build_plist(app, _no_permissions(), "3.13.2")
        assert plist["CFBundleIdentifier"] == "com.example.myapp"

    def test_arm64_only(self, tmp_path):
        plist = build_plist(_make_app(tmp_path), _no_permissions(), "3.13.2")
        assert plist["LSArchitecturePriority"] == ["arm64"]

    def test_minimum_system_version(self, tmp_path):
        plist = build_plist(_make_app(tmp_path), _no_permissions(), "3.13.2")
        assert plist["LSMinimumSystemVersion"] == "11.0"

    def test_no_icon_when_not_set(self, tmp_path):
        plist = build_plist(_make_app(tmp_path), _no_permissions(), "3.13.2")
        assert "CFBundleIconFile" not in plist

    def test_icon_included_when_set(self, tmp_path):
        app = _make_app(tmp_path)
        icon = tmp_path / "AppIcon.icns"
        icon.touch()
        app.icon = icon
        plist = build_plist(app, _no_permissions(), "3.13.2")
        assert plist["CFBundleIconFile"] == "AppIcon"


# ---------------------------------------------------------------------------
# 权限声明
# ---------------------------------------------------------------------------

class TestPermissions:
    def test_no_permissions_by_default(self, tmp_path):
        plist = build_plist(_make_app(tmp_path), _no_permissions(), "3.13.2")
        assert "NSCameraUsageDescription" not in plist
        assert "NSMicrophoneUsageDescription" not in plist

    def test_camera_permission(self, tmp_path):
        perms = PermissionsConfig(camera=True)
        plist = build_plist(_make_app(tmp_path), perms, "3.13.2")
        assert "NSCameraUsageDescription" in plist

    def test_microphone_permission(self, tmp_path):
        perms = PermissionsConfig(microphone=True)
        plist = build_plist(_make_app(tmp_path), perms, "3.13.2")
        assert "NSMicrophoneUsageDescription" in plist

    def test_location_permission(self, tmp_path):
        perms = PermissionsConfig(location=True)
        plist = build_plist(_make_app(tmp_path), perms, "3.13.2")
        assert "NSLocationWhenInUseUsageDescription" in plist

    def test_multiple_permissions(self, tmp_path):
        perms = PermissionsConfig(camera=True, microphone=True)
        plist = build_plist(_make_app(tmp_path), perms, "3.13.2")
        assert "NSCameraUsageDescription" in plist
        assert "NSMicrophoneUsageDescription" in plist


# ---------------------------------------------------------------------------
# write_plist（序列化验证）
# ---------------------------------------------------------------------------

class TestWritePlist:
    def test_writes_valid_xml(self, tmp_path):
        plist_dict = build_plist(_make_app(tmp_path), _no_permissions(), "3.13.2")
        output = tmp_path / "Info.plist"
        write_plist(plist_dict, output)
        assert output.exists()
        # 用 plistlib 重新解析，验证合法性
        with open(output, "rb") as f:
            parsed = plistlib.load(f)
        assert parsed["CFBundleName"] == "TestApp"

    def test_creates_parent_dirs(self, tmp_path):
        plist_dict = build_plist(_make_app(tmp_path), _no_permissions(), "3.13.2")
        output = tmp_path / "deep" / "nested" / "Info.plist"
        write_plist(plist_dict, output)
        assert output.exists()
