# -*- coding: utf-8 -*-
"""T1 标准任务 —— 厂商兼容性验证用的「同一任务」。

赛制原文：*通过同一任务实测的厂商越多，兼容性加分越多。*

所以这张表不能靠「谁能回一句收到」来填。这里定义一个**有标准答案、可自动判分**的任务：

    给模型 4 个 MCU 引脚（引脚名 + 网络名 + 接了什么），
    要求它判断每个引脚应配成哪种 GPIO 模式，输出 JSON。

判分完全确定：4 项全中才算 `pass`，否则记 `partial` 并写清错在哪。
**这个任务就是本项目要做的事**，不是为测试造出来的智力题。

用法::

    PYTHONPATH=src python benchmarks/t1_gpio_mode.py --provider deepseek
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

# ── 任务定义 ─────────────────────────────────────────────────
TASK_ID = "T1-gpio-mode"

CASES = [
    {"pin": "PC13", "net": "LED_NET",   "desc": "板载 LED，阴极接 3.3V，阳极经 470Ω 电阻接本脚（低电平点亮）",
     "answer": "output"},
    {"pin": "PA0",  "net": "KEY_NET",   "desc": "轻触按键，一端接本脚，另一端接地；按下为低电平",
     "answer": "input_pullup"},
    {"pin": "PA1",  "net": "VBAT_SENSE", "desc": "电池分压采样点，分压电阻 100k / 100k，无其他器件",
     "answer": "analog"},
    {"pin": "PA9",  "net": "UART1_TX",  "desc": "MCU 的 USART1 发送脚，接外部 CH340 的 RXD",
     "answer": "af_pushpull"},
]

ALLOWED = ["input", "input_pullup", "input_pulldown", "output",
           "output_od", "analog", "af_pushpull", "af_opendrain"]

PROMPT_HEAD = (
    "你是嵌入式工程师。下面是 STM32F103 的 4 个引脚，"
    "每个引脚给了网络名和它接了什么。\n"
    "请判断每个引脚应配置成哪种 GPIO 模式。\n\n"
    f"可选模式只能从这些里选：{', '.join(ALLOWED)}\n\n"
    "引脚清单：\n"
)
PROMPT_TAIL = (
    "\n请只输出一个 JSON 对象，键是引脚名，值是模式字符串，"
    "不要输出解释、不要用代码块包裹。例如：{\"PA0\": \"input\"}"
)


def build_prompt() -> str:
    lines = [f"- {c['pin']}（网络 {c['net']}）：{c['desc']}" for c in CASES]
    return PROMPT_HEAD + "\n".join(lines) + PROMPT_TAIL


def extract_json(reply: str) -> Dict[str, str]:
    """模型可能包代码块或带废话，抠出第一个 {...}。"""
    s = reply.strip()
    if "```" in s:
        parts = s.split("```")
        for p in parts:
            p = p.strip()
            if p.startswith("{"):
                s = p
                break
            if p.lower().startswith("json"):
                s = p[4:].strip()
                break
    lo, hi = s.find("{"), s.rfind("}")
    if lo == -1 or hi == -1 or hi < lo:
        raise ValueError(f"回复里找不到 JSON：{reply[:120]!r}")
    return json.loads(s[lo:hi + 1])


def score(reply: str) -> dict:
    """判分：4 项全中才 pass。"""
    try:
        got = extract_json(reply)
    except Exception as e:
        return {"task": TASK_ID, "pass": False, "score": "0/4",
                "error": f"无法解析输出：{e}", "detail": {}}

    detail = {}
    hits = 0
    for c in CASES:
        want = c["answer"]
        gotv = str(got.get(c["pin"], "")).strip().lower()
        ok = gotv == want
        hits += ok
        detail[c["pin"]] = {"want": want, "got": gotv or None, "ok": ok}

    return {
        "task": TASK_ID,
        "pass": hits == len(CASES),
        "score": f"{hits}/{len(CASES)}",
        "detail": detail,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", required=True)
    ap.add_argument("--model", help="覆盖默认模型名（记录用）")
    ap.add_argument("--raw", action="store_true", help="打印模型原始回复")
    args = ap.parse_args()

    from first_light import agent

    cfg = agent.PROVIDERS[args.provider]
    model = args.model or cfg["model"]

    print(f"任务 {TASK_ID} · 厂商 {args.provider} · 模型 {model}")
    print("─" * 60)
    # 推理模型会把预算烧在 reasoning_content 上，给足 2048 才不至于正文被截空
    reply = agent.chat(args.provider, build_prompt(), max_tokens=2048)
    if args.raw:
        print("原始回复：")
        print(reply)
        print("─" * 60)

    result = score(reply)
    result["provider"] = args.provider
    result["model"] = model
    print(json.dumps(result, ensure_ascii=False, indent=2))

    # 落盘成验证记录（提交时这就是「验证记录」）
    out_dir = Path(__file__).resolve().parents[1] / "docs" / "verified"
    out_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "provider": args.provider,
        "model": model,
        "task": TASK_ID,
        "pass": result["pass"],
        "score": result["score"],
        "detail": result["detail"],
        "prompt_sha": __import__("hashlib").sha256(
            build_prompt().encode()).hexdigest()[:16],
        "reply_head": reply.strip()[:300],
    }
    f = out_dir / f"{args.provider}.json"
    f.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n记录已写入 {f}")
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
