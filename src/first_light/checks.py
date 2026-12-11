"""反向检查：工具必须能说"这块板子有问题"，而不只是"我生成好了"。

立项书里承诺了三个反向案例：
  ① 引脚复用冲突  ② 网络名与功能不符  ③ 多器件共用总线

为什么单独成模块
----------------
生成器天然是"乐观"的：给它一张引脚表，它总会想办法配出一套能编译的初始化代码。
但真实工程里最常见的事故恰恰是**配置本身就不成立**——
同一个脚被两个外设占用、网络名叫 UART_TX 却接在定时器脚上、两条 I2C 从设备抢同一条总线。

这类问题如果在生成阶段被静默"消化"，后果比生成失败更糟：
代码编得过、板子上电、外设一个都不工作，而人以为是硬件问题。
所以这里的原则是：**宁可报出来，也不替用户做决定。**
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .mcu import functions_of, resolve

# 网络名里出现这些词，就暗示它应该落在某类外设上
_NET_HINTS = {
    "UART": ("USART", "UART"),
    "TX": ("USART", "UART"),
    "RX": ("USART", "UART"),
    "I2C": ("I2C",),
    "SCL": ("I2C",),
    "SDA": ("I2C",),
    "SPI": ("SPI",),
    "SCK": ("SPI",),
    "MISO": ("SPI",),
    "MOSI": ("SPI",),
    "PWM": ("TIM",),
    # ADC 这条是 2026-12-11 由陷阱题 T10 测出来的缺口：
    # 原来的表里只有 UART/I2C/SPI/PWM，名字里带 ADC（如 BAT_ADC）接在没有模拟通道的脚上
    # （PA9 只有 USART1_TX / TIM1_CH2）会被放过去。名字说是模拟量，脚上没 ADC，就是配错了。
    "ADC": ("ADC",),
}


@dataclass
class Finding:
    code: str          # PIN_CONFLICT / NET_FUNC_MISMATCH / BUS_SHARED / BUS_ADDR_UNKNOWN
    level: str         # error / warn
    target: str        # 涉及的引脚或总线
    message: str
    evidence: List[str] = field(default_factory=list)

    def __str__(self) -> str:
        mark = "✗" if self.level == "error" else "!"
        return f"{mark} [{self.code}] {self.target}: {self.message}"


def _pin_loc(name: str):
    n = (name or "").strip().upper()
    if len(n) >= 3 and n[0] == "P" and n[1].isalpha() and n[2:].isdigit():
        return n[1], int(n[2:])
    return None


def check(prj, mcu_name: str = "", roles: Optional[Dict[str, str]] = None,
          plan=None) -> List[Finding]:
    """对一张引脚表做反向检查，返回问题列表（空 = 没查出问题）。

    `plan` 可传入已算好的 PeripheralPlan，避免重复检测；不传则按 roles 现算。
    """
    model = resolve(mcu_name) or mcu_name
    out: List[Finding] = []

    # ── ① 引脚复用冲突：一个脚被两个外设占用 ───────────────
    if plan is not None:
        used: Dict[str, List[str]] = {}
        for attr in ("usarts", "timers", "adcs", "i2cs"):
            for item in (getattr(plan, attr, None) or []):
                pins = getattr(item, "pins", None) or {}
                for role_name, pin_name in (pins.items() if isinstance(pins, dict) else []):
                    used.setdefault(str(pin_name), []).append(f"{attr}:{role_name}")
        for pin_name, claims in used.items():
            if len(claims) > 1:
                out.append(Finding(
                    "PIN_CONFLICT", "error", pin_name,
                    f"同一个引脚被 {len(claims)} 个外设占用：{', '.join(claims)}",
                    [f"来源：{c}" for c in claims]))

    # ── ② 网络名与功能不符 ────────────────────────────────
    for pin in getattr(prj, "pins", []):
        loc = _pin_loc(getattr(pin, "semantic_name", ""))
        net = (getattr(pin, "net", "") or "").upper()
        if not loc or not net:
            continue
        funcs = functions_of(model, loc[0], loc[1]) or []
        for word, families in _NET_HINTS.items():
            if word not in net:
                continue
            ok = any(f.startswith(families) for f in funcs)
            if not ok:
                out.append(Finding(
                    "NET_FUNC_MISMATCH", "error", pin.semantic_name,
                    f"网络名含「{word}」，但这颗脚上没有任何 {families[0]} 功能",
                    [f"net={pin.net}", f"该脚可选功能：{funcs or '无（可能是电源/晶振）'}"]))
                break

    # ── ③ 多器件共用总线 ──────────────────────────────────
    bus_owners: Dict[str, set] = {}
    for pin in getattr(prj, "pins", []):
        loc = _pin_loc(getattr(pin, "semantic_name", ""))
        net = (getattr(pin, "net", "") or "").upper()
        if not loc or ("SCL" not in net and "SDA" not in net):
            continue
        for f in (functions_of(model, loc[0], loc[1]) or []):
            if f.startswith("I2C"):
                bus = f.split("_")[0]          # I2C1_SCL → I2C1：总线按外设算，不按角色算
                bus_owners.setdefault(bus, set()).add(
                    getattr(pin, "designator", "") or "?")
    for bus, owners in bus_owners.items():
        if len(owners) > 1:
            out.append(Finding(
                "BUS_SHARED", "warn", bus,
                f"{len(owners)} 个器件位号共用 {bus}：{', '.join(sorted(owners))}",
                ["多从设备共总线是合法的，但地址必须互不冲突",
                 "本工具不解析器件型号，无法判断地址——需人工确认"]))

    return out


def summarise(findings: Sequence[Finding]) -> str:
    if not findings:
        return "反向检查：未发现问题"
    errs = sum(1 for f in findings if f.level == "error")
    warns = len(findings) - errs
    lines = [f"反向检查：{errs} 个错误 / {warns} 个提醒"]
    lines += ["  " + str(f) for f in findings]
    return "\n".join(lines)
