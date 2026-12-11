"""闭环的可复现部分：需求解析 + 故障注入。

上板那一段不在这里测（要真硬件），但**注入必须真的改变代码**——
否则闭环会"永远通过"，证明不了任何事。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import workflow                             # noqa: E402

SAMPLE_MAIN = """
  htim2.Init.Prescaler = 1;
  HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_1);
"""


@pytest.mark.parametrize("text,hz,duty", [
    ("1 kHz、占空比 50%", 1000, 50),
    ("2.5 kHz 40%", 2500, 40),
    ("10000 Hz 占空比 30%", 10000, 30),
    ("随便来一个", 1000, 50),
])
def test_parse_requirement(text, hz, duty):
    cfg = workflow.parse_requirement(text)
    assert cfg["pwm_hz"] == hz and cfg["pwm_duty"] == duty


def test_parse_clamps_out_of_range():
    assert workflow.parse_requirement("99 kHz 95%")["pwm_hz"] == 10000
    assert workflow.parse_requirement("1 kHz 95%")["pwm_duty"] == 90


def test_injection_stuck_pwm_changes_code():
    out = workflow.INJECTIONS["stuck_pwm"]["apply"](SAMPLE_MAIN)
    assert out != SAMPLE_MAIN
    assert "INJECTED" in out
    assert "\n  HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_1);" not in out


def test_injection_wrong_psc_doubles_prescaler():
    out = workflow.INJECTIONS["wrong_psc"]["apply"](SAMPLE_MAIN)
    assert out != SAMPLE_MAIN
    assert "htim2.Init.Prescaler = 3;" in out      # 1*2+1


def test_every_injection_declares_expectation():
    for name, spec in workflow.INJECTIONS.items():
        assert spec["desc"] and spec["expect"], name
        assert callable(spec["apply"]), name


def test_unmatched_injection_would_be_caught():
    """注入没改变代码时必须报错，否则闭环会假通过。"""
    with pytest.raises(AssertionError):
        before = "完全无关的内容"
        after = workflow.INJECTIONS["stuck_pwm"]["apply"](before)
        assert after != before
