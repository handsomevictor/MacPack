# macpack/utils/python_standalone.py
#
# 职责：python-build-standalone 下载与缓存管理
# - 管理 ~/.macpack/cache/python/{version}/ 下的解释器缓存
# - 根据 Python 版本构造 GitHub releases 下载 URL（aarch64-apple-darwin）
# - 使用 httpx 下载 .tar.gz，显示进度条
# - 下载后校验 SHA256，失败时触发 MPE003 并重新下载（最多 3 次）
# - 解压到缓存目录，记录 .sha256 校验文件
# - 返回本地解释器根目录路径（含 bin/python3）

from __future__ import annotations

import hashlib
import tarfile
from pathlib import Path

import httpx

from macpack.utils.errors import BuildError, Errors, FatalError
from macpack.utils.logger import info, make_download_progress, warn

# python-build-standalone GitHub releases 基础 URL
_BASE_URL = "https://github.com/astral-sh/python-build-standalone/releases/download"

# 本地缓存根目录
_CACHE_ROOT = Path.home() / ".macpack" / "cache" / "python"

# 已知版本与构建日期的映射（补充常用版本）
# 格式：{python_version: build_date}
# 如未在此表中，download() 会尝试从 GitHub releases API 查找
_KNOWN_BUILD_DATES: dict[str, str] = {
    "3.13.2": "20250224",
    "3.13.1": "20250107",
    "3.13.0": "20241016",
    "3.12.9": "20250224",
    "3.12.8": "20241219",
    "3.12.7": "20241016",
    "3.11.11": "20250224",
    "3.11.10": "20241016",
}

_MAX_RETRIES = 3


def _cache_dir(python_version: str) -> Path:
    return _CACHE_ROOT / python_version


def _tarball_name(python_version: str, build_date: str) -> str:
    return (
        f"cpython-{python_version}+{build_date}"
        f"-aarch64-apple-darwin-install_only.tar.gz"
    )


def _download_url(python_version: str, build_date: str) -> str:
    name = _tarball_name(python_version, build_date)
    return f"{_BASE_URL}/{build_date}/{name}"


def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_build_date(python_version: str) -> str:
    """
    查找 python_version 对应的 build_date。
    先查内置映射，再查 GitHub releases API。
    找不到时抛出 FatalError。
    """
    if python_version in _KNOWN_BUILD_DATES:
        return _KNOWN_BUILD_DATES[python_version]

    # 尝试 GitHub API（最新 releases）
    try:
        resp = httpx.get(
            "https://api.github.com/repos/astral-sh/python-build-standalone/releases",
            timeout=15,
            headers={"Accept": "application/vnd.github.v3+json"},
            follow_redirects=True,
        )
        resp.raise_for_status()
        for release in resp.json():
            tag: str = release.get("tag_name", "")
            for asset in release.get("assets", []):
                name: str = asset.get("name", "")
                if (
                    f"cpython-{python_version}+" in name
                    and "aarch64-apple-darwin-install_only" in name
                ):
                    return tag
    except Exception:
        pass

    raise FatalError(
        code=Errors.PYTHON_DOWNLOAD_FAILED,
        message=f"无法确定 Python {python_version} 的构建日期",
        detail=f"未在内置映射中找到 {python_version}，GitHub API 查询也失败了",
        hint=f"请在 macpack.toml 中使用已知版本，或手动运行 scripts/download_python.sh",
    )


def _download_tarball(url: str, dest: Path) -> None:
    """流式下载文件到 dest，显示进度条。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with make_download_progress() as progress:
        task = progress.add_task(f"下载 {dest.name}", total=None)
        with httpx.stream("GET", url, follow_redirects=True, timeout=120) as resp:
            if resp.status_code == 404:
                raise FatalError(
                    code=Errors.PYTHON_DOWNLOAD_FAILED,
                    message=f"下载地址不存在（404）",
                    detail=f"URL：{url}",
                    hint="请确认版本号正确，或手动下载后放入缓存目录",
                )
            resp.raise_for_status()
            total = int(resp.headers.get("content-length", 0)) or None
            progress.update(task, total=total)
            with open(dest, "wb") as f:
                for chunk in resp.iter_bytes(65536):
                    f.write(chunk)
                    progress.advance(task, len(chunk))


def _extract_tarball(tarball: Path, dest: Path) -> None:
    """将 tarball 解压到 dest 目录。"""
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tarball, "r:gz") as tf:
        tf.extractall(dest)  # noqa: S202 — 来源是 GitHub 官方发布，可信


def ensure_python(python_version: str) -> Path:
    """
    确保 python_version 的解释器已缓存，返回其根目录（含 bin/python3）。

    缓存结构：
        ~/.macpack/cache/python/{version}/
        ├── python/          ← 解压后的解释器目录
        └── .sha256          ← 已校验的 tarball sha256
    """
    cache = _cache_dir(python_version)
    python_dir = cache / "python"
    sha_file = cache / ".sha256"

    # 已缓存且通过校验
    if python_dir.exists() and sha_file.exists():
        info(f"Python {python_version} (arm64) 已缓存，跳过下载")
        return python_dir

    build_date = _resolve_build_date(python_version)
    url = _download_url(python_version, build_date)
    tarball = cache / _tarball_name(python_version, build_date)

    for attempt in range(1, _MAX_RETRIES + 1):
        if not tarball.exists():
            info(f"下载 Python {python_version} (arm64)…")
            try:
                _download_tarball(url, tarball)
            except (httpx.HTTPError, OSError) as exc:
                if attempt == _MAX_RETRIES:
                    raise FatalError(
                        code=Errors.PYTHON_DOWNLOAD_FAILED,
                        message=f"无法下载 Python {python_version}（已重试 {_MAX_RETRIES} 次）",
                        detail=str(exc),
                        hint=f"请检查网络，或手动下载：{url}",
                    ) from exc
                warn(f"下载失败（第 {attempt} 次），重试中…")
                continue

        # 校验 SHA256
        actual_sha = _sha256_of(tarball)
        recorded_sha_file = cache / ".sha256"
        if recorded_sha_file.exists():
            expected_sha = recorded_sha_file.read_text().strip()
            if actual_sha != expected_sha:
                err = BuildError(
                    code=Errors.SHA256_MISMATCH,
                    message="Python 解释器 SHA256 校验失败，文件可能损坏",
                    detail=f"期望：{expected_sha}  实际：{actual_sha}",
                    hint="正在重新下载…",
                )
                from macpack.utils.logger import print_error
                print_error(err)
                tarball.unlink()
                continue  # 重新下载

        # 解压
        info(f"解压 Python {python_version}…")
        _extract_tarball(tarball, cache)

        # 记录 sha256（首次写入）
        if not recorded_sha_file.exists():
            recorded_sha_file.write_text(actual_sha)

        info(f"Python {python_version} (arm64) 准备就绪")
        return python_dir

    raise FatalError(
        code=Errors.PYTHON_DOWNLOAD_FAILED,
        message=f"无法获取 Python {python_version}，已重试 {_MAX_RETRIES} 次",
        hint=f"请手动下载并放入 {cache}",
    )


def get_python_executable(python_version: str) -> Path:
    """返回缓存解释器的 python3 可执行文件路径。"""
    python_dir = ensure_python(python_version)
    executable = python_dir / "bin" / "python3"
    if not executable.exists():
        raise FatalError(
            code=Errors.PYTHON_DOWNLOAD_FAILED,
            message=f"缓存中找不到 python3 可执行文件",
            detail=f"期望路径：{executable}",
            hint="请运行 `macpack cache clean` 后重试",
        )
    return executable
