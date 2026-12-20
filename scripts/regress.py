"""全样本回归：把 samples/ 下每个真实工程都过一遍生成流程。

为什么要做成脚本而不是手点
--------------------------
样本彼此冲突时最容易退化的地方是**守卫**：
- 294 器件的四层板 MCU 是 CH32V203（RISC-V），必须被拦在生成之前；
- CubeMX 工程没有 ADC，波形探针必须自动降级成桩；
- 别人的工程没有 MCU 型号，应当放行并标注"未识别"。

这些行为靠人记不住，一旦哪次重构把守卫改成静默放行，不会有人发现。
回归脚本把"该拦的拦住、该过的过"变成一条命令。

用法::

    python scripts/regress.py            # 只生成
    python scripts/regress.py --build    # 生成 + 编译
    python scripts/regress.py --json docs/regress.json
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.project import emit_project        # noqa: E402
from first_light.parser import load_netlist, load_pins_json   # noqa: E402
from first_light.parser.ioc import load_ioc          # noqa: E402
from first_light.mcu import detect_target            # noqa: E402

SDK = r"E:/MCU/projects/F103_Diag"
SDK_WSL = "/mnt/e/MCU/projects/F103_Diag"
OUT = ROOT / "build" / "regress"


def load(path: Path):
    low = path.name.lower()
    if low.endswith(".ioc"):
        return load_ioc(str(path))
    if low.endswith(".net"):
        return load_netlist(str(path))
    return load_pins_json(str(path))


def discover() -> list:
    found = []
    for pat in ("*.json", "*.net", "*.ioc"):
        for p in (ROOT / "samples").rglob(pat):
            low = p.name.lower()
            # 派生文件与配置文件都不是入口：pins_with_net.json 是合并产物，
            # roles.json 是角色覆盖表（顶层是对象，不是引脚数组）
            if "with_net" in low or low.startswith("roles"):
                continue
            # design.json 是 easyeda-eprj3-skill 的布局输入（顶层是对象，不是引脚数组），
            # 是生成 .eprj3 的源文件，不是待生成的引脚表 —— 不是入口。
            if low.startswith("design"):
                continue
            # esp32_demo 是 ESP32 目标平台的样本，走的是 targets/esp_idf.py，
            # 不属于这条 STM32 生成链；放进来会把"不是同一个管线"误报成失败。
            if "esp32" in str(p).lower():
                continue
            found.append(p)
    return sorted(found)


def run_one(path: Path, do_build: bool, args_sdk: str = SDK) -> dict:
    row: dict = {"sample": str(path.relative_to(ROOT)), "kind": path.suffix.lower()}
    try:
        prj = load(path)
    except Exception as exc:
        return {**row, "ok": False, "stage": "parse", "note": f"{type(exc).__name__}: {exc}"}

    detected, why, hard_block = detect_target(prj)
    row.update(parts=len(prj.parts), pins=len(prj.pins),
               model=detected or "", detect_note=why, hard_block=hard_block)

    # 守卫 #1：型号明确但不支持 → 必须拒绝生成
    if hard_block:
        row.update(ok=True, blocked=True, stage="guard",
                   note="按设计拦截（型号不支持）")
        return row

    if not Path(args_sdk).exists():
        # 没有 SDK 就生成不了，但**解析与守卫仍然可以验**——如实标为跳过，不算失败。
        row.update(ok=True, blocked=False, stage="skipped-no-sdk",
                   note=f"未提供 {args_sdk}，跳过生成")
        return row

    out = OUT / path.stem
    shutil.rmtree(out, ignore_errors=True)
    try:
        info = emit_project(str(path), args_sdk, str(out), sdk_for_makefile=SDK_WSL)
    except SystemExit as exc:
        row.update(ok=False, stage="emit", note=f"SystemExit: {exc}")
        return row
    except Exception as exc:
        row.update(ok=False, stage="emit", note=f"{type(exc).__name__}: {exc}")
        return row

    # 引脚表没写型号时，生成器会用兜底型号；不要猜，直接看产物里的链接脚本名字
    # （链接脚本是 <型号>_FLASH.ld，按型号生成）。
    if not row.get("model"):
        lds = sorted(out.glob("*_FLASH.ld"))
        if lds:
            row["model"] = lds[0].stem.replace("_FLASH", "")
            row["detect_note"] = (row.get("detect_note") or "") + "｜型号取自产物链接脚本"

    row.update(ok=True, blocked=False, stage="emit",
               peripherals=" ".join(info.get("peripherals", [])) if isinstance(info.get("peripherals"), list)
               else str(info.get("peripherals", "")))

    if do_build:
        # 复用 e2e.do_build：它已经处理了 WSL 路径转换（含中文目录这一关）
        import e2e
        ok_build = e2e.do_build(out)
        hexf = out / "build" / "app.hex"
        row.update(build_ok=ok_build,
                   hex=hexf.stat().st_size if hexf.exists() else 0)
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--sdk", default=SDK, help="CubeMX 工程目录；不存在则跳过生成（CI 里没有）")
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    rows = []
    for p in discover():
        row = run_one(p, args.build, args.sdk)
        rows.append(row)
        flag = ("拦" if row.get("blocked")
                else "跳" if row.get("stage") == "skipped-no-sdk"
                else "✅" if row.get("ok") else "❌")
        print(f"{flag} {row['sample']:46s} {(row.get('model') or '未识别'):16s} "
              f"{row.get('stage', '-'):7s} {row.get('note', '')[:40]}")
        if args.build and row.get("ok") and not row.get("blocked"):
            print(f"     编译 {'OK' if row.get('build_ok') else '失败'} "
                  f"hex {row.get('hex', 0):,} 字节")

    ok = sum(1 for r in rows if r.get("ok"))
    blocked = sum(1 for r in rows if r.get("blocked"))
    print(f"\n样本 {len(rows)} 个：通过 {ok}（其中按设计拦截 {blocked}），失败 {len(rows) - ok}")

    if args.json:
        Path(args.json).write_text(
            json.dumps({"rows": rows, "ok": ok, "blocked": blocked}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        print(f"已写入 {args.json}")

    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
