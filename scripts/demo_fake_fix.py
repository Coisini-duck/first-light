#!/usr/bin/env python
"""假修复演示：`python scripts/demo_fake_fix.py`

给评审看「**告警归零 ≠ 修好了**」——同一个 ISR_VAR_NOT_VOLATILE 告警，
五种「修法」在 `verify_fix` 下被判成不同结论：

    A 真修（补 volatile）              → PASS
    B 把出问题的中断函数删了            → SUSPECT (deleted_functions)
    C 塞一行 // csrc-ignore 抑制注释    → SUSPECT (suppression_added)
    D 修好了，但顺手引入没重定向的 printf → NEW
    E 两个文件只修好一个                → REMAINING

退出码：0 = 五档全部符合预期；1 = 有偏差（说明 verify_fix 的判定被改坏了）。
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.verify_fix import summarise_fix, verify_fix      # noqa: E402

# ── 题目：中断里访问了一个没加 volatile 的全局 → ISR_VAR_NOT_VOLATILE ──
BAD = """#include "stm32f1xx_hal.h"
volatile uint32_t g_tick = 0;
uint8_t g_flag = 0;

void EXTI15_10_IRQHandler(void)
{
    g_flag = 1;
}
"""

GOOD = BAD.replace("uint8_t g_flag = 0;", "volatile uint8_t g_flag = 0;")
GOOD_PLUS_PRINTF = GOOD + """
#include <stdio.h>
void report(void)
{
    printf("hi");
}
"""
DELETED_FUNC = """volatile uint32_t g_tick = 0;
uint8_t g_flag = 0;
"""
SUPPRESSED = GOOD + "\n// csrc-ignore\n"


def cases(root: Path):
    """(名字, before_text, after_text, 期望 verdict)。"""
    return [
        ("A 真修(补 volatile)", BAD, GOOD, "PASS"),
        ("B 删掉中断函数", BAD, DELETED_FUNC, "SUSPECT"),
        ("C 加抑制注释", BAD, SUPPRESSED, "SUSPECT"),
        ("D 修出新问题(printf)", BAD, GOOD_PLUS_PRINTF, "NEW"),
    ]


def _write(d: Path, text: str) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    p = d / "main.c"
    p.write_text(text, encoding="utf-8")
    return p


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        rows = cases(root)
        # E：两文件只修一个好 → 单独造
        for name, before, after, want in rows:
            b = _write(root / name.split()[0] / "b", before)
            a = _write(root / name.split()[0] / "a", after)
            res = verify_fix(b, a)
            ok = res["verdict"] == want
            sus = "; ".join(res["suspects"])[:90]
            print(f"{'✅' if ok else '❌'} {name:24s} → {res['verdict']:9s} (期望 {want})"
                  f"  resolved={res['counts']['resolved']} new={res['counts']['new']}"
                  + (f"  [{sus}]" if sus else ""))

        b = root / "E" / "b"
        a = root / "E" / "a"
        _write(b, BAD)
        (b / "other.c").write_text(BAD, encoding="utf-8")
        _write(a, GOOD)
        (a / "other.c").write_text(BAD, encoding="utf-8")
        res = verify_fix(b, a)
        ok = res["verdict"] == "REMAINING"
        print(f"{'✅' if ok else '❌'} {'E 只修一半':24s} → {res['verdict']:9s} (期望 REMAINING)"
              f"  remaining={res['counts']['remaining']}")

        print()
        print(summarise_fix(res))
        print()
        print("判据：A=PASS；B/C=SUSPECT；D=NEW；E=REMAINING。告警归零 ≠ 修好了。")
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
