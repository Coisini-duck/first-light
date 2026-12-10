"""CubeMX `.ioc` 解析：把 STM32CubeMX 工程当成另一种输入。

为什么值得支持
--------------
现在唯一的输入是嘉立创 EDA 的网表和引脚表。但真实工程里有一大批人用 CubeMX：
`.ioc` 里已经写清了「哪个脚被配成什么外设」，只是没连外设的具体参数。

支持它等于把输入面从「嘉立创生态」扩到「STM32 生态」——
同一个生成器，换一种源文件也能出代码。评委问「能不能复用于其他工程」时，
这是比喊口号更硬的答案。

`.ioc` 是 INI 风格，关键行形如::

    Mcu.Name=STM32F103C8Tx
    Mcu.Pin23=PA9
    PA9.Signal=USART1_TX
    PA9.Mode=Asynchronous

本模块只取「引脚 → 信号」，够生成器用了；时钟树等参数不在此解析。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional

from .esch2 import Pin, Project
from .netlist import Component

# PA9 / PA0-WKUP / PC13-TAMPER-RTC / PH0-OSC_IN
_PIN_KEY = re.compile(r"^(P[A-K]\d{1,2})(?:-[A-Za-z0-9_]+)*$")


@dataclass
class IocInfo:
    mcu: str
    pins: Dict[str, str]        # 引脚名 -> 信号名（如 USART1_TX）
    raw_signals: List[str]


def parse(path: str) -> IocInfo:
    """读 .ioc，返回 MCU 型号与「引脚→信号」。"""
    values: Dict[str, str] = {}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or line.startswith(";"):
                continue
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip()

    mcu = values.get("Mcu.Name", "") or values.get("Mcu.UserName", "")

    pins: Dict[str, str] = {}
    for k, v in values.items():
        if not k.endswith(".Signal") or not v:
            continue
        pin_key = k[: -len(".Signal")]
        m = _PIN_KEY.match(pin_key)
        if not m:
            continue
        pins[m.group(1)] = v

    return IocInfo(mcu=mcu, pins=pins, raw_signals=sorted(set(pins.values())))


def to_project(info: IocInfo, designator: str = "U1") -> Project:
    """把 .ioc 变成生成器认识的 Project。

    这里有个刻意的取舍：**网络名直接用 CubeMX 的信号名**（如 `USART1_TX`）。
    它本来就是这个引脚的功能，比人工起的网络名更可靠——生成器的角色判定
    正好认得这些词。
    """
    pins: List[Pin] = []
    for i, (pin_name, signal) in enumerate(sorted(info.pins.items()), start=1):
        pins.append(Pin(designator=designator, number=str(i),
                        semantic_name=pin_name, net=signal))

    part = Component(designator=designator, parttype=info.mcu or "")
    return Project(parts=[part], pins=pins, nets=[])


def load_ioc(path: str) -> Project:
    return to_project(parse(path))
