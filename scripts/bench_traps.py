"""陷阱题集打分：把「检查能力」变成「考题」。

为什么换题而不是加题
--------------------
24 条方向判断题在 2026-12-11 的实测里 7 家全对（见 docs/cross_model.json），
已经没有区分度。继续加同类题是重复劳动。

真正难的是**辨矛盾**：名字和引脚对不上、脚是禁区、两个外设抢一个脚、
多器件共用总线、名字看着像东西其实是空脚。这四类恰好是本项目
`checks.py` 已经会拦的东西——把它们变成考题，既能评价模型，也能评价我们自己的规则。

两种解法共用一套题
------------------
    python scripts/bench_traps.py              # 规则基线（不调模型，零成本）
    python scripts/bench_traps.py --provider deepseek   # 未来接模型判

规则基线先立在这里的意义：**如果规则已经 8/8，模型就没必要上场**；
模型只有在规则做不到的地方才有价值。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.checks import check                      # noqa: E402
from first_light.parser.esch2 import Pin, Project         # noqa: E402

BENCH = ROOT / "docs" / "benchmark_traps.json"


def build(item: dict) -> Project:
    pins = [Pin(p.get("ref", "U1"), str(i + 1),
                semantic_name=p["name"], net=p.get("net", ""))
            for i, p in enumerate(item["pins"])]
    return Project(parts=[], pins=pins, nets=[])


def plan_of(item: dict):
    """把 JSON 里的简化 plan 变成 checks.check 认的形状。"""
    p = item.get("plan")
    if not p:
        return None
    ns = SimpleNamespace(usarts=[], timers=[], adcs=[], i2cs=[])
    for attr in ("usarts", "timers", "adcs", "i2cs"):
        setattr(ns, attr, [SimpleNamespace(pins=dict(x["pins"])) for x in p.get(attr, [])])
    return ns


def score_item(item: dict, findings: list) -> tuple:
    """返回 (是否得分, 说明)。"""
    errors = {f.code for f in findings if f.level == "error"}
    warns = {f.code for f in findings if f.level == "warn"}
    got = errors | warns

    if item.get("expect_none"):
        ok = not errors
        return ok, ("无 error 级误报" if ok else f"误报 {sorted(errors)}")

    want = set(item["expect"])
    missing = want - got
    extra = errors - want          # 多报的 error 级也算错
    ok = not missing and not extra
    bits = []
    if missing:
        bits.append(f"漏报 {sorted(missing)}")
    if extra:
        bits.append(f"多报 {sorted(extra)}")
    return ok, ("；".join(bits) if bits else "命中")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="", help="留空则只跑规则基线")
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    bench = json.loads(BENCH.read_text(encoding="utf-8"))
    items = bench["items"]
    print(f"陷阱题 {len(items)} 条，解法：{'规则 + 模型 ' + args.provider if args.provider else '纯规则'}\n")
    print(f"{'ID':<5}{'类别':<10}{'得分':<6}说明")
    print("-" * 60)

    results = []
    total = 0
    for item in items:
        prj = build(item)
        findings = check(prj, item["mcu"], plan=plan_of(item))
        ok, why = score_item(item, findings)
        total += ok
        results.append({"id": item["id"], "cat": item["cat"], "solve": ok, "why": why,
                        "got": [str(f) for f in findings]})
        print(f"{item['id']:<5}{item['cat']:<10}{'✅' if ok else '❌':<6}{why}")

    print("-" * 60)
    print(f"规则基线：{total}/{len(items)}")
    if args.provider:
        print("（模型判分尚未接入——需要先把题面与输出格式对齐，属于下一步）")

    if args.json:
        Path(args.json).write_text(json.dumps(
            {"solver": args.provider or "rules", "score": f"{total}/{len(items)}",
             "items": results}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"已写入 {args.json}")

    return 0 if total == len(items) else 1


if __name__ == "__main__":
    raise SystemExit(main())
