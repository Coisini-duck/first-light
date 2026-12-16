#!/usr/bin/env python
"""修复前后语义 Diff：`python scripts/verify_fix.py --before <旧目录> --after <新目录>`

用法示例
--------
    python scripts/verify_fix.py --before out/before --after out/after
    python scripts/verify_fix.py --before a.c --after b.c --json

退出码：0 = PASS；1 = 非 PASS（REMAINING / NEW / SUSPECT）；2 = 参数/读取问题。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.verify_fix import summarise_fix, verify_fix      # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="修复前后语义 Diff（告警归零 ≠ 修好了）")
    ap.add_argument("--before", required=True, help="修之前的源码目录或单个 .c 文件")
    ap.add_argument("--after", required=True, help="修之后的源码目录或单个 .c 文件")
    ap.add_argument("--family", default="f1", help="芯片家族：f1 / f4 / l0 / g0（默认 f1）")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    args = ap.parse_args(argv)

    for p in (args.before, args.after):
        if not Path(p).exists():
            print(f"路径不存在：{p}", file=sys.stderr)
            return 2

    res = verify_fix(args.before, args.after, family=args.family)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(summarise_fix(res))
    return 0 if res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
