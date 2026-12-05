"""工程文件解析。

输入：嘉立创 EDA 专业版工程（.eprj3 包内 .esch2 原理图源文件）
输出：器件表、引脚表、网络表

已知坑（2026-12 实测）：
- 官方网表导出在大工程上会超时，**不要依赖它**，直接解析 .esch2
- .esch2 里 PIN 图元的 "Pin Number" / "Pin Name" 是两个独立属性，
  靠 parentId 关联到同一个 PIN id
- 网络来自 LINE.lineGroup → WIRE.id → ATTR[NET].value
- 有少量引脚没有唯一网络，必须保留为 None，不能猜
"""

from .esch2 import Pin, Project, load_project  # noqa: F401
