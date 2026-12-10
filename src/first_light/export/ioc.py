"""反向：把网表 / 引脚表导出成 STM32CubeMX 的 `.ioc`。

为什么这个方向值得做
--------------------
正向（`.ioc` → 固件）让 CubeMX 用户能直接用这个工具；
反向（网表 → `.ioc`）让**嘉立创 EDA 画的板子能在 CubeMX 里接着配**。

两头都通以后，这个工具就不再是"某个生态的插件"，而是一个**转换层**：
画在哪个 EDA 里都行，配在 CubeMX 里也行，最后都能生成能跑的固件。

口径上的取舍
------------
CubeMX 的 `xxx.Signal=` 写的是**引脚功能名**（`USART1_TX`、`I2C1_SCL`），
不是网络名。所以导出时按三级判定，和正向的角色判定用同一套优先级：

1. 网络名本身就是一个合法功能名（`USART1_TX`）→ 直接用；
2. 网络名能反推出功能（`UART1_TX` / `TX`）→ 归一后再用；
3. 认不出 → `GPIO_Input`（保守：宁可少配，不要配错成输出顶电平）。

**认不出的一律不猜成外设**——把 TX 猜成 RX 会生成一个收不到数据的固件，
比留成 GPIO 难查得多。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ..mcu import functions_of, resolve

_HEADER = """#MicroXplorer Configuration settings - do not modify
# 由 first-light 导出（{source}）
Mcu.Name={mcu}
Mcu.UserName={mcu}
Mcu.Package={package}
"""


def _pin_name(pin) -> Optional[Tuple[str, int]]:
    m = re.match(r"^P([A-K])(\d{1,2})$", (pin.semantic_name or "").strip().upper())
    if not m:
        return None
    return (m.group(1), int(m.group(2)))


# 语义网络名 → 该脚上的哪一类功能。顺序有效：PWM 要在 OUT 之前判，
# 否则 PWM_OUT 会被 "OUT" 抢先当成普通输出。
_HINTS = [
    (("PWM", "TIM"), lambda f: f.startswith("TIM")),
    (("ADC",), lambda f: f.startswith("ADC")),
    (("SCL", "SDA", "I2C"), lambda f: f.startswith("I2C")),
    (("MISO", "MOSI", "SCK", "SPI"), lambda f: f.startswith("SPI")),
    (("TX",), lambda f: f.startswith(("USART", "UART")) and f.endswith("_TX")),
    (("RX",), lambda f: f.startswith(("USART", "UART")) and f.endswith("_RX")),
]


def _pick_signal(pin, model: str) -> str:
    """网络名 → CubeMX 功能名（三级判定）。"""
    net = (getattr(pin, "net", "") or "").strip().upper()
    if not net:
        return "GPIO_Input"

    loc = _pin_name(pin)
    funcs = functions_of(model, loc[0], loc[1]) if (loc and model) else []

    if net in funcs:                       # ① 网络名本身就是合法功能名
        return net

    for f in funcs:                        # ② 能反推（TX / SCL / CH1 这种简写）
        tail = f.split("_", 1)[-1]
        if net == tail or net.endswith("_" + tail) or net == f.split("_")[0]:
            return f

    # ②b 语义网络名反推：PWM_OUT → TIMx_CHy、ADC_IN → ADCn_INx
    for keys, pred in _HINTS:
        if any(k in net for k in keys):
            for f in funcs:
                if pred(f):
                    return f

    # ③ 认不出：按名字性质给个最保守的 IO 方向，绝不猜成外设
    if any(k in net for k in ("LED", "OUT", "RELAY", "EN", "CS")):
        return "GPIO_Output"
    return "GPIO_Input"


def to_ioc(prj, model: str, source: str = "") -> str:
    model = resolve(model) or model or "STM32F103C8"
    lines: List[str] = [_HEADER.format(source=source or "first-light", mcu=model,
                                       package="LQFP48")]

    entries: List[Tuple[str, str]] = []
    for pin in prj.pins:
        loc = _pin_name(pin)
        if not loc:
            continue
        entries.append((f"P{loc[0]}{loc[1]}", _pick_signal(pin, model)))

    for i, (name, _sig) in enumerate(entries):
        lines.append(f"Mcu.Pin{i}={name}")
    for name, sig in entries:
        lines.append(f"{name}.Signal={sig}")

    return "\n".join(lines) + "\n"


def write_ioc(prj, model: str, path: str, source: str = "") -> str:
    text = to_ioc(prj, model, source=source)
    Path(path).write_text(text, encoding="utf-8", newline="\n")
    return text


def stats(prj, model: str) -> Dict[str, int]:
    """导出统计：多少脚配成外设、多少落成 GPIO。"""
    from collections import Counter
    c: Counter = Counter()
    for pin in prj.pins:
        if not _pin_name(pin):
            continue
        sig = _pick_signal(pin, model)
        c["peripheral" if not sig.startswith("GPIO_") else "gpio"] += 1
    return dict(c)
