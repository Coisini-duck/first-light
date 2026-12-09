"""UART 压力测试：连续灌字节，看固件丢不丢。

为什么值得测
------------
轮询接收（`HAL_UART_Receive` 带 10 ms 超时）在主循环里是阻塞的：两次轮询之间
到达的字节会躺在 DR 寄存器里被下一个覆盖，直接消失。低速看不出来，一压就露馅。

中断接收 + 环形缓冲把它变成**可量化**的：中断只入队、不阻塞，满了才计数。

怎么判"没丢"
------------
不逐字节比对——丢一个字节后面全错位，比对会假报一堆"不一致"。改成让固件自己算：

```
C  ->  RXSTAT:<收到的字节数>:<字节和>:<溢出次数>
```

主机算什么，固件就算什么，两个数字对上就是没丢。这招对丢字节、错位、重复都灵敏。

用法::

    python scripts/stress_uart.py --port COM9
"""
from __future__ import annotations

import argparse
import threading
import time

import serial

CMD_BYTES = {ord(b) for b in "DSOCERF"}


def pattern(n: int) -> bytes:
    """可校验的模式：避开命令字节，其余用可打印区间。"""
    out = bytearray()
    i = 1
    while len(out) < n:
        b = 0x20 + (i % 90)
        if b not in CMD_BYTES:
            out.append(b)
        i += 1
    return bytes(out)


def read_line(s: serial.Serial, prefix: str, timeout: float = 3.0) -> str:
    buf = b""
    end = time.time() + timeout
    while time.time() < end:
        buf += s.read(256)
        for line in buf.decode("utf-8", "replace").splitlines():
            if line.startswith(prefix):
                return line
    return ""


def run(port: str, n: int, drain: bool, echo_off: bool = True) -> dict:
    """drain=True 边灌边读；False 不读，故意让缓冲溢出。"""
    payload = pattern(n)
    s = serial.Serial(port, 115200, timeout=0.05)
    time.sleep(0.3)
    s.reset_input_buffer()

    stop = threading.Event()
    drained = [0]

    def reader():
        while not stop.is_set():
            chunk = s.read(512)
            drained[0] += len(chunk)

    th = None
    if drain:
        th = threading.Thread(target=reader, daemon=True)
        th.start()

    # 先复位计数（否则跨会话累加，比对永远对不上）
    s.write(b"R")
    read_line(s, "RST:")
    # 回显是逐字节原样发回，收发同速会把链路塞满——那样测的是链路吞吐，
    # 不是接收路径。用绝对值命令定死状态：E=开、F=关，命令字节数才可预期。
    mode = b"F" if echo_off else b"E"
    s.write(mode)
    read_line(s, "ECHO:")

    t0 = time.time()
    for i in range(0, n, 256):
        s.write(payload[i:i + 256])
    if th:
        time.sleep(0.8)          # 让回显排空
        stop.set()
        th.join(timeout=5)
    else:
        time.sleep(1.5)          # 不读：让环形缓冲填满
    elapsed = time.time() - t0

    s.reset_input_buffer()
    s.write(b"C")
    line = read_line(s, "RXSTAT:")
    s.close()

    stat = {"sent": n, "drained": drained[0], "elapsed_ms": int(elapsed * 1000)}
    if line:
        p = line.split(":")
        stat.update({"dev_count": int(p[1]), "dev_sum": int(p[2]),
                     "dev_ovf": int(p[3])})
        # 固件计数里除了数据，还包含压测前那条 E 和查询用的 C，共 2 个命令字节
        stat["ok"] = (stat["dev_count"] == n + 2
                      and stat["dev_sum"] == sum(payload) + ord("F" if echo_off else "E") + ord("C"))
    else:
        stat["ok"] = False
        stat["error"] = "没收到 RXSTAT"
    stat["host_sum"] = sum(payload) + ord("F" if echo_off else "E") + ord("C")
    return stat


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM9")
    ap.add_argument("--bytes", type=int, default=4096)
    args = ap.parse_args()

    print(f"=== 边灌边读 {args.bytes} 字节（正常用法）===")
    a = run(args.port, args.bytes, drain=True)
    if a.get("dev_count") is None:
        print("  ❌", a.get("error"))
        return 2
    print(f"  主机送出 {a['sent']}，固件计数 {a['dev_count']}（含模式命令与 C 两个字节），"
          f"溢出 {a['dev_ovf']}")
    print(f"  字节和：主机 {a['host_sum']} / 固件 {a['dev_sum']}  "
          f"{'一致 ✅' if a['dev_sum'] == a['host_sum'] else '不一致 ❌'}")
    print(f"  耗时 {a['elapsed_ms']} ms")
    print("  判定：" + ("✅ 零丢失" if a["ok"] else "❌ 有丢失"))

    print(f"\n=== 只灌不读 {args.bytes} 字节（故意堵住）===")
    b = run(args.port, args.bytes, drain=False)
    if b.get("dev_count") is not None:
        print(f"  固件计数 {b['dev_count']} / 溢出 {b['dev_ovf']}")
        if b["dev_ovf"] > 0:
            print("  判定：✅ 溢出被如实计数（不是丢得无声无息）")
        else:
            print("  判定：⚠️ 没压出溢出 —— CH340 与 Windows 驱动自带几 KB 缓冲，"
                  "主机不读也会被它们吞掉，这个平台压不满固件的环形缓冲")
    return 0 if a["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
