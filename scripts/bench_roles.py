#!/usr/bin/env python3
"""规则 vs 规则+大模型：引脚角色判定的对照实验。

为什么做这个
------------
"接了大模型"这句话本身没有说服力。要么给出**同一份测试集上的数字**，
要么就别声称模型有用。

测试集是自己标的（`LABELED`），标的是"这块脚驱动/读取/采样什么"，
不涉及具体参数，所以判定是客观的。里面刻意混了中英文两种命名，
因为国内工程的网络名大量用中文，而规则对中文完全失效。

用法::

    python scripts/bench_roles.py                    # 规则基线
    python scripts/bench_roles.py --provider deepseek  # 再跑一遍接模型的
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light.parser.esch2 import Pin              # noqa: E402
from first_light.pinmap import roles                  # noqa: E402
from first_light.pinmap.roles_llm import refine       # noqa: E402

# (网络名, 期望角色)
LABELED = [
    # 英文命名——规则的主场
    ("LED",              "GPIO_OUT"),
    ("LED_STATUS",       "GPIO_OUT"),
    ("MOTOR_EN",         "GPIO_OUT"),
    ("IMU_CS",           "GPIO_OUT"),
    ("IMU_MOSI",         "GPIO_OUT"),
    ("KEY_OK",           "GPIO_IN"),
    ("IMU_INT1",         "GPIO_IN"),
    ("VBAT_SENSE",       "ADC"),
    ("POT_1",            "ADC"),
    # 中文命名——规则的死区
    ("蜂鸣器",            "GPIO_OUT"),
    ("电源指示",          "GPIO_OUT"),
    ("继电器",            "GPIO_OUT"),
    ("呼吸灯",            "GPIO_OUT"),
    ("指示灯",            "GPIO_OUT"),
    ("风扇控制",          "GPIO_OUT"),
    ("舵机PWM",           "GPIO_OUT"),
    ("按键1",             "GPIO_IN"),
    ("限位开关",          "GPIO_IN"),
    ("光电传感器",        "GPIO_IN"),
    ("启动按钮",          "GPIO_IN"),
    ("编码器A相",         "GPIO_IN"),
    ("红外接收",          "GPIO_IN"),
    ("温度传感器",        "ADC"),
    ("电位器",            "ADC"),
]

# 模型角色 → 测试集期望值的对应（NC 视为"不该生成"，本集里没有）
_NORM = {"GPIO_OUT": "GPIO_OUT", "GPIO_IN": "GPIO_IN", "ADC": "ADC"}


def make_pins() -> list:
    return [Pin(designator="U1", number=str(i + 1), semantic_name=f"P{chr(65 + i // 16)}{i % 16}",
                net=net)
            for i, (net, _) in enumerate(LABELED)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default=None, help="给厂商名则再跑模型对照")
    ap.add_argument("--timeout", type=int, default=90)
    args = ap.parse_args()

    pins = make_pins()

    # ── 基线：纯规则 ────────────────────────────────────────────────
    rule_ok = 0
    rows = []
    for net, expect in LABELED:
        r = roles.classify(Pin(designator="U1", number="1",
                               semantic_name="PA0", net=net))
        got = _NORM.get(r.role, r.role)
        ok = got == expect
        rule_ok += ok
        rows.append((net, expect, got, ok, "rule"))

    print(f"纯规则：{rule_ok}/{len(LABELED)} = {rule_ok / len(LABELED):.1%}")

    # ── 对照：规则 + 模型（只处理规则 UNKNOWN 的）───────────────────
    llm_ok = None
    report = None
    if args.provider:
        refined, banned, report = refine(pins, provider=args.provider,
                                         timeout=args.timeout)
        by_net = {}
        for r in refined:
            by_net[r.net] = r
        llm_ok = 0
        rows = []
        for net, expect in LABELED:
            r = roles.classify(Pin(designator="U1", number="1",
                                   semantic_name="PA0", net=net))
            if r.role == "UNKNOWN" and net in by_net:
                got = _NORM.get(by_net[net].role, by_net[net].role)
                src = "llm"
            else:
                got = _NORM.get(r.role, r.role)
                src = "rule"
            ok = got == expect
            llm_ok += ok
            rows.append((net, expect, got, ok, src))
        print(f"规则+模型：{llm_ok}/{len(LABELED)} = {llm_ok / len(LABELED):.1%}")
        print(f"模型状态：{report.get('llm')}")
        print(f"规则判不出、交给模型的：{report.get('unknown_before')} 个")

    print()
    print("| 网络名 | 期望 | 判定 | 对不对 | 来源 |")
    print("|---|---|---|---|---|")
    for net, expect, got, ok, src in rows:
        print(f"| {net} | {expect} | {got} | {'✅' if ok else '❌'} | {src} |")

    if llm_ok is not None:
        print()
        print(f"提升：{rule_ok}/{len(LABELED)} → {llm_ok}/{len(LABELED)}"
              f"（+{llm_ok - rule_ok} 条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
