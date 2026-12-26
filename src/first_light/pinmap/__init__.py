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

_PORT_RE = re.compile(r"^P([A-K])(\d{1,2})$", re.IGNORECASE)


def split_alias(semantic: Optional[str]) -> List[str]:
    """`PA0/WKUP` → ['PA0', 'WKUP']；`PA0-WKUP` 同样拆开。

    连字符也要拆：不少库把引脚名写成 `PA0-WKUP` 或 `PB12-SPI2_NSS`。
    """
    if not semantic:
        return []
    return [s.strip() for s in re.split(r"[/,\-\s]+", semantic) if s.strip()]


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
        designator: 指定位号；不给则自动找 MCU。

    识别 MCU 分两步：
      1. 器件表里 `is_mcu` 为真（型号含 STM32/GD32/CH32…）—— 只有网表来源有型号；
      2. **回退：按引脚名推断**。`pins.js` 的输出不含器件型号，
         但 MCU 的引脚名一定是 PA0/PC13 这种端口写法，数一下哪个位号上这类引脚最多即可。
    第二步是必需的，否则官方 CLI 的 pins 输出会识别不到任何 MCU。
    """
    if designator is None:
        for c in project.parts:
            if getattr(c, "is_mcu", False):
                designator = c.designator
                break

    if designator is None:
        # 回退：按端口式引脚名投票，取命中最多的位号（至少 2 个才算）
        tally: Dict[str, int] = {}
        for p in project.pins:
            if parse_port_pin(p.semantic_name):
                tally[p.designator] = tally.get(p.designator, 0) + 1
        if tally:
            best = max(tally.items(), key=lambda kv: kv[1])
            if best[1] >= 2:
                designator = best[0]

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


def mcu_like_refs(project, min_pins: int = 3) -> List[str]:
    """哪些位号「像 MCU」（≥3 个端口式引脚）。多板工程用它列候选（--ref 指定用哪个）。"""
    tally: Dict[str, int] = {}
    for p in project.pins:
        if parse_port_pin(getattr(p, "semantic_name", None)):
            tally[p.designator] = tally.get(p.designator, 0) + 1
    return sorted(d for d, n in tally.items() if n >= min_pins)
