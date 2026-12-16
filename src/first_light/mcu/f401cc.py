"""STM32F401CC（Black Pill / UFQFPN48）引脚功能表 —— **自动生成，别手改**。

数据源：STM32F401C(B-C)Ux.xml (STM32CubeMX 6.18.1, UFQFPN48)  生成脚本：scripts/gen_pinmap_from_cubemx.py
过滤口径同 F103 表：USARTx_TX/RX、I2Cx_SCL/SDA、TIMx_CHy、ADC1_INx（SPI/USB/SYS 未收录）。
"""
from __future__ import annotations

MODEL = 'STM32F401CC'

PIN_FUNCS = {
    ("A", 0): ['ADC1_IN0', 'TIM2_CH1', 'TIM5_CH1'],
    ("A", 1): ['ADC1_IN1', 'TIM2_CH2', 'TIM5_CH2'],
    ("A", 2): ['ADC1_IN2', 'TIM2_CH3', 'TIM5_CH3', 'TIM9_CH1', 'USART2_TX'],
    ("A", 3): ['ADC1_IN3', 'TIM2_CH4', 'TIM5_CH4', 'TIM9_CH2', 'USART2_RX'],
    ("A", 4): ['ADC1_IN4'],
    ("A", 5): ['ADC1_IN5', 'TIM2_CH1'],
    ("A", 6): ['ADC1_IN6', 'TIM3_CH1'],
    ("A", 7): ['ADC1_IN7', 'TIM3_CH2'],
    ("A", 8): ['I2C3_SCL', 'TIM1_CH1'],
    ("A", 9): ['TIM1_CH2', 'USART1_TX'],
    ("A", 10): ['TIM1_CH3', 'USART1_RX'],
    ("A", 11): ['TIM1_CH4', 'USART6_TX'],
    ("A", 12): ['USART6_RX'],
    ("A", 13): [],
    ("A", 14): [],
    ("A", 15): ['TIM2_CH1'],
    ("B", 0): ['ADC1_IN8', 'TIM3_CH3'],
    ("B", 1): ['ADC1_IN9', 'TIM3_CH4'],
    ("B", 2): [],
    ("B", 3): ['I2C2_SDA', 'TIM2_CH2'],
    ("B", 4): ['I2C3_SDA', 'TIM3_CH1'],
    ("B", 5): ['TIM3_CH2'],
    ("B", 6): ['I2C1_SCL', 'TIM4_CH1', 'USART1_TX'],
    ("B", 7): ['I2C1_SDA', 'TIM4_CH2', 'USART1_RX'],
    ("B", 8): ['I2C1_SCL', 'TIM10_CH1', 'TIM4_CH3'],
    ("B", 9): ['I2C1_SDA', 'TIM11_CH1', 'TIM4_CH4'],
    ("B", 10): ['I2C2_SCL', 'TIM2_CH3'],
    ("B", 12): [],
    ("B", 13): [],
    ("B", 14): [],
    ("B", 15): [],
    ("C", 13): [],
    ("C", 14): [],
    ("C", 15): [],
    ("H", 0): [],
    ("H", 1): [],
}

PACKAGE_PORTS = {
    "A": {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15},
    "B": {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15},
    "C": {13, 14, 15},
    "H": {0, 1},
}
