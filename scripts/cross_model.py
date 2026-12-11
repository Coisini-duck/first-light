"""多模型交叉校验：让 7 家模型判**同一组**引脚，看它们在哪类问题上分歧。

为什么值得做
------------
赛制只要求"每家能跑通、同一家只计一次"。但"都通过"是个很弱的结论——
它没说清**它们各自强在哪、弱在哪**。把同一组样例喂给所有模型，
就能得到一张分歧矩阵：哪些题人人会、哪些题人人都错、哪些题只有少数对。

后两类才是真正有用的信息：
  人人都错 → 说明**我们的题面/提示词**有问题，不是模型的问题
  只有少数对 → 说明这类引脚**不能交给模型**，必须回到规则或人工

用法::

    python scripts/cross_model.py                 # 探所有有密钥的厂商
    python scripts/cross_model.py --provider deepseek zhipu
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from first_light import agent                                   # noqa: E402
from first_light.parser.esch2 import Pin                        # noqa: E402
from first_light.pinmap.roles_llm import SYSTEM, parse_reply     # noqa: E402
from bench_roles import LABELED                                  # noqa: E402

OUT = ROOT / "docs" / "cross_model.json"


class _J:
    """题面用的轻量替身：只要 semantic 与 net 两个字段。"""
    def __init__(self, semantic, net):
        self.semantic, self.net = semantic, net


def make_pins():
    return [Pin(designator="U1", number=str(i + 1),
                semantic_name=f"P{chr(65 + i // 16)}{i % 16}", net=net)
            for i, (net, _) in enumerate(LABELED)]


def neutral_prompt(pins) -> str:
    """中性题面：不说"规则判断不出来"，也不暗示难度。

    直接复用 roles_llm.build_prompt 会写"规则判断不出来（中文或非标准写法）"，
    拿它测英文样例等于提前告诉模型"这题很难"——结论会被题面带偏。
    """
    lines = ["下列引脚的引脚名与网络名如下，请逐个判断每个引脚该配置成什么角色。", ""]
    for p in pins:
        lines.append(f"- 引脚 {p.semantic_name} | 网络名：{p.net or '(空)'}")
    lines.append("")
    lines.append("只输出 JSON 数组，pin 字段用上面给出的引脚名（如 PA0）。")
    return chr(10).join(lines)


def ask(provider: str, pins, timeout: int = 90, max_tokens: int = 1500) -> dict:
    """问一家模型，返回 {网络名: 角色}；失败返回 {'__error__': ...}。"""
    try:
        reply = agent.chat(provider, neutral_prompt(pins), system=SYSTEM,
                           timeout=timeout, max_tokens=max_tokens)
    except Exception as exc:
        return {"__error__": f"{type(exc).__name__}: {exc}"}
    decisions = parse_reply(reply) or {}
    out = {}
    by_name = {p.semantic_name: p.net for p in pins}
    for pin_name, spec in decisions.items():
        net = by_name.get(pin_name, pin_name)
        role = spec.get("role") if isinstance(spec, dict) else str(spec)
        if role:
            out[net] = role
    if not out:
        out["__error__"] = "回复里没有可解析的 JSON"
        out["__raw__"] = (reply or "")[:300]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", nargs="*", default=None)
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--max-tokens", type=int, default=1500,
                    help="推理模型会先花大量 token 在 reasoning 上，给小了正文会被截空")
    args = ap.parse_args()

    pins = make_pins()
    names = args.provider or [p for p, cfg in agent.PROVIDERS.items()
                              if agent._api_key(cfg["key_env"])]
    print(f"样例 {len(LABELED)} 条（英文 {sum(1 for n,_ in LABELED if n.isascii())} / "
          f"中文 {sum(1 for n,_ in LABELED if not n.isascii())}），"
          f"厂商 {len(names)} 家\n")

    results: dict = {}
    for p in names:
        print(f"  询问 {p} …", end=" ", flush=True)
        t0 = time.time()
        results[p] = ask(p, pins, args.timeout, args.max_tokens)
        err = results[p].get("__error__")
        print(f"{'失败: ' + err[:60] if err else 'ok'}（{time.time()-t0:.1f}s）")

    ok_providers = [p for p in names if "__error__" not in results[p]]
    if not ok_providers:
        print("\n没有一家成功，无法做交叉校验")
        return 1

    # ── 逐题统计 ────────────────────────────────────────────
    rows = []
    for net, expect in LABELED:
        got = {p: results[p].get(net, "—") for p in ok_providers}
        n_ok = sum(1 for p in ok_providers if got[p] == expect)
        rows.append({
            "net": net, "expect": expect,
            "ascii": net.isascii(),
            "ok": n_ok, "total": len(ok_providers),
            "answers": got,
            "verdict": ("全对" if n_ok == len(ok_providers)
                        else "全错" if n_ok == 0 else "分歧"),
        })

    # ── 按厂商统计 ──────────────────────────────────────────
    per_provider = {}
    for p in ok_providers:
        en = [r for r in rows if r["ascii"]]
        zh = [r for r in rows if not r["ascii"]]
        per_provider[p] = {
            "all": f"{sum(1 for r in rows if r['answers'][p] == r['expect'])}/{len(rows)}",
            "ascii": f"{sum(1 for r in en if r['answers'][p] == r['expect'])}/{len(en)}",
            "chinese": f"{sum(1 for r in zh if r['answers'][p] == r['expect'])}/{len(zh)}",
        }

    print("\n=== 各厂商正确率 ===")
    print(f"{'厂商':<14}{'全部':>8}{'英文命名':>10}{'中文命名':>10}")
    for p, s in per_provider.items():
        print(f"{p:<14}{s['all']:>8}{s['ascii']:>10}{s['chinese']:>10}")

    print("\n=== 分歧分布 ===")
    for verdict in ("全对", "分歧", "全错"):
        sub = [r for r in rows if r["verdict"] == verdict]
        print(f"  {verdict}: {len(sub)} 条")
        for r in sub:
            if verdict != "全对":
                print(f"    {r['net']:<14} 期望 {r['expect']:<9} 答对 {r['ok']}/{r['total']}")

    print("\n=== 逐题矩阵（✓=对 ✗=错 —=没答）===")
    head = "题".ljust(14) + "".join(p[:6].ljust(8) for p in ok_providers)
    print(head)
    for r in rows:
        line = r["net"][:13].ljust(14)
        for p in ok_providers:
            a = r["answers"][p]
            line += ("✓" if a == r["expect"] else "—" if a == "—" else "✗").ljust(8)
        print(line)

    payload = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "providers": ok_providers,
        "failed": {p: results[p]["__error__"] for p in names if "__error__" in results[p]},
        "per_provider": per_provider,
        "items": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n已写入 {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
