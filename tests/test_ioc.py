"""CubeMX `.ioc` 输入。

支持它等于把输入面从「嘉立创生态」扩到「STM32 生态」——
同一个生成器，换一种源文件也能出可编译工程。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.parser.ioc import load_ioc, parse      # noqa: E402

DEMO = ROOT / "samples" / "cubemx_demo" / "demo.ioc"


def test_parses_mcu_and_pins():
    info = parse(str(DEMO))
    assert info.mcu == "STM32F103C8Tx"
    assert info.pins["PA9"] == "USART1_TX"
    assert info.pins["PB6"] == "I2C1_SCL"


def test_strips_pin_suffixes():
    """.ioc 里引脚常写成 PA0-WKUP / PC13-TAMPER-RTC，要取回 PA0 / PC13。"""
    info = parse(str(DEMO))
    assert "PA0" in info.pins and info.pins["PA0"] == "TIM2_CH1"
    assert "PC13" in info.pins


def test_project_uses_signal_as_net():
    """网络名直接用 CubeMX 的信号名，生成器的角色判定正好认得这些词。"""
    prj = load_ioc(str(DEMO))
    assert prj.parts[0].parttype == "STM32F103C8Tx"
    nets = {p.semantic_name: p.net for p in prj.pins}
    assert nets["PA9"] == "USART1_TX"
    assert len(prj.pins) == 6


def test_tolerates_comments_and_blank_lines(tmp_path):
    f = tmp_path / "x.ioc"
    f.write_text("# comment\n; also comment\n\nMcu.Name=STM32F103C8Tx\n"
                 "PA2.Signal=USART2_TX\n", encoding="utf-8")
    info = parse(str(f))
    assert info.mcu == "STM32F103C8Tx"
    assert info.pins == {"PA2": "USART2_TX"}


def test_ignores_non_pin_signals(tmp_path):
    f = tmp_path / "y.ioc"
    f.write_text("Mcu.Name=STM32F103C8Tx\n"
                 "PA9.Signal=USART1_TX\n"
                 "VP_SYS_VS_Systick.Signal=SYS_VS_Systick\n", encoding="utf-8")
    info = parse(str(f))
    assert list(info.pins) == ["PA9"]
