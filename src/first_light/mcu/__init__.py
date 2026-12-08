"""MCU 引脚功能表。

为什么必须硬编码：**引脚 → 复用功能的对应关系来自芯片数据手册**，
网表里只有「PA9 接了什么网络」，推不出「PA9 能当 USART1_TX」。
所以这张表是知识，不是解析结果。

覆盖范围与诚实边界：
- 只做 **STM32F103C8T6（LQFP48）** 的最小系统常用引脚。
- 表里没有的引脚一律按 **未识别** 处理（返回值里列出），**不猜**。
- 扩展方式：按同样格式新增一个 `PINOUTS["STM32F411xE"]`，不动生成器。

数据来源：STM32F103x8/xB 数据手册 Table 5（Pin definitions）。
只收录「能引出一级复用功能」的引脚，SWD/OSC/电源不做外设映射。
"""
from __future__ import annotations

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

PINOUTS: Dict[str, Dict[PortPin, List[str]]] = {
    "STM32F103C8": _STM32F103C8,
}

# CubeMX / 论文里同一个芯片有多种写法，统一到一个键
_ALIASES = {
    "stm32f103c8": "STM32F103C8",
    "stm32f103c8t6": "STM32F103C8",
    "stm32f103c8tx": "STM32F103C8",
    "stm32f103c8t6tr": "STM32F103C8",
}

SUPPORTED = sorted(PINOUTS)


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


def functions_of(mcu_name: str, port: str, number: int) -> List[str]:
    """返回该引脚可用的外设功能列表；查不到返回空列表。"""
    key = resolve(mcu_name)
    if key is None:
        return []
    return PINOUTS[key].get((port.upper(), number), [])
