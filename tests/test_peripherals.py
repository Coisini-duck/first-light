"""外设初始化生成器测试（2026-12-08 新增）。

钉住四件事：
1. 引脚→外设的映射来自 MCU 功能表，不是猜的；表里没有的进 unknown。
2. `roles` 显式指定时严格照办，不支持就报错，不偷偷换一个。
3. TIM 的 PSC/ARR/CCR 是**实算**的，且与听诊器工程里手写的值一致。
4. 不支持的 MCU 型号不产出任何代码。
"""
from __future__ import annotations

import pytest

from first_light import codegen
from first_light.codegen import peripherals as P
from first_light.mcu import functions_of, resolve
from first_light.parser.esch2 import Pin


def _pin(name: str, net: str = "", number: str = "1") -> Pin:
    return Pin("U1", number, semantic_name=name, net=net)


def _sounder_pins():
    """听诊器工程的真实引脚用途：PA0 PWM → PA1 ADC，PA9/PA10 串口，PC13 LED。"""
    return [
        _pin("PC13", "LED_PC13", "10"),
        _pin("PA0", "PWM_OUT", "11"),
        _pin("PA1", "ADC_IN", "12"),
        _pin("PA9", "UART1_TX", "30"),
        _pin("PA10", "UART1_RX", "31"),
        _pin("VSS", "GND", "8"),
    ]


ROLES = {"PA0": "TIM2_CH1", "PA1": "ADC1_IN1", "PA9": "USART1_TX", "PA10": "USART1_RX"}


# ── MCU 功能表 ───────────────────────────────────────────────────────────

def test_mcu_alias_resolves():
    assert resolve("STM32F103C8Tx") == "STM32F103C8"
    assert resolve("stm32f103c8t6") == "STM32F103C8"
    assert resolve("ESP32") is None


def test_function_table_matches_datasheet_facts():
    assert "USART1_TX" in functions_of("STM32F103C8", "A", 9)
    assert "USART1_RX" in functions_of("STM32F103C8", "A", 10)
    assert "TIM2_CH1" in functions_of("STM32F103C8", "A", 0)
    assert "ADC1_IN1" in functions_of("STM32F103C8", "A", 1)
    # PC13 在 F103 上只有 GPIO，不该出现在任何外设表里
    assert functions_of("STM32F103C8", "C", 13) == []


# ── 检测 ────────────────────────────────────────────────────────────────

def test_roles_are_strict():
    """指定了引脚不支持的功能 → 进 unknown 并写明原因，绝不换一个凑数。"""
    plan = codegen.detect([_pin("PC13")], roles={"PC13": "USART1_TX"})
    assert plan.unknown
    assert any("只支持" in n or "GPIO" in n for n in plan.notes)


def test_heuristic_reports_ambiguity():
    """不指定 roles 时按启发式分工，但必须提示该引脚还有别的用途。"""
    plan = codegen.detect([_pin("PA0")])
    assert "TIM2" in plan.timers
    assert any("roles" in n for n in plan.notes)


def test_sounder_pins_produce_all_three_peripherals():
    plan = codegen.detect(_sounder_pins(), roles=ROLES)
    assert "USART1" in plan.usarts
    u = plan.usarts["USART1"]
    assert u.tx is not None and u.tx.semantic_name == "PA9"
    assert u.rx is not None and u.rx.semantic_name == "PA10"
    assert [c.channel for c in plan.timers["TIM2"]] == [1]
    assert plan.adc is not None and [p.semantic_name for p in plan.adc.pins] == ["PA1"]
    assert {p.semantic_name for p in plan.unknown} == {"PC13", "VSS"}


def test_summarize_line():
    plan = codegen.detect(_sounder_pins(), roles=ROLES)
    s = codegen.summarize(plan)
    assert "USART1(TX+RX)" in s
    assert "TIM2(CH1)" in s
    assert "ADC1(1 通道)" in s


# ── 生成：串口 ───────────────────────────────────────────────────────────

def test_usart_full_duplex():
    code = codegen.emit_peripherals(_sounder_pins(), roles=ROLES)
    assert "static void MX_USART1_UART_Init(void)" in code
    assert "huart1.Instance = USART1;" in code
    assert "huart1.Init.Mode = UART_MODE_TX_RX;" in code
    assert "huart1.Init.BaudRate = 115200;" in code


def test_usart_baud_is_parameterized():
    code = codegen.emit_peripherals(_sounder_pins(), roles=ROLES, baud=9600)
    assert "huart1.Init.BaudRate = 9600;" in code


def test_usart_half_duplex_is_flagged():
    """只接 TX 时给单向模式，并在代码里点名缺另一半。"""
    plan = codegen.detect([_pin("PA9")], roles={"PA9": "USART1_TX"})
    code = codegen.emit_usart(plan)
    assert "UART_MODE_TX;" in code
    assert "RX 缺失" in code


# ── 生成：定时器（实算，与手写固件对齐）──────────────────────────────────

def test_tim_params_match_handwritten_firmware_1khz_50():
    """听诊器工程手写的是 PSC=1 / ARR=35999 / CCR=18000，生成器必须算出同一组值。"""
    code = codegen.emit_peripherals(_sounder_pins(), roles=ROLES, freq=1000, duty=50)
    assert "htim2.Init.Prescaler = 1;" in code
    assert "htim2.Init.Period = 35999;" in code
    assert "sConfigOC.Pulse = 18000;" in code


def test_tim_params_3khz_80():
    code = codegen.emit_peripherals(_sounder_pins(), roles=ROLES, freq=3000, duty=80)
    assert "htim2.Init.Prescaler = 0;" in code
    assert "htim2.Init.Period = 23999;" in code
    assert "sConfigOC.Pulse = 19200;" in code


def test_tim_high_freq_uses_no_prescaler():
    """周期装得下时不该开分频，否则白白丢分辨率。"""
    code = codegen.emit_peripherals([_pin("PA0")], roles={"PA0": "TIM2_CH1"}, freq=10000)
    assert "htim2.Init.Prescaler = 0;" in code
    assert "htim2.Init.Period = 7199;" in code


# ── 生成：ADC ────────────────────────────────────────────────────────────

def test_adc_channel_and_rank():
    code = codegen.emit_peripherals(_sounder_pins(), roles=ROLES)
    assert "hadc1.Init.NbrOfConversion = 1;" in code
    assert "sConfig.Channel = ADC_CHANNEL_1;" in code
    assert "sConfig.Rank = ADC_REGULAR_RANK_1;" in code
    assert "sConfig.SamplingTime = ADC_SAMPLETIME_55CYCLES_5;" in code


def test_adc_multi_channel_ranking():
    pins = [_pin("PA1"), _pin("PA4")]
    code = codegen.emit_peripherals(pins, roles={"PA1": "ADC1_IN1", "PA4": "ADC1_IN4"})
    assert "ADC_REGULAR_RANK_1" in code and "ADC_REGULAR_RANK_2" in code
    assert "ADC_CHANNEL_4;" in code


# ── 边界 ────────────────────────────────────────────────────────────────

def test_unknown_mcu_emits_no_code():
    code = codegen.emit_peripherals(_sounder_pins(), mcu_name="ESP32-S3")
    assert "未支持该 MCU 型号" in code
    assert "static void" not in code
    assert "STM32F103C8" in code          # 列出已支持的型号


def test_gpio_only_pins_report_unknown():
    code = codegen.emit_peripherals([_pin("PC13")])
    assert "没有可识别的串口 / 定时器 / ADC 引脚" in code
    assert "PC13" in code


def test_empty_input_is_safe():
    code = codegen.emit_peripherals([])
    assert "没有可识别" in code


def test_no_tim_when_roles_pick_adc():
    """同一引脚两种用途时，roles 选 ADC 就不该再生成定时器。"""
    plan = codegen.detect([_pin("PA1")], roles={"PA1": "ADC1_IN1"})
    assert plan.timers == {}
    assert plan.adc is not None


def test_gpio_skips_pins_claimed_by_peripherals():
    """复用脚不能被 GPIO 生成器再配成普通 IO，否则顺序一错就把外设配置覆盖了。"""
    pins = _sounder_pins()
    plan = codegen.detect(pins, roles=ROLES)
    code = codegen.emit_gpio_init(pins, mcu_name="STM32F103C8Tx",
                                  exclude=codegen.claimed_pins(plan))

    assert "已由外设初始化接管" in code
    assert "GPIO_PIN_0;" not in code        # PA0 归 TIM2_CH1
    assert "GPIO_PIN_9;" not in code        # PA9 归 USART1_TX
    assert "GPIO_PIN_13;" in code           # PC13 仍是普通 IO


# ── I2C / 触发定时器 / ADC 增强（2026-12-08 晚）─────────────────────────

def test_i2c_detected_from_pin_functions():
    pins = [_pin("PB6"), _pin("PB7")]
    plan = codegen.detect(pins, roles={"PB6": "I2C1_SCL", "PB7": "I2C1_SDA"})
    assert "I2C1" in plan.i2cs
    b = plan.i2cs["I2C1"]
    assert b.scl is not None and b.scl.semantic_name == "PB6"
    assert b.sda is not None and b.sda.semantic_name == "PB7"


def test_i2c_emit_defaults():
    plan = codegen.detect([_pin("PB6"), _pin("PB7")],
                          roles={"PB6": "I2C1_SCL", "PB7": "I2C1_SDA"})
    code = codegen.emit_i2c(plan)
    assert "static void MX_I2C1_Init(void)" in code
    assert "hi2c1.Init.ClockSpeed = 100000;" in code
    assert "I2C_ADDRESSINGMODE_7BIT" in code
    assert "I2C_DUALADDRESS_DISABLE" in code


def test_i2c_speed_parameterized():
    plan = codegen.detect([_pin("PB6"), _pin("PB7")],
                          roles={"PB6": "I2C1_SCL", "PB7": "I2C1_SDA"})
    assert "ClockSpeed = 400000;" in codegen.emit_i2c(plan, speed=400_000)


def test_timer_trigger_50khz_matches_frequency():
    """50 kHz：72 MHz / 1440 = 50000，PSC 用 0 保持最高分辨率。"""
    code = codegen.emit_timer_trigger("TIM3", 50_000)
    assert "htim3.Init.Prescaler = 0;" in code
    assert "htim3.Init.Period = 1439;" in code
    assert "TIM_TRGO_UPDATE" in code
    assert "TIM_AUTORELOAD_PRELOAD_DISABLE" in code      # 与手写固件一致


def test_timer_trigger_opens_prescaler_when_period_too_big():
    """1 Hz 的周期远超 16 位 ARR，必须开分频。"""
    code = codegen.emit_timer_trigger("TIM4", 1)
    assert "Prescaler = 0;" not in code


def test_adc_external_trigger():
    plan = codegen.detect([_pin("PA1")], roles={"PA1": "ADC1_IN1"})
    code = codegen.emit_adc(plan, trigger="T3_TRGO")
    assert "ADC_EXTERNALTRIGCONV_T3_TRGO;" in code
    assert "ADC_SOFTWARE_START" not in code


def test_adc_software_start_by_default():
    plan = codegen.detect([_pin("PA1")], roles={"PA1": "ADC1_IN1"})
    assert "ADC_SOFTWARE_START;" in codegen.emit_adc(plan)


def test_adc_clock_and_calibration():
    plan = codegen.detect([_pin("PA1")], roles={"PA1": "ADC1_IN1"})
    code = codegen.emit_adc(plan)
    assert "RCC_ADCPCLK2_DIV6;" in code            # 12 MHz，不超 14 MHz 上限
    assert "HAL_ADCEx_Calibration_Start" in code   # F1 必须校准
    assert "ADC_SCAN_DISABLE;" in code             # 单通道不扫描


def test_adc_scan_enabled_for_multi_channel():
    plan = codegen.detect([_pin("PA1"), _pin("PA4")],
                          roles={"PA1": "ADC1_IN1", "PA4": "ADC1_IN4"})
    assert "ADC_SCAN_ENABLE;" in codegen.emit_adc(plan)


def test_emit_peripherals_orders_trigger_before_adc():
    """触发源必须在 ADC 之前初始化，否则 ADC 等一个永远不来的信号。"""
    pins = [_pin("PA1"), _pin("PA9"), _pin("PA10")]
    code = codegen.emit_peripherals(
        pins, roles={"PA1": "ADC1_IN1", "PA9": "USART1_TX", "PA10": "USART1_RX"},
        trigger_timers={"TIM3": 50_000}, adc_trigger="T3_TRGO")
    assert code.index("MX_TIM3_Init") < code.index("MX_ADC1_Init")


def test_summary_includes_i2c():
    plan = codegen.detect([_pin("PB6"), _pin("PB7")],
                          roles={"PB6": "I2C1_SCL", "PB7": "I2C1_SDA"})
    assert "I2C1(SCL+SDA)" in codegen.summarize(plan)


def test_claimed_pins_includes_i2c():
    plan = codegen.detect([_pin("PB6"), _pin("PB7")],
                          roles={"PB6": "I2C1_SCL", "PB7": "I2C1_SDA"})
    names = {p.semantic_name for p in codegen.claimed_pins(plan)}
    assert names == {"PB6", "PB7"}


def test_pwm_timer_opens_its_clock():
    """真机踩过的坑：少了 __HAL_RCC_TIMx_CLK_ENABLE()，寄存器写不进去，
    PWM 一点输出都没有，但编译、链接、烧录全部正常——只有上板采样才看得出来。"""
    code = codegen.emit_peripherals([_pin("PA0")], roles={"PA0": "TIM2_CH1"})
    assert "__HAL_RCC_TIM2_CLK_ENABLE();" in code


def test_trigger_timer_opens_its_clock():
    code = codegen.emit_timer_trigger("TIM3", 50_000)
    assert "__HAL_RCC_TIM3_CLK_ENABLE();" in code
