# macpack/builders/plist.py
#
# 职责：Info.plist 生成
# - 根据 macpack.toml 中的 [app] 和 [permissions] 配置生成标准 macOS Info.plist
# - 填写必填字段：CFBundleName / CFBundleVersion / CFBundleExecutable 等
# - 将 [permissions] 中声明的权限转换为 NSUsageDescription 等 plist 键
# - 输出为 XML 格式（使用标准库 plistlib）

from __future__ import annotations

import plistlib
from pathlib import Path

from macpack.core.analyzer import AppConfig, PermissionsConfig

# 权限 → (plist key, 默认提示语)
_PERMISSION_KEYS: dict[str, tuple[str, str]] = {
    "camera": (
        "NSCameraUsageDescription",
        "此应用需要访问摄像头。",
    ),
    "microphone": (
        "NSMicrophoneUsageDescription",
        "此应用需要访问麦克风。",
    ),
    "location": (
        "NSLocationWhenInUseUsageDescription",
        "此应用需要在使用期间访问您的位置。",
    ),
    "files_user_selected": (
        "NSOpenPanelUsageDescription",
        "此应用需要读写您选择的文件。",
    ),
    "files_downloads_read": (
        "NSDownloadsFolderUsageDescription",
        "此应用需要读取下载文件夹中的文件。",
    ),
}


def build_plist(
    app: AppConfig,
    permissions: PermissionsConfig,
    python_version: str,
) -> dict:
    """
    返回 Info.plist 的 Python 字典表示。
    调用方用 plistlib.dumps() 序列化为 XML bytes。
    """
    bundle_id = app.bundle_id or f"com.macpack.{app.name.lower().replace(' ', '-')}"

    # 从 python_version 提取 major.minor（用于 LSMinimumSystemVersion 参考）
    py_major_minor = ".".join(python_version.split(".")[:2])

    plist: dict = {
        # 基本身份
        "CFBundleName": app.name,
        "CFBundleDisplayName": app.name,
        "CFBundleIdentifier": bundle_id,
        "CFBundleVersion": app.version,
        "CFBundleShortVersionString": app.version,
        "CFBundleExecutable": app.name,
        "CFBundlePackageType": "APPL",
        "CFBundleSignature": "????",

        # 图标（如有）
        **({"CFBundleIconFile": app.icon.stem} if app.icon else {}),

        # 架构限制（仅 arm64）
        "LSArchitecturePriority": ["arm64"],

        # macOS 最低版本（Apple Silicon 要求 11.0+）
        "LSMinimumSystemVersion": "11.0",

        # 不出现在 Dock 中的辅助进程标记（命令行 app 设为 True）
        # 注：如果是有窗口的 app 应设为 False
        "LSUIElement": False,

        # 高分辨率支持
        "NSHighResolutionCapable": True,

        # 禁止恢复上次状态（CLI app 无意义）
        "NSQuitAlwaysKeepsWindows": False,

        # macpack 生成标记（方便排查问题）
        "MacPackGeneratedBy": f"macpack/python-{py_major_minor}",
    }

    # 权限声明
    permissions_dict = permissions.__dict__
    for field_name, (plist_key, default_desc) in _PERMISSION_KEYS.items():
        if permissions_dict.get(field_name, False):
            plist[plist_key] = default_desc

    return plist


def write_plist(
    plist_dict: dict,
    output_path: Path,
) -> None:
    """将 plist 字典序列化为 XML 格式并写入 output_path。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as f:
        plistlib.dump(plist_dict, f, fmt=plistlib.FMT_XML)
