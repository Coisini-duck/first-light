"""`.esch2` 原理图源文件解析（骨架）。

TODO(寒假): 实现 handle → 图元 → 属性 的遍历。
参考已验证结论：官方四层板样本 294 器件 / 717 引脚 / 74 网络。
"""
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Pin:
    designator: str            # 位号，如 U1
    number: str                # 物理引脚号，如 "10"
    semantic_name: Optional[str] = None   # 语义名，如 "PA0/WKUP/ADC0"
    net: Optional[str] = None             # 网络名；无唯一网络时为 None


@dataclass
class Project:
    parts: list = field(default_factory=list)   # list[Part]
    pins: list = field(default_factory=list)    # list[Pin]
    nets: list = field(default_factory=list)


def load_project(path: str) -> Project:
    """读取工程文件，返回 Project。

    Args:
        path: .eprj3 或解包后的 .esch2 路径
    """
    raise NotImplementedError("parser 尚未实现（寒假开发）")
