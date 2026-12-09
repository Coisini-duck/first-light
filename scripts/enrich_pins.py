#!/usr/bin/env python3
"""把网表里的网络名合并进引脚表。

为什么需要这一步：
`read-pins.js` 从原理图读到的引脚**只有位号/引脚号/引脚名/坐标，没有网络名**——
网络是靠导线或网络标签表达的，不在引脚对象上。

而 `eda.sch_ManufactureData.getNetlistFile(name, 'Protel2')` 能导出**完整的 Protel 网表**，
里面有每个引脚连到哪个网络。本模块把两者按 (位号, 引脚号) 合并。

合并后生成器才能判断方向（LED/EN → 输出，KEY/ADC → 输入），
否则只能把引脚列进「无网络名，未生成」。

用法::

    python scripts/enrich_pins.py \\
        --pins samples/555_badge/pins.json \\
        --netlist samples/555_badge/badge4.net \\
        --out samples/555_badge/pins_with_net.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light.parser import load_netlist          # noqa: E402


def net_index(netlist_path: str) -> Dict[Tuple[str, str], str]:
    """网表 → {(位号, 引脚号): 网络名}。"""
    prj = load_netlist(netlist_path)
    return {(p.designator, str(p.number)): p.net
            for p in prj.pins if p.net}


def enrich(rows: List[dict], index: Dict[Tuple[str, str], str]) -> Tuple[List[dict], int]:
    """把网络名写进引脚行；返回 (新行列表, 命中数)。不改动已有 net 非空的行。"""
    hit = 0
    out = []
    for r in rows:
        r = dict(r)
        if not r.get("net"):
            k = (str(r.get("ref", "")), str(r.get("pin", "")))
            if k in index:
                r["net"] = index[k]
                hit += 1
        out.append(r)
    return out, hit


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pins", required=True)
    ap.add_argument("--netlist", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    rows = json.loads(Path(args.pins).read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        print("pins 文件顶层应当是数组")
        return 2

    idx = net_index(args.netlist)
    merged, hit = enrich(rows, idx)

    Path(args.out).write_text(json.dumps(merged, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    total_net = sum(1 for r in merged if r.get("net"))
    print(f"网表网络数: {len(idx)}")
    print(f"引脚行数:   {len(merged)}")
    print(f"本次命中:   {hit}")
    print(f"合并后带网络: {total_net} / {len(merged)}")
    print(f"已写入 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
