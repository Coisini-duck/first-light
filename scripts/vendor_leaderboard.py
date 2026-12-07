# -*- coding: utf-8 -*-
"""从 docs/verified/*.json 生成厂商加分表。

**唯一的数据来源是验证记录文件**，不是 README 里手写的表格——
赛制说「以提交作品时的验证记录为准」，那就让记录自己说话。

用法::

    python scripts/vendor_leaderboard.py          # 打印
    python scripts/vendor_leaderboard.py --md     # 输出 markdown 表格（贴进 README）
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERIFIED_DIR = ROOT / "docs" / "verified"

# 聚合平台：代理别家模型，**不计入厂商数**（2026-12-07 用户确认口径）。
# 记录保留，只用来证明适配层通用；不进加分表的分母也不进分子。
PLATFORMS = {"siliconflow"}


def load() -> tuple[list[dict], list[str]]:
    ok, problems = [], []
    if not VERIFIED_DIR.is_dir():
        return ok, problems
    for f in sorted(VERIFIED_DIR.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            problems.append(f"{f.name}: JSON 损坏（{e}）")
            continue
        if d.get("task") != "T1-gpio-mode":
            problems.append(f"{f.name}: 任务不是 T1-gpio-mode（{d.get('task')}）")
            continue
        if d.get("pass"):
            ok.append(d)
        else:
            problems.append(f"{f.name}: {d.get('score')} 未通过")
    return ok, problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", action="store_true")
    args = ap.parse_args()

    ok, problems = load()

    if args.md:
        print("| 厂商 | 模型 | 任务 | 结果 |")
        print("|---|---|---|---|")
        for d in ok:
            if d["provider"] in PLATFORMS:
                continue
            print(f"| {d['provider']} | `{d['model']}` | {d['task']} | ✅ {d['score']} |")
        vendors = [d for d in ok if d["provider"] not in PLATFORMS]
        print(f"\n**实测通过厂商 {len(vendors)} 家**（聚合平台不计入）")
        return 0

    vendors = [d for d in ok if d["provider"] not in PLATFORMS]
    platforms = [d for d in ok if d["provider"] in PLATFORMS]
    print(f"实测通过厂商：{len(vendors)} 家")
    for d in vendors:
        print(f"  ✅ {d['provider']:12s} {d['model']:30s} {d['score']}")
    if platforms:
        print(f"\n聚合平台 {len(platforms)} 家 —— **不计入厂商数**，仅证明适配层通用：")
        for d in platforms:
            print(f"  · {d['provider']:12s} {d['model']:30s} {d['score']}")
    if problems:
        print(f"\n未通过 / 记录有问题：{len(problems)} 项")
        for p in problems:
            print(f"  ❌ {p}")
    if not ok:
        print("\n还没有任何验证记录。跑：")
        print("  PYTHONPATH=src python benchmarks/t1_gpio_mode.py --provider deepseek")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
