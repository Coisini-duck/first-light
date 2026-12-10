"""容量按型号推：C6/C8/CB 同 die、同引脚，但 Flash 不一样。

这条如果搞错，后果比编译失败更糟——
**给 C6 用 64K 的链接脚本，链接会通过，烧进 32K 的片子却跑不起来**。
所以容量必须按用户写的原始型号查，不能跟着别名一起归一到 C8。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.mcu import memory_kb          # noqa: E402
from first_light.project import emit_project  # noqa: E402

SDK = r"E:/MCU/projects/F103_Diag"
PINS = str(ROOT / "samples" / "f103_diag" / "pins.json")


def test_c6_is_32k():
    assert memory_kb("STM32F103C6T6") == (32, 10)


def test_cb_is_128k():
    assert memory_kb("stm32f103cbt6") == (128, 20)


def test_c8_is_64k():
    assert memory_kb("STM32F103C8T6") == (64, 20)


def test_unknown_part_falls_back_to_c8():
    """查不到就按 C8：引脚表本来就按 C8 建的，这是唯一安全的默认。"""
    assert memory_kb("SOMETHING-ELSE") == (64, 20)
    assert memory_kb("") == (64, 20)


def test_fallback_argument_is_used():
    assert memory_kb("", fallback="STM32F103CB") == (128, 20)


@pytest.mark.skipif(not Path(SDK).exists(), reason="需要 SDK 目录")
def test_emit_writes_per_model_linker_script(tmp_path):
    for part, flash, ram in (("STM32F103C6", 32, 10),
                             ("STM32F103C8", 64, 20),
                             ("STM32F103CB", 128, 20)):
        out = tmp_path / part
        emit_project(PINS, SDK, str(out), mcu_name=part)
        ld = out / f"{part}_FLASH.ld"
        assert ld.exists(), f"{part} 没有生成链接脚本"
        text = ld.read_text(encoding="utf-8")
        assert f"LENGTH = {flash}K" in text
        assert f"LENGTH = {ram}K" in text
        # Makefile 必须链到这一份，不能还写死 C8 的名字
        mk = (out / "Makefile").read_text(encoding="utf-8")
        assert f"-T{part}_FLASH.ld" in mk
        assert "STM32F103C8TX_FLASH.ld" not in mk
