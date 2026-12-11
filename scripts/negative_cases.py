"""三个反向案例演示（立项书承诺项）。

    python scripts/negative_cases.py

每条案例都断言"必须报出指定问题"，缺一即退出码非 0。
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.checks import check, summarise      # noqa: E402
from first_light.parser.esch2 import Pin, Project   # noqa: E402


def prj(*pins):
    return Project(parts=[], pins=list(pins), nets=[])


CASES = []


def case(no, title, expect_code, builder, plan=None):
    CASES.append((no, title, expect_code, builder, plan))


case(1, "引脚复用冲突：PA9 同时被 USART1_TX 和 TIM1_CH2 占用", "PIN_CONFLICT",
     lambda: prj(),
     SimpleNamespace(usarts=[SimpleNamespace(pins={"TX": "PA9"})],
                     timers=[SimpleNamespace(pins={"CH2": "PA9"})],
                     adcs=[], i2cs=[]))
case(2, "网络名与功能不符：叫 UART3_TX，却接在只有定时器的 PA0", "NET_FUNC_MISMATCH",
     lambda: prj(Pin("U1", "10", semantic_name="PA0", net="UART3_TX")))
case(3, "多器件共用总线：U1 与 U2 挂同一条 I2C1", "BUS_SHARED",
     lambda: prj(Pin("U1", "1", semantic_name="PB6", net="EEPROM_SCL"),
                 Pin("U2", "1", semantic_name="PB7", net="SENSOR_SDA")))


def main() -> int:
    bad = 0
    print("=== 反向案例（立项承诺项）===\n")
    for no, title, code, builder, plan in CASES:
        fs = check(builder(), "STM32F103C8", plan=plan)
        got = [f for f in fs if f.code == code]
        ok = bool(got)
        if not ok:
            bad += 1
        print(f"案例 {no} · {title}")
        print(f"  期望报出 : {code}")
        print(f"  实际结果 : {'✅ 已报出' if ok else '❌ 未报出'}")
        for line in summarise(fs).splitlines()[1:]:
            print("  " + line)
        print()

    print(f"三条案例：{len(CASES) - bad}/{len(CASES)} 达到预期")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
