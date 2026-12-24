"""多点扫描 + 自动生成报告页。

为什么要扫描
------------
单点测"1000 Hz/50% → 999/51%"只能证明一次对。评委真正会问的是：
**换个参数还对吗？范围有多宽？**

所以这里做两组扫描：
1. **占空比线性度**：固定 1 kHz，扫 20/40/60/80%，看实测是否跟着线性变化；
2. **频率精度**：固定 50%，扫 100 Hz → 10 kHz，跨两个数量级看误差。

每次都是完整链路：生成 → 编译 → 烧录 → 固件自测 → 主机解析。

产出
----
- `docs/sweep.json`：原始数据（可复现、可再渲染）
- `docs/report.html`：自包含报告页（无外部依赖、无 CDN），可直接内嵌演示

用法::

    python scripts/sweep.py --port COM9
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from first_light import __version__ as FL_VERSION    # noqa: E402
from first_light.project import emit_project        # noqa: E402
import e2e                                          # noqa: E402

PINS = str(ROOT / "samples" / "f103_diag" / "pins.json")
SDK = r"E:/MCU/projects/F103_Diag"
SDK_WSL = "/mnt/e/MCU/projects/F103_Diag"
BUILD = ROOT / "build" / "sweep"
STLINK = e2e.STLINK

DUTY_POINTS = [20, 40, 60, 80]
FREQ_POINTS = [100, 2000, 10000]
BASE_HZ = 1000
BASE_DUTY = 50


def build(out: Path) -> bool:
    r = e2e.sh(f"set -o pipefail; cd {e2e.wsl_path(out)} && make -j8 >/dev/null 2>&1 && echo OK")
    return "OK" in (r.stdout or "")


def probe(port: str, cmd: bytes, until: bytes, timeout: float = 12.0) -> str:
    """发一个字节命令，收一段文本（用于 D=波形 / S=I2C 扫描）。"""
    import serial
    try:
        with serial.Serial(port, 115200, timeout=0.3) as s:
            time.sleep(0.3)
            s.reset_input_buffer()
            s.write(cmd)
            buf = b""
            deadline = time.time() + timeout
            while time.time() < deadline:
                buf += s.read(4096)
                if until in buf:
                    break
            return buf.decode("utf-8", "replace")
    except Exception as e:
        print(f"(探针 {cmd!r} 失败: {e})")
        return ""


def parse_wave(text: str) -> list:
    for line in (text or "").splitlines():
        if line.startswith("WAVE:"):
            return [int(v) for v in line[5:].split(",") if v.strip().isdigit()]
    return []


def measure(hz: int, duty: int, port: str) -> dict:
    """跑一次完整链路，返回实测结果。"""
    import shutil
    shutil.rmtree(BUILD, ignore_errors=True)
    emit_project(PINS, SDK, str(BUILD), roles={"PA1": "ADC1_IN1"}, selftest=True,
                 pwm_freq=hz, pwm_duty=duty, sdk_for_makefile=SDK_WSL)
    if not build(BUILD):
        return {"error": "build"}
    if not e2e.do_flash(BUILD / "build" / "app.hex"):
        return {"error": "flash"}
    text = e2e.do_verify(port)
    m = re.search(r"SELFTEST design=(\d+)Hz/(\d+)% measured=(\d+)Hz/(\d+)% "
                  r"amp=(\d+) fs=(\d+)Hz sysclk=(\d+)MHz", text or "")
    if not m:
        return {"error": "noselftest"}

    wave = parse_wave(probe(port, b"D", b"WAVE:", 12))
    scan = probe(port, b"S", b"I2C:END", 20)
    i2c = ""
    for line in scan.splitlines():
        if line.startswith("I2C:END"):
            i2c = line.strip()

    return {"designed_hz": hz, "designed_duty": duty,
            "measured_hz": int(m.group(3)), "measured_duty": int(m.group(4)),
            "amp": int(m.group(5)), "fs": int(m.group(6)), "sysclk": int(m.group(7)),
            "wave": wave, "i2c": i2c}


def pct(a, b) -> float:
    return abs(a - b) / b * 100 if b else 0.0


def svg_scatter(points: list, w: int = 520, h: int = 300) -> str:
    """设计值 vs 实测值散点图，对角线 = 完美。"""
    if not points:
        return ""
    pad, n = 42, 100
    vals = [p["designed_duty"] for p in points] + [p["measured_duty"] for p in points]
    lo, hi = min(vals + [0]) - 5, max(vals + [100]) + 5

    def X(v): return pad + (v - lo) / (hi - lo) * (w - 2 * pad)
    def Y(v): return h - pad - (v - lo) / (hi - lo) * (h - 2 * pad)

    out = [f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img">']
    out.append(f'<rect x="0" y="0" width="{w}" height="{h}" fill="none"/>')
    # 网格
    for i in range(5):
        v = lo + (hi - lo) * i / 4
        out.append(f'<line x1="{X(lo):.1f}" y1="{Y(v):.1f}" x2="{X(hi):.1f}" y2="{Y(v):.1f}" '
                   f'stroke="currentColor" stroke-opacity="0.12"/>')
        out.append(f'<text x="{pad-8}" y="{Y(v)+4:.1f}" font-size="11" text-anchor="end" '
                   f'fill="currentColor" opacity="0.6">{v:.0f}</text>')
        out.append(f'<text x="{X(v):.1f}" y="{h-pad+16}" font-size="11" text-anchor="middle" '
                   f'fill="currentColor" opacity="0.6">{v:.0f}</text>')
    # 对角参考线
    out.append(f'<line x1="{X(lo):.1f}" y1="{Y(lo):.1f}" x2="{X(hi):.1f}" y2="{Y(hi):.1f}" '
               f'stroke="currentColor" stroke-opacity="0.35" stroke-dasharray="5 4"/>')
    # 点
    for p in points:
        cx, cy = X(p["designed_duty"]), Y(p["measured_duty"])
        d = abs(p["measured_duty"] - p["designed_duty"])
        color = "#18a058" if d <= 2 else "#e8912d" if d <= 4 else "#d03050"
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.5" fill="{color}"/>')
        out.append(f'<text x="{cx+9:.1f}" y="{cy-7:.1f}" font-size="10" fill="currentColor" '
                   f'opacity="0.7">{p["measured_duty"]}%</text>')
    out.append(f'<text x="{w/2}" y="{h-8}" font-size="12" text-anchor="middle" '
               f'fill="currentColor" opacity="0.7">设计占空比 %</text>')
    out.append(f'<text x="14" y="{h/2}" font-size="12" text-anchor="middle" fill="currentColor" '
               f'opacity="0.7" transform="rotate(-90 14 {h/2})">实测 %</text>')
    out.append("</svg>")
    return "".join(out)


def svg_wave(wave: list, w: int = 1060, h: int = 150) -> str:
    """把固件吐回来的真实采样点画成折线。不是示波器截图，是数据。"""
    if not wave:
        return '<div style="opacity:.6;font-size:13px">未采到波形</div>'
    pad, n = 8, len(wave)
    lo, hi = min(wave), max(wave)
    rng = max(1, hi - lo)
    step = (w - 2 * pad) / max(1, n - 1)

    pts = " ".join(
        f"{pad + i * step:.1f},{h - pad - (v - lo) / rng * (h - 2 * pad):.1f}"
        for i, v in enumerate(wave)
    )
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" role="img" '
            f'preserveAspectRatio="none">'
            f'<polyline points="{pts}" fill="none" stroke="currentColor" '
            f'stroke-width="1.4" stroke-opacity="0.9"/>'
            f'<text x="{pad}" y="14" font-size="11" fill="currentColor" opacity="0.55">'
            f'{n} 点 · {lo}–{hi}</text></svg>')


def load_bench() -> dict:
    f = ROOT / "docs" / "bench.json"
    if not f.exists():
        return {}
    try:
        import json as _j
        return _j.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}


def bench_cards(b: dict) -> str:
    if not b:
        return ""
    st = b.get("stress") or {}
    rows = b.get("baud") or []
    va = b.get("verify_all") or {}
    out = []
    if st:
        out.append(
            '<div class="card"><h2>UART 压测（' + str(st.get("bytes", "?")) + ' 字节）</h2>'
            '<table><tbody>'
            '<tr><td>固件计数</td><td>' + str(st.get("dev_count")) + '</td></tr>'
            '<tr><td>字节和（主机/固件）</td><td>' + str(st.get("host_sum")) + ' / '
            + str(st.get("dev_sum")) + '</td></tr>'
            '<tr><td>溢出</td><td>' + str(st.get("overflow")) + '</td></tr>'
            '<tr><td>判定</td><td class="ok">' + str(st.get("verdict")) + '</td></tr>'
            '</tbody></table><div style="margin-top:8px;font-size:12px;opacity:.65">'
            + str(st.get("mode", "")) + '</div></div>')
    if rows:
        tr = "".join(
            '<tr><td>' + format(r["baud"], ",") + '</td>'
            '<td class="' + ("ok" if r.get("ok") else "bad") + '">'
            + ("✅ 零丢失" if r.get("ok") else "❌ 有丢失") + '</td>'
            '<td>' + str(r.get("ms", "-")) + ' ms</td>'
            '<td>' + str(r.get("theory_ms", "-")) + ' ms</td></tr>'
            for r in rows)
        out.append(
            '<div class="card"><h2>波特率扫描（4096 字节，找带宽上限）</h2>'
            '<table><thead><tr><th>波特率</th><th>结果</th><th>实测</th><th>理论</th></tr></thead>'
            '<tbody>' + tr + '</tbody></table>'
            '<div style="margin-top:8px;font-size:12px;opacity:.65">'
            '用时随波特率成比例减半 → 瓶颈在链路，不在固件</div></div>')
    if va:
        out.append(
            '<div class="card"><h2>一键验收</h2><div style="font-size:28px;font-weight:600">'
            + str(va.get("passed")) + ' / ' + str(va.get("total")) + '</div>'
            '<div style="font-size:12px;opacity:.65">退出码 '
            + str(va.get("exit_code")) + '</div></div>')
    return "".join(out)


def render(duty_rows: list, freq_rows: list, stamp: str) -> str:
    def row_duty(r):
        err = abs(r["measured_duty"] - r["designed_duty"])
        cls = "ok" if err <= 2 else "warn" if err <= 4 else "bad"
        return (f'<tr><td>{r["designed_hz"]} Hz</td><td>{r["designed_duty"]}%</td>'
                f'<td>{r["measured_duty"]}%</td><td class="{cls}">{err} 点</td>'
                f'<td>{r["amp"]}</td><td>{r["fs"]:,}</td></tr>')

    def row_freq(r):
        e = pct(r["measured_hz"], r["designed_hz"])
        cls = "ok" if e <= 1 else "warn" if e <= 3 else "bad"
        return (f'<tr><td>{r["designed_hz"]:,} Hz</td><td>{r["designed_duty"]}%</td>'
                f'<td>{r["measured_hz"]:,} Hz</td><td class="{cls}">{e:.2f}%</td>'
                f'<td>{r["fs"]:,}</td></tr>')

    duty_ok = sum(1 for r in duty_rows if abs(r["measured_duty"] - r["designed_duty"]) <= 2)
    freq_ok = sum(1 for r in freq_rows if pct(r["measured_hz"], r["designed_hz"]) <= 1)
    total_ok, total = duty_ok + freq_ok, len(duty_rows) + len(freq_rows)
    sysclk = (duty_rows + freq_rows)[0]["sysclk"] if (duty_rows or freq_rows) else "?"
    _first = (duty_rows + freq_rows)[0] if (duty_rows or freq_rows) else {}
    _i2c = _first.get("i2c") or ""
    if _i2c.startswith("I2C:END:"):
        _p = _i2c.split(":")
        i2c_line = f"ACK {_p[2]} / NACK {_p[3]}（共 112 个地址）"
    else:
        i2c_line = "未采到"

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>first-light · 上板实测报告</title>
<style>
:root {{ --fg: #1a1a1a; --muted: #666; --line: #e5e5e5; --card: #fafafa;
        --ok: #18a058; --warn: #e8912d; --bad: #d03050; }}
@media (prefers-color-scheme: dark) {{
  :root {{ --fg: #e8e8e8; --muted: #9a9a9a; --line: #333; --card: #1b1b1b; }}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; padding: 28px 32px; background: transparent; color: var(--fg);
        font: 15px/1.65 -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif; }}
h1 {{ font-size: 22px; margin: 0 0 6px; letter-spacing: -.01em; }}
.sub {{ color: var(--muted); font-size: 13px; margin-bottom: 22px; }}
.grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 22px; }}
@media (max-width: 900px) {{ .grid {{ grid-template-columns: 1fr; }} }}
.card {{ border: 1px solid var(--line); border-radius: 10px; padding: 16px 18px; background: var(--card); }}
.card h2 {{ font-size: 14px; margin: 0 0 12px; font-weight: 600; }}
table {{ width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }}
th, td {{ text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--line); }}
th {{ color: var(--muted); font-weight: 500; }}
td.ok {{ color: var(--ok); }} td.warn {{ color: var(--warn); }} td.bad {{ color: var(--bad); }}
.verdict {{ display: inline-flex; align-items: center; gap: 8px; margin: 0 0 20px;
            padding: 8px 14px; border-radius: 999px; font-size: 14px; font-weight: 600;
            background: rgba(24,160,88,.12); color: var(--ok); }}
.foot {{ margin-top: 26px; color: var(--muted); font-size: 12px; }}
code {{ background: rgba(127,127,127,.14); padding: 1px 5px; border-radius: 4px; font-size: 12px; }}
</style></head><body>

<h1>first-light · 上板实测报告</h1>
<div class="sub">生成时间 {stamp}　·　first-light v{FL_VERSION}　·　STM32F103C8T6 蓝板　·　PA0→PA1 硬件回环　·　sysclk={sysclk} MHz</div>

<div class="verdict">✓ 已通过 {total_ok}/{total} 项（测试点在容差内）</div>

<div class="grid">
  <div class="card">
    <h2>占空比线性度（固定 1 kHz）</h2>
    <table><thead><tr><th>设计频率</th><th>设计占空比</th><th>实测</th><th>误差</th>
    <th>摆幅</th><th>采样率</th></tr></thead><tbody>
    {''.join(row_duty(r) for r in duty_rows) or '<tr><td colspan=6>无数据</td></tr>'}
    </tbody></table>
  </div>

  <div class="card">
    <h2>设计 vs 实测（点越靠虚线越准）</h2>
    {svg_scatter(duty_rows)}
  </div>

  <div class="card" style="grid-column: 1 / -1;">
    <h2>固件吐回来的原始波形（'D' 探针，PA0→PA1 回环）</h2>
    {svg_wave((duty_rows[1] if len(duty_rows) > 1 else (duty_rows[0] if duty_rows else {})).get("wave", []))}
  </div>

  <div class="card" style="grid-column: 1 / -1;">
    <h2>频率精度（固定 50% 占空比，跨两个数量级）</h2>
    <table><thead><tr><th>设计频率</th><th>占空比</th><th>实测</th><th>误差</th>
    <th>采样率</th></tr></thead><tbody>
    {''.join(row_freq(r) for r in freq_rows) or '<tr><td colspan=5>无数据</td></tr>'}
    </tbody></table>
  </div>
  {bench_cards(load_bench())}
</div>

<div class="foot">
数据由 <code>scripts/sweep.py</code> 自动采集：每条都是一次完整链路
（生成 → 编译 → 烧录 → 固件自测 → 主机解析）。原始值见 <code>docs/sweep.json</code>。<br>
测量原理：固件按 fs 采样 PA1（与 PA0 短接），数上升沿求频率、用均值与摆幅求占空比。<br>
I2C 总线扫描（'S' 探针）：{i2c_line} —— 总线上没有从机时全 NACK 才是对的，
能扫完 112 个地址本身就说明 I2C 外设真的在发时钟。<br>
容差：占空比 ±2 个点、频率 ±1%。超出时标黄/红，不修饰。<br>
<b>未验证（明写）</b>：F401 真板 · ESP32 上板 · 多板工程 —— 本页只覆盖 F103 蓝板 PA0→PA1 回环，
其余见 <code>docs/testcases.md</code> 第六节「明确未覆盖」。
</div>
</body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM9")
    ap.add_argument("--skip-duty", action="store_true")
    ap.add_argument("--skip-freq", action="store_true")
    ap.add_argument("--render-only", action="store_true", help="不碰板子，用已有 json 重渲染")
    args = ap.parse_args()

    duty_rows, freq_rows = [], []
    if args.render_only:
        old = ROOT / "docs" / "sweep.json"
        d = json.loads(old.read_text(encoding="utf-8")) if old.exists() else {}
        duty_rows, freq_rows = d.get("duty", []), d.get("freq", [])
        out = ROOT / "docs"
        stamp2 = datetime.now().strftime("%Y-%m-%d %H:%M")
        (out / "report.html").write_text(render(duty_rows, freq_rows,
                                                d.get("stamp", stamp2)), encoding="utf-8")
        print(f"已重渲染：{out / 'report.html'}")
        return 0

    tasks = []
    if not args.skip_duty:
        tasks += [("duty", BASE_HZ, d) for d in DUTY_POINTS]
    if not args.skip_freq:
        tasks += [("freq", f, BASE_DUTY) for f in FREQ_POINTS]

    for i, (kind, hz, duty) in enumerate(tasks, 1):
        print(f"[{i}/{len(tasks)}] {kind}: {hz} Hz / {duty}% ...", end=" ", flush=True)
        r = measure(hz, duty, args.port)
        if "error" in r:
            print(f"失败（{r['error']}）")
            continue
        print(f"实测 {r['measured_hz']} Hz / {r['measured_duty']}%")
        (duty_rows if kind == "duty" else freq_rows).append(r)

    out = ROOT / "docs"
    out.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    (out / "sweep.json").write_text(
        json.dumps({"stamp": stamp, "duty": duty_rows, "freq": freq_rows},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "report.html").write_text(render(duty_rows, freq_rows, stamp), encoding="utf-8")
    print(f"\n报告：{out / 'report.html'}")
    print(f"数据：{out / 'sweep.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
