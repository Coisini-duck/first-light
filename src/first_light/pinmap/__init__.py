"""物理引脚号 → 语义引脚名 → (端口, 引脚号)。

数据来源：`.net` 引脚行的 `<PARTTYPE>-<引脚名>`，例如
`U2-10 STM32F103C8Tx-PA0 Passive` → 语义名 `PA0`。
**不靠猜、不靠引脚号推断**：PA0 在 LQFP48 上是第 10 脚，
但 CH32V203 / GD32 的排布不同，硬编码「引脚号→端口」表是错的。

语义名可能是复合的（`PA0/WKUP/ADC0`），取能识别出端口的那一段作为主功能名，
同时保留完整串供报告引用。
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from ..parser.esch2 import Pin

_PORT_RE = re.compile(r"^P?([A-K])(\d{1,2})$", re.IGNORECASE)


def split_alias(semantic: Optional[str]) -> List[str]:
    """`PA0/WKUP/ADC0` → ['PA0', 'WKUP', 'ADC0']"""
    if not semantic:
        return []
    return [s.strip() for s in re.split(r"[/,]", semantic) if s.strip()]


def parse_port_pin(semantic: Optional[str]) -> Optional[Tuple[str, int]]:
    """从语义名取出 (端口字母, 引脚号)。认不出就返回 None。"""
    for alias in split_alias(semantic):
        m = _PORT_RE.match(alias.replace(".", ""))
        if m:
            return m.group(1).upper(), int(m.group(2))
    return None


def resolve_semantic_name(pin: Pin) -> Optional[str]:
    """引脚已自带语义名（来自网表），直接返回。"""
    return pin.semantic_name


def mcu_pins(project, designator: Optional[str] = None) -> List[Pin]:
    """筛出 MCU 上**能映射到端口**的引脚。

    Args:
        designator: 指定位号；不给则自动找第一个被识别为 MCU 的器件。
                     找不到 MCU 时返回空列表（不抛错，调用方自己决定怎么提示）。
    """
    if designator is None:
        for c in project.parts:
            if getattr(c, "is_mcu", False):
                designator = c.designator
                break
    if designator is None:
        return []
    out = []
    for p in project.pins:
        if p.designator != designator:
            continue
        if parse_port_pin(p.semantic_name):
            out.append(p)
    return out


def by_port(pins: List[Pin]) -> Dict[str, Dict[int, Pin]]:
    """{端口: {引脚号: Pin}}，便于按端口分组生成代码。"""
    d: Dict[str, Dict[int, Pin]] = {}
    for p in pins:
        pp = parse_port_pin(p.semantic_name)
        if not pp:
            continue
        port, num = pp
        d.setdefault(port, {})[num] = p
    return d
