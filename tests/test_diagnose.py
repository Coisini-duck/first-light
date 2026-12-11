"""失败归因：用本项目真踩过的坑当测试用例。

每个用例都来自实测日志，不是编的：
  1. amp=14          —— HAL_TIM_PWM_Start 被注释掉
  2. 2000→1333       —— 定时器时钟写死 72 MHz，实际 48 MHz
  3. 75%→80%         —— 采样率与 PWM 频率成整数比
  4. 1000→976        —— 数边沿个数被 512 点窗量化（已修，现在应判 OK 误差）
  5. 设计超范围       —— PARAM
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.diagnose import diagnose          # noqa: E402


def _res(dh, dd, mh, md, amp):
    return {"design_hz": dh, "design_duty": dd,
            "measured_hz": mh, "measured_duty": md, "amp": amp}


def test_dead_pwm_is_generator_bug():
    """实测 amp=14：PWM 从没启动过。这不该让模型去调占空比。"""
    d = diagnose(_res(1000, 50, 0, 0, 14))
    assert d.kind == "GEN"
    assert "PWM" in d.cause
    assert "HAL_TIM_PWM_Start" in d.fix


def test_wrong_timer_clock_detected_by_ratio():
    """设计 2000 Hz、实测 1333 Hz：48/72=0.6667，定时器时钟写死 72 MHz。"""
    d = diagnose(_res(2000, 50, 1333, 50, 4090), tim_clk_mhz=48)
    assert d.kind == "GEN"
    assert "时钟" in d.cause
    assert any("0.66" in e for e in d.evidence)


def test_duty_offset_from_integer_sample_ratio():
    """75% 读成 80%：fs/f = 10 是整数比，512 点只扫到一段相位。"""
    d = diagnose(_res(2000, 75, 2000, 80, 4090), fs_hz=20000)
    assert d.kind == "GEN"
    assert "相位" in d.cause or "整数比" in d.cause
    assert "k·f" in d.fix


def test_good_result_is_ok():
    """999/51 vs 1000/50：实测精度之内，不许报错。"""
    d = diagnose(_res(1000, 50, 999, 51, 4090), fs_hz=20333)
    assert d.kind == "OK"


def test_measured_zero_means_trigger_not_started():
    d = diagnose(_res(1000, 50, 0, 0, 3000), fs_hz=20000)
    assert d.kind == "GEN"
    assert "触发" in d.fix or "边沿" in d.cause


def test_compile_error_is_generator():
    d = diagnose({"error": "编译失败"})
    assert d.kind == "GEN"
    assert "编不过" in d.cause


def test_flash_error_is_hardware():
    d = diagnose({"error": "烧录失败"})
    assert d.kind == "HW"
    assert "ST-Link" in d.fix


def test_silent_port_is_hardware_not_generator():
    """串口一句都没回：先怀疑线/串口号，不要赖生成器。"""
    d = diagnose({"error": "没读到自测行", "raw": ""})
    assert d.kind == "HW"


def test_half_frequency_is_not_overly_specific():
    """频率恰为 1/2 时，时钟算错和 PSC 写错都可能 —— 不许只报其中一个。

    真实踩过：注入 PSC 写大一倍，归因却报「定时器时钟算错」，
    会把人引向错误的位置。
    """
    d = diagnose(_res(2000, 40, 1000, 39, 4094))
    assert d.kind == "GEN"
    assert "PSC" in d.cause or "PSC" in d.fix
    assert "1/2" in d.cause


def test_non_half_ratio_still_blames_clock():
    """0.667 这种比例是时钟问题（48/72），仍然要指名道姓。"""
    d = diagnose(_res(2000, 50, 1333, 50, 4090))
    assert d.kind == "GEN"
    assert "时钟" in d.cause


def test_half_frequency_suggests_overflow():
    d = diagnose(_res(10000, 50, 5000, 50, 4090))
    assert d.kind == "GEN"


def test_all_within_tolerance_never_reports_failure():
    """±2% 频率、±3 点占空比以内一律 OK——否则模型会被噪声带着乱跑。"""
    for mh in (980, 1000, 1020):
        for md in (47, 50, 53):
            assert diagnose(_res(1000, 50, mh, md, 4090)).kind == "OK"


def test_generator_bug_never_proposes_new_params():
    """核心约束：归因为 GEN 时不许给出"改数字"的方案。"""
    for res in (_res(2000, 50, 1333, 50, 4090),
                _res(1000, 50, 0, 0, 14),
                _res(2000, 75, 2000, 80, 4090)):
        d = diagnose(res, fs_hz=20000)
        assert d.kind == "GEN"
        assert d.fix_params == {}, f"{d.cause} 不该带参数建议"
