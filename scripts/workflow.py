"""完整闭环：一句需求 → 生成 → 上板 → 实测 → 归因 → 修 → 复跑。

和 `agent_loop.py` 的区别
------------------------
`agent_loop` 是"让模型决定要不要改参数"；这里是**可复现的工程闭环**：
每一步都留痕（`logs/workflow_<时间>.json`），任何一步失败都带着原始输出停下，
并且**归因决定了修复动作的性质**——
`GEN` 只能改代码，`PARAM` 才允许改数字，`HW` 什么都不改。

为什么要有故障注入
------------------
一个"永远通过"的闭环证明不了任何事。`--inject` 会在**生成出来的代码上**做一次单点破坏
（不是改生成器本身），复现真实生成器 bug 的表现，然后验证：
    它能不能自己发现?  → 归因对不对?  → 会不会错误地靠调参数蒙过去?

用法::

    python scripts/workflow.py --需求 "1 kHz、占空比 50%" --port COM9
    python scripts/workflow.py --需求 "1 kHz、占空比 50%" --inject stuck_pwm --port COM9
    python scripts/workflow.py --需求 "1 kHz、占空比 50%" --no-board      # 只到编译
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from first_light.diagnose import diagnose                # noqa: E402
from first_light.project import emit_project             # noqa: E402
import e2e                                               # noqa: E402

PINS = str(ROOT / "samples" / "f103_diag" / "pins.json")
SDK = r"E:/MCU/projects/F103_Diag"
SDK_WSL = "/mnt/e/MCU/projects/F103_Diag"
OUT = ROOT / "build" / "workflow"
LOGS = ROOT / "logs" / "workflow"

# ── 故障注入：只在**生成物**上动手，模拟生成器 bug 的表现 ──────────────
INJECTIONS = {
    "stuck_pwm": {
        "desc": "PWM 从未启动（等价于 HAL_TIM_PWM_Start 被注释掉）",
        "expect": "amp≈0，归因为 GEN",
        "apply": lambda t: t.replace(
            "  HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_1);",
            "  /* INJECTED: HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_1); */"),
    },
    "wrong_psc": {
        "desc": "定时器预分频写大一倍，PWM 频率变成一半",
        "expect": "measured ≈ design/2，归因为 GEN",
        "apply": lambda t: re.sub(r"htim2\.Init\.Prescaler = (\d+);",
                                  lambda m: f"htim2.Init.Prescaler = {int(m.group(1)) * 2 + 1};", t, count=1),
    },
}


def parse_requirement(text: str) -> dict:
    """从中文需求里取频率与占空比。**确定性解析**，不依赖模型，保证可复现。"""
    hz = 1000
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|K)?\s*[hH]z", text)
    if m:
        hz = int(float(m.group(1)) * (1000 if m.group(2) else 1))
    duty = 50
    m = re.search(r"(\d+)\s*%", text)
    if m:
        duty = int(m.group(1))
    return {"pwm_hz": max(100, min(10000, hz)), "pwm_duty": max(10, min(90, duty))}


def step(no: int, title: str) -> None:
    print(f"\n[{no}] {title}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--需求", dest="req", required=True)
    ap.add_argument("--inject", default="", choices=["", *INJECTIONS])
    ap.add_argument("--port", default="COM9")
    ap.add_argument("--no-board", action="store_true", help="不烧板子，只到编译")
    args = ap.parse_args()

    cfg = parse_requirement(args.req)
    trace = {"requirement": args.req, "config": cfg, "inject": args.inject,
             "started": time.strftime("%Y-%m-%d %H:%M:%S"), "rounds": []}
    print(f"需求：{args.req}")
    print(f"解析：{cfg['pwm_hz']} Hz / {cfg['pwm_duty']}%（确定性解析，不经模型）")
    if args.inject:
        print(f"注入：{args.inject} — {INJECTIONS[args.inject]['desc']}")
        print(f"     预期：{INJECTIONS[args.inject]['expect']}")

    main_c = OUT / "Core" / "Src" / "main.c"
    backup = OUT / "Core" / "Src" / "main.c.orig"

    def build_and_flash(rnd: int) -> dict:
        step(2, "生成工程")
        shutil.rmtree(OUT, ignore_errors=True)
        emit_project(PINS, SDK, str(OUT), roles={"PA1": "ADC1_IN1"}, selftest=True,
                     pwm_freq=cfg["pwm_hz"], pwm_duty=cfg["pwm_duty"],
                     sdk_for_makefile=SDK_WSL)

        if args.inject:
            shutil.copy2(main_c, backup)
            before = main_c.read_text(encoding="utf-8")
            after = INJECTIONS[args.inject]["apply"](before)
            assert after != before, f"注入 {args.inject} 没有改变任何内容"
            main_c.write_text(after, encoding="utf-8", newline="\n")
            print(f"  已注入：{args.inject}")

        step(3, "编译")
        if not e2e.do_build(OUT):
            raise SystemExit("编译失败")
        hexf = OUT / "build" / "app.hex"
        print(f"  app.hex {hexf.stat().st_size:,} 字节")

        if args.no_board:
            return {"compile": "ok", "board": "skipped"}

        step(4, "烧录")
        if not e2e.do_flash(hexf):
            raise SystemExit("烧录失败")
        step(5, "上板自测")
        text = e2e.do_verify(args.port) or ""
        print("  " + (text.strip().splitlines()[-1] if text.strip() else "（无输出）"))
        m = re.search(r"SELFTEST design=(\d+)Hz/(\d+)% measured=(\d+)Hz/(\d+)% amp=(\d+)", text)
        fs = re.search(r"fs=(\d+)Hz", text)
        if not m:
            raise SystemExit("没读到自测行")
        return {"design_hz": int(m.group(1)), "design_duty": int(m.group(2)),
                "measured_hz": int(m.group(3)), "measured_duty": int(m.group(4)),
                "amp": int(m.group(5)), "fs_hz": int(fs.group(1)) if fs else 0}

    # ── 第 1 轮 ────────────────────────────────────────────
    step(1, "第 1 轮")
    res = build_and_flash(1)
    if args.no_board:
        trace["rounds"].append({"round": 1, "res": res})
        print("\n未上板：闭环止于编译（不编造实测值）")
        _save(trace)
        return 0

    diag = diagnose(res, cfg, fs_hz=res.get("fs_hz", 0))
    print(f"\n  归因：{diag}")
    for e in diag.evidence:
        print(f"        · {e}")
    print(f"        处置：{diag.fix}")
    trace["rounds"].append({"round": 1, "res": res,
                            "diag": {"kind": diag.kind, "cause": diag.cause,
                                     "fix": diag.fix, "evidence": diag.evidence}})

    if diag.kind == "OK":
        print("\n首轮达标，无需修复")
        _save(trace)
        return 0
    if diag.kind == "GEN" and not args.inject:
        print("\n⛔ 归因为 GEN 但本轮没有注入 —— 说明生成器真有 bug。不改参数，停下等人看。")
        _save(trace)
        return 3
    if diag.kind == "HW":
        print("\n⛔ 归因为 HW（板子/接线）—— 不动代码，请检查串口与供电。")
        _save(trace)
        return 4

    # ── 修复：GEN 只改代码（撤销注入 = 修生成器产物的等价动作）──
    step(6, "修复：还原被破坏的那一行（GEN 归因不调参数）")
    shutil.copy2(backup, main_c)
    print(f"  已还原 {main_c.name}")

    step(7, "第 2 轮：重新编译 → 烧录 → 自测")
    if not e2e.do_build(OUT):
        raise SystemExit("修复后编译失败")
    if not e2e.do_flash(OUT / "build" / "app.hex"):
        raise SystemExit("修复后烧录失败")
    text = e2e.do_verify(args.port) or ""
    m = re.search(r"SELFTEST design=(\d+)Hz/(\d+)% measured=(\d+)Hz/(\d+)% amp=(\d+)", text)
    if not m:
        raise SystemExit("修复后没读到自测行")
    res2 = {"design_hz": int(m.group(1)), "design_duty": int(m.group(2)),
            "measured_hz": int(m.group(3)), "measured_duty": int(m.group(4)),
            "amp": int(m.group(5))}
    diag2 = diagnose(res2, cfg)
    print("  " + (text.strip().splitlines()[-1] if text.strip() else ""))
    print(f"  归因：{diag2}")
    trace["rounds"].append({"round": 2, "res": res2,
                            "diag": {"kind": diag2.kind, "cause": diag2.cause}})

    ok = diag2.kind == "OK"
    print("\n=== 闭环结论 ===")
    print(f"  第 1 轮：{diag.kind} — {diag.cause}")
    print(f"  第 2 轮：{diag2.kind} — {diag2.cause}")
    print(f"  结果：{'✅ 修复后达标' if ok else '❌ 仍未达标'}")
    _save(trace)
    return 0 if ok else 5


def _save(trace: dict) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    p = LOGS / f"workflow_{time.strftime('%Y%m%d_%H%M%S')}.json"
    trace["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    p.write_text(json.dumps(trace, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n留痕：{p.relative_to(ROOT)}")


if __name__ == "__main__":
    raise SystemExit(main())
