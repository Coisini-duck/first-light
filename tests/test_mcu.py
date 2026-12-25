"""型号识别与封装校验。

为什么值得单独测：**引脚名相同不等于同一个芯片**。
那块四层徽章板的 MCU 引脚名是 PA13/SWDIO、PA0/WKUP/ADC0，看着就是 STM32F103，
但 PARTTYPE 是 CH32V203C8T6（RISC-V）。按 STM32 生成 HAL 代码：编得过、烧不进。
所以"认错型号"必须被拦在生成之前。
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light import mcu                        # noqa: E402
from first_light.parser.esch2 import Pin           # noqa: E402


def test_alias_same_die():
    """C8 / C6 / CB 同为 LQFP48 低密度，引脚表可共用。"""
    for name in ("STM32F103C8T6", "stm32f103cb", "STM32F103C6T6", "STM32F103C8Tx"):
        assert mcu.resolve(name) == "STM32F103C8", name


def test_unsupported_models_have_reasons():
    for name in ("CH32V203C8T6", "GD32F103C8T6", "STM32F103RBT6", "STM32F407VGT6"):
        why = mcu.explain_unsupported(name)
        assert why, f"{name} 应当给出拒绝原因"
        assert len(why) > 10


def test_supported_model_not_in_unsupported():
    assert mcu.explain_unsupported("STM32F103C8T6") is None


def _fake_project(*parttypes):
    parts = [SimpleNamespace(parttype=t) for t in parttypes]
    return SimpleNamespace(parts=parts)


def test_detect_target_ch32_is_hard_block():
    model, note, blocked = mcu.detect_target(_fake_project("CH32V203C8T6"))
    assert model is None and blocked is True
    assert "CH32V203" in note and "RISC-V" in note


def test_detect_target_stm32_ok():
    model, note, blocked = mcu.detect_target(_fake_project("STM32F103C8T6"))
    assert model == "STM32F103C8" and blocked is False


def test_detect_target_without_type_info_is_not_blocked():
    """CLI 读出的 pins.json 没有型号——这不是错误，是信息缺失。"""
    model, note, blocked = mcu.detect_target(_fake_project(""))
    assert model is None and blocked is False
    assert "没有器件型号" in note


def test_validate_package_flags_pins_not_on_lqfp48():
    pins = [Pin("U1", "10", "PA0"), Pin("U1", "1", "PC13"), Pin("U1", "5", "PC0")]
    problems = mcu.validate_package("STM32F103C8", pins)
    assert any("PC0" in p for p in problems), "PC0 不在 LQFP48 上"
    assert not any("PA0" in p or "PC13" in p for p in problems)


def test_validate_package_unknown_model():
    problems = mcu.validate_package("CH32V203C8T6", [Pin("U1", "1", "PA0")])
    assert problems and "不支持" in problems[0]


def test_functions_of_uses_resolved_model():
    assert "USART1_TX" in mcu.functions_of("STM32F103CBT6", "A", 9)
    assert mcu.functions_of("CH32V203C8T6", "A", 9) == []


def test_validate_package_allows_osc_pins_on_lqfp48():
    """LQFP48 有 PD0/PD1（OSC_IN/OSC_OUT 晶振脚）——
    2026-12-25 盲测真板时被误报「LQFP48 没有 D 端口」。"""
    pins = [Pin("U1", "5", "PD0-OSC_IN"), Pin("U1", "6", "PD1-OSC_OUT")]
    assert mcu.validate_package("STM32F103C8", pins) == []
