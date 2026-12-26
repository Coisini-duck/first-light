"""F4（STM32F401CC）代码生成适配的契约测试（2026-12-20）。

CI 里没有 F4 SDK / 工具链，所以这里只钉生成物内容；
真编译验证（WSL + arm-none-eabi-gcc + STM32CubeF4）见 CHANGELOG 2026-12-20 的验证表。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light.project import (                                   # noqa: E402
    COPY_FILES_FAMILY, emit_periph_gpio, emit_project, emit_sysclock, makefile,
)
from first_light import codegen                                     # noqa: E402
from first_light.parser import load_pins_json                       # noqa: E402
from first_light.pinmap import mcu_pins                             # noqa: E402
from first_light.mcu import f401cc, f401cc_af                       # noqa: E402

FIXTURE_PINS = Path(__file__).resolve().parents[1] / "samples" / "f103_diag" / "pins.json"


@pytest.fixture()
def fake_sdk_f4(tmp_path):
    sdk = tmp_path / "sdk"
    for rel, _ in COPY_FILES_FAMILY["F4"]:
        f = sdk / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("/* stub */\n", encoding="utf-8")
    return sdk


def test_af_table_covers_every_f401_function():
    missing = []
    for (port, num), funcs in f401cc.PIN_FUNCS.items():
        for f in funcs:
            if f.startswith("ADC1"):
                continue
            if f not in f401cc_af.AF.get((port, num), {}):
                missing.append((port, num, f))
    assert not missing, missing


def test_af_table_spot_checks():
    assert f401cc_af.AF[("A", 9)]["USART1_TX"] == 7
    assert f401cc_af.AF[("A", 10)]["USART1_RX"] == 7
    assert f401cc_af.AF[("A", 0)]["TIM2_CH1"] == 1
    assert f401cc_af.AF[("B", 6)]["I2C1_SCL"] == 4
    assert f401cc_af.AF[("B", 7)]["I2C1_SDA"] == 4


def test_f4_periph_gpio_writes_alternate():
    prj = load_pins_json(str(FIXTURE_PINS))
    plan = codegen.detect(mcu_pins(prj), mcu_name="STM32F401CC")
    code = emit_periph_gpio(plan, "F4")
    assert "GPIO_InitStruct.Alternate = GPIO_AF7_USART1;" in code
    assert "GPIO_AF1_TIM2" in code and "GPIO_AF4_I2C1" in code
    assert "__HAL_RCC_AFIO_CLK_ENABLE" not in code        # F4 没有 AFIO
    assert "Alternate" not in emit_periph_gpio(plan, "F1")  # F1 不该有


def test_f4_sysclock_uses_pllmnpq_25mhz():
    c = emit_sysclock(84, "F4", 25.0)
    assert "PLLM = 25" in c and "PLLN = 336" in c and "PLLP = 4" in c and "PLLQ = 7" in c
    assert "FLASH_LATENCY_2" in c
    assert "PLLMUL" not in c


def test_f4_makefile_points_at_f4_sdk():
    mk = makefile("/sdk", "STM32F401CC_FLASH.ld", "STM32F401CC")
    assert "STM32F4xx_HAL_Driver" in mk and "startup_stm32f401xc.s" in mk
    assert "stm32f4xx_it.c" in mk and "system_stm32f4xx.c" in mk
    assert "-mcpu=cortex-m4" in mk and "-DSTM32F401xC" in mk


def test_emit_project_f4_writes_f4_files(fake_sdk_f4, tmp_path):
    out = tmp_path / "out"
    info = emit_project(str(FIXTURE_PINS), str(fake_sdk_f4), str(out), mcu_name="STM32F401CC")
    assert info["target"] == "STM32F401CC" and info["missing"] == []
    assert (out / "Core" / "Src" / "stm32f4xx_it.c").exists()
    assert "stm32f4xx_hal.h" in (out / "Core" / "Inc" / "main.h").read_text(encoding="utf-8")
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
    assert "GPIO_AF7_USART1" in src and "PLLM = 25" in src

def test_f4_adc_uses_f4_fields_not_f1_macros():
    """F4 的 ADC 初始化和 F1 不是一套：ClockPrescaler/Resolution/56CYCLES，没有 RCC_ADCPCLK2_DIV。"""
    from first_light import codegen
    from first_light.parser import load_pins_json
    from first_light.pinmap import mcu_pins
    prj = load_pins_json(str(FIXTURE_PINS))
    code = codegen.emit_peripherals(mcu_pins(prj), mcu_name="STM32F401CC",
                                    roles={"PA1": "ADC1_IN1"})
    assert "ClockPrescaler" in code and "ADC_SAMPLETIME_56CYCLES" in code
    assert "RCC_ADCPCLK2_DIV" not in code and "ADC_REGULAR_RANK_" not in code

def test_f4_dma_rx_uses_stream_and_channel(fake_sdk_f4, tmp_path):
    """F4 的 DMA 接收是 Stream+Channel（F1 是 Channel 一级）；HT/TC 标志用自动取索引的宏。"""
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk_f4), str(out),
                 mcu_name="STM32F401CC", rx_mode="dma")
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
    assert "DMA2_Stream2" in src and "DMA_CHANNEL_4" in src
    assert "DMA_FLAG_HT5" not in src and "DMA_FLAG_TC5" not in src
    assert "__HAL_DMA_GET_HT_FLAG_INDEX" in src
    assert "probe_dma_idle_handler" in src

def test_f4_usart_rx_pin_is_alternate_not_input():
    """F4 的 USART RX 必须配成复用（AF7）。2026-12-26 真板：PA10 配成 GPIO_MODE_INPUT
    → 串口一个字节都收不到（回环 0 字节）。
    """
    prj = load_pins_json(str(FIXTURE_PINS))
    plan = codegen.detect(mcu_pins(prj), mcu_name="STM32F401CC")
    code = emit_periph_gpio(plan, "F4")
    assert "PA10 ← USART1_RX（GPIO_MODE_AF_PP）" in code
    assert "GPIO_MODE_INPUT" not in code
    assert "GPIO_AF7_USART1" in code
    # F1 不变：RX 是上拉输入
    assert "USART1_RX（GPIO_MODE_INPUT）" in emit_periph_gpio(plan, "F1")
