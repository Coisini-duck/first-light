"""引脚角色判定测试。

核心不是"分得准不准"，而是**安全相关的判定必须是确定性的**：
调试口 / USB / 晶振 / BOOT / 电源 / 复位 这六类脚，任何情况下都不能被
生成成普通 GPIO——配错了板子会锁死或不起振，这不是风格问题。

2026-12-09 之前的实现只有一个正则（命中 LED|EN|CTRL|OUT|SIG 算输出），
在真实的 294 器件四层板上，18 个有网络的 MCU 引脚里判对了 0 个：
SWDIO/SWCLK 被配成 `GPIO_MODE_INPUT + PULLDOWN`，烧进去 SWD 下载口就废。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light import codegen                      # noqa: E402
from first_light.parser.esch2 import Pin            # noqa: E402
from first_light.pinmap import roles                # noqa: E402


def P(semantic, net, number="10", designator="U1"):
    return Pin(designator=designator, number=number, semantic_name=semantic, net=net)


# ── 禁区：这六类一条都不能漏 ────────────────────────────────────────────

@pytest.mark.parametrize("semantic,net,expect", [
    ("PA13/SWDIO", "SWDIO", "SWD"),
    ("PA14/SWCLK", "SWCLK", "SWD"),
    ("PB3/JTDO", "JTDO", "SWD"),
    ("PA11/USB1DM", "USB_DM", "USB"),
    ("PA12/USB1DP", "USB_DP", "USB"),
    ("OSC_IN/PD0", "OSC_IN", "OSC"),
    ("OSC_OUT/PD1", "OSC_OUT", "OSC"),
    ("PC14/OSC32IN", "OSC32_IN", "OSC"),
    ("PB2/BOOT1", "BOOT1", "BOOT"),
    ("BOOT0", "BOOT0", "BOOT"),
    ("NRST", "NRST", "RESET"),
    ("VBAT", "3V3", "POWER"),
    ("VSSA", "GND", "POWER"),
])
def test_reserved_pins_are_banned(semantic, net, expect):
    r = roles.classify(P(semantic, net))
    assert r.banned, f"{semantic}←{net} 应当被判为禁区，实际 {r.role}"
    assert r.role == expect
    assert r.reason, "禁区必须给出原因，否则注释里没法解释为什么跳过"


def test_banned_pins_never_emit_gpio_code():
    """生成的代码里，禁区引脚不能出现 HAL_GPIO_Init。"""
    pins = [P("PA13/SWDIO", "SWDIO", "34"), P("PA14/SWCLK", "SWCLK", "37"),
            P("PA0", "LED", "10")]
    code = codegen.emit_gpio_init(pins, mcu_name="STM32F103C8Tx")
    assert "GPIO_PIN_13" not in code
    assert "GPIO_PIN_14" not in code
    # 端口号取自语义名 PA0（不是 number 字段"10"）——硬编码「引脚号→端口」表是错的，
    # 不同封装排布不同，这条断言同时钉住了这个设计
    assert "GPIO_PIN_0;" in code
    assert "GPIO_PIN_10" not in code
    assert "禁区" in code and "锁死" in code


def test_reserved_survives_via_alias_not_just_net():
    """网络名写成 LED、但引脚本身是 PA13/SWDIO 时，也必须拦住。"""
    r = roles.classify(P("PA13/SWDIO", "LED"))
    assert r.banned and r.role == "SWD"


# ── 规则：常见命名 ─────────────────────────────────────────────────────

@pytest.mark.parametrize("net,expect_role", [
    ("LED", "GPIO_OUT"),
    ("LED_R", "GPIO_OUT"),
    ("MOTOR_EN", "GPIO_OUT"),
    ("BUZZER", "GPIO_OUT"),
    ("IMU_CS", "GPIO_OUT"),
    ("IMU_MOSI", "GPIO_OUT"),
    ("IMU_SCK", "GPIO_OUT"),
    ("KEY", "GPIO_IN"),
    ("BTN_START", "GPIO_IN"),
    ("IMU_INT1", "GPIO_IN"),
    ("POT_ADC", "ADC"),
])
def test_rule_classification(net, expect_role):
    r = roles.classify(P("PA0", net))
    assert r.role == expect_role, f"{net} → {r.role}（期望 {expect_role}）"


def test_key_gets_pullup_not_pulldown():
    """按键默认上拉：下拉会把常开按键读成常闭。"""
    r = roles.classify(P("PA0", "KEY"))
    assert r.pull == "GPIO_PULLUP"


def test_output_uses_push_pull():
    r = roles.classify(P("PA0", "LED"))
    assert r.mode == "GPIO_MODE_OUTPUT_PP"
    assert r.pull == "GPIO_NOPULL"


# ── 未定：中文/非标准命名，正是留给 LLM 的部分 ─────────────────────────

@pytest.mark.parametrize("net", ["蜂鸣器", "按键1", "电源指示", "CN3", "NET_12"])
def test_chinese_and_odd_names_are_unknown(net):
    r = roles.classify(P("PA0", net))
    assert r.role == "UNKNOWN", f"{net} 不该被规则硬猜"
    assert "未定" not in r.reason          # reason 描述状态，标注由生成器加


def test_unknown_still_generated_but_flagged():
    code = codegen.emit_gpio_init([P("PA0", "蜂鸣器")], mcu_name="STM32F103C8Tx")
    assert "GPIO_PIN_0" in code
    assert "未定" in code


# ── assign 的三分类 ────────────────────────────────────────────────────

def test_assign_splits_three_ways():
    pins = [P("PA0", "LED"), P("PA13/SWDIO", "SWDIO"), P("PA1", "蜂鸣器"),
            P("PA2", "")]                                  # 末位无网络名，不参与
    usable, banned, unknown = roles.assign(pins)
    assert len(banned) == 1 and banned[0].role == "SWD"
    assert len(unknown) == 1 and unknown[0].net == "蜂鸣器"
    assert len(usable) == 2                                # LED + 蜂鸣器


def test_assign_can_allow_banned_for_debug():
    pins = [P("PA13/SWDIO", "SWDIO")]
    usable, banned, _ = roles.assign(pins, allow_banned=True)
    assert banned == [] and len(usable) == 1


def test_summarize_is_stable():
    pins = [P("PA0", "LED"), P("PA1", "KEY")]
    usable, banned, unknown = roles.assign(pins)
    s = roles.summarize(usable)
    assert "GPIO_OUT" in s and "GPIO_IN" in s
