#!/usr/bin/env python
"""从 STM32CubeMX 的 MCU 数据库 XML 生成引脚功能表（不手抄数据手册）。

数据源：`<CubeMX>/db/mcu/STM32F401C(B-C)Ux.xml`（STM32CubeMX 6.18.1，ST 官方 db）。
为什么走这条路：`mcu/__init__.py` 的规矩是「引脚功能表是知识，缺表宁可拒绝，不猜」——
手敲 48 个脚的多功能映射一定会错几位，所以让官方库出表、脚本只做过滤与落盘。

用法::

    python scripts/gen_pinmap_from_cubemx.py \
        "E:/ST/STM32CubeMX/db/mcu/STM32F401C(B-C)Ux.xml" \
        src/first_light/mcu/f401cc.py

过滤口径与 F103 表保持一致：USARTx_TX/RX、I2Cx_SCL/SDA、TIMx_CHy、ADC1_INx。
（SPI / USB / SYS_ 这类不进表——F1 那张表也没有，`checks.py` 只按这套词表比。）
"""
from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PORT_PIN = re.compile(r"^P([A-K])(\d{1,2})(?:[\s\-].*)?$")
KEEP_SIG = re.compile(r"^(USART\d+_(?:TX|RX)|I2C\d+_(?:SCL|SDA)|TIM\d+_CH\d+|ADC1_IN\d+)$")


def parse(xml_path: Path):
    root = ET.parse(xml_path).getroot()
    tag = root.tag
    ns = tag[: tag.index("}") + 1] if tag.startswith("{") else ""

    pins = {}
    for p in root.iter(ns + "Pin"):
        name = p.get("Name", "")
        if p.get("Type") == "Power":
            continue
        m = PORT_PIN.match(name)
        if not m:
            continue
        port, num = m.group(1), int(m.group(2))
        sigs = []
        for s in p.findall(ns + "Signal"):
            sn = s.get("Name", "")
            if KEEP_SIG.match(sn) and sn not in sigs:
                sigs.append(sn)
        pins[(port, num)] = sigs
    return pins


def render(pins, model="STM32F401CC", source="STM32F401C(B-C)Ux.xml (STM32CubeMX 6.18.1, UFQFPN48)"):
    L = ['"""STM32F401CC（Black Pill / UFQFPN48）引脚功能表 —— **自动生成，别手改**。',
         "",
         f"数据源：{source}  生成脚本：scripts/gen_pinmap_from_cubemx.py",
         "过滤口径同 F103 表：USARTx_TX/RX、I2Cx_SCL/SDA、TIMx_CHy、ADC1_INx（SPI/USB/SYS 未收录）。",
         '"""',
         "from __future__ import annotations",
         "",
         "MODEL = %r" % model,
         "",
         f"PIN_FUNCS = {{"]
    for (port, num) in sorted(pins):
        sigs = pins[(port, num)]
        L.append('    ("%s", %d): %s,' % (port, num, sigs if sigs else "[]"))
    L += ["}", "", "PACKAGE_PORTS = {"]
    ports = {}
    for (port, num) in pins:
        ports.setdefault(port, set()).add(num)
    for port in sorted(ports):
        L.append('    "%s": {%s},' % (port, ", ".join(str(x) for x in sorted(ports[port]))))
    L += ["}", ""]
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("xml")
    ap.add_argument("out", nargs="?", default=str(Path(__file__).resolve().parents[1] / "src" / "first_light" / "mcu" / "f401cc.py"))
    args = ap.parse_args(argv)

    pins = parse(Path(args.xml))
    if len(pins) < 20:
        print(f"只解析到 {len(pins)} 个引脚，不对：{args.xml}", file=sys.stderr)
        return 2
    n_func = sum(1 for v in pins.values() if v)
    Path(args.out).write_text(render(pins), encoding="utf-8")
    print(f"写出 {args.out}：引脚 {len(pins)}，有外设功能 {n_func}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
