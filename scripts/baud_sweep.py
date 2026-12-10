"""波特率扫描：测出中断接收的真实带宽上限。

为什么要测
----------
"115200 下零丢失"只说明够用，不说明**多快开始丢**。评委（和以后的自己）真正想知道的是
能力边界在哪。所以把波特率往上推，直到开始丢字节，把拐点找出来。

方法：每个波特率重新生成固件（波特率是编译期参数）→ 烧录 → 关回显 →
灌 4096 字节 → 用固件的 RXSTAT 计数与字节和对账。

用法::

    python scripts/baud_sweep.py --port COM9
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from first_light.project import emit_project        # noqa: E402
import e2e                                          # noqa: E402
import stress_uart                                  # noqa: E402

PINS = str(ROOT / "samples" / "f103_diag" / "pins.json")
SDK = r"E:/MCU/projects/F103_Diag"
SDK_WSL = "/mnt/e/MCU/projects/F103_Diag"
BUILD = ROOT / "build" / "baud_sweep"

BAUDS = [115200, 230400, 460800, 921600, 1500000]
N = 4096


def run_one(baud: int, port: str, rx_mode: str = "irq") -> dict:
    shutil.rmtree(BUILD, ignore_errors=True)
    emit_project(PINS, SDK, str(BUILD), roles={"PA1": "ADC1_IN1"}, selftest=True,
                 baud=baud, rx_mode=rx_mode, sdk_for_makefile=SDK_WSL)
    if not e2e.do_build(BUILD):
        return {"baud": baud, "error": "build"}
    if not e2e.do_flash(BUILD / "build" / "app.hex"):
        return {"baud": baud, "error": "flash"}

    # 注意：固件与主机必须同一波特率，stress_uart 里写死 115200，
    # 这里单独实现一份带 baud 参数的压测
    import threading
    import time
    import serial

    payload = stress_uart.pattern(N)
    try:
        s = serial.Serial(port, baud, timeout=0.05)
    except Exception as ex:
        return {"baud": baud, "error": f"open: {ex}"}
    time.sleep(0.4)
    s.reset_input_buffer()

    # 复位计数 + 关回显
    s.write(b"R")
    stress_uart.read_line(s, "RST:")
    s.write(b"F")
    stress_uart.read_line(s, "ECHO:")

    stop = threading.Event()

    def drain():
        while not stop.is_set():
            s.read(4096)

    th = threading.Thread(target=drain, daemon=True)
    th.start()

    t0 = time.time()
    step = 256
    for i in range(0, N, step):
        s.write(payload[i:i + step])
    t1 = time.time()          # 只计"灌数据"这一段，后面的等待不算吞吐
    time.sleep(1.0)
    stop.set()
    th.join(timeout=5)
    elapsed = t1 - t0

    s.reset_input_buffer()
    s.write(b"C")
    line = stress_uart.read_line(s, "RXSTAT:", 3.0)
    s.close()

    if not line:
        return {"baud": baud, "error": "no RXSTAT"}
    p = line.split(":")
    cnt, sm, ovf = int(p[1]), int(p[2]), int(p[3])
    expect_cnt = N + 2
    expect_sum = sum(payload) + ord("F") + ord("C")
    return {"baud": baud, "count": cnt, "sum": sm, "ovf": ovf,
            "lost": expect_cnt - cnt, "ok": cnt == expect_cnt and sm == expect_sum,
            "ms": int(elapsed * 1000),
            "kbps": round(N * 10 / max(elapsed, 1e-3) / 1024, 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM9")
    ap.add_argument("--rx", default="irq", choices=["irq", "dma"])
    args = ap.parse_args()

    rows = []
    for b in BAUDS:
        print(f"[{b}] {args.rx} 生成→编译→烧录→压测 {N} 字节 ...", end=" ", flush=True)
        r = run_one(b, args.port, args.rx)
        rows.append(r)
        if "error" in r:
            print(f"跳过（{r['error']}）")
        else:
            lost = r.get("lost", 0)
            tag = "✅ 零丢失" if r["ok"] else f"❌ 丢 {lost}"
            print(f"{tag}　计数 {r['count']} / 溢出 {r['ovf']}")

    print("\n| 波特率 | 结果 | 固件计数 | 溢出 | 用时 |")
    print("|---|---|---|---|---|")
    for r in rows:
        if "error" in r:
            print(f"| {r['baud']} | {r['error']} | — | — | — |")
        else:
            lost = r["lost"]
            print(f"| {r['baud']} | {'✅ 零丢失' if r['ok'] else f'❌ 丢 {lost}'} "
                  f"| {r['count']} | {r['ovf']} | {r['ms']} ms |")

    ok = [r for r in rows if r.get("ok")]
    if ok:
        print(f"\n零丢失的最高波特率：**{max(r['baud'] for r in ok)}**")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
