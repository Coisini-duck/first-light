"""报告页（scripts/sweep.py 的 render）：首屏要有版本号 + 「已通过 N/M 项」进度，并明写未验证项。

2026-12-24 借鉴同赛道 ProbePilot 的报告页写法：
- 它首屏写「调试基线 · 已通过 1/8 项」+ 版本号 + 生成时间；
- 报告是评委唯一会打开的 HTML → 把这三样钉成测试，免得重渲染时弄丢。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import sweep  # noqa: E402


def _duty(duty, measured, hz=1000):
    return {"designed_hz": hz, "designed_duty": duty, "measured_duty": measured,
            "amp": 4090, "fs": 20333, "sysclk": 72, "wave": [1, 2, 3]}


def _freq(hz, measured):
    return {"designed_hz": hz, "designed_duty": 50, "measured_hz": measured,
            "fs": 20333, "sysclk": 72, "wave": [1, 2, 3]}


def test_render_has_version_and_passed_progress():
    html = sweep.render([_duty(20, 20), _duty(40, 41)], [_freq(100, 100)],
                        "2026-12-24 12:00")
    assert f"first-light v{sweep.FL_VERSION}" in html
    assert "已通过 3/3 项" in html


def test_render_counts_out_of_tolerance_as_not_passed():
    html = sweep.render([_duty(20, 25)], [_freq(100, 200)], "2026-12-24 12:00")
    assert "已通过 0/2 项" in html


def test_render_states_unverified_items():
    html = sweep.render([_duty(20, 20)], [_freq(100, 100)], "2026-12-24 12:00")
    assert "未验证（明写）" in html
    assert "F401 真板" in html and "testcases.md" in html
