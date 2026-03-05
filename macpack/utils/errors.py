# macpack/utils/errors.py
#
# 职责：错误类型定义
# - 定义 MacPackError 基类及各级子类：
#     FatalError（MPF*）/ BuildError（MPE*）/ BuildWarning（MPW*）
# - 每个异常类携带错误码、用户提示文本、建议操作
# - 提供 format_error() 函数，生成标准错误输出格式：
#     [FATAL] MPF002  找不到入口文件
#             文件路径：...
#             可能原因：...
#             建议操作：...

from __future__ import annotations


class MacPackError(Exception):
    """所有 MacPack 异常的基类。"""

    def __init__(
        self,
        code: str,
        message: str,
        detail: str | None = None,
        hint: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code        # e.g. "MPF002"
        self.message = message  # 一句话描述
        self.detail = detail    # 具体上下文（文件路径、实际值等）
        self.hint = hint        # 建议操作


class FatalError(MacPackError):
    """
    MPF* — 无法继续的致命错误。
    触发后打印原因 + 建议操作，以 exit(1) 退出。
    """


class BuildError(MacPackError):
    """
    MPE* — 当前步骤失败，可能可恢复。
    触发后打印原因 + 建议操作，询问用户是否继续。
    """


class BuildWarning(MacPackError):
    """
    MPW* — 可能影响结果但不阻断构建的警告。
    打印警告后继续执行。
    """


# ---------------------------------------------------------------------------
# 预定义错误码
# ---------------------------------------------------------------------------

class Errors:
    # FATAL
    NOT_APPLE_SILICON = "MPF001"
    ENTRY_NOT_FOUND   = "MPF002"
    UV_NOT_FOUND      = "MPF003"
    DISK_SPACE_LOW    = "MPF004"
    PYTHON_DOWNLOAD_FAILED = "MPF005"
    NO_DEPS_FOUND     = "MPF006"
    HDIUTIL_UNAVAILABLE = "MPF007"
    PYTHON_VERSION_REQUIRED = "MPF008"
    REQUIREMENTS_NOT_FOUND  = "MPF009"
    INVALID_ICON            = "MPF010"
    INVALID_CONFIG          = "MPF011"

    # ERROR
    RPATH_FIX_FAILED  = "MPE001"
    ZIP_INCOMPATIBLE  = "MPE002"
    SHA256_MISMATCH   = "MPE003"
    AST_PARSE_FAILED  = "MPE004"

    # WARN
    DYNAMIC_IMPORT    = "MPW001"
    DEPS_SIZE_LARGE   = "MPW002"
    LARGE_PACKAGE     = "MPW003"
    MISSING_PERMISSION = "MPW004"


def format_error(err: MacPackError) -> str:
    """
    将异常格式化为标准多行错误输出，例如：

        [FATAL] MPF002  找不到入口文件
                文件路径：/Users/user/myproject/mian.py
                可能原因：文件名拼写错误，或路径相对于项目根目录不正确
                建议操作：检查 macpack.toml 中的 entry 配置
    """
    if isinstance(err, FatalError):
        level = "FATAL"
    elif isinstance(err, BuildError):
        level = "ERROR"
    else:
        level = "WARN"

    prefix = f"[{level}] {err.code}"
    indent = " " * (len(prefix) + 2)

    lines = [f"{prefix}  {err.message}"]
    if err.detail:
        lines.append(f"{indent}{err.detail}")
    if err.hint:
        lines.append(f"{indent}建议操作：{err.hint}")

    return "\n".join(lines)
