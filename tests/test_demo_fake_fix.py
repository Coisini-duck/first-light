"""假修复陷阱：`scripts/demo_fake_fix.py` 的五档必须全对。

为什么钉这个：verify_fix 的判定很容易被"好心"改坏 —— 比如觉得 SUSPECT 太严就把它并进 PASS，
那「删掉中断函数」这种假修复就又能过。这组用例把它钉死。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_demo_fake_fix_five_verdicts():
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "demo_fake_fix.py")],
        capture_output=True, text=True, timeout=120,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    out = r.stdout
    for want in ("→ PASS", "→ SUSPECT", "→ NEW", "→ REMAINING"):
        assert want in out
    assert out.count("✅") == 5, out
    assert "❌" not in out
