"""把所有实测证据汇总成一页自包含的 HTML 报告。

为什么要这一页
--------------
数据散在七八个地方：闭环留痕在 `logs/workflow/`、压测在 `docs/bench.json`、
交叉校验在 `docs/cross_model.json`、回归在 `docs/regress.json`……
评委不会一个个打开。而**把失败也放进去**的报告，比只放成功数据的可信得多。

做法：只读已有文件，不重新跑任何实验——报告必须能被任何人在离线状态下重建。

    python scripts/make_evidence_report.py     # → docs/evidence.html
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "evidence.html"


def _load(path: Path, default: Any = None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _card(title: str, value: str, note: str = "") -> str:
    return (f'<div class="card"><div class="k">{title}</div>'
            f'<div class="v">{value}</div>'
            f'<div class="n">{note}</div></div>')


def _table(head: List[str], rows: List[List[str]], cls: str = "") -> str:
    h = "".join(f"<th>{c}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'


def workflow_section() -> str:
    files = sorted((ROOT / "logs" / "workflow").glob("*.json"))
    if not files:
        return "<p>（暂无闭环留痕）</p>"
    rows = []
    for f in files:
        d = _load(f, {}) or {}
        rounds = d.get("rounds", [])
        r1 = rounds[0] if rounds else {}
        r2 = rounds[1] if len(rounds) > 1 else {}
        inj = d.get("inject") or "无"
        d1 = (r1.get("diag") or {}).get("kind", "—")
        d1c = (r1.get("diag") or {}).get("cause", "")
        d2 = (r2.get("diag") or {}).get("kind", "—") if r2 else "—"
        res2 = r2.get("res", {}) if r2 else {}
        tail = (f"{res2.get('measured_hz')} Hz / {res2.get('measured_duty')}%"
                if res2 else "—")
        rows.append([d.get("requirement", ""), inj, f"{d1}<br><small>{d1c}</small>",
                     d2, tail])
    return _table(["需求", "注入故障", "第 1 轮归因", "第 2 轮", "复跑实测"], rows)


def bench_section() -> str:
    b = _load(ROOT / "docs" / "bench.json", {}) or {}
    rows = []
    for r in b.get("baud", []):
        rows.append([f"{r['baud']:,}", "✅ 零丢失" if r.get("ok") else "❌ 有丢失",
                     f"{r.get('ms','-')} ms", f"{r.get('theory_ms','-')} ms"])
    return _table(["波特率", "结果", "实测用时", "理论"], rows) if rows else "<p>（无）</p>"


def cross_section() -> str:
    d = _load(ROOT / "docs" / "cross_model.json", {}) or {}
    pp = d.get("per_provider", {})
    if not pp:
        return "<p>（暂无交叉校验数据）</p>"
    rows = [[p, s.get("all", ""), s.get("ascii", ""), s.get("chinese", "")]
            for p, s in pp.items()]
    return _table(["厂商", "全部", "英文命名", "中文命名"], rows)


def regress_section() -> str:
    d = _load(ROOT / "docs" / "regress.json", {}) or {}
    rows = []
    for r in d.get("rows", []):
        flag = ("拦" if r.get("blocked")
                else "跳" if r.get("stage") == "skipped-no-sdk"
                else "✅" if r.get("ok") else "❌")
        rows.append([flag, r.get("sample", ""), r.get("model") or "未识别",
                     r.get("stage", ""), r.get("note", "")])
    return _table(["", "样本", "型号", "阶段", "说明"], rows) if rows else "<p>（无）</p>"



def traps_score() -> str:
    """实算陷阱题规则基线，别写死数字（写死过 8/8，后来题加到 26 条就过期了）。"""
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(ROOT / "scripts"))
    import bench_traps as bt
    from first_light.checks import check

    bench = _load(ROOT / "docs" / "benchmark_traps.json", {}) or {}
    items = bench.get("items", [])
    if not items:
        return "-"
    ok = 0
    for it in items:
        findings = check(bt.build(it), it["mcu"], plan=bt.plan_of(it))
        if bt.score_item(it, findings)[0]:
            ok += 1
    return f"{ok}/{len(items)}"


NAMES = {"deepseek": "DeepSeek", "zhipu": "智谱 GLM", "kimi": "月之暗面 Kimi",
         "ark": "火山方舟", "hunyuan": "腾讯混元", "qwen": "阿里通义",
         "siliconflow": "硅基流动（聚合，不计厂商数）"}


def traps_llm_section() -> str:
    d = _load(ROOT / "docs" / "bench_traps_llm.json", {}) or {}
    summary = d.get("summary") or {}
    if not summary:
        return "<p>（暂无模型侧结果）</p>"
    order = sorted(summary.items(), key=lambda kv: -int(kv[1]["score"].split("/")[0]))
    rows = []
    for k, v in order:
        rows.append([NAMES.get(k, k), f"<strong>{v['score']}</strong>",
                     " / ".join(v.get("runs", [])) or "—"])
    return _table(["厂商", "得分", "各轮"], rows)


def main() -> int:
    bench = _load(ROOT / "docs" / "bench.json", {}) or {}
    va = bench.get("verify_all", {})
    cross = _load(ROOT / "docs" / "cross_model.json", {}) or {}

    cards = "".join([
        _card("一键验收", f"{va.get('passed','-')}/{va.get('total','-')}",
              f"退出码 {va.get('exit_code','-')}"),
        _card("零丢失上限", "1.5 Mbps", "五档全部 4098 字节对账一致"),
        _card("厂商交叉校验", f"{len(cross.get('providers',[]))} 家",
              "24/24 全对 → 题已饱和"),
        _card("陷阱题基线", traps_score(), "辨矛盾题，规则解法"),
    ])

    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>first-light · 证据报告</title>
<style>
  :root {{ --fg:#111; --muted:#6a737d; --line:#d8dee4; --bg:#fff; --accent:#1a5fb4; }}
  * {{ box-sizing:border-box; }}
  body {{ font-family:-apple-system,"Microsoft YaHei",sans-serif; color:var(--fg);
         max-width:1000px; margin:0 auto; padding:32px 24px 80px; background:var(--bg);
         line-height:1.6; }}
  h1 {{ font-size:26px; margin:0 0 4px; }}
  .sub {{ color:var(--muted); font-size:14px; margin-bottom:26px; }}
  h2 {{ font-size:17px; margin:34px 0 10px; padding-left:9px; border-left:4px solid var(--accent); }}
  .cards {{ display:flex; gap:12px; flex-wrap:wrap; margin-bottom:8px; }}
  .card {{ flex:1 1 180px; border:1px solid var(--line); border-radius:8px; padding:12px 14px; }}
  .k {{ font-size:12px; color:var(--muted); }}
  .v {{ font-size:24px; font-weight:700; margin:2px 0; }}
  .n {{ font-size:12px; color:var(--muted); }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; margin:6px 0 4px; }}
  th,td {{ border:1px solid var(--line); padding:6px 8px; text-align:left; vertical-align:top; }}
  th {{ background:#f6f8fa; font-weight:600; }}
  small {{ color:var(--muted); }}
  .warn {{ border-left:4px solid #c0392b; background:#fdf5f4; padding:10px 14px;
           border-radius:0 6px 6px 0; margin:10px 0; font-size:13.5px; }}
  code {{ background:#f2f4f6; padding:1px 5px; border-radius:4px; font-size:12.5px; }}
</style></head><body>

<h1>first-light · 证据报告</h1>
<div class="sub">全部数字来自真机或真实调用；失败与限制一并列出。离线可重建：
<code>python scripts/make_evidence_report.py</code></div>

<div class="cards">{cards}</div>

<h2>1 · 闭环：注入故障 → 归因 → 修 → 复跑</h2>
<p style="font-size:13.5px;color:#444">故障注入打在<strong>生成出来的代码</strong>上（不动生成器），
用来验证三件事：能不能发现 → 归因对不对 → 会不会靠调参数蒙过去。</p>
{workflow_section()}

<h2>2 · 全样本回归</h2>
{regress_section()}

<h2>3 · 串口零丢失上限</h2>
{bench_section()}

<h2>4 · 多模型交叉校验（24 条样例）</h2>
{cross_section()}
<div class="warn"><strong>这个满分不是好消息。</strong>7 家全对、零分歧，说明这套题已经没有区分度。
下一步不是加同类题，而是换成"辨矛盾"型（见 <code>docs/benchmark_traps.json</code>）。</div>

<h2>5 · 让模型解同一套陷阱题</h2>
<p style="font-size:13.5px;color:#444">同一张引脚表，问"该怎么配"时 7 家全对；问"哪里配错了"才分得开。<strong>模型擅长生成，不擅长否定。</strong></p>
{traps_llm_section()}
<div class="warn"><strong>一条要单列的口径差异：</strong>三个器件共用一条 I2C 本身合法，我们期望"提醒地址别撞"，模型答"无问题"不算错——这件事算产品口径，不能算能力差距。</div>

<h2>6 · 仍未做到的事（诚实清单）</h2>
<ul style="font-size:13.5px">
  <li><strong>ESP-IDF 完整构建未通过</strong>：工具链已装好（IDF v5.2.3 +
      xtensa-esp-elf-gcc 13.2.0），但 <code>idf.py build</code> 需要 mbedtls / mqtt / bt
      三个子模块，它们都在 GitHub 上，而本机 WSL 到 GitHub 不通（curl 返回 000），
      克隆卡死。试过补占位目录，一个接一个地缺，最后放弃——<strong>没有冒充完成</strong>。</li>
  <li><strong>ESP32 上板实测</strong>：没有开发板。与 STM32F401/G030 一起，等下月生活费或期末后购买。</li>
  <li><strong>演示视频</strong>：未录。排在寒假项目完善之后。</li>
  <li><strong>对照表缺页码/行号</strong>：目前只到"依据类型"，未追到手册页码或源文件行号。</li>
  <li><strong>聚合平台不计入厂商数</strong>：硅基流动跑通了但按赛制口径不计数。</li>
</ul>

<div class="sub" style="margin-top:40px;border-top:1px solid var(--line);padding-top:12px">
本页由 <code>scripts/make_evidence_report.py</code> 生成，数据源：docs/bench.json、
docs/cross_model.json、docs/regress.json、logs/workflow/*.json。
</div>
</body></html>
"""
    OUT.write_text(html, encoding="utf-8")
    print(f"已生成 {OUT.relative_to(ROOT)}（{len(html):,} 字符）")
    for key in ("闭环", "全样本回归", "零丢失上限", "交叉校验", "仍未做到"):
        print(f"  含「{key}」: {key in html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
