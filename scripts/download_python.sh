#!/bin/bash
# scripts/download_python.sh
#
# 手动下载 python-build-standalone 到本地缓存
# 用于网络受限环境或提前预热缓存
#
# 用法：./scripts/download_python.sh [python_version] [build_date]
# 示例：./scripts/download_python.sh 3.13.2 20250101

set -euo pipefail

PYTHON_VERSION="${1:-3.13.2}"
BUILD_DATE="${2:-20250101}"
CACHE_DIR="$HOME/.macpack/cache/python/$PYTHON_VERSION"
FILENAME="cpython-${PYTHON_VERSION}+${BUILD_DATE}-aarch64-apple-darwin-install_only.tar.gz"
URL="https://github.com/astral-sh/python-build-standalone/releases/download/${BUILD_DATE}/${FILENAME}"

echo "Downloading $FILENAME ..."
mkdir -p "$CACHE_DIR"
curl -L --progress-bar -o "$CACHE_DIR/$FILENAME" "$URL"
echo "Saved to $CACHE_DIR/$FILENAME"
