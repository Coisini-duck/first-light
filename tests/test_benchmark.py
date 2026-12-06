"""T1 标准任务的判分测试（离线，不发网络）。"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))

import t1_gpio_mode as t1  # noqa: E402


PERFECT = '{"PC13": "output", "PA0": "input_pullup", "PA1": "analog", "PA9": "af_pushpull"}'


def test_task_has_ground_truth():
    assert len(t1.CASES) == 4
    for c in t1.CASES:
        assert c["answer"] in t1.ALLOWED
    # 答案不能重复，否则任务太容易
    assert len({c["answer"] for c in t1.CASES}) >= 3


def test_prompt_is_deterministic():
    """同一任务：prompt 必须每次都一样，否则厂商之间不可比。"""
    assert t1.build_prompt() == t1.build_prompt()
    for c in t1.CASES:
        assert c["pin"] in t1.build_prompt()


def test_perfect_reply_passes():
    r = t1.score(PERFECT)
    assert r["pass"] is True and r["score"] == "4/4"


def test_code_block_wrapper_is_stripped():
    r = t1.score("```json\n" + PERFECT + "\n```")
    assert r["pass"] is True


def test_chatty_reply_still_parsed():
    r = t1.score("好的，结果如下：\n" + PERFECT + "\n以上。")
    assert r["pass"] is True


def test_partial_reply_fails_but_records_which():
    bad = PERFECT.replace('"PA1": "analog"', '"PA1": "input"')
    r = t1.score(bad)
    assert r["pass"] is False
    assert r["score"] == "3/4"
    assert r["detail"]["PA1"]["ok"] is False
    assert r["detail"]["PA1"]["got"] == "input"


def test_case_and_space_tolerant():
    noisy = json.dumps({"PC13": " Output ", "PA0": "INPUT_PULLUP",
                        "PA1": "analog", "PA9": "af_pushpull"})
    assert t1.score(noisy)["score"] == "4/4"


def test_garbage_reply_is_zero_not_crash():
    r = t1.score("我不确定这是什么。")
    assert r["pass"] is False and r["score"] == "0/4"
    assert "无法解析" in r["error"]


def test_missing_pin_counts_as_wrong():
    r = t1.score('{"PC13": "output"}')
    assert r["score"] == "1/4"
    assert r["detail"]["PA0"]["got"] is None


def test_extra_keys_are_ignored():
    extra = json.dumps({"PC13": "output", "PA0": "input_pullup", "PA1": "analog",
                        "PA9": "af_pushpull", "PB5": "whatever"})
    assert t1.score(extra)["pass"] is True
