"""MCU 引脚功能表 + **型号识别**。

为什么必须硬编码：**引脚 → 复用功能的对应关系来自芯片数据手册**，
网表里只有「PA9 接了什么网络」，推不出「PA9 能当 USART1_TX」。
所以这张表是知识，不是解析结果。

## 型号识别（2026-12-10 补）

真实案例教训：那块四层徽章板上 U1 的引脚名是 PA13/SWDIO、PA0/WKUP/ADC0，
看起来和 STM32F103 一模一样，工具就按 STM32 生成了 HAL 代码。
但网表里 PARTTYPE 写的是 **CH32V203C8T6**——一块 RISC-V 的国产替代芯片。

**引脚名相同 ≠ 同一个芯片。** 生成 STM32 HAL 代码给它，能编过、烧不进、也跑不对。
所以现在先认型号：

| 情况 | 行为 |
|---|---|
| STM32F103C8/CB 系列（同 die 同 LQFP48） | 生成 |
| 其它 STM32F1 型号 | 拒绝，提示需补引脚表（不猜） |
| CH32V203 / GD32F103 / APM32 / AT32 | 拒绝，说明引脚可能兼容但固件库不同 |
| 认不出 | 报告里明确标注"未识别"，不假装知道 |

## 封装校验

LQFP48 引出 PA0-15、PB0-15、PC13-15，外加 PD0/PD1（OSC_IN/OSC_OUT 晶振脚）。网表里若出现 PC0，
说明封装不是 LQFP48（或解析错了）——要报出来，而不是硬生成一个不存在的脚。

数据来源：STM32F103x8/xB 数据手册 Table 5。
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

PortPin = Tuple[str, int]          # ('A', 9)

# ── STM32F103C8T6 ───────────────────────────────────────────────────────
# 值是该引脚可选的外设功能；顺序不表示优先级。
_STM32F103C8: Dict[PortPin, List[str]] = {
    ("A", 0):  ["TIM2_CH1", "ADC1_IN0"],
    ("A", 1):  ["TIM2_CH2", "ADC1_IN1"],
    ("A", 2):  ["TIM2_CH3", "USART2_TX", "ADC1_IN2"],
    ("A", 3):  ["TIM2_CH4", "USART2_RX", "ADC1_IN3"],
    ("A", 4):  ["ADC1_IN4"],
    ("A", 5):  ["ADC1_IN5"],
    ("A", 6):  ["TIM3_CH1", "ADC1_IN6"],
    ("A", 7):  ["TIM3_CH2", "ADC1_IN7"],
    ("A", 8):  ["TIM1_CH1"],
    ("A", 9):  ["USART1_TX", "TIM1_CH2"],
    ("A", 10): ["USART1_RX", "TIM1_CH3"],
    ("A", 11): ["TIM1_CH4"],
    ("A", 15): ["TIM2_CH1"],           # JTDI 复用
    ("B", 0):  ["TIM3_CH3", "ADC1_IN8"],
    ("B", 1):  ["TIM3_CH4", "ADC1_IN9"],
    ("B", 6):  ["TIM4_CH1", "I2C1_SCL"],
    ("B", 7):  ["TIM4_CH2", "I2C1_SDA"],
    ("B", 8):  ["TIM4_CH3"],
    ("B", 9):  ["TIM4_CH4"],
    ("B", 10): ["USART3_TX", "I2C2_SCL"],
    ("B", 11): ["USART3_RX", "I2C2_SDA"],
}

from .f401cc import PIN_FUNCS as _F401CC_PIN_FUNCS, PACKAGE_PORTS as _F401CC_PACKAGE  # 自动生成（CubeMX db）

PINOUTS: Dict[str, Dict[PortPin, List[str]]] = {
    "STM32F103C8": _STM32F103C8,
    "STM32F401CC": _F401CC_PIN_FUNCS,
}

# ── 封装：LQFP48 实际引出的端口引脚 ────────────────────────────────────
PACKAGE_PORTS: Dict[str, Dict[str, set]] = {
    "STM32F103C8": {
        "A": set(range(16)),                       # PA0-PA15
        "B": set(range(16)),                       # PB0-PB15
        "C": {13, 14, 15},                         # 只有 PC13-PC15
        # PD0/PD1 = OSC_IN/OSC_OUT（晶振脚，脚名就叫 PD0-OSC_IN / PD1-OSC_OUT）。
        # 2026-12-25 盲测真板误报「LQFP48 没有 D 端口」→ 补上；不配成 GPIO（roles 判 OSC）。
        "D": {0, 1},
    },
    "STM32F401CC": _F401CC_PACKAGE,             # UFQFPN48：PA0-15 / PB0-10,12-15 / PC13-15 / PH0-1
}

# ── 型号别名：同 die、同封装、同引脚表 ─────────────────────────────────
_ALIASES: Dict[str, str] = {}


def _alias(model: str, *names: str) -> None:
    for n in names:
        _ALIASES[n] = model


_alias("STM32F103C8",
       "stm32f103c8", "stm32f103c8t6", "stm32f103c8tx", "stm32f103c8t6tr",
       # C6/CB 与 C8 同为 LQFP48 低密度器件，引脚表一致，只是 Flash 大小不同
       "stm32f103c6", "stm32f103c6t6", "stm32f103cb", "stm32f103cbt6", "stm32f103cbtx")

# F401C(B-C)Ux 同一颗 die（UFQFPN48）：CB=128K / CC=256K，引脚表一致
_alias("STM32F401CC",
       "stm32f401cc", "stm32f401ccu6", "stm32f401ccu6tr",
       "stm32f401cb", "stm32f401cbu6")

# ── 容量：同 die 不同型号，Flash/RAM 不一样 ────────────────────────────
# 别名会把 C6/CB 都归一到 C8 的引脚表，但**不能连容量一起归一**：
# 给 C6 生成 64K 的链接脚本，会编译通过、烧进去跑不起来。
MEMORY_KB: Dict[str, Tuple[int, int]] = {
    "STM32F103C6": (32, 10),
    "STM32F103C8": (64, 20),
    "STM32F103CB": (128, 20),
    # 其他家族：容量按型号后缀，别跟 F1 混
    "STM32F401CB": (128, 64),     # 同 die，Flash 128K
    "STM32F401CC": (256, 64),     # Black Pill，xC 版
    "STM32F401RE": (512, 96),     # Nucleo-64，xE 版
    "STM32G030F6": (32, 8),       # 20 脚小封装
    "STM32G030C8": (64, 8),
}


def memory_kb(part_name: str, fallback: str = "") -> Tuple[int, int]:
    """按用户写的原始型号取 (Flash KB, RAM KB)。

    先按原始型号精确匹配（stm32f103c6t6 → C6），匹配不到再用归一型号兜底；
    都匹配不到按 C8 处理——这是唯一可接受的默认值，因为引脚表本来就按 C8 建的。
    """
    for cand in (part_name, fallback):
        if not cand:
            continue
        k = cand.strip().lower().replace("-", "").replace("_", "").replace(" ", "")
        for part, sizes in MEMORY_KB.items():
            if k.startswith(part.lower()):
                return sizes
    return MEMORY_KB["STM32F103C8"]


SUPPORTED = sorted(PINOUTS)

# ── 认得出但**不支持生成**的型号：必须给出具体原因，不能沉默 ──────────────
_UNSUPPORTED_PATTERNS: List[Tuple["re.Pattern[str]", str]] = [
    (re.compile(r"^STM32F10[3-9]R", re.I),
     "LQFP64 封装（PA-PD），本工具目前只收录 LQFP48 的引脚表；补表才能生成，不猜"),
    (re.compile(r"^STM32F10[3-9]V", re.I),
     "LQFP100 封装（PA-PE），引脚表未收录"),
    (re.compile(r"^STM32F4", re.I),
     "F4 目前只收录 STM32F401CC（Black Pill / UFQFPN48）的引脚表（由 CubeMX db 生成）；"
     "F401RE / F407 / F411 等需补表——不猜"),
    (re.compile(r"^STM32F[2-9]", re.I),
     "STM32F2 以上系列（非 F4）的 GPIO 初始化结构体与 F1 不同（多 Alternate 字段），需单独后端"),
    (re.compile(r"^CH32V", re.I),
     "CH32V203 是 RISC-V 内核，引脚名与 STM32F103 相同但指令集与固件库完全不同；"
     "生成 STM32 HAL 代码能编过，却烧不进、跑不对"),
    (re.compile(r"^GD32F103", re.I),
     "GD32F103 引脚兼容 STM32F103，但用的是 GD32 固件库，HAL 头文件和时钟树不同"),
    (re.compile(r"^APM32", re.I),
     "APM32 引脚兼容 STM32F103，但使用极海自己的 SDK"),
    (re.compile(r"^AT32", re.I),
     "AT32 引脚兼容 STM32F103，但使用雅特力自己的 SDK"),
]


def resolve(mcu_name: str) -> Optional[str]:
    """把用户写的型号归一化；不支持的返回 None（调用方必须据此报警，不许静默当通用 MCU）。"""
    if not mcu_name:
        return None
    key = mcu_name.strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    if key in _ALIASES:
        return _ALIASES[key]
    for name in PINOUTS:
        if name.lower() == key:
            return name
    return None


def explain_unsupported(model: str) -> Optional[str]:
    """认得出但不支持 → 返回原因；认不出 → None。"""
    m = (model or "").strip()
    for pat, why in _UNSUPPORTED_PATTERNS:
        if pat.match(m):
            return why
    return None


def functions_of(mcu_name: str, port: str, number: int) -> List[str]:
    """返回该引脚可用的外设功能列表；查不到返回空列表。"""
    key = resolve(mcu_name)
    if key is None:
        return []
    return PINOUTS[key].get((port.upper(), number), [])


def validate_package(mcu_name: str, pins) -> List[str]:
    """检查引脚是否真的存在于该封装。返回问题描述列表（空 = 没问题）。

    例：网表里出现 PC0 → LQFP48 没有这个脚，说明封装选错或解析错了。
    """
    key = resolve(mcu_name)
    if key is None:
        return [f"不支持的型号 {mcu_name!r}"]
    pkg = PACKAGE_PORTS.get(key)
    if not pkg:
        return []
    from ..pinmap import parse_port_pin
    problems: List[str] = []
    for p in pins:
        pp = parse_port_pin(getattr(p, "semantic_name", None))
        if not pp:
            continue
        port, num = pp
        allowed = pkg.get(port)
        if allowed is None:
            problems.append(f"P{port}{num}：{key} 的封装里没有 {port} 端口")
        elif num not in allowed:
            problems.append(f"P{port}{num}：{key}（LQFP48）未引出该引脚")
    return problems


def detect_target(project) -> Tuple[Optional[str], str, bool]:
    """从器件型号识别目标 MCU。

    返回 (可生成的型号 / None, 说明, 是否硬性阻断)。

    "硬性阻断"只在这一种情况为真：**网表里明确写了型号，但不支持生成**。
    如果网表根本没有型号信息（CLI 读出的 pins.json 就是这种），不算阻断——
    此时按默认型号生成，但说明里标"未识别"，让人知道这是假设不是识别。说明在任何情况下都要展示给用户：
    认出来了要说，认不出更要说。
    """
    types: List[str] = []
    for c in getattr(project, "parts", []):
        t = (getattr(c, "parttype", "") or "").strip()
        if t and re.search(r"STM32|CH32|GD32|APM32|AT32", t, re.I):
            types.append(t)

    if not types:
        return None, "网表里没有器件型号（PARTTYPE 为空），无法确认目标芯片", False

    for t in types:
        ok = resolve(t)
        if ok:
            return ok, f"按器件型号识别为 {t} → {ok}", False
        why = explain_unsupported(t)
        if why:
            return None, f"器件型号为 {t}：{why}", True
    return None, f"型号 {types[0]} 未收录", True
