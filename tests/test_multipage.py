"""多页原理图（pins.json 带 sheet 字段）实测：2026-12-16 补。

背景：docs/testcases.md 原来把「多页原理图 / 多板工程」标成**未实测**（手上只有单页样本）。
今天用一张**合成多页表**（`tests/fixtures/multipage_pins.json`）实测三件事：

1. `sheet` 字段被忽略、不同页的同一位号（U1 拆开画）能合并成一张引脚表；
2. 同一 (位号, 引脚, 引脚名, 网络) 在两张页里**重复出现**时，加载时去重（之前会翻倍）；
3. 同名脚**不同网络**（真冲突）不去重，留给 checks 去报。

⚠️ 这份是**合成样本**；**真实两页 `.eprj3` 的实测**见 `tests/test_multipage_real.py` + `samples/two_page_f103/`（12-20 补）。
多板工程（一工程两板、位号重名）**不做合并**——同一位号两板会撞在一起，未处理，见 docs。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light.parser.cli_pins import load_pins_json     # noqa: E402
from first_light import checks, codegen                   # noqa: E402
from first_light.pinmap import mcu_pins                   # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "multipage_pins.json"


def test_multipage_pins_merge_and_dedupe():
    prj = load_pins_json(str(FIX))
    keys = [(p.designator, p.number) for p in prj.pins]
    # 6 行 → 5 个引脚（PC13 在两张页各一次，去重一条）
    assert len(keys) == 5, keys
    assert keys.count(("U1", "2")) == 1
    # 两页的引脚都在
    assert ("U1", "10") in keys and ("U1", "11") in keys      # P1 的 PA0 / P2 的 PA1
    # MCU 引脚自动认出来（按引脚名，不靠型号）
    assert len(mcu_pins(prj)) == 4


def test_multipage_no_false_findings():
    prj = load_pins_json(str(FIX))
    f = checks.check(prj, mcu_name="STM32F103C8")
    codes = {x.code for x in f}
    assert "PIN_DATA_MISSING" not in codes
    assert "NET_FUNC_MISMATCH" not in codes, [str(x) for x in f]


def test_multipage_codegen_covers_both_pages():
    prj = load_pins_json(str(FIX))
    code = codegen.emit_gpio_init(mcu_pins(prj), mcu_name="STM32F103C8")
    assert "GPIO_PIN_13" in code and "GPIO_PIN_1" in code and "GPIO_PIN_0" in code


def test_same_pin_different_net_is_not_deduped():
    """同名脚、不同网络 = 真冲突（例如两页各接一个网络）→ 两条都留，不去重。"""
    import json, tempfile
    rows = [
        {"sheet": "S1/P1", "ref": "U1", "pin": "12", "name": "PA9", "net": "USART1_TX"},
        {"sheet": "S1/P2", "ref": "U1", "pin": "12", "name": "PA9", "net": "USART1_RX"},
    ]
    d = Path(tempfile.mkdtemp()) / "pins.json"
    d.write_text(json.dumps(rows), encoding="utf-8")
    prj = load_pins_json(str(d))
    assert len([p for p in prj.pins if p.designator == "U1" and p.number == "12"]) == 2
