"""Protel NETLIST 2.0 解析（嘉立创 EDA 导出的 `.net`）。

为什么不解析 .esch2 几何：
  .esch2 里**没有显式的 NET 记录**，连通性要靠 LINE/WIRE/PIN 的坐标几何推导，
  一个 1px 的坐标偏差就会断网。而工程目录里本来就有官方导出的 `.net`，
  网络关系是**明写的**，解析成本低一个数量级、结果可核对。

格式（实测 555 Blinky，2649 行 / 34 元件 / 25 网络）：

    PROTEL NETLIST 2.0
    [                      <- 元件块
    DESIGNATOR
    U1
    PARTTYPE
    TP4056-42-ESOP8
    ...
    ]
    (                      <- 网络块
    BAT_P
    U1-5 TP4056-42-ESOP8-BAT Passive
    R4-1 0603WAF1002T5E-1 Input
    )

引脚行的形态：`<位号>-<引脚号> <PARTTYPE>-<引脚名> <引脚类型>`
  - 第二段含连字符，但前缀恒等于该位号的 PARTTYPE，
    用 PARTTYPE 剥前缀才能正确取出引脚名（如 BAT / PA0 / 1）。
  - 位号用 rsplit('-', 1)，避免符号名带连字符时切错。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .esch2 import Pin, Project

# 电源类网络：不参与 GPIO 配置
_POWER_NETS = re.compile(
    r"^(GND|AGND|DGND|VSS|VCC|VDD|VBUS|VBAT|VIN|3V3|5V|"
    r"\+3V3|\+5V|\+12V|BAT[_-]?[PN]?|PWR.*)$",
    re.IGNORECASE,
)


@dataclass
class Component:
    designator: str
    parttype: str = ""
    footprint: str = ""
    description: str = ""
    symbol: str = ""
    supplier_part: str = ""
    attrs: Dict[str, str] = field(default_factory=dict)

    @property
    def is_mcu(self) -> bool:
        blob = " ".join([self.parttype, self.symbol, self.description]).upper()
        return any(k in blob for k in ("STM32", "GD32", "CH32", "APM32", "AT32",
                                       "NRF52", "ESP32", "RP2040"))


def _blocks(text: str, open_ch: str, close_ch: str):
    """从文本中切出顶层块的内容（不含首尾括号）。"""
    out, buf, depth = [], [], 0
    for line in text.splitlines():
        s = line.strip()
        if depth == 0 and s == open_ch:
            buf, depth = [], 1
            continue
        if depth:
            if s == close_ch:
                out.append(buf)
                buf, depth = [], 0
            else:
                buf.append(line)
    return out


def _kv(lines: List[str]) -> Dict[str, str]:
    """元件块是 `KEY\\nVALUE` 交替；出现落单的 KEY 时值记为空串。"""
    d: Dict[str, str] = {}
    i = 0
    while i < len(lines):
        k = lines[i].strip()
        v = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if v and v.isupper() and len(k) < 45 and not k.isupper():
            # 下一行看起来又是一个 KEY，当前 KEY 无值
            d[k] = ""
            i += 1
        else:
            d[k] = v
            i += 2
    return d


def load_netlist(path: str) -> Project:
    """解析 .net，返回 Project（parts / pins / nets）。"""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    parts: List[Component] = []
    by_desig: Dict[str, Component] = {}

    for lines in _blocks(text, "[", "]"):
        kv = _kv(lines)
        desig = kv.get("DESIGNATOR") or kv.get("Designator") or ""
        if not desig:
            continue
        c = Component(
            designator=desig,
            parttype=kv.get("PARTTYPE", ""),
            footprint=kv.get("FOOTPRINT", ""),
            description=kv.get("DESCRIPTION", ""),
            symbol=kv.get("Symbol", ""),
            supplier_part=kv.get("Supplier Part", ""),
            attrs=kv,
        )
        parts.append(c)
        by_desig[desig] = c

    pins: List[Pin] = []
    nets: List[str] = []
    for lines in _blocks(text, "(", ")"):
        if not lines:
            continue
        net = lines[0].strip()
        if not net:
            continue
        nets.append(net)
        for line in lines[1:]:
            toks = line.split()
            if not toks:
                continue
            left = toks[0]
            if "-" not in left:
                continue
            desig, num = left.rsplit("-", 1)
            semantic = None
            if len(toks) > 1:
                seg = toks[1]
                ptype = by_desig[desig].parttype if desig in by_desig else ""
                if ptype and seg.startswith(ptype + "-"):
                    semantic = seg[len(ptype) + 1:]
                elif "-" in seg:
                    semantic = seg.rsplit("-", 1)[1]
                else:
                    semantic = seg
            pins.append(Pin(designator=desig, number=num,
                            semantic_name=semantic, net=net))

    return Project(parts=parts, pins=pins,
                   nets=sorted(set(nets)))


def signal_pins(project: Project) -> List[Pin]:
    """去掉电源/地，留下真正要配 GPIO 的引脚。"""
    return [p for p in project.pins
            if p.net and not _POWER_NETS.match(p.net)]


def pin_net_map(project: Project) -> Dict[str, str]:
    """`U1-5` → `BAT_P`，方便核对。"""
    return {f"{p.designator}-{p.number}": (p.net or "") for p in project.pins}
