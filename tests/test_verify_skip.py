"""没插板子时的验收行为：必须「跳过」，不能说「通过」。

这条锁的是一个很容易被改坏的口径：为了让人跑得通，有人会把无板分支改成
`return 1`（看起来是失败）或者干脆把上板项都标成 ✅（看起来全是绿的）。
两种改法都能让 CI 变绿，但前者吓人、后者骗人——所以用测试钉死。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import verify_all  # noqa: E402


def test_board_present_is_false_for_missing_port():
    """不存在的串口必须判成「没板子」，而不是抛异常。"""
    assert verify_all._board_present("COM_DOES_NOT_EXIST_99") is False


def test_skip_branch_reports_skip_not_pass(capsys):
    """无板分支：打印跳过、退出码 0、且绝不出现「9/9」。"""
    card = verify_all.Card()
    card.add("生成工程", True, "USART1")
    card.add("编译（0 告警）", True, "180,127 字节")

    code = verify_all._report_skip(card, "COM99")
    out = capsys.readouterr().out

    assert code == 0, "跳过不是失败，退出码应为 0"
    assert "跳过" in out
    assert "未检测到板子" in out
    assert "跳过 ≠ 通过" in out, "必须明确写出跳过不等于通过"

    # 已完成的项照常报
    assert "✅ 生成工程" in out
    assert "✅ 编译（0 告警）" in out

    # 绝不能出现「全绿」的假象
    assert "9/9" not in out
    assert "计分卡 2/2" not in out or "跳过" in out


def test_skip_branch_lists_board_checks_as_skipped(capsys):
    """上板那七项要逐项声明为跳过，不能沉默省略。"""
    card = verify_all.Card()
    code = verify_all._report_skip(card, "COM1")
    out = capsys.readouterr().out

    assert code == 0
    for item in ("烧录", "上电横幅", "PWM·ADC 自测", "回环", "波形", "I2C", "压测"):
        assert item in out, f"「{item}」没有在跳过清单里出现"
