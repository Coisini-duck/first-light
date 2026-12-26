#!/usr/bin/env python3
"""生成 docs/pinmap.html：一张「引脚表 → 角色判定 → 生成的初始化」的静态对照页。

为什么做：评委/读者最想知道的是「工具到底怎么把一个引脚变成一行配置」。
这一页把 `samples/f103_diag` 的真实中间结果摊开：每个引脚从网表里的
（位号/脚号/引脚名/网络名）走到「判给哪个外设 / 哪条初始化」。

用法::

    python scripts/gen_pinmap_page.py            # 写 docs/pinmap.html
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light import codegen                       # noqa: E402
from first_light.parser import load_pins_json         # noqa: E402

SAMPLE = ROOT / "samples" / "f103_diag"
OUT = ROOT / "docs" / "pinmap.html"


def claims_of(plan, cfg):
    """pin 名 → 一句「它被判成了什么」；来自真实 plan 对象，不手写。"""
    d = {}
    for name, u in (plan.usarts or {}).items():
        if u.tx is not None:
            d[u.tx.semantic_name] = f"{name}_TX · 复用推挽 · {cfg.get('params', {}).get('baud', 115200)} baud"
        if u.rx is not None:
            d[u.rx.semantic_name] = f"{name}_RX · 复用输入/浮空"
    for name, i in (plan.i2cs or {}).items():
        for p, role in ((getattr(i, "scl", None), "SCL"), (getattr(i, "sda", None), "SDA")):
            if p is not None:
                d[p.semantic_name] = f"{name}_{role} · 复用开漏 · 100 kHz"
    for name, chans in (plan.timers or {}).items():
        for ch in chans:
            d[ch.pin.semantic_name] = f"{name}_CH{ch.channel} · PWM {cfg.get('params', {}).get('freq', 1000)} Hz / {cfg.get('params', {}).get('duty', 50)}%"
    if getattr(plan, "adc", None):
        for k, p in enumerate(plan.adc.pins, 1):
            d[p.semantic_name] = f"ADC1 · 通道 {k} · 规则组采样"
    return d


def main() -> int:
    cfg = json.loads((SAMPLE / "roles.json").read_text(encoding="utf-8"))
    prj = load_pins_json(str(SAMPLE / "pins.json"))
    mcu = cfg["mcu"]
    roles = cfg.get("roles", {})
    plan = codegen.detect(prj.pins, mcu, roles=roles)
    claim = claims_of(plan, cfg)
    unknown = {p.semantic_name for p in (plan.unknown or [])}

    rows = []
    for p in prj.pins:
        name = p.semantic_name or "?"
        if name in claim:
            judged = roles.get(name, "—")
            what = claim[name]
            cls = "ok"
        elif name in unknown:
            judged = "未识别"
            what = "不生成（只在注释里说明）"
            cls = "dim"
        elif roles.get(name):
            judged = roles[name]
            what = "GPIO（按网络名定方向）"
            cls = "gpio"
        else:
            judged = "—"
            what = f"未生成初始化（{html.escape(p.net or 'NC')}）"
            cls = "dim"
        rows.append(
            f"<tr class=\"{cls}\"><td><code>{html.escape(name)}</code></td>"
            f"<td>{html.escape(str(p.number))}</td><td>{html.escape(p.net or '—')}</td>"
            f"<td>{html.escape(judged)}</td><td>{html.escape(what)}</td></tr>")

    page = '''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>first-light · 引脚 → 配置 对照</title>
<style>
:root{--bg:#0b1020;--card:#121a2e;--fg:#e6edf7;--dim:#8ea0b8;--acc:#ffb020;--ok:#5fdc87}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:30px 18px}
h1{font-size:28px;margin:0 0 6px}.sub{color:var(--dim);margin:0 0 18px}
table{width:100%;border-collapse:collapse;background:var(--card);border-radius:10px;overflow:hidden}
th,td{padding:8px 10px;border-bottom:1px solid #1d2942;text-align:left;font-size:14px}
th{color:var(--dim);font-weight:500;background:#0f1729}
td code{color:#9ad0ff}
tr.ok td:nth-child(5){color:var(--ok)}
tr.dim td{color:#6f7f96}
.tag{display:inline-block;padding:2px 8px;border:1px solid #2a3a58;border-radius:99px;color:var(--dim);font-size:12px;margin-right:6px}
.foot{color:var(--dim);font-size:13px;margin-top:14px}
</style></head><body><div class="wrap">
<h1>引脚 → 配置 · 对照</h1>
<p class="sub">输入：<code>samples/f103_diag/pins.json</code>（官方 CLI 读出的真实听诊器板引脚表）· MCU：<code>__MCU__</code> · 外设：<code>__SUMMARY__</code></p>
<table>
<tr><th>引脚</th><th>脚号</th><th>网络</th><th>角色判定</th><th>生成的初始化</th></tr>
__ROWS__
</table>
<p class="foot">角色判定三级：<span class="tag">禁区</span>SWD / USB / 晶振 / BOOT / 电源 / 复位 → 一律不配（只在注释里写为什么）　
<span class="tag">规则</span>LED/EN/CS… → 输出；KEY/INT… → 输入上拉　<span class="tag">大模型</span>规则判不出的才问模型。<br>
本页由 <code>scripts/gen_pinmap_page.py</code> 从真实 plan 对象生成（不手写）。</p>
</div></body></html>'''
    page = (page.replace("__MCU__", html.escape(mcu))
                .replace("__SUMMARY__", html.escape(codegen.summarize(plan)))
                .replace("__ROWS__", "\n".join(rows)))
    OUT.write_text(page, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}  ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
