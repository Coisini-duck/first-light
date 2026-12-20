"""立项书承诺的三个反向案例，每条都要能跑出预期提示。

① 引脚复用冲突  ② 网络名与功能不符  ③ 多器件共用总线

为什么用测试而不是文档：反向检查最容易被"顺手改成不报错"——
某次重构把告警当噪声删掉，功能看起来更"顺"，但承诺的验证能力就没了。
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.checks import check, summarise          # noqa: E402
from first_light.parser.esch2 import Pin, Project       # noqa: E402


def _prj(*pins):
    return Project(parts=[], pins=list(pins), nets=[])


# ── ① 引脚复用冲突 ───────────────────────────────────────
def test_pin_conflict_detected():
    """同一个引脚被两个外设占用 —— 生成器必须报错，不能二选一糊过去。"""
    plan = SimpleNamespace(
        usarts=[SimpleNamespace(pins={"TX": "PA9"})],
        timers=[SimpleNamespace(pins={"CH2": "PA9"})],
        adcs=[], i2cs=[])
    fs = check(_prj(), "STM32F103C8", plan=plan)
    codes = [f.code for f in fs]
    assert "PIN_CONFLICT" in codes
    hit = [f for f in fs if f.code == "PIN_CONFLICT"][0]
    assert hit.level == "error"
    assert "PA9" in hit.target
    assert len(hit.evidence) == 2


def test_no_conflict_when_pins_distinct():
    plan = SimpleNamespace(
        usarts=[SimpleNamespace(pins={"TX": "PA9"})],
        timers=[SimpleNamespace(pins={"CH1": "PA0"})],
        adcs=[], i2cs=[])
    assert not [f for f in check(_prj(), "STM32F103C8", plan=plan)
                if f.code == "PIN_CONFLICT"]


# ── ② 网络名与功能不符 ───────────────────────────────────
def test_net_name_mismatch():
    """网络名写着 UART_TX，却接在只有定时器功能的 PA0 上。"""
    fs = check(_prj(Pin("U1", "10", semantic_name="PA0", net="UART3_TX")),
               "STM32F103C8")
    assert any(f.code == "NET_FUNC_MISMATCH" for f in fs)
    hit = [f for f in fs if f.code == "NET_FUNC_MISMATCH"][0]
    assert hit.level == "error"
    assert "UART" in hit.message


def test_net_name_matches_when_pin_supports_it():
    """PA9 本来就是 USART1_TX，不该报错。"""
    fs = check(_prj(Pin("U1", "1", semantic_name="PA9", net="UART1_TX")),
               "STM32F103C8")
    assert not [f for f in fs if f.code == "NET_FUNC_MISMATCH"]


def test_pwm_net_on_non_timer_pin():
    fs = check(_prj(Pin("U1", "2", semantic_name="PC13", net="PWM_LED")),
               "STM32F103C8")
    assert any(f.code == "NET_FUNC_MISMATCH" for f in fs)


# ── ③ 多器件共用总线 ─────────────────────────────────────
def test_bus_shared_across_devices():
    """两个器件位号挂同一条 I2C —— 合法，但地址必须人工确认。"""
    fs = check(_prj(
        Pin("U1", "1", semantic_name="PB6", net="EEPROM_SCL"),
        Pin("U2", "1", semantic_name="PB7", net="SENSOR_SDA")), "STM32F103C8")
    assert any(f.code == "BUS_SHARED" for f in fs)
    hit = [f for f in fs if f.code == "BUS_SHARED"][0]
    assert hit.level == "warn"          # 提醒，不是错误
    assert "U1" in str(hit.evidence) or "U1" in " ".join(
        f"{f.target}{f.message}" for f in fs)


def test_single_device_no_bus_warning():
    fs = check(_prj(
        Pin("U1", "1", semantic_name="PB6", net="EEPROM_SCL"),
        Pin("U1", "2", semantic_name="PB7", net="EEPROM_SDA")), "STM32F103C8")
    assert not [f for f in fs if f.code == "BUS_SHARED"]


# ── 干净工程不应有噪音 ───────────────────────────────────
def test_clean_board_has_no_findings():
    fs = check(_prj(
        Pin("U1", "1", semantic_name="PA9", net="UART1_TX"),
        Pin("U1", "2", semantic_name="PA10", net="UART1_RX"),
        Pin("U1", "3", semantic_name="PC13", net="LED"),
        Pin("U1", "4", semantic_name="PA0", net="KEY1"),
    ), "STM32F103C8")
    assert fs == [], f"干净板子不该报警：{[str(f) for f in fs]}"


def test_real_sample_has_no_false_alarm():
    """真板子上不许误报。第二轮接入时 PA10/PB6/PB7 被误判成「网络名不符」——
    原因是模型字段取错、功能表为空。这种"狼来了"比不检查更糟：
    用户看两次就学会忽略告警，真问题就会漏掉。"""
    from first_light.parser import load_pins_json
    prj = load_pins_json(str(ROOT / "samples" / "f103_diag" / "pins.json"))
    fs = check(prj, "STM32F103C8")
    assert fs == [], f"真板子误报：{[str(f) for f in fs]}"


def test_summary_renders():
    fs = check(_prj(Pin("U1", "10", semantic_name="PA0", net="UART3_TX")),
               "STM32F103C8")
    text = summarise(fs)
    assert "反向检查" in text and "NET_FUNC_MISMATCH" in text
    assert summarise([]) == "反向检查：未发现问题"

# ── ④ 多板工程检测（2026-12-20 加）─────────────────────────
def test_multi_board_two_mcus_flagged():
    """两个位号都像 MCU（各 ≥3 个端口脚）→ 判为多板工程。"""
    fs = check(_prj(
        Pin("U1", "1", semantic_name="PA9", net="UART1_TX"),
        Pin("U1", "2", semantic_name="PA10", net="UART1_RX"),
        Pin("U1", "3", semantic_name="PB6", net="I2C1_SCL"),
        Pin("U3", "1", semantic_name="PA9", net="UART1_TX"),
        Pin("U3", "2", semantic_name="PA10", net="UART1_RX"),
        Pin("U3", "3", semantic_name="PB7", net="I2C1_SDA")), "STM32F103C8")
    hit = [f for f in fs if f.code == "MULTI_BOARD"]
    assert hit and hit[0].level == "error"
    assert "U1" in " ".join(hit[0].evidence) and "U3" in " ".join(hit[0].evidence)


def test_two_i2c_slaves_are_not_multi_board():
    """单板上的 I2C 从设备（每个位号 1–2 个端口脚）不算多板 —— 陷阱 T05/T13 的教训。"""
    fs = check(_prj(
        Pin("U1", "1", semantic_name="PB6", net="EEPROM_SCL"),
        Pin("U1", "2", semantic_name="PB7", net="EEPROM_SDA"),
        Pin("U2", "3", semantic_name="PB6", net="SENSOR_SCL"),
        Pin("U2", "4", semantic_name="PB7", net="SENSOR_SDA")), "STM32F103C8")
    assert not [f for f in fs if f.code == "MULTI_BOARD"]


def test_multi_board_same_slot_different_pin_names_flagged():
    """同一位号同一脚号、两个不同引脚名 → 很可能是两块板各有一颗 U1。"""
    fs = check(_prj(
        Pin("U1", "10", semantic_name="PA0", net="X"),
        Pin("U1", "10", semantic_name="PB5", net="Y")), "STM32F103C8")
    assert any(f.code == "MULTI_BOARD" for f in fs)


def test_single_mcu_not_flagged_as_multi_board():
    fs = check(_prj(Pin("U1", "1", semantic_name="PA9", net="UART1_TX")), "STM32F103C8")
    assert not [f for f in fs if f.code == "MULTI_BOARD"]
