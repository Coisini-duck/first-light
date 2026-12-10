"""Agent 闭环：一句中文需求 → 配置决策 → 生成 → 上板 → 自测 → 按实测结果自修正。

和之前那些脚本的区别
--------------------
前面的流程是「人给参数，工具照做」。这里把**决策**交给模型：
需求是自然语言（"我要 2.5 kHz、占空比 40% 的 PWM"），模型负责翻成生成器参数；
固件跑完把**实测值**回传，模型再判断达标没有、要不要改。

为什么要闭环而不是一次生成
--------------------------
生成器会算错（实测踩过：定时器时钟写死 72 MHz，48 MHz 下 2000 Hz 生成成 1333 Hz）。
如果只看"编译通过"，这个错永远发现不了；闭环的价值就是让**硬件回来打模型的脸**。

用法::

    python scripts/agent_loop.py --需求 "我要一个 2.5 kHz、占空比 40% 的 PWM，串口 115200"
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from first_light import agent                       # noqa: E402
from first_light.diagnose import diagnose           # noqa: E402
from first_light.project import emit_project        # noqa: E402
import e2e                                          # noqa: E402

PINS = str(ROOT / "samples" / "f103_diag" / "pins.json")
SDK = r"E:/MCU/projects/F103_Diag"
SDK_WSL = "/mnt/e/MCU/projects/F103_Diag"
OUT = str(ROOT / "build" / "agent_loop")

# 判达标的容差：频率 2%、占空比 3 个点（自测精度实测是 <0.1% / ≤2%）
TOL_FREQ = 0.02
TOL_DUTY = 3

SYS_SPEC = (
    "你是嵌入式配置助手。把用户的中文需求翻译成生成器参数。\n"
    "只输出一个 JSON 对象，不要解释、不要代码块。\n"
    '字段：{"pwm_hz": 整数, "pwm_duty": 整数, "baud": 整数, "why": "20字内理由"}\n'
    "限制：pwm_hz 100–10000；pwm_duty 10–90；baud 取 9600/19200/38400/57600/115200。"
)

SYS_FIX = (
    "你是嵌入式调试助手。工具按给定参数生成了固件，硬件实测与设计不符。\n"
    "判断这是「参数该改」还是「测量噪声可接受」，只输出 JSON：\n"
    '{"keep": true/false, "pwm_hz": 整数, "pwm_duty": 整数, "why": "20字内"}\n'
    "若误差在频率 2%、占空比 3 个点以内，必须 keep=true。"
)


def parse_json(text: str) -> dict:
    t = re.sub(r"```(?:json)?", "", text or "")
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        return {}
    try:
        return json.loads(t[i:j + 1])
    except Exception:
        return {}


def clamp(cfg: dict) -> dict:
    hz = int(cfg.get("pwm_hz", 1000))
    duty = int(cfg.get("pwm_duty", 50))
    baud = int(cfg.get("baud", 115200))
    return {
        "pwm_hz": max(100, min(10000, hz)),
        "pwm_duty": max(10, min(90, duty)),
        "baud": baud if baud in (9600, 19200, 38400, 57600, 115200) else 115200,
        "why": str(cfg.get("why", "")),
    }


def run_once(cfg: dict, provider: str, port: str) -> dict:
    """生成 → 编译 → 烧录 → 自测，返回实测结果。"""
    import shutil
    shutil.rmtree(OUT, ignore_errors=True)
    emit_project(PINS, SDK, OUT, roles={"PA1": "ADC1_IN1"}, selftest=True,
                 pwm_freq=cfg["pwm_hz"], pwm_duty=cfg["pwm_duty"],
                 sdk_for_makefile=SDK_WSL)
    out = Path(OUT)
    if not e2e.do_build(out):
        return {"error": "编译失败"}
    if not e2e.do_flash(out / "build" / "app.hex"):
        return {"error": "烧录失败"}
    text = e2e.do_verify(port)
    m = re.search(r"SELFTEST design=(\d+)Hz/(\d+)% measured=(\d+)Hz/(\d+)% amp=(\d+)", text or "")
    fs_m = re.search(r"fs=(\d+)Hz", text or "")
    if not m:
        return {"error": "没读到自测行", "raw": (text or "")[:200]}
    return {"design_hz": int(m.group(1)), "design_duty": int(m.group(2)),
            "measured_hz": int(m.group(3)), "measured_duty": int(m.group(4)),
            "amp": int(m.group(5)),
            "fs_hz": int(fs_m.group(1)) if fs_m else 0}


def judge(res: dict) -> tuple:
    """(达标?, 说明)"""
    dh, dd = res["design_hz"], res["design_duty"]
    mh, md = res["measured_hz"], res["measured_duty"]
    ferr = abs(mh - dh) / dh if dh else 1
    derr = abs(md - dd)
    ok = ferr <= TOL_FREQ and derr <= TOL_DUTY
    return ok, f"频率误差 {ferr*100:.2f}%，占空比误差 {derr} 个点"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--需求", dest="req", required=True)
    ap.add_argument("--provider", default="deepseek")
    ap.add_argument("--port", default="COM9")
    ap.add_argument("--rounds", type=int, default=2, help="最多迭代轮数（含首轮）")
    args = ap.parse_args()

    print(f"需求：{args.req}")

    print(f"\n[第 1 轮] 让 {args.provider} 把需求翻成参数…")
    raw = agent.chat(args.provider, args.req, system=SYS_SPEC, timeout=90, max_tokens=400)
    cfg = clamp(parse_json(raw))
    print(f"  配置：{cfg['pwm_hz']} Hz / {cfg['pwm_duty']}% / {cfg['baud']}"
          f"（模型理由：{cfg['why'] or '—'}）")

    history = []
    for rnd in range(1, args.rounds + 1):
        print(f"\n[第 {rnd} 轮] 生成 → 编译 → 烧录 → 自测")
        res = run_once(cfg, args.provider, args.port)
        if "error" in res:
            print(f"  ❌ {res['error']} {res.get('raw', '')}")
            return 2
        ok, why = judge(res)
        history.append({"round": rnd, "cfg": dict(cfg), "res": res, "ok": ok})
        print(f"  实测：{res['measured_hz']} Hz / {res['measured_duty']}% "
              f"（摆幅 {res['amp']}）")
        print(f"  判定：{'✅ 达标' if ok else '❌ 不达标'} — {why}")
        if ok:
            break

        # 先归因：是生成器的错、需求超范围、还是板子的问题
        diag = diagnose(res, cfg, fs_hz=res.get("fs_hz", 0))
        print(f"  归因：{diag}")
        for e in diag.evidence:
            print(f"        · {e}")
        print(f"        处置：{diag.fix}")
        history[-1]["diag"] = diag

        if diag.kind in ("GEN", "HW"):
            # 关键：这不是"数字没调好"，问模型改参数只会把 bug 掩盖成巧合
            print(f"  ⛔ 归因为 {diag.kind}，不调参数、结束迭代。"
                  "这是代码/硬件问题，需要改生成器或查接线。")
            break
        if rnd == args.rounds:
            break

        print(f"\n  把实测差异回给 {args.provider}，问要不要改参数…")
        ask = (f"设计 {res['design_hz']} Hz / {res['design_duty']}%，"
               f"实测 {res['measured_hz']} Hz / {res['measured_duty']}%。{why}。"
               f"当前参数 pwm_hz={cfg['pwm_hz']}, pwm_duty={cfg['pwm_duty']}。")
        raw = agent.chat(args.provider, ask, system=SYS_FIX, timeout=90, max_tokens=400)
        fix = parse_json(raw)
        print(f"  模型判断：keep={fix.get('keep')}（{fix.get('why', '')}）")
        if fix.get("keep"):
            print("  模型认为差异可接受，结束迭代")
            break
        cfg = clamp({**cfg, "pwm_hz": fix.get("pwm_hz", cfg["pwm_hz"]),
                     "pwm_duty": fix.get("pwm_duty", cfg["pwm_duty"]),
                     "why": fix.get("why", "")})
        print(f"  新参数：{cfg['pwm_hz']} Hz / {cfg['pwm_duty']}%")

    last = history[-1]
    print("\n=== 闭环报告 ===")
    for h in history:
        c, r = h["cfg"], h["res"]
        tag = "✅" if h["ok"] else "❌"
        extra = f"  {h['diag']}" if h.get("diag") else ""
        print(f"  轮 {h['round']}: 设计 {r['design_hz']}/{r['design_duty']}% "
              f"实测 {r['measured_hz']}/{r['measured_duty']}% {tag}{extra}")
    return 0 if last["ok"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
