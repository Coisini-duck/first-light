#!/usr/bin/env python3
"""用**官方客户端**校验生成的 eprj3 工程（不开界面）。

为什么需要它：`easyeda-eprj3` 工具链的 `build.js` 自检只是它自己的规则，
和客户端 4.1.123 的 schema 并不等价——实测它产出的工程有 5 个必填字段缺失，
`build.js` 却报 0 error。只有 `lceda-pro format validate` 才代表客户端认不认。

用法::

    python scripts/verify_eprj3.py --dir <工程目录>

退出码：0 = 所有文件 0 error；1 = 有 error。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

DEFAULT_CLI = "E:/lceda-pro/lceda-pro.exe"


def run_validate(cli: str, path: str) -> dict:
    p = subprocess.run([cli, "format", "validate", path],
                       capture_output=True, text=True, timeout=180)
    out = p.stdout + p.stderr
    start = out.find('{"ok"')
    if start < 0:
        return {"ok": False, "raw": out[-400:]}
    try:
        # 客户端在 JSON 之后可能还有别的输出，只取第一个完整对象
        obj, _end = json.JSONDecoder().raw_decode(out[start:])
        return obj
    except json.JSONDecodeError:
        return {"ok": False, "raw": out[-400:]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help=".eprj3 工程目录")
    ap.add_argument("--cli", default=os.environ.get("LCEDA_CLI", DEFAULT_CLI))
    args = ap.parse_args()

    if not os.path.exists(args.cli):
        print(f"找不到客户端：{args.cli}（用 --cli 或环境变量 LCEDA_CLI 指定）")
        return 2

    files = []
    for root, _dirs, names in os.walk(args.dir):
        for n in names:
            if n.endswith((".epcb2", ".esch2", ".epan2")):
                files.append(os.path.join(root, n))

    if not files:
        print("目录里没有 .epcb2 / .esch2 / .epan2 文件")
        return 2

    bad = 0
    for f in sorted(files):
        res = run_validate(args.cli, f)
        name = os.path.basename(f)
        if not res.get("ok"):
            print(f"✗ {name}: 校验器无响应 {res.get('raw', '')[:120]}")
            bad += 1
            continue
        v = res["value"]
        s = v["summary"]
        flag = "✓" if s["error"] == 0 else "✗"
        if s["error"]:
            bad += 1
        print(f"{flag} {name}: error {s['error']} · warning {s['warning']} · info {s['info']}"
              f"  ({v['input']['records']} 条记录)")
        for prob in v["problems"]:
            if prob["severity"] == "error":
                print(f"    - {prob['code']}: {prob.get('message', '')[:90]}")

    print("-" * 60)
    print("全部通过" if bad == 0 else f"{bad} 个文件有 error")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
