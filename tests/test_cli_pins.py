"""官方 CLI 输出的解析测试。

fixtures 是真机导出的：
- `lceda_555_pins.json`    ← `lceda-pro invoke --file scripts/read-pins.js`
- `lceda_555_netlist.json` ← `lceda-pro invoke`（netlist 类 API，见官方 easyeda-cli-skill）

客户端版本 4.1.123.e61f456f，导出结果 34 器件 / 107 引脚 / 25 网络，
与 Protel `.net` 解析出的 34 元件 / 25 网络一致。
"""
import json
import os

import pytest

from first_light import codegen, pinmap
from first_light.parser import (
    load_netlist_json,
    load_pins_json,
    load_project,
)

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = os.path.join(HERE, "fixtures", "lceda_555_pins.json")
NETS = os.path.join(HERE, "fixtures", "lceda_555_netlist.json")


def test_pins_fixture_exists():
    assert os.path.exists(PINS), "缺少真机导出的 pins.js 输出"
    assert os.path.exists(NETS), "缺少真机导出的 netlist.json"


def test_load_pins_json_counts():
    prj = load_pins_json(PINS)
    assert len(prj.parts) == 34, f"器件数不符：{len(prj.parts)}"
    assert len(prj.pins) == 107, f"引脚数不符：{len(prj.pins)}"
    assert len(prj.nets) == 25, f"网络数不符：{len(prj.nets)}"


def test_pins_json_carries_semantic_name_and_net():
    """这是整个方案的立足点：pins.js 同时给引脚名和网络名。"""
    prj = load_pins_json(PINS)
    idx = {(p.designator, p.number): p for p in prj.pins}
    p = idx[("U1", "5")]
    assert p.semantic_name == "BAT"      # TP4056 的 BAT 引脚
    assert p.net == "BAT_P"              # 与 Protel 网表解析结果一致

    named = [p for p in prj.pins if p.semantic_name]
    assert len(named) == 107, "应当 107 个引脚全部带引脚名"


def test_pins_json_nc_pin_is_none():
    prj = load_pins_json(PINS)
    nc = [p for p in prj.pins if p.net is None]
    assert len(nc) == 8, f"NC 引脚数不符：{len(nc)}"


def test_netlist_json_has_parts_but_no_pin_names():
    """eda.js netlist 只有「引脚号→网络」，没有引脚名——这是选型的依据。"""
    prj = load_netlist_json(NETS)
    assert len(prj.parts) == 34
    assert len(prj.nets) == 25
    assert all(p.semantic_name is None for p in prj.pins)

    u1 = next(c for c in prj.parts if c.designator == "U1")
    assert "TP4056" in u1.parttype.upper()


def test_load_project_dispatches_by_extension():
    a = load_project(PINS)
    b = load_project(NETS)
    assert len(a.pins) == 107 and len(b.parts) == 34


def test_merge_fills_names_into_netlist_project():
    """合并后：器件型号来自 netlist，引脚名与网络来自 pins。"""
    from first_light.parser import merge
    base = load_netlist_json(NETS)
    names = load_pins_json(PINS)
    m = merge(base, names)
    idx = {(p.designator, p.number): p for p in m.pins}
    assert idx[("U1", "5")].semantic_name == "BAT"
    assert idx[("U1", "5")].net == "BAT_P"


def test_555_has_no_mcu_and_codegen_degrades():
    """555 板没有 MCU → 必须优雅返回，而不是崩。"""
    prj = load_pins_json(PINS)
    assert pinmap.mcu_pins(prj) == []
    assert codegen.emit_gpio_init([]).startswith("/* 没有可用的 GPIO")


def _write_stm32_fixture(tmp_path):
    """把真实 pins 数据改造成一块假 STM32 板，验证完整链路。"""
    src = json.load(open(PINS, encoding="utf-8"))
    fake = [
        {"sheet": "S1/P1", "ref": "U9", "pin": "10", "name": "PC13",
         "x": 0, "y": 0, "dir": "right", "net": "LED_NET"},
        {"sheet": "S1/P1", "ref": "U9", "pin": "11", "name": "PA0/WKUP",
         "x": 0, "y": 0, "dir": "right", "net": "KEY_NET"},
        {"sheet": "S1/P1", "ref": "U9", "pin": "8", "name": "VSS",
         "x": 0, "y": 0, "dir": "down", "net": "GND"},
    ]
    p = tmp_path / "stm32_pins.json"
    p.write_text(json.dumps(fake, ensure_ascii=False), encoding="utf-8")
    return str(p)


def test_end_to_end_cli_json_to_gpio_code(tmp_path):
    path = _write_stm32_fixture(tmp_path)
    prj = load_pins_json(path)
    pins = pinmap.mcu_pins(prj)
    assert {p.semantic_name for p in pins} == {"PC13", "PA0/WKUP"}

    code = codegen.emit_gpio_init(pins, mcu_name="STM32F103C8Tx")
    assert "__HAL_RCC_GPIOC_CLK_ENABLE();" in code
    assert "GPIO_InitStruct.Pin = GPIO_PIN_13;" in code
    assert "GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;" in code
    # PA0 接按键 → 输入
    assert "GPIO_PIN_0;\n  GPIO_InitStruct.Mode = GPIO_MODE_INPUT;" in code


# ── read-pins.js 的两种输出形态（2026-12-08）─────────────────────────────
# 背景：scripts/read-pins.js 一度改成按器件分组的嵌套结构，而 load_pins_json
# 只认扁平结构，导致 README 快速开始静默产出空工程。解析器现在两种都吃。

def _nested_shape():
    """read-pins.js（按器件分组）的输出形态。"""
    return [
        {"ref": "U1", "id": "prim-1", "pins": [
            {"number": "1", "name": "PA0", "x": 100, "y": 200},
            {"number": "2", "name": "PA1", "x": 110, "y": 200},
            {"number": "3", "name": "PC13", "x": 120, "y": 200},
        ]},
    ]


def _flat_shape():
    """早期 pins.js --json（每引脚一行）的输出形态。"""
    return [
        {"sheet": "S1/P1", "ref": "U1", "pin": "1", "name": "PA0",
         "x": 100, "y": 200, "dir": "right", "net": "LED_A"},
        {"sheet": "S1/P1", "ref": "U1", "pin": "2", "name": "PA1",
         "x": 110, "y": 200, "dir": "right", "net": ""},
        {"sheet": "S1/P1", "ref": "U1", "pin": "3", "name": "PC13",
         "x": 120, "y": 200, "dir": "right", "net": "KEY"},
    ]


def test_nested_read_pins_shape_is_accepted(tmp_path):
    """新版 read-pins.js 的嵌套结构必须能解析，否则 README 快速开始是空的。"""
    p = tmp_path / "nested.json"
    p.write_text(json.dumps(_nested_shape(), ensure_ascii=False), encoding="utf-8")

    prj = load_pins_json(str(p))
    assert len(prj.pins) == 3
    assert {x.semantic_name for x in prj.pins} == {"PA0", "PA1", "PC13"}
    assert {x.number for x in prj.pins} == {"1", "2", "3"}
    assert {x.designator for x in prj.pins} == {"U1"}

    # 嵌套结构没有网络名 → net 一律 None，不猜
    assert all(x.net is None for x in prj.pins)

    # 仍然能认出 MCU 并生成代码
    pins = pinmap.mcu_pins(prj)
    assert {x.semantic_name for x in pins} == {"PA0", "PA1", "PC13"}


def test_flat_and_nested_shapes_agree(tmp_path):
    """两种形态解析出的引脚集合必须一致（除了 net）。"""
    a = tmp_path / "flat.json"
    a.write_text(json.dumps(_flat_shape(), ensure_ascii=False), encoding="utf-8")
    b = tmp_path / "nested.json"
    b.write_text(json.dumps(_nested_shape(), ensure_ascii=False), encoding="utf-8")

    flat = load_pins_json(str(a))
    nested = load_pins_json(str(b))
    key = lambda prj: {(x.designator, x.number, x.semantic_name) for x in prj.pins}
    assert key(flat) == key(nested)


def test_codegen_does_not_silently_drop_pins_without_net(tmp_path):
    """无网络名的引脚不猜方向，但必须在注释里点名，不能静默消失。"""
    p = tmp_path / "nested.json"
    p.write_text(json.dumps(_nested_shape(), ensure_ascii=False), encoding="utf-8")
    prj = load_pins_json(str(p))
    code = codegen.emit_gpio_init(pinmap.mcu_pins(prj), mcu_name="STM32F103C8Tx")

    # 一个都生成不出来时，也要说明"识别到了但没有网络名"
    assert "没有可用的 GPIO 引脚" in code
    assert "3 个端口引脚被识别到" in code
    assert "PA0" in code and "PC13" in code


def test_codegen_lists_skipped_pins_when_some_have_net(tmp_path):
    """部分引脚有网络名时，其余引脚也要在末尾列出。"""
    rows = _flat_shape()          # PA0=LED_A, PA1='', PC13=KEY
    p = tmp_path / "mixed.json"
    p.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    prj = load_pins_json(str(p))
    code = codegen.emit_gpio_init(pinmap.mcu_pins(prj), mcu_name="STM32F103C8Tx")

    assert "GPIO_InitStruct.Pin = GPIO_PIN_0;" in code     # PA0 → LED_A 输出
    assert "未生成（1 个引脚无网络名" in code
    assert "PA1" in code
