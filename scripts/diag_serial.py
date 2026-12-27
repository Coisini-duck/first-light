#!/usr/bin/env python3
"""F401/F103 串口一键诊断（2026-12-27）。

用法：
    python scripts/diag_serial.py --port COM8

做三件事：
  1. 打开串口、读 1 秒（看固件有没有打印横幅）
  2. 持续发 0x55，同时用 SWD 读 GPIOA IDR（0x40020010），看 PA10(bit10) 是否抖动
     → 抖 = CH340 TXD 已到 PA10；不抖 = 线没通
  3. 发 PING-12345，等回显（固件回了 = 双向通）

只读 SWD（HotPlug），不烧录、不复位。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time

PROG = os.path.join(os.environ.get("LOCALAPPDATA", ""),
                    r"stm32cube\bundles\programmer\2.23.0\bin\STM32_Programmer_CLI.exe")


def read_idr() -> int | None:
    """用 HotPlug 读 GPIOA->IDR（0x40020010），失败返回 None。"""
    try:
        r = subprocess.run([PROG, "-c", "port=SWD", "mode=HotPlug", "-r32", "0x40020010", "1"],
                           capture_output=True, text=True, timeout=20)
    except Exception:
        return None
    for line in r.stdout.splitlines():
        if line.strip().startswith("0x40020010"):
            try:
                return int(line.split(":")[1].strip(), 16)
            except Exception:
                return None
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True, help="COMx（CH340）")
    ap.add_argument("--bit", default="10", choices=["9", "10"], help="看的引脚位：PA9=9(MCU TX)，PA10=10(MCU RX)")
    ap.add_argument("--seconds", type=float, default=6.0)
    a = ap.parse_args()
    bit = int(a.bit)

    try:
        import serial
    except ImportError:
        print("缺 pyserial：pip install pyserial")
        return 2

    print(f"[1] 打开 {a.port} 115200 …")
    s = serial.Serial(a.port, 115200, timeout=0.3)
    time.sleep(0.2)
    s.reset_input_buffer()
    banner = b""
    t0 = time.time()
    while time.time() - t0 < 1.0:
        banner += s.read(256)
    print("    横幅/首包:", repr(banner[:120]), "" if banner else "（0 字节）")

    print("[2] 发 0x55 的同时读 GPIOA IDR …（SWD HotPlug）")
    stop = threading.Event()

    def spam():
        while not stop.is_set():
            try:
                s.write(b"\x55" * 64)
            except Exception:
                return
            time.sleep(0.002)

    th = threading.Thread(target=spam, daemon=True)
    th.start()
    vals = []
    t0 = time.time()
    while time.time() - t0 < a.seconds:
        v = read_idr()
        if v is not None:
            vals.append((v >> bit) & 1)
    stop.set()
    th.join(timeout=1)
    if not vals:
        print("    读不到 IDR（ST-Link 不在？先 STM32_Programmer_CLI -c port=SWD -l 看 0x433）")
        toggled = None
    else:
        toggled = len(set(vals)) > 1
        print(f"    PA{bit} 采样 {len(vals)} 次：0={vals.count(0)} 1={vals.count(1)} → {'✅ 在抖（线通了）' if toggled else '❌ 不抖（线没到）'}")

    print("[3] 发 PING-12345 等回显 …")
    s.reset_input_buffer()
    s.write(b"PING-12345")
    time.sleep(0.4)
    echo = s.read(64)
    print("    回显:", repr(echo), "✅ 双向通" if echo else "❌ 无回显")
    s.close()

    print("\n结论：")
    print("  · 回显有 → 串口判定 OK（本诊断只测 3 项；完整 9 项 用 verify_all）")
    print("  · 抖动无 → 换线 / 确认 CH340 TXD→PA10、RXD→PA9（见 嵌入式\\F401_串口排查预案_20261227.md）")
    return 0 if echo else 1


if __name__ == "__main__":
    sys.exit(main())
