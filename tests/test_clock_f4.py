"""F4 时钟树：与 F1 的 PLLMUL 完全不同的一套。

这类错的杀伤力：拿 F1 公式套 F4，编译零告警，跑起来外设全偏，
偏的倍数还取决于 PLLP——最难查的那种。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.clock import plan as plan_f1                    # noqa: E402
from first_light.clock_f4 import plan_f4, plan_for               # noqa: E402


def test_84mhz_with_8mhz_hse():
    p = plan_f4(84, 8.0)
    assert abs(p.sysclk_mhz - 84) < 0.01
    assert abs(p.usb48_mhz - 48) < 0.1
    assert p.pclk1_mhz <= 42 + 0.01
    assert p.latency == 2


def test_84mhz_with_25mhz_hse():
    """Black Pill 用 25 MHz 晶振，不能沿用 8 MHz 的 PLLM。"""
    p = plan_f4(84, 25.0)
    assert abs(p.sysclk_mhz - 84) < 0.01
    assert abs(p.usb48_mhz - 48) < 0.1


def test_usb_is_48_not_anything_else():
    """USB 必须是 48 MHz；曾经算出 42 MHz 的方案（USB 直接不可用）。"""
    for hse in (8.0, 25.0):
        for tgt in (48, 72, 84):
            p = plan_f4(tgt, hse)
            assert abs(p.usb48_mhz - 48) < 0.1, f"HSE {hse} → {tgt} MHz 的 USB {p.usb48_mhz}"


def test_vco_input_within_1_to_2_mhz():
    for hse in (8.0, 25.0):
        p = plan_f4(84, hse)
        vco_in = hse / p.pll_m
        assert 1.0 - 1e-6 <= vco_in <= 2.0 + 1e-6


def test_pllp_in_allowed_set():
    p = plan_f4(84, 8.0)
    assert p.pll_p in (2, 4, 6, 8)


def test_flash_latency_steps():
    assert plan_f4(16, 8.0).latency == 0
    assert plan_f4(48, 8.0).latency == 1
    assert plan_f4(84, 8.0).latency == 2


def test_unreachable_target_raises():
    with pytest.raises(ValueError):
        plan_f4(200, 8.0)


def test_plan_for_dispatches_by_family():
    assert plan_for("STM32F103C8", 72).pll_mul == 9
    assert plan_for("STM32F401CC", 84).pll_p in (2, 4, 6, 8)


def test_g0_not_implemented_yet():
    with pytest.raises(ValueError):
        plan_for("STM32G030F6", 64)


def test_f1_path_unchanged():
    """加 F4 不许动 F1 的结果。"""
    p = plan_f1(72)
    assert p.summary().startswith("HSE×9")
    assert abs(p.sysclk_mhz - 72) < 0.01
