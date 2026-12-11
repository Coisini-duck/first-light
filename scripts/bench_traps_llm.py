"""用模型解陷阱题集，和规则基线对比。

为什么这样问
------------
题集是「判断这张引脚表有没有问题」，正解是代码集合。所以不问模型"该怎么配"，
只问"哪里错了"——这样规则的错和模型的错是同一把尺子量的。

一次问一道会浪费 16 倍调用，所以**一次把 16 道题全发给同一家**，要它回一个
`[{"id":"T01","codes":[...]}]` 的数组。省调用，也顺带测它能不能在多题之间不串台。

用法::

    python scripts/bench_traps_llm.py --provider deepseek
    python scripts/bench_traps_llm.py                    # 所有有密钥的厂商
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from first_light import agent                  # noqa: E402
import bench_traps                             # noqa: E402

BENCH = ROOT / "docs" / "benchmark_traps.json"
OUT = ROOT / "docs" / "bench_traps_llm.json"

CODES = ["NET_FUNC_MISMATCH", "PIN_CONFLICT", "BUS_SHARED", "NONE"]

SYSTEM = (
    "你是嵌入式硬件评审。给你一张 MCU 引脚表，判断它有没有配错。"
    "只从下列代码里选，不要发明新的：\n"
    "NET_FUNC_MISMATCH — 网络名暗示的功能，这个引脚上并不存在\n"
    "PIN_CONFLICT — 同一个引脚被两个外设同时占用\n"
    "BUS_SHARED — 多个器件挂同一条总线（合法但要提醒）\n"
    "NONE — 没有任何问题\n"
    "没有任何问题时返回 [\"NONE\"]。只输出 JSON，不要解释。"
)


def build_prompt(items: list) -> str:
    lines = [
        "MCU：STM32F103C8（Cortex-M3，48 脚 LQFP）。",
        "请逐题判断，每题给一个 codes 数组。",
        "",
    ]
    for it in items:
        lines.append(f"### {it['id']}")
        for p in it["pins"]:
            ref = p.get("ref", "U1")
            lines.append(f"- {ref} pin {p['name']}  net={p.get('net','(空)')}")
        plan = it.get("plan")
        if plan:
            desc = []
            for k, v in plan.items():
                for grp in v:
                    pins = ", ".join(f"{a}={b}" for a, b in grp["pins"].items())
                    desc.append(f"{k}:{pins}")
            lines.append("已规划外设占用：" + "；".join(desc))
        lines.append("")
    lines.append("只输出数组：")
    lines.append('[{"id":"T01","codes":["..."]},{"id":"T02","codes":["..."]}]')
    return "\n".join(lines)


def parse_codes(reply: str) -> dict:
    """从回复里抠出 id→codes；解析失败返回 {}。"""
    m = re.search(r"\[[\s\S]*\]", reply or "")
    if not m:
        return {}
    try:
        data = json.loads(m.group(0))
    except Exception:
        return {}
    out = {}
    for row in data if isinstance(data, list) else []:
        if not isinstance(row, dict):
            continue
        tid = str(row.get("id", "")).strip().upper()
        codes = row.get("codes") or row.get("code") or []
        if isinstance(codes, str):
            codes = [codes]
        codes = {str(c).strip().upper() for c in codes}
        if tid:
            out[tid] = codes
    return out


def score(item: dict, codes: set) -> tuple:
    """与 bench_traps.score_item 同口径：漏报、多报都算错。"""
    codes = {c for c in codes if c in CODES}
    if item.get("expect_none"):
        bad = codes - {"NONE"}
        return (not bad), ("未报问题" if not bad else f"误报 {sorted(bad)}")
    want = set(item["expect"])
    got = codes - {"NONE"}
    missing, extra = want - got, got - want
    ok = not missing and not extra
    bits = []
    if missing:
        bits.append(f"漏报 {sorted(missing)}")
    if extra:
        bits.append(f"误报 {sorted(extra)}")
    return ok, ("命中" if ok else "；".join(bits))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", nargs="*", default=None)
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--max-tokens", type=int, default=6000)
    ap.add_argument("--repeat", type=int, default=1,
                    help="同一家跑几次取中位；采样敏感时用 3")
    args = ap.parse_args()

    bench = json.loads(BENCH.read_text(encoding="utf-8"))
    items = bench["items"]
    prompt = build_prompt(items)
    names = args.provider or [p for p, cfg in agent.PROVIDERS.items()
                              if agent._api_key(cfg["key_env"])]
    print(f"陷阱题 {len(items)} 条，厂商 {len(names)} 家，题面 {len(prompt)} 字\n")

    results = {}
    for p in names:
        runs, parsed_runs, errs = [], [], []
        for r in range(max(1, args.repeat)):
            print(f"  询问 {p} [{r+1}/{max(1, args.repeat)}] …", end=" ", flush=True)
            t0 = time.time()
            try:
                reply = agent.chat(p, prompt, system=SYSTEM,
                                   timeout=args.timeout, max_tokens=args.max_tokens)
                parsed = parse_codes(reply)
                err = "" if parsed else "回复无法解析成 JSON 数组"
            except Exception as exc:
                reply, parsed, err = "", {}, f"{type(exc).__name__}: {exc}"
            print(f"{'失败: ' + err[:30] if err else f'ok {len(parsed)} 条'}"
                  f"（{time.time()-t0:.1f}s）")
            if not err:
                parsed_runs.append(parsed)
                runs.append(sum(1 for it in items if score(it, parsed.get(it["id"], set()))[0]))
            else:
                errs.append(err)

        if not parsed_runs:
            results[p] = {"parsed": {}, "error": errs[-1] if errs else "无有效回复",
                          "runs": []}
            continue
        # 取中位那一轮作为代表（分数相同则取第一次）
        runs_sorted = sorted(runs)
        median_n = runs_sorted[len(runs_sorted) // 2]
        pick = parsed_runs[runs.index(median_n)]
        results[p] = {"parsed": pick, "error": "",
                      "runs": [f"{n}/{len(items)}" for n in runs],
                      "median": f"{median_n}/{len(items)}"}

    ok_providers = [p for p in names if not results[p]["error"]]
    if not ok_providers:
        print("\n没有一家解析成功，无法对比")
        return 1

    print("\n=== 逐题（✓对 ✗错 —未答）===")
    head = "题".ljust(6) + "期望".ljust(20) + "".join(p[:8].ljust(10) for p in ok_providers)
    print(head)
    per_item = {}
    for it in items:
        line = it["id"].ljust(6) + ("NONE" if it.get("expect_none") else
                                    ",".join(it["expect"])).ljust(20)
        per_item[it["id"]] = {}
        for p in ok_providers:
            codes = results[p]["parsed"].get(it["id"])
            if codes is None:
                line += "—".ljust(10)
                per_item[it["id"]][p] = None
                continue
            ok, why = score(it, codes)
            line += ("✓" if ok else "✗").ljust(10)
            per_item[it["id"]][p] = {"ok": ok, "why": why, "codes": sorted(codes)}
        print(line)

    print("\n=== 各家得分 ===")
    summary = {}
    for p in ok_providers:
        n = sum(1 for it in items
                if per_item[it["id"]][p] and per_item[it["id"]][p]["ok"])
        answered = sum(1 for it in items if per_item[it["id"]][p])
        summary[p] = {"score": f"{n}/{len(items)}", "answered": answered}
        if results[p].get("runs"):
            summary[p]["runs"] = results[p]["runs"]
            summary[p]["median"] = results[p].get("median", summary[p]["score"])
        extra = ("  各轮 " + " / ".join(results[p]["runs"])) if results[p].get("runs") else ""
        print(f"  {p:<12} {n}/{len(items)}  (作答 {answered}){extra}")

    print("\n=== 错在哪 ===")
    for it in items:
        bad = [(p, per_item[it["id"]][p]["why"]) for p in ok_providers
               if per_item[it["id"]][p] and not per_item[it["id"]][p]["ok"]]
        if bad:
            print(f"  {it['id']}（期望 {'NONE' if it.get('expect_none') else it['expect']}）")
            for p, why in bad:
                print(f"      {p}: {why}")

    # 合并而不是覆盖：分批跑（比如推理模型要单独调大预算）时，不能把上一批结果冲掉。
    prev = {}
    if OUT.exists():
        try:
            prev = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            prev = {}
    merged_summary = {**prev.get("summary", {}), **summary}
    merged_items = {}
    for it in items:
        merged_items[it["id"]] = {**prev.get("per_item", {}).get(it["id"], {}),
                                  **per_item[it["id"]]}
    merged_errors = {**prev.get("errors", {}),
                     **{p: results[p]["error"] for p in names if results[p]["error"]}}
    # 本次成功的厂商要从 errors 里剔除——否则"跑通了"和"上次失败"会同时留在记录里，
    # 同一份 JSON 自相矛盾。
    merged_errors = {k: v for k, v in merged_errors.items() if k not in ok_providers}
    OUT.write_text(json.dumps({
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        # 记下这次用的预算/超时：换一家跑、或隔一周复跑时，参数不同分数就不可比。
        "params": {"timeout_s": args.timeout, "max_tokens": args.max_tokens,
                   "items": len(items)},
        "providers": list(merged_summary.keys()),
        "summary": merged_summary,
        "per_item": merged_items,
        "errors": merged_errors,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n已写入 {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
