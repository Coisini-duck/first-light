"""五态（PASS / FAIL / RISK / UNKNOWN / NOT_APPLICABLE）的回归测试。

为什么要单独钉住"unknown"：
以前把「缺引脚功能表、名实核对跳过」写成 warn，读起来像"有点小问题"——
它其实是"**没查得了**"。这两件事的后续动作完全不同：
  FAIL=改设计   RISK=人工确认   UNKNOWN=去补数据/补工具，**不能当成通过**。
所以用测试把"缺数据 → UNKNOWN"钉死，防止哪天被"顺手"改回 warn。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.checks import Finding, check, state_of, states, summarise  # noqa: E402
from first_light.csrc import lint_files                                          # noqa: E402
from first_light.parser.esch2 import Pin, Project                                # noqa: E402


def _prj(*pins):
    return Project(parts=[], pins=list(pins), nets=[])


def test_state_mapping_is_three_to_three():
    assert state_of("error") == "FAIL"
    assert state_of("warn") == "RISK"
    assert state_of("unknown") == "UNKNOWN"
    assert state_of("whatever") == "UNKNOWN"     # 不认识的 level 一律按 UNKNOWN，不能默认通过


def test_states_counts_by_level():
    fs = [Finding("A", "error", "PA9", "x"),
          Finding("B", "warn", "PB6", "y"),
          Finding("C", "unknown", "PA0", "z")]
    assert states(fs) == {"FAIL": 1, "RISK": 1, "UNKNOWN": 1}


def test_missing_pin_map_is_unknown_not_warn():
    """没有引脚功能表的型号（2026-12-16 起 F401CC 已有表，改用 F401RE）：必须报 UNKNOWN，不是 RISK。"""
    fs = check(_prj(Pin("U1", "1", semantic_name="PA9", net="UART1_TX")), "STM32F401RE")
    hit = [f for f in fs if f.code == "PIN_DATA_MISSING"]
    assert hit, "缺功能表必须有一条 PIN_DATA_MISSING"
    assert hit[0].level == "unknown"
    assert str(hit[0]).startswith("?"), f"unknown 的标记应是 '?'：{hit[0]}"


def test_summarise_prints_three_states_and_warns_about_unknown():
    fs = check(_prj(Pin("U1", "1", semantic_name="PA9", net="UART1_TX")), "STM32F401RE")
    text = summarise(fs)
    assert "UNKNOWN" in text and "FAIL" in text and "RISK" in text
    assert "无 FAIL 不等于通过" in text


def test_summarise_with_no_unknown_has_no_note():
    fs = [Finding("NET_FUNC_MISMATCH", "error", "PC13", "x")]
    text = summarise(fs)
    assert "UNKNOWN" in text           # 会打印 0 UNKNOWN
    assert "无 FAIL 不等于通过" not in text


def test_csrc_missing_vector_table_is_unknown(tmp_path):
    p = tmp_path / "main.c"
    p.write_text("void WWDG_IRQHandler(void) {}\n", encoding="utf-8")
    fs = lint_files([p], family="g030")
    hit = [f for f in fs if f.code == "VECTOR_TABLE_MISSING"]
    assert hit and hit[0].level == "unknown"


def test_clean_zero_findings_is_pass_by_absence():
    """空 findings = 该查的都查了、没发现问题（PASS），不写 PASS 一行。"""
    assert summarise([]) == "反向检查：未发现问题"
