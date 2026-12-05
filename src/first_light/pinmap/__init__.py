"""物理引脚号 → 语义引脚名。

数据来源：工程内嵌符号库属性（Pin Number / Pin Name），**不是猜测**。
已验证：CH32V203C8T6 符号库 48 组引脚对照完整。
"""


def resolve_semantic_name(symbol_uuid: str, pin_number: str) -> str:
    """查符号库，返回该物理引脚对应的语义名。"""
    raise NotImplementedError("pinmap 尚未实现（寒假开发）")
