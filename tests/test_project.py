"""工程生成器测试：不发真实编译（CI 没有工具链），只钉住生成物的**内容契约**。

真正的编译验证由 `scripts/emit_project.py --build` 手工跑
（WSL + arm-none-eabi-gcc 13.2.1，实测 text 48804 / data 12 / bss 1796，零告警）。

这里要保证的是几件容易回归的事：
1. 外设占用的脚必须配成 AF/ANALOG —— 不配，代码能编过但外设不工作；
2. 这些脚**不能**再被 MX_GPIO_Init 重复配置，否则 AF 被覆盖；
3. SDK 缺文件要**报告**，不能静默少文件；
4. 生成的 Makefile 必须能指到 SDK_DIR。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light.project import (                 # noqa: E402
    COPY_FILES, emit_periph_gpio, emit_project, makefile,
)

FIXTURE_PINS = Path(__file__).resolve().parents[1] / "samples" / "f103_diag" / "pins.json"


@pytest.fixture()
def fake_sdk(tmp_path):
    """造一个只有必需文件的假 SDK，避免测试依赖 E 盘上的真工程。"""
    sdk = tmp_path / "sdk"
    for rel, _ in COPY_FILES:
        f = sdk / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("/* stub */\n", encoding="utf-8")
    return sdk


def test_emit_project_writes_core_files(fake_sdk, tmp_path):
    out = tmp_path / "out"
    info = emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    assert (out / "Core" / "Src" / "main.c").exists()
    assert (out / "Core" / "Src" / "stm32f1xx_it.c").exists()
    assert (out / "Core" / "Inc" / "main.h").exists()
    assert (out / "Makefile").exists()
    assert info["missing"] == []


def test_periph_pins_get_af_and_are_not_repeated_in_gpio(fake_sdk, tmp_path):
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")

    # 复用配置存在，且模式正确
    assert "MX_Periph_GPIO_Init" in src
    assert "GPIO_MODE_AF_OD" in src        # I2C 必须是开漏
    assert "GPIO_MODE_AF_PP" in src        # USART TX / TIM CH

    # MX_GPIO_Init 里不能再出现 PA9（否则 AF 配置被覆盖）
    # 用 rsplit：文件顶部还有一行函数原型，split 会截到原型后面
    gpio_body = src.rsplit("static void MX_GPIO_Init(void)", 1)[1]
    assert "GPIO_PIN_9;" not in gpio_body
    # 而 PC13（LED，非外设脚）应该在
    assert "PC13" in src


def test_missing_sdk_files_are_reported(tmp_path):
    sdk = tmp_path / "empty_sdk"
    sdk.mkdir()
    info = emit_project(str(FIXTURE_PINS), str(sdk), str(tmp_path / "out"))
    assert info["missing"], "SDK 不全时必须报告，不能静默"
    assert len(info["missing"]) == len(COPY_FILES)


def test_peripheral_summary_and_claimed(fake_sdk, tmp_path):
    info = emit_project(str(FIXTURE_PINS), str(fake_sdk), str(tmp_path / "out"))
    assert "USART1" in info["peripherals"]
    assert set(info["claimed"]) >= {"PA9", "PA10", "PB6", "PB7"}


def test_makefile_points_at_sdk():
    mk = makefile("/mnt/e/sdk")
    assert "SDK_DIR ?= /mnt/e/sdk" in mk
    assert "stm32f1xx_hal_rcc.c" in mk or "stm32f1xx_hal_" in mk
    assert "objcopy" in mk and "$(TARGET).hex" in mk


def test_emit_periph_gpio_handles_empty_plan():
    class FakePlan:
        usarts = {}
        i2cs = {}
        timers = {}
        adc = None
    code = emit_periph_gpio(FakePlan())
    assert "MX_Periph_GPIO_Init" in code
    assert "GPIO_MODE_AF" not in code


def test_it_c_does_not_reference_project_globals(fake_sdk, tmp_path):
    """SDK 的 stm32f1xx_it.c 引用 hadc1/huart1，复制过来会链接失败。"""
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    it = (out / "Core" / "Src" / "stm32f1xx_it.c").read_text(encoding="utf-8")
    assert "hadc1" not in it and "huart1" not in it
    assert "SysTick_Handler" in it and "HAL_IncTick" in it
