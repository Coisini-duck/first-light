"""家族抽象层：F1 / F4 / G0 的差异只许出现在 mcu/family.py 里。

为什么值得单独测：这类"常量散落"的错不会报错，只会生成一个
**编得过、跑不对**的固件——正好是本项目最忌讳的失败模式。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.mcu import memory_kb                        # noqa: E402
from first_light.mcu.family import (cpu_flags, cmsis_dir,   # noqa: E402
                                     device_define, family_of,
                                     spec_of, startup_stem)


@pytest.mark.parametrize("model,fam", [
    ("STM32F103C8", "F1"), ("stm32f103c8t6", "F1"),
    ("STM32F401CC", "F4"), ("STM32F401CCU6", "F4"),
    ("STM32G030F6", "G0"), ("STM32G030F6P6", "G0"),
])
def test_family_of(model, fam):
    assert family_of(model) == fam


def test_unknown_family_is_none_not_guess():
    assert family_of("CH32V203C8T6") is None
    assert family_of("") is None


def test_cpu_flags_differ_per_family():
    assert "cortex-m3" in cpu_flags("STM32F103C8")
    assert "cortex-m4" in cpu_flags("STM32F401CC")
    assert "fpv4-sp-d16" in cpu_flags("STM32F401CC")
    assert "cortex-m0plus" in cpu_flags("STM32G030F6")


def test_cortex_m3_never_leaks_to_other_families():
    """最容易犯的错：忘了改 -mcpu，F4 被按 M3 编译，编得过但 FPU 用不了。"""
    for m in ("STM32F401CC", "STM32G030F6"):
        assert "cortex-m3" not in cpu_flags(m)


def test_device_define():
    assert device_define("STM32F103C8") == "STM32F103xB"
    assert device_define("STM32F401CCU6") == "STM32F401xC"
    assert device_define("STM32F401RET6") == "STM32F401xE"


def test_startup_stem():
    assert startup_stem("STM32F401CCU6") == "stm32f401cc"
    assert startup_stem("STM32G030F6P6") == "stm32g030f6"


def test_cmsis_dir():
    assert cmsis_dir("STM32F103C8") == "STM32F1xx"
    assert cmsis_dir("STM32F401CC") == "STM32F4xx"
    assert cmsis_dir("STM32G030F6") == "STM32G0xx"


def test_spec_raises_on_unknown():
    with pytest.raises(ValueError):
        spec_of("CH32V203C8T6")


def test_capacity_for_new_families():
    assert memory_kb("STM32F401CCU6") == (256, 64)
    assert memory_kb("STM32G030F6P6") == (32, 8)


def test_makefile_uses_family_cpu(tmp_path):
    """Makefile 的 -mcpu 必须跟着型号走，不能写死。"""
    from first_light.project import makefile
    mk = makefile("/sdk", "STM32F401CC_FLASH.ld", "STM32F401CC")
    assert "-mcpu=cortex-m4" in mk and "cortex-m3" not in mk
    assert "-DSTM32F401xC" in mk

    mk1 = makefile("/sdk", "STM32F103C8_FLASH.ld", "STM32F103C8")
    assert "-mcpu=cortex-m3" in mk1 and "-DSTM32F103xB" in mk1
