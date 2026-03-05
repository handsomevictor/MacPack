# macpack/resources/icon.py
#
# 生成 macpack 默认 app 图标（无需任何第三方依赖）
# 流程：纯 Python 生成 PNG → sips 生成各尺寸 → iconutil 打包为 ICNS

from __future__ import annotations

import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

# macpack 品牌配色
_BG  = (30, 41, 59)    # slate-800  (#1e293b)
_ACC = (96, 165, 250)  # blue-400   (#60a5fa)
_WHT = (248, 250, 252) # slate-50   (#f8fafc)

# iconset 标准尺寸列表
_ICONSET_SIZES: list[tuple[str, int]] = [
    ("icon_16x16.png",      16),
    ("icon_16x16@2x.png",   32),
    ("icon_32x32.png",      32),
    ("icon_32x32@2x.png",   64),
    ("icon_128x128.png",   128),
    ("icon_128x128@2x.png",256),
    ("icon_256x256.png",   256),
    ("icon_256x256@2x.png",512),
    ("icon_512x512.png",   512),
    ("icon_512x512@2x.png",1024),
]


# ---------------------------------------------------------------------------
# 纯 Python PNG 生成
# ---------------------------------------------------------------------------

def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _make_macpack_png(size: int) -> bytes:
    """
    生成 macpack 默认图标：深色背景 + 居中菱形（仿 macOS 风格）。
    纯 Python，无任何依赖。
    """
    bg_r, bg_g, bg_b = _BG
    ac_r, ac_g, ac_b = _ACC
    wh_r, wh_g, wh_b = _WHT

    half = size / 2
    # 菱形外圈（accent 色）和内圈（白色高亮），带抗锯齿风格的边缘软化
    outer = half * 0.62
    inner = half * 0.30

    rows = bytearray()
    for y in range(size):
        rows.append(0)  # PNG filter byte（None）
        dy = abs(y - half + 0.5)
        for x in range(size):
            dx = abs(x - half + 0.5)
            d = dx + dy  # 曼哈顿距离 → 菱形
            if d < inner:
                rows.extend([wh_r, wh_g, wh_b])
            elif d < outer:
                # 边缘混合：外圈到背景的渐变
                t = max(0.0, min(1.0, (outer - d) / (outer - inner)))
                r = int(ac_r * t + bg_r * (1 - t))
                g = int(ac_g * t + bg_g * (1 - t))
                b = int(ac_b * t + bg_b * (1 - t))
                rows.extend([r, g, b])
            else:
                rows.extend([bg_r, bg_g, bg_b])

    idat = zlib.compress(bytes(rows), 6)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)

    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


# ---------------------------------------------------------------------------
# ICNS 生成
# ---------------------------------------------------------------------------

def create_default_icns(output_path: Path) -> None:
    """
    生成 macpack 默认图标并写入 output_path（.icns 格式）。
    依赖 macOS 内置工具：sips（图片处理）和 iconutil（iconset → icns）。
    """
    png_data = _make_macpack_png(1024)

    with tempfile.TemporaryDirectory(prefix="macpack_icon_") as tmp_str:
        tmp = Path(tmp_str)
        src = tmp / "source_1024.png"
        src.write_bytes(png_data)

        iconset = tmp / "icon.iconset"
        iconset.mkdir()

        for filename, size in _ICONSET_SIZES:
            subprocess.run(
                ["sips", "-z", str(size), str(size), str(src),
                 "--out", str(iconset / filename)],
                check=True, capture_output=True,
            )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["iconutil", "-c", "icns", str(iconset), "-o", str(output_path)],
            check=True, capture_output=True,
        )


def get_or_create_default_icns(cache_dir: Path) -> Path:
    """
    在 cache_dir 下返回（必要时生成）默认 icon.icns 的路径。
    避免每次 build 都重新生成。
    """
    icns_path = cache_dir / "default_icon.icns"
    if not icns_path.exists():
        create_default_icns(icns_path)
    return icns_path
