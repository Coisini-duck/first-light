"""陷阱题集：题目本身要可辩护，规则基线不能退。

两件事必须钉住：
1. 每题都有 rationale 与唯一正解，否则这道题没有资格当考题
2. 规则基线当前 8/8 —— 退了说明检查能力被改弱了
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import bench_traps                            # noqa: E402
from first_light.checks import check           # noqa: E402

BENCH = json.loads((ROOT / "docs" / "benchmark_traps.json").read_text(encoding="utf-8"))


def test_every_item_has_rationale_and_category():
    for it in BENCH["items"]:
        assert it["rationale"].strip(), it["id"]
        assert it["cat"] in BENCH["categories"], it["id"]
        assert it["pins"], it["id"]


def test_ids_unique():
    ids = [it["id"] for it in BENCH["items"]]
    assert len(ids) == len(set(ids))


def test_rule_baseline_is_perfect():
    """规则全对是当前事实。哪天真加了更难的题导致这里下降，是有意义的信号。"""
    bad = []
    for it in BENCH["items"]:
        findings = check(bench_traps.build(it), it["mcu"], plan=bench_traps.plan_of(it))
        ok, why = bench_traps.score_item(it, findings)
        if not ok:
            bad.append(f"{it['id']}: {why}")
    assert not bad, bad


def test_no_item_expects_a_code_we_never_produce():
    known = {"PIN_CONFLICT", "NET_FUNC_MISMATCH", "BUS_SHARED"}
    for it in BENCH["items"]:
        for c in it["expect"]:
            assert c in known, f"{it['id']} 期望了不存在的代码 {c}"
