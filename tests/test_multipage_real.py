"""真实两页 .eprj3 导出的 pins.json 实测（2026-12-20）。

样本：`samples/two_page_f103/pins.json`（= `tests/fixtures/multipage_real_pins.json`）
  · P1：R1/R2 分压 VIN → MID → GND（MID 用网络端口跨页）
  · P2：U1 = STM32F103C8T6（48 脚，其中 13 脚有网络；其余 NC）
  · 52 行（P1 4 行 + P2 48 行）——客户端 4.1.128 + scripts/read-pins.js 真导出

和合成表（tests/test_multipage.py）的区别：这份的引脚名是 EDA 原始写法
（PC13-TAMPER-RTC / PA0-WKUP / VSS_1 / VDD_1），还有 48 个引脚里 35 个 NC 行。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light.parser.cli_pins import load_pins_json   # noqa: E402
from first_light import checks, codegen                  # noqa: E402
from first_light.pinmap import mcu_pins                  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "multipage_real_pins.json"


def _prj():
    return load_pins_json(str(FIX))


def test_real_two_page_all_rows_load():
    prj = _prj()
    assert len(prj.pins) == 52
    by = {}
    for p in prj.pins:
        by[p.designator] = by.get(p.designator, 0) + 1
    assert by == {"R1": 2, "R2": 2, "U1": 48}, by


def test_real_two_page_cross_page_net_resolved():
    """MID 跨页：R1.2 和 R2.1 都是 MID；11 个网络都在。"""
    prj = _prj()
    assert len([p for p in prj.pins if p.net == "MID"]) == 2
    nets = {p.net for p in prj.pins if p.net}
    for n in ("VIN", "MID", "GND", "LED_PC13", "PWM_OUT", "ADC_IN",
              "UART1_TX", "UART1_RX", "I2C1_SCL", "I2C1_SDA", "3V3"):
        assert n in nets, n


def test_real_two_page_mcu_pins_and_checks():
    """48 脚认出 37 个 GPIO（电源/晶振/NRST/BOOT0 不算）；checks 0 条。"""
    prj = _prj()
    m = mcu_pins(prj)
    assert len(m) == 37
    names = {p.semantic_name for p in m}
    assert "PA0-WKUP" in names and "PC13-TAMPER-RTC" in names
    f = checks.check(prj, mcu_name="STM32F103C8")
    assert len(f) == 0, [str(x) for x in f]


def test_real_two_page_codegen_covers_both_sheets():
    m = mcu_pins(_prj())
    code = codegen.emit_gpio_init(m, mcu_name="STM32F103C8")
    for pin in ("GPIO_PIN_13", "GPIO_PIN_0", "GPIO_PIN_1", "GPIO_PIN_9", "GPIO_PIN_6"):
        assert pin in code, pin
