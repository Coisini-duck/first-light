"""LLM 层的测试：重点不是"模型聪明"，而是**模型挂了/胡说了会不会把代码搞坏**。

三条硬约束：
1. 模型失败 → 原样退回规则结果，不抛异常；
2. 模型不能推翻禁区（SWD 等），它只拿得到规则 UNKNOWN 的引脚；
3. 模型返回脏格式（带 markdown 围栏、带解释文字、角色名不合法）→ 丢弃该条，不猜。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light.parser.esch2 import Pin                           # noqa: E402
from first_light.pinmap import roles_llm                          # noqa: E402


def P(semantic, net):
    return Pin(designator="U1", number="1", semantic_name=semantic, net=net)


# ── 解析：脏回复不能把链路带崩 ─────────────────────────────────────────

def test_parse_plain_json():
    t = '[{"pin":"PA0","role":"GPIO_OUT","pull":"GPIO_NOPULL","why":"蜂鸣器"}]'
    d = roles_llm.parse_reply(t)
    assert d["PA0"]["role"] == "GPIO_OUT"


def test_parse_strips_markdown_fence():
    t = '```json\n[{"pin":"PA1","role":"GPIO_IN","pull":"GPIO_PULLUP","why":"按键"}]\n```'
    d = roles_llm.parse_reply(t)
    assert d["PA1"]["role"] == "GPIO_IN"
    assert d["PA1"]["pull"] == "GPIO_PULLUP"


def test_parse_tolerates_surrounding_prose():
    t = '好的，判断如下：\n[{"pin":"PA2","role":"ADC","why":"电位器"}]\n以上。'
    assert roles_llm.parse_reply(t)["PA2"]["role"] == "ADC"


def test_parse_rejects_unknown_role():
    t = '[{"pin":"PA0","role":"GPIO_AF","why":"SPI"}]'
    assert roles_llm.parse_reply(t) == {}


def test_parse_garbage_returns_empty():
    assert roles_llm.parse_reply("我不知道") == {}
    assert roles_llm.parse_reply("[{不完整") == {}
    assert roles_llm.parse_reply("") == {}


def test_invalid_pull_falls_back_to_role_default():
    t = '[{"pin":"PA0","role":"GPIO_IN","pull":"随便拉一下"}]'
    assert roles_llm.parse_reply(t)["PA0"]["pull"] == "GPIO_NOPULL"


# ── refine：降级与边界 ─────────────────────────────────────────────────

def test_refine_falls_back_when_model_raises():
    def boom(*a, **k):
        raise RuntimeError("402 余额不足")

    usable, banned, report = roles_llm.refine([P("PA0", "蜂鸣器")], chat_fn=boom)
    assert report["llm"].startswith("error")
    assert usable[0].role == "UNKNOWN"        # 退回规则结果，不猜
    assert usable[0].source == "rule"


def test_refine_falls_back_when_reply_unparsable():
    usable, _, report = roles_llm.refine([P("PA0", "蜂鸣器")],
                                         chat_fn=lambda *a, **k: "我不会")
    assert report["llm"].startswith("error")
    assert usable[0].role == "UNKNOWN"


def test_refine_applies_decision():
    reply = '[{"pin":"PA0","role":"GPIO_OUT","pull":"GPIO_NOPULL","why":"蜂鸣器是负载"}]'
    usable, banned, report = roles_llm.refine([P("PA0", "蜂鸣器")],
                                              chat_fn=lambda *a, **k: reply)
    assert report["llm"].startswith("ok")
    r = usable[0]
    assert r.role == "GPIO_OUT" and r.mode == "GPIO_MODE_OUTPUT_PP"
    assert r.source == "llm" and "蜂鸣器" in r.reason


def test_refine_drops_nc():
    reply = '[{"pin":"PA0","role":"NC","why":"未连接"}]'
    usable, _, _ = roles_llm.refine([P("PA0", "空脚")], chat_fn=lambda *a, **k: reply)
    assert usable == []


def test_refine_never_touches_banned_pins():
    """禁区引脚根本不会出现在提示里，模型也就无从改动。"""
    pins = [P("PA13/SWDIO", "SWDIO"), P("PA0", "蜂鸣器")]
    seen = {}

    def fake(provider, prompt, **k):
        seen["prompt"] = prompt
        return '[{"pin":"PA13","role":"GPIO_OUT","why":"想强行改"}]'

    usable, banned, _ = roles_llm.refine(pins, chat_fn=fake)
    assert "SWDIO" not in seen["prompt"]           # 没把禁区送出去
    assert len(banned) == 1 and banned[0].role == "SWD"
    assert all(r.semantic != "PA13/SWDIO" for r in usable)


def test_refine_skips_llm_when_nothing_unknown():
    def must_not_call(*a, **k):
        raise AssertionError("规则全能判时不该调模型，白花钱")

    usable, _, report = roles_llm.refine([P("PA0", "LED")], chat_fn=must_not_call)
    assert report["llm"] == "not-needed"
    assert len(usable) == 1


def test_prompt_contains_net_names():
    from first_light.pinmap.roles import classify
    p = roles_llm.build_prompt([classify(P("PA0", "蜂鸣器")),
                                classify(P("PA1", "按键1"))])
    assert "蜂鸣器" in p and "按键1" in p
    assert "PA0" in p and "PA1" in p
