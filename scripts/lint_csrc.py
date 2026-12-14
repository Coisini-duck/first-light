#!/usr/bin/env python
"""源码纪律检查 CLI：`python scripts/lint_csrc.py <文件...> [--family f1]`

用法示例
--------
    python scripts/lint_csrc.py Core/Src/main.c Core/Src/gpio.c
    python scripts/lint_csrc.py --dir Core/Src --family f1
    python scripts/lint_csrc.py Core/Src --json

退出码：0 无 error（warn 不算失败）；1 存在 error；2 参数/读取问题。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.csrc import lint_files, summarise      # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="生成代码的源码级纪律检查")
    ap.add_argument("paths", nargs="*", help="C 源文件")
    ap.add_argument("--dir", help="递归检查目录下的 .c 文件")
    ap.add_argument("--family", default="f1", help="芯片家族：f1 / f4 / l0 / g0（默认 f1）")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    args = ap.parse_args(argv)

    files = [Path(p) for p in args.paths]
    if args.dir:
        files += sorted(Path(args.dir).rglob("*.c"))
    if not files:
        print("没有输入文件：给文件路径或 --dir", file=sys.stderr)
        return 2

    findings = lint_files(files, family=args.family)
    errs = [f for f in findings if f.level == "error"]

    if args.json:
        print(json.dumps({
            "family": args.family,
            "files": len(files),
            "errors": len(errs),
            "warnings": len(findings) - len(errs),
            "findings": [
                {"code": f.code, "level": f.level, "target": f.target,
                 "message": f.message, "evidence": f.evidence}
                for f in findings
            ],
        }, ensure_ascii=False, indent=2))
    else:
        print(summarise(findings))
        print(f"-- 检查文件 {len(files)}，错误 {len(errs)} --")
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
