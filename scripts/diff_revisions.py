#!/usr/bin/env python3
"""改板回归：两版引脚表逐网络对比（revdiff）。

用法::

    export PYTHONPATH=src
    python scripts/diff_revisions.py --a samples/f103_diag/pins.json \\
                                     --b samples/f103_diag_revb/pins.json

    # 有漂移 → 退出码 1（可挂 CI / pre-commit）；无漂移 → 0
    # --json 出机器可读结果
    # --roles <roles.json> --out out/revb_init.c：顺手按 rev B 重新生成初始化

判定口径（见 src/first_light/revdiff.py）：
  moved / removed → DRIFT（改板后旧固件要重生成）
  只有 added     → PASS（加了新器件，旧接线没动）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.parser import load_pins_json  # noqa: E402
from first_light.revdiff import diff_pins, summarise  # noqa: E402


def _emit_code(prj_b, roles_path: Path, out_path: Path) -> None:
    """按 rev B 的引脚表 + roles 重新生成初始化代码。"""
    from first_light import codegen  # noqa: E402

    cfg = json.loads(roles_path.read_text(encoding="utf-8"))
    mcu = cfg["mcu"]
    roles = cfg["roles"]
    params = cfg.get("params", {})
    plan = codegen.detect(prj_b.pins, mcu, roles=roles)
    code = codegen.emit_gpio_init(prj_b.pins, mcu_name=mcu, exclude=codegen.claimed_pins(plan))
    code += "\n" + codegen.emit_peripherals(prj_b.pins, mcu_name=mcu, roles=roles, **params)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(code, encoding="utf-8")
    print(f"已按 rev B 重新生成：{out_path}（{len(code)} 字节）")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True, help="旧版 pins.json（改板前）")
    ap.add_argument("--b", required=True, help="新版 pins.json（改板后）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--roles", default=None, help="rev B 的 roles.json（配合 --out 重新生成）")
    ap.add_argument("--out", default=None, help="重新生成的代码写到这个文件")
    args = ap.parse_args()

    prj_a = load_pins_json(args.a)
    prj_b = load_pins_json(args.b)
    d = diff_pins(prj_a, prj_b)

    if args.json:
        print(json.dumps(d.as_dict(), ensure_ascii=False, indent=1))
    else:
        print(summarise(d))

    if args.roles:
        if not args.out:
            ap.error("--roles 需要配 --out")
        _emit_code(prj_b, Path(args.roles), Path(args.out))

    return 1 if d.drift else 0


if __name__ == "__main__":
    raise SystemExit(main())
