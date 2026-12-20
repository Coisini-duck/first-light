"""STM32F401CC 复用功能号（AF）表 —— **自动生成，别手改**。

数据源：STM32duino Arduino_Core_STM32 的 PeripheralPins.c
  variants/STM32F4xx/F401CC(F-U-Y)_F401C(B-D-E)(U-Y)/PeripheralPins.c
  （其文件头注明：Automatically generated from STM32F401C(B-C)Ux.xml … CubeMX DB release 6.0.180）
  生成脚本：scripts/gen_af_f401_from_stm32duino.py
口径与 mcu/f401cc.py 的 PIN_FUNCS 对齐：只有 USART/I2C/TIM；ADC 是模拟模式不需要 AF 号。

用法：AF[(port, num)][func] → AF 号（GPIO_AFn_xxx 里的 n）
"""
from __future__ import annotations

AF = {
    ("A", 0): {"TIM2_CH1": 1, "TIM5_CH1": 2},
    ("A", 1): {"TIM2_CH2": 1, "TIM5_CH2": 2},
    ("A", 2): {"TIM2_CH3": 1, "TIM5_CH3": 2, "TIM9_CH1": 3, "USART2_TX": 7},
    ("A", 3): {"TIM2_CH4": 1, "TIM5_CH4": 2, "TIM9_CH2": 3, "USART2_RX": 7},
    ("A", 5): {"TIM2_CH1": 1},
    ("A", 6): {"TIM3_CH1": 2},
    ("A", 7): {"TIM3_CH2": 2},
    ("A", 8): {"I2C3_SCL": 4, "TIM1_CH1": 1},
    ("A", 9): {"TIM1_CH2": 1, "USART1_TX": 7},
    ("A", 10): {"TIM1_CH3": 1, "USART1_RX": 7},
    ("A", 11): {"TIM1_CH4": 1, "USART6_TX": 8},
    ("A", 12): {"USART6_RX": 8},
    ("A", 15): {"TIM2_CH1": 1},
    ("B", 0): {"TIM3_CH3": 2},
    ("B", 1): {"TIM3_CH4": 2},
    ("B", 3): {"I2C2_SDA": 9, "TIM2_CH2": 1},
    ("B", 4): {"I2C3_SDA": 9, "TIM3_CH1": 2},
    ("B", 5): {"TIM3_CH2": 2},
    ("B", 6): {"I2C1_SCL": 4, "TIM4_CH1": 2, "USART1_TX": 7},
    ("B", 7): {"I2C1_SDA": 4, "TIM4_CH2": 2, "USART1_RX": 7},
    ("B", 8): {"I2C1_SCL": 4, "TIM10_CH1": 3, "TIM4_CH3": 2},
    ("B", 9): {"I2C1_SDA": 4, "TIM11_CH1": 3, "TIM4_CH4": 2},
    ("B", 10): {"I2C2_SCL": 4, "TIM2_CH3": 1},
}
