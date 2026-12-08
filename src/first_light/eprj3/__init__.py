"""eprj3 工程文件的生成与合规处理。

两条职责分开：
- `fixup`：把第三方工具链产出的工程修成客户端 schema 认的格式（补必填字段、
  清悬空引用、补 CANVAS）。
- 生成本身交给官方 `easyeda-eprj3` 工具链（node 脚本），本项目不重复实现。

为什么合规这一步必须自己做：`build.js` 的自检规则和客户端 schema 不等价，
它报 0 error 的工程在客户端 `format validate` 下仍有 5 个必填字段缺失。
"""
from __future__ import annotations

from .fixup import (
    MINIMAL_CANVAS,
    add_missing_canvas,
    clear_dangling_blobs,
    finalize,
    find_sources,
    fix_file,
    fix_line,
)

__all__ = [
    "fixup",
    "fix_line",
    "fix_file",
    "find_sources",
    "clear_dangling_blobs",
    "add_missing_canvas",
    "finalize",
    "MINIMAL_CANVAS",
]
