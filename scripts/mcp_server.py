"""MCP Server：把生成器暴露成 Agent 可直接调用的工具。

为什么手写而不用官方 SDK
------------------------
本项目全程零第三方依赖（标准库之外一概不装），理由是"评委 clone 下来就能跑"。
MCP 的传输层就是 **JSON-RPC 2.0 over stdio**，协议本身很薄——手写 200 行，
比为了它引入一个 SDK 及其依赖树更符合这个仓库的性格。

支持的协议方法：
  initialize      → 返回 serverInfo 与 capabilities
  tools/list      → 列出工具
  tools/call      → 调用工具

为什么 `verify` 需要 confirm_board
-----------------------------------
MCP 的调用方是**模型**。让模型可以无确认地烧写真实板子，是危险的默认值。
所以上板类工具强制带 `confirm_board: true`，并且文档里写清"这个参数要由人给"。

用法::

    python scripts/mcp_server.py            # stdio 模式，给 MCP 宿主管道用
    python scripts/mcp_server.py --selftest # 本地自检：走一遍 initialize/list/call
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.checks import check, states, state_of, summarise   # noqa: E402
from first_light.revdiff import diff_pins, summarise as revdiff_summarise   # noqa: E402
from first_light.diagnose import diagnose               # noqa: E402
from first_light.mcu import detect_target               # noqa: E402
from first_light.parser import load_netlist, load_pins_json   # noqa: E402
from first_light.parser.ioc import load_ioc             # noqa: E402
from first_light.project import emit_project            # noqa: E402
from first_light.targets import esp_idf                 # noqa: E402

PROTOCOL = "2026-06-18"


# ── 工具实现 ────────────────────────────────────────────────
def _load(path: str):
    low = path.lower()
    if low.endswith(".ioc"):
        return load_ioc(path)
    if low.endswith(".net"):
        return load_netlist(path)
    return load_pins_json(path)


def tool_read_pins(path: str) -> dict:
    """读工程，回报器件/引脚/网络与外设，**不生成任何东西**。"""
    prj = _load(path)
    model, why, hard = detect_target(prj)
    return {
        "parts": len(prj.parts),
        "pins": len(prj.pins),
        "nets": len(prj.nets),
        "model": model or "",
        "model_note": why,
        "unsupported": bool(hard),
        "findings": [str(f) for f in check(prj, model or "")],
    }


def tool_generate(path: str, out: str, target: str = "stm32",
                  sdk: str = "", roles: Dict[str, str] | None = None) -> dict:
    """生成工程。STM32 需要 sdk；ESP32 不需要。反向检查结果一并返回。"""
    prj = _load(path)
    if target == "esp32":
        info = esp_idf.write(out, prj.pins)
        return {"target": "esp32", "out": info["out"], "pins": info["pins"],
                "skipped": [f"GPIO{g} {n}: {w}" for g, n, w in info["skipped"]]}

    if not sdk:
        return {"error": "生成 STM32 工程需要 sdk 参数（CubeMX 工程目录）"}
    info = emit_project(path, sdk, out, roles=roles or {})
    return {"target": "stm32", "out": str(out), "pins": info["pins"],
            "peripherals": info["peripherals"] if isinstance(info["peripherals"], str)
            else " ".join(info["peripherals"]),
            "findings": [str(f) for f in check(prj, info.get("target", ""))]}


def tool_diagnose(design_hz: int, design_duty: int, measured_hz: int,
                  measured_duty: int, amp: int, fs_hz: int = 0) -> dict:
    """只做归因，不碰硬件。给 Agent 一个"先想清楚是谁的错"的入口。"""
    d = diagnose({"design_hz": design_hz, "design_duty": design_duty,
                  "measured_hz": measured_hz, "measured_duty": measured_duty,
                  "amp": amp}, fs_hz=fs_hz)
    return {"kind": d.kind, "cause": d.cause, "fix": d.fix,
            "evidence": d.evidence, "may_tune_params": d.kind == "PARAM"}


def tool_verify(port: str, confirm_board: bool = False) -> dict:
    """烧录并跑九项验收。**必须由人确认板子已就绪**。"""
    if not confirm_board:
        return {"error": "拒绝执行：上板操作需要 confirm_board=true，且该参数必须由人给出。",
                "hint": "让用户确认板子已插好、可随时断电；由人明确同意后，再在调用参数里传 confirm_board=true。"}
    import e2e
    out = ROOT / "build" / "workflow"
    if not (out / "build" / "app.hex").exists():
        return {"error": "没有可烧录的 hex，请先调用 generate 并编译"}
    flashed = e2e.do_flash(out / "build" / "app.hex")
    text = e2e.do_verify(port) if flashed else ""
    return {"flashed": flashed, "selftest": (text or "").strip().splitlines()[-1:] or []}



def tool_bench(providers: list = None, confirm_cost: bool = False) -> dict:
    """跑陷阱题基线。默认只跑规则（零成本）；要跑模型必须显式放行费用。"""
    import json as _json
    import bench_traps as bt
    from first_light.checks import check

    bench = _json.loads((ROOT / "docs" / "benchmark_traps.json").read_text(encoding="utf-8"))
    items = bench["items"]
    rows = []
    for it in items:
        findings = check(bt.build(it), it["mcu"], plan=bt.plan_of(it))
        ok, why = bt.score_item(it, findings)
        rows.append({"id": it["id"], "cat": it["cat"], "ok": ok, "why": why})
    passed = sum(1 for r in rows if r["ok"])
    rules = {"score": f"{passed}/{len(rows)}",
             "failed": [r for r in rows if not r["ok"]]}

    if not providers:
        return {**rules, "note": "只跑了规则侧（零成本）。要跑模型请传 providers 并置 confirm_cost=true。"}

    # ── 费用闸门：与 verify 的 confirm_board 同一套思路，闸门放服务端 ──
    if not confirm_cost:
        return {**rules,
                "error": "拒绝调用模型：会产生 API 费用且耗时数分钟，需要 confirm_cost=true。",
                "hint": "先告诉用户将调用哪几家、大概花费多少；由人明确同意后，再在参数里传 confirm_cost=true。"}

    import bench_traps_llm as bt_llm
    from first_light import agent

    prompt = bt_llm.build_prompt(items)
    out = {}
    for prov in providers:
        try:
            reply = agent.chat(prov, prompt, system=bt_llm.SYSTEM,
                               timeout=420, max_tokens=32000)
            parsed = bt_llm.parse_codes(reply)
        except Exception as exc:
            out[prov] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
            continue
        if not parsed:
            out[prov] = {"error": "回复无法解析成 JSON 数组"}
            continue
        n = sum(1 for it in items
                if bt_llm.score(it, parsed.get(it["id"], set()))[0])
        wrong = [it["id"] for it in items
                 if not bt_llm.score(it, parsed.get(it["id"], set()))[0]]
        out[prov] = {"score": f"{n}/{len(items)}", "wrong": wrong}

    return {**rules, "providers": out,
            "note": "规则侧与模型侧同题同口径；口径差异（如 T05 共用总线）不应算作能力差距。"}


def tool_check_design(path: str, mcu: str = "",
                      roles: Dict[str, str] | None = None) -> dict:
    """完整反向检查：逐条返回 Finding（引脚冲突 / 网络名与功能不符 / 总线 / 多板…）。

    与 read_pins 的区别：read_pins 给的是摘要（一行一条的 str），这里给**结构化**的
    每条问题（code / level / state / target / message / evidence），外加五态计数。
    只读：不生成、不烧录、不碰硬件。
    """
    prj = _load(path)
    model = mcu or ""
    if not model:
        model, _why, _hard = detect_target(prj)
        model = model or ""
    findings = check(prj, model, roles=roles or None)
    st = states(findings)
    return {
        "path": path,
        "mcu": model or "(未识别)",
        "pass": not findings,
        "fail": st["FAIL"],
        "risk": st["RISK"],
        "unknown": st["UNKNOWN"],
        "findings": [{
            "code": f.code,
            "level": f.level,
            "state": state_of(f.level),
            "target": f.target,
            "message": f.message,
            "evidence": list(f.evidence)[:5],
        } for f in findings],
        "summary": summarise(findings),
    }


def tool_diff_revisions(path_a: str, path_b: str) -> dict:
    """改板回归：比两版工程/引脚表（旧 → 新），回报漂移。

    改板后旧固件不会自己知道脚换了 —— 先跑这个：moved/removed → DRIFT，
    列出「旧固件还写着哪些脚」，该按新引脚表重新生成初始化。
    """
    a, b = _load(path_a), _load(path_b)
    d = diff_pins(a, b)
    out = d.as_dict()
    out["summary"] = revdiff_summarise(d)
    return out


def tool_lint_csrc(path: str, family: str = "f1") -> dict:
    """源码纪律检查（8 条规则）：对 .c/.h 文件或整个工程目录做只读静态检查。

    family 决定中断向量表（f1 / f4 / g030 / l0）。源码类问题编译常常能过、上板才炸，
    所以单独成一个工具让 Agent 在「生成完」之后还能再自检一次。
    """
    from first_light import csrc

    p = Path(path)
    skip = {"Drivers", "CMSIS", "Middlewares", "build", "out", "logs"}
    if p.is_dir():
        files = [q for q in sorted(list(p.rglob("*.c")) + list(p.rglob("*.h")))
                 if not skip & set(q.relative_to(p).parts)]
    elif p.is_file():
        files = [p]
    else:
        return {"error": f"路径不存在：{path}"}
    if not files:
        return {"error": f"{path} 下没有 .c/.h 文件"}

    findings = csrc.lint_files(files, family=family)
    st = states(findings)
    return {
        "path": path,
        "family": family,
        "n_files": len(files),
        "files": [q.name for q in files][:20],
        "pass": not findings,
        "fail": st["FAIL"],
        "risk": st["RISK"],
        "unknown": st["UNKNOWN"],
        "codes": sorted({f.code for f in findings}),
        "findings": [{
            "code": f.code,
            "level": f.level,
            "state": state_of(f.level),
            "target": f.target,
            "message": f.message,
        } for f in findings][:50],
        "summary": csrc.summarise(findings),
    }


TOOLS: Dict[str, Dict[str, Any]] = {
    "read_pins": {
        "fn": tool_read_pins,
        "desc": "读 EasyEDA/.ioc/网表，回报器件、引脚、网络、型号与反向检查结果。不生成任何东西。",
        "schema": {"type": "object", "properties": {
            "path": {"type": "string", "description": ".eprj3 目录 / .net / .ioc / pins.json"}},
            "required": ["path"]},
    },
    "generate": {
        "fn": tool_generate,
        "desc": "从工程生成固件工程。target=stm32 需要 sdk；target=esp32 不需要。",
        "schema": {"type": "object", "properties": {
            "path": {"type": "string"},
            "out": {"type": "string"},
            "target": {"type": "string", "enum": ["stm32", "esp32"]},
            "sdk": {"type": "string", "description": "CubeMX 工程目录（STM32 必填）"},
            "roles": {"type": "object", "description": '引脚角色覆盖，如 {"PA1":"ADC1_IN1"}'}},
            "required": ["path", "out"]},
    },
    "diagnose": {
        "fn": tool_diagnose,
        "desc": "把实测与设计值对比后归因：GEN(改代码)/PARAM(可调参数)/HW(查接线)/OK。",
        "schema": {"type": "object", "properties": {
            "design_hz": {"type": "integer"}, "design_duty": {"type": "integer"},
            "measured_hz": {"type": "integer"}, "measured_duty": {"type": "integer"},
            "amp": {"type": "integer"}, "fs_hz": {"type": "integer"}},
            "required": ["design_hz", "design_duty", "measured_hz", "measured_duty", "amp"]},
    },
    "bench": {
        "fn": tool_bench,
        "desc": "跑陷阱题基线（26 条）。默认只跑规则侧（零成本、毫秒级）；"
                "传 providers 且 confirm_cost=true 才会调用模型（会产生费用、耗时数分钟）。",
        "schema": {"type": "object", "properties": {
            "providers": {"type": "array", "items": {"type": "string"},
                          "description": "要评测的厂商，如 [\"deepseek\", \"qwen\"]；省略则只跑规则"},
            "confirm_cost": {"type": "boolean",
                             "description": "调用模型会产生费用，必须由人同意后置 true"}},
            "required": []},
    },
    "verify": {
        "fn": tool_verify,
        "desc": "烧录并跑九项验收。需要 confirm_board=true，该参数必须由人给出。",
        "schema": {"type": "object", "properties": {
            "port": {"type": "string"}, "confirm_board": {"type": "boolean"}},
            "required": ["port"]},
    },
    "check_design": {
        "fn": tool_check_design,
        "desc": "完整反向检查：逐条返回 Finding（code/level/state/target/message/evidence）+ 五态计数。"
                "比 read_pins 细：read_pins 只给摘要，这里给结构化问题列表。只读，不生成不烧录。",
        "schema": {"type": "object", "properties": {
            "path": {"type": "string", "description": ".eprj3 目录 / .net / .ioc / pins.json"},
            "mcu": {"type": "string", "description": "可选：芯片型号，如 STM32F103C8；省略则自动识别"},
            "roles": {"type": "object", "description": '引脚角色覆盖，如 {"PA1":"ADC1_IN1"}'}},
            "required": ["path"]},
    },
    "diff_revisions": {
        "fn": tool_diff_revisions,
        "desc": "改板回归：比两版工程/引脚表（旧 → 新），回报 moved/added/removed 与 DRIFT；"
                "DRIFT 时列出「旧固件还写着的脚」——该重新生成固件。只读。",
        "schema": {"type": "object", "properties": {
            "path_a": {"type": "string", "description": "旧版：.eprj3 目录 / .net / .ioc / pins.json"},
            "path_b": {"type": "string", "description": "新版：同上"}},
            "required": ["path_a", "path_b"]},
    },
    "lint_csrc": {
        "fn": tool_lint_csrc,
        "desc": "源码纪律检查（8 条规则：向量名/volatile/ISR 阻塞/SysTick 冲突/printf 重定向/"
                "时钟使能/UART IRQ 入口/引脚重复初始化）。传 .c/.h 或工程目录（自动跳过 Drivers/build）。",
        "schema": {"type": "object", "properties": {
            "path": {"type": "string", "description": ".c/.h 文件，或一个工程目录"},
            "family": {"type": "string", "enum": ["f1", "f4", "g030", "l0"],
                       "description": "中断向量表家族，默认 f1"}},
            "required": ["path"]},
    },
}


# ── JSON-RPC 层 ────────────────────────────────────────────
def handle(req: dict) -> dict:
    mid = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def err(code, msg):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": msg}}

    if method == "initialize":
        return ok({"protocolVersion": PROTOCOL,
                   "serverInfo": {"name": "first-light", "version": "1.0.0"},
                   "capabilities": {"tools": {}}})
    if method == "tools/list":
        return ok({"tools": [{"name": k, "description": v["desc"],
                              "inputSchema": v["schema"]} for k, v in TOOLS.items()]})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name not in TOOLS:
            return err(-32601, f"未知工具 {name!r}")
        try:
            result = TOOLS[name]["fn"](**args)
        except TypeError as exc:
            return err(-32602, f"参数不对：{exc}")
        except Exception as exc:
            return err(-32000, f"{type(exc).__name__}: {exc}")
        return ok({"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]})
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    return err(-32601, f"未实现的方法 {method!r}")


def serve() -> int:
    for line in sys.stdin:
        # Windows 下经 PowerShell 管道时，首行可能带 UTF-8 BOM（\ufeff）→ json 解析会失败。
        # 2026-12-26 外部 Agent（Claude Code）实调时踩到：第一条 read_pins 被 BOM 打成解析失败。
        line = line.strip().lstrip("\ufeff")
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32700, "message": "解析失败"}}), flush=True)
            continue
        resp = handle(req)
        if resp is not None:
            print(json.dumps(resp, ensure_ascii=False), flush=True)
    return 0


def selftest() -> int:
    """本地走一遍握手与调用，不需要宿主管道。"""
    calls = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "read_pins", "arguments": {"path": "samples/f103_diag/pins.json"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "diagnose", "arguments": {
             "design_hz": 2000, "design_duty": 40, "measured_hz": 1000,
             "measured_duty": 39, "amp": 4094}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
         "params": {"name": "bench", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call",
         "params": {"name": "verify", "arguments": {"port": "COM9"}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
         "params": {"name": "check_design", "arguments": {"path": "samples/f103_diag/pins.json"}}},
        {"jsonrpc": "2.0", "id": 8, "method": "tools/call",
         "params": {"name": "diff_revisions", "arguments": {
             "path_a": "samples/f103_diag/pins.json",
             "path_b": "samples/f103_diag_revb/pins.json"}}},
    ]
    bad = 0
    for c in calls:
        r = handle(c)
        if r is None or "error" in (r or {}):
            bad += 1
        print(f"[{c['id']}] {c['method']:12s} "
              f"{'ok' if r and 'error' not in r else 'FAIL'}")
        if c["id"] == 3 and r:
            payload = json.loads(r["result"]["content"][0]["text"])
            print(f"      pins={payload['pins']} nets={payload['nets']} "
                  f"model={payload['model'] or '未识别'}")
        if c["id"] == 4 and r:
            payload = json.loads(r["result"]["content"][0]["text"])
            print(f"      归因={payload['kind']} may_tune_params={payload['may_tune_params']}")
        if c["id"] == 5 and r:
            payload = json.loads(r["result"]["content"][0]["text"])
            print(f"      规则基线={payload['score']} 失败={len(payload['failed'])}")
        if c["id"] == 6 and r:
            payload = json.loads(r["result"]["content"][0]["text"])
            print(f"      未确认时被拒：{payload['error'][:40]}…")
        if c["id"] == 7 and r:
            payload = json.loads(r["result"]["content"][0]["text"])
            print(f"      检查：{payload['fail']} FAIL / {payload['risk']} RISK / "
                  f"{payload['unknown']} UNKNOWN")
        if c["id"] == 8 and r:
            payload = json.loads(r["result"]["content"][0]["text"])
            print(f"      改板回归：{payload['verdict']}（moved {len(payload['moved'])}）")
    print(f"\n{len(calls) - bad}/{len(calls)} 通过")
    return 0 if bad == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    return selftest() if args.selftest else serve()


if __name__ == "__main__":
    raise SystemExit(main())
