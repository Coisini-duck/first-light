"""网表解析与代码生成的实体测试。

两部分：
1. 合成网表（含 STM32）——验证完整链路：解析 → 语义引脚 → GPIO 代码
2. 真实工程 555 Blinky——验证能吃掉嘉立创实际导出的文件，不是只吃我造的样例
"""
import os
import textwrap

import pytest

from first_light import codegen, pinmap
from first_light.parser import load_project, load_netlist, pin_net_map, signal_pins

REAL_NET = (r"C:\Users\INA\Documents\LCEDA-Pro\projects"
            r"\555 Blinky\555_netlist.net")

SYNTH = textwrap.dedent("""\
    PROTEL NETLIST 2.0
    [
    DESIGNATOR
    U1
    PARTTYPE
    STM32F103C8Tx
    FOOTPRINT
    LQFP-48_L7.0-W7.0-P0.50-LS9.0-BL
    Symbol
    STM32F103C8Tx
    ]
    [
    DESIGNATOR
    D1
    PARTTYPE
    LED-0805
    FOOTPRINT
    LED0805
    Symbol
    LED
    ]
    [
    DESIGNATOR
    R1
    PARTTYPE
    RES-1K
    FOOTPRINT
    R0603
    Symbol
    RES
    ]
    (
    LED_NET
    U1-10 STM32F103C8Tx-PC13 Passive
    R1-1 RES-1K-1 Input
    )
    (
    R1_2
    R1-2 RES-1K-2 Passive
    D1-1 LED-0805-A Passive
    )
    (
    KEY_NET
    U1-11 STM32F103C8Tx-PA0/WKUP Passive
    )
    (
    GND
    U1-8 STM32F103C8Tx-VSS Passive
    D1-2 LED-0805-K Passive
    )
    """)


@pytest.fixture
def synth_file(tmp_path):
    p = tmp_path / "board_netlist.net"
    p.write_text(SYNTH, encoding="utf-8")
    return str(p)


def test_parse_components(synth_file):
    prj = load_netlist(synth_file)
    assert [c.designator for c in prj.parts] == ["U1", "D1", "R1"]
    u1 = prj.parts[0]
    assert u1.parttype == "STM32F103C8Tx"
    assert u1.is_mcu is True
    assert prj.parts[1].is_mcu is False


def test_parse_nets_and_pin_names(synth_file):
    prj = load_netlist(synth_file)
    assert sorted(prj.nets) == ["GND", "KEY_NET", "LED_NET", "R1_2"]

    m = pin_net_map(prj)
    assert m["U1-10"] == "LED_NET"
    assert m["D1-1"] == "R1_2"
    assert m["U1-8"] == "GND"

    names = {(p.designator, p.number): p.semantic_name for p in prj.pins}
    # PARTTYPE 前缀必须被剥掉，取出真正的引脚名
    assert names[("U1", "10")] == "PC13"
    assert names[("U1", "11")] == "PA0/WKUP"
    assert names[("D1", "1")] == "A"


def test_signal_pins_drops_power(synth_file):
    prj = load_netlist(synth_file)
    nets = {p.net for p in signal_pins(prj)}
    assert "GND" not in nets
    assert "LED_NET" in nets


def test_port_pin_parsing():
    assert pinmap.parse_port_pin("PC13") == ("C", 13)
    assert pinmap.parse_port_pin("PA0/WKUP") == ("A", 0)
    assert pinmap.parse_port_pin("PB12/SPI2_NSS") == ("B", 12)
    assert pinmap.parse_port_pin("BOOT0") is None
    assert pinmap.parse_port_pin(None) is None


def test_mcu_pins_and_codegen(synth_file):
    prj = load_netlist(synth_file)
    pins = pinmap.mcu_pins(prj)
    assert {(p.semantic_name, p.net) for p in pins} == {
        ("PC13", "LED_NET"), ("PA0/WKUP", "KEY_NET")}

    code = codegen.emit_gpio_init(pins, mcu_name="STM32F103C8Tx")
    assert "MX_GPIO_Init" in code
    assert "__HAL_RCC_GPIOA_CLK_ENABLE();" in code
    assert "__HAL_RCC_GPIOC_CLK_ENABLE();" in code
    assert "GPIO_InitStruct.Pin = GPIO_PIN_13;" in code
    # PC13 驱动 LED_NET → 输出；PA0 接按键 → 输入
    assert "GPIO_PIN_13;\n  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;" in code
    assert "GPIO_PIN_0;\n  GPIO_InitStruct.Mode = GPIO_MODE_INPUT;" in code

    md = codegen.emit_selfcheck(pins)
    assert "PC13" in md and "LED_NET" in md


def test_no_mcu_gives_clear_message(synth_file):
    prj = load_netlist(str(synth_file))
    # 指定位号时只筛该器件的端口引脚
    assert pinmap.mcu_pins(prj, designator="D1") == []

    # 没有端口式引脚名（PA0/PC13）→ 无论型号怎么写都认不出 MCU
    blank = load_netlist(str(synth_file))
    for p in blank.pins:
        p.semantic_name = "A" if p.designator == "D1" else "K"
    for c in blank.parts:
        c.parttype = "RES-1K"
        c.symbol = "RES"
    assert pinmap.mcu_pins(blank) == []
    assert codegen.emit_gpio_init(pinmap.mcu_pins(blank)).startswith("/* 没有可用的 GPIO")


@pytest.mark.skipif(not os.path.exists(REAL_NET), reason="真实工程不在本机")
def test_real_lceda_netlist():
    """嘉立创 EDA 专业版真实导出：34 元件 / 25 网络。"""
    prj = load_project(REAL_NET)
    assert len(prj.parts) == 34, f"元件数不符：{len(prj.parts)}"
    assert len(prj.nets) == 25, f"网络数不符：{len(prj.nets)}"
    assert len(prj.pins) > 60

    m = pin_net_map(prj)
    assert m["U1-5"] == "BAT_P"
    assert m["U4-1"] == "GND"

    names = {(p.designator, p.number): p.semantic_name for p in prj.pins}
    assert names[("U1", "5")] == "BAT"      # TP4056-42-ESOP8-BAT

    # 555 板没有 MCU → 必须优雅返回空，而不是崩
    assert pinmap.mcu_pins(prj) == []
