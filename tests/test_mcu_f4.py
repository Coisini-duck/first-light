"""F401CC 引脚表（由 CubeMX db 自动生成）：只验"表在、认得出、装得对、别越界"。

为什么是 F4 的第一个家族：F4 时钟树（clock_f4.py）早就有了，缺的就是引脚功能表，
所以 `checks.py` 对 F401 一直是 UNKNOWN（缺数据跳过名实核对）。
2026-12-16 用 STM32CubeMX 6.18.1 的 MCU db（`STM32F401C(B-C)Ux.xml`）生成，
不手抄数据手册——手抄一定错几位。

⚠️ 边界：这里有表 ≠ F4 代码生成已验证（F4 的 GPIO_InitTypeDef 多 Alternate 字段，
生成器仍按 F1 写）。这张表目前只让**名实核对 / 封装校验**对 F401 生效。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light import mcu                       # noqa: E402
from first_light.mcu import f401cc                  # noqa: E402

VOCAB = re.compile(r"^(USART\d+_(TX|RX)|I2C\d+_(SCL|SDA)|TIM\d+_CH\d+|ADC1_IN\d+)$")


def test_f401cc_and_cb_resolve_to_same_table():
    for name in ("STM32F401CC", "STM32F401CCU6", "stm32f401ccu6", "STM32F401CBU6"):
        assert mcu.resolve(name) == "STM32F401CC", name


def test_f401_known_pins():
    assert "USART1_TX" in mcu.functions_of("STM32F401CCU6", "A", 9)
    assert "TIM1_CH2" in mcu.functions_of("STM32F401CCU6", "A", 9)
    assert {"ADC1_IN0", "TIM2_CH1"} <= set(mcu.functions_of("STM32F401CC", "A", 0))
    assert "I2C1_SCL" in mcu.functions_of("STM32F401CC", "B", 6)
    assert mcu.functions_of("STM32F401CC", "B", 8) and "I2C1_SCL" in mcu.functions_of("STM32F401CC", "B", 8)


def test_f401_swd_and_osc_pins_have_no_vocab_function():
    """PA13/PA14 只有 SWD；PH0/PH1 只有 OSC —— 表里应为空（不猜外设）。"""
    assert mcu.functions_of("STM32F401CC", "A", 13) == []
    assert mcu.functions_of("STM32F401CC", "H", 0) == []


def test_generated_table_only_contains_known_vocabulary():
    for pin, funcs in f401cc.PIN_FUNCS.items():
        for f in funcs:
            assert VOCAB.match(f), f"{pin}: {f} 不在 checks 的词表里"
        assert len(funcs) == len(set(funcs)), pin


def test_package_ufqfp48_boundary():
    assert "PH0" in "".join("P%s%d" % (p, n) for p, ns in f401cc.PACKAGE_PORTS.items() for n in ns)
    bad = [SimpleNamespace(semantic_name="PE3"), SimpleNamespace(semantic_name="PB11")]
    probs = mcu.validate_package("STM32F401CCU6", bad)
    assert len(probs) == 2, probs
    ok = [SimpleNamespace(semantic_name="PA9"), SimpleNamespace(semantic_name="PH0-OSC_IN")]
    assert mcu.validate_package("STM32F401CCU6", ok) == []


def test_other_f4_models_still_refused_with_reason():
    why = mcu.explain_unsupported("STM32F401RET6")
    assert why and "STM32F401CC" in why and "不猜" in why


def test_f401_net_check_no_longer_unknown():
    """有一张表之后，check 不再对 F401 报 PIN_DATA_MISSING —— 名实核对真的跑了。"""
    from first_light.checks import check
    from first_light.parser.esch2 import Pin, Project

    prj = Project(parts=[], pins=[
        Pin("U1", "30", semantic_name="PA0", net="ADC_IN"),
        Pin("U1", "31", semantic_name="PA9", net="USART1_TX"),
    ], nets=[])
    # 型号来自 part
    prj.parts = [SimpleNamespace(designator="U1", parttype="STM32F401CCU6")]
    findings = check(prj, mcu_name="STM32F401CCU6")
    codes = {f.code for f in findings}
    assert "PIN_DATA_MISSING" not in codes
    # PA9 接 USART1_TX 是对的 → 不该报名实不符；PA0 接 ADC_IN 也是
    assert "NET_FUNC_MISMATCH" not in codes
