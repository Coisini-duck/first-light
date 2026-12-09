"""时钟树推导 + 采样率选择。

这两块都是"配错了不报错、只是结果整体偏"的典型：
- 时钟配错 → 串口波特率、PWM 频率、ADC 采样率一起偏一个倍数；
- 采样率选错 → 占空比读数系统性偏（实测 75% 读成 80%、再读成 70%）。

所以它们必须有确定性的单元测试，而不是只靠上板看。
"""
from __future__ import annotations

import sys
from math import gcd
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light import clock                       # noqa: E402
from first_light.project import pick_sample_hz      # noqa: E402


# ── 时钟推导 ───────────────────────────────────────────────────────────

def test_max_clock_matches_handwritten_config():
    """72 MHz 的方案必须和原来手写的 ×9 / APB1÷2 / LATENCY_2 一致。"""
    p = clock.plan(72)
    assert p.pll_mul == 9
    assert p.sysclk_mhz == 72
    assert p.pclk1_mhz == 36          # APB1 上限 36
    assert p.apb2_div == 1
    assert p.latency == 2
    assert p.check() == []


@pytest.mark.parametrize("mhz,expect_mul,expect_lat", [(16, 2, 0), (24, 3, 0), (48, 6, 1)])
def test_other_clock_points(mhz, expect_mul, expect_lat):
    p = clock.plan(mhz)
    assert p.pll_mul == expect_mul
    assert p.latency == expect_lat
    assert p.check() == []


def test_apb1_never_exceeds_limit():
    for mhz in range(16, 73, 8):
        p = clock.plan(mhz)
        assert p.pclk1_mhz <= clock.APB1_MAX + 0.01, f"{mhz} MHz 时 APB1 超限"


def test_impossible_clock_is_rejected_not_silently_clamped():
    with pytest.raises(ValueError):
        clock.plan(100)
    with pytest.raises(ValueError):
        clock.plan(8)        # 低于 PLLMUL 下限，不能说"凑合用 16"


# ── 采样率选择 ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("f", [100, 500, 1000, 2000, 3000, 4000, 10000])
def test_sample_rate_sweeps_phase(f):
    """采样相位必须在一个 PWM 周期内均匀扫过，否则占空比读数会系统性偏。"""
    fs = pick_sample_hz(f)
    assert gcd(fs, f) == 1, "与 PWM 频率必须互质"
    # 相位步进（小数部分）要明显偏离 0/1，否则 512 点只扫过一小段相位
    step = (fs / f) % 1
    assert 0.2 < step < 0.8, f"f={f} 时相位步进 {step:.3f} 太靠近整数"


def test_sample_rate_near_target():
    for f in (1000, 2000):
        assert 18000 < pick_sample_hz(f) < 23000


def test_naive_coprime_is_not_enough():
    """留证据：20001 Hz 采 2000 Hz 虽然互质，但相位步进 0.0005，仍会偏 5%。"""
    assert gcd(20001, 2000) == 1
    step = (20001 / 2000) % 1
    assert step < 0.01
    assert pick_sample_hz(2000) != 20001


def test_sample_count_covers_periods():
    """低频时必须加采样点数：50 Hz 用固定 512 点只有 1.28 个周期，频率读成 0。"""
    from first_light.project import pick_sample_count
    for f in (50, 100, 500):
        fs = pick_sample_hz(f)
        n = pick_sample_count(f, fs)
        periods = n / fs * f
        assert periods >= 9.5, f"f={f} 时窗口只有 {periods:.1f} 个周期"
        assert n <= 8192, "点数上限要守住 RAM"


def test_sample_count_stays_small_at_normal_freq():
    from first_light.project import pick_sample_count
    fs = pick_sample_hz(1000)
    assert pick_sample_count(1000, fs) == 512
