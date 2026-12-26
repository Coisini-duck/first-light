"""MCP 层：协议正确、工具可调、上板类工具有人工闸门。

MCP 的调用方是模型，所以"默认安全"这件事必须由服务端保证，
不能指望宿主自觉。`verify` 没有 confirm_board 时必须拒绝。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import mcp_server as srv                       # noqa: E402


def rpc(method, params=None, mid=1):
    return srv.handle({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})


def tool(name, arguments):
    """调用工具并解出 payload（content[0].text 里的 JSON）。"""
    r = rpc("tools/call", {"name": name, "arguments": arguments})
    return json.loads(r["result"]["content"][0]["text"])


def test_initialize_shape():
    r = rpc("initialize")
    assert r["result"]["serverInfo"]["name"] == "first-light"
    assert "tools" in r["result"]["capabilities"]


def test_tools_list_has_eight_tools():
    names = {t["name"] for t in rpc("tools/list")["result"]["tools"]}
    assert names == {"read_pins", "generate", "diagnose", "bench", "verify",
                     "check_design", "diff_revisions", "lint_csrc"}
    for t in rpc("tools/list")["result"]["tools"]:
        assert t["description"] and t["inputSchema"]["type"] == "object"


def test_unknown_tool_is_error():
    r = rpc("tools/call", {"name": "nope", "arguments": {}})
    assert r["error"]["code"] == -32601


def test_read_pins_returns_counts():
    r = rpc("tools/call", {"name": "read_pins",
                           "arguments": {"path": "samples/f103_diag/pins.json"}})
    payload = json.loads(r["result"]["content"][0]["text"])
    assert payload["pins"] == 9
    assert payload["nets"] == 9


def test_diagnose_says_whether_params_may_be_tuned():
    r = rpc("tools/call", {"name": "diagnose", "arguments": {
        "design_hz": 2000, "design_duty": 40, "measured_hz": 1000,
        "measured_duty": 39, "amp": 4094}})
    payload = json.loads(r["result"]["content"][0]["text"])
    assert payload["kind"] == "GEN"
    assert payload["may_tune_params"] is False      # GEN 不许调参数


def test_verify_refuses_without_human_confirmation():
    """模型不能自己烧板子。"""
    r = rpc("tools/call", {"name": "verify", "arguments": {"port": "COM9"}})
    payload = json.loads(r["result"]["content"][0]["text"])
    assert "拒绝执行" in payload["error"]
    assert "confirm_board" in payload["hint"]


def test_bad_arguments_return_protocol_error():
    r = rpc("tools/call", {"name": "read_pins", "arguments": {"wrong": 1}})
    assert r["error"]["code"] == -32602


def test_notification_returns_none():
    assert srv.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

def test_bench_rules_only_returns_score():
    """不带 providers：只跑规则，零成本，必须给出 26 条的分数。"""
    payload = tool("bench", {})
    assert payload["score"].endswith("/26")
    assert "providers" not in payload


def test_bench_model_call_refused_without_human_consent():
    """调用模型会产生费用，没 confirm_cost=true 必须在服务端被拒。

    这条锁的是与 verify 相同的原则：**闸门放服务端**，别指望宿主自觉。
    """
    payload = tool("bench", {"providers": ["deepseek"]})
    assert "error" in payload
    assert "confirm_cost" in payload["hint"]
    assert payload["score"].endswith("/26")   # 规则侧结果仍然返回


# ── 只读工具：check_design / diff_revisions / lint_csrc ────────
def test_check_design_lists_findings_bad_pin(tmp_path):
    """check_design：PA0 标成 UART1_TX（F103 上 PA0 没有 USART）→ 必须报 NET_FUNC_MISMATCH。"""
    bad = [{"sheet": "S", "ref": "U1", "pin": "10", "name": "PA0", "x": 0, "y": 0,
            "dir": "right", "net": "UART1_TX"},
           {"sheet": "S", "ref": "U1", "pin": "30", "name": "PA9", "x": 0, "y": 0,
            "dir": "right", "net": "UART1_RX"}]
    (tmp_path / "pins.json").write_text(json.dumps(bad), encoding="utf-8")
    payload = tool("check_design", {"path": str(tmp_path / "pins.json"),
                                    "mcu": "STM32F103C8"})
    assert payload["pass"] is False
    hit = [f for f in payload["findings"] if f["code"] == "NET_FUNC_MISMATCH"][0]
    assert hit["state"] == "FAIL" and hit["target"] == "PA0"
    assert hit["evidence"]


def test_check_design_without_mcu_reports_unknown_not_pass():
    """没型号不能当「没问题」—— 必须是 UNKNOWN（五态要诚实）。"""
    payload = tool("check_design", {"path": "samples/f103_diag/pins.json"})
    assert payload["pass"] is False
    assert payload["unknown"] >= 1
    assert "PIN_DATA_MISSING" in [f["code"] for f in payload["findings"]]


def test_diff_revisions_reports_drift_with_old_pins():
    payload = tool("diff_revisions", {"path_a": "samples/f103_diag/pins.json",
                                      "path_b": "samples/f103_diag_revb/pins.json"})
    assert payload["drift"] is True and payload["verdict"] == "DRIFT"
    assert len(payload["moved"]) == 6
    assert "PC13" in payload["old_pins"]
    assert payload["summary"]


def test_diff_revisions_same_file_is_pass():
    payload = tool("diff_revisions", {"path_a": "samples/f103_diag/pins.json",
                                      "path_b": "samples/f103_diag/pins.json"})
    assert payload["drift"] is False and payload["verdict"] == "PASS"


def test_lint_csrc_flags_isr_nonvolatile(tmp_path):
    (tmp_path / "main.c").write_text(
        "uint8_t g_flag = 0;\nvoid EXTI15_10_IRQHandler(void)\n{\n    g_flag = 1;\n}\n",
        encoding="utf-8")
    payload = tool("lint_csrc", {"path": str(tmp_path)})
    assert "ISR_VAR_NOT_VOLATILE" in payload["codes"]
    assert payload["fail"] >= 1


def test_lint_csrc_skips_vendor_dirs(tmp_path):
    (tmp_path / "Drivers").mkdir()
    (tmp_path / "Drivers" / "hal.c").write_text(
        "uint8_t g;\nvoid EXTI15_10_IRQHandler(void){ g = 1; }\n", encoding="utf-8")
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
    payload = tool("lint_csrc", {"path": str(tmp_path)})
    assert payload["n_files"] == 1 and payload["pass"] is True


def test_serve_strips_bom_on_first_line(monkeypatch, capsys):
    """Windows 管道首行带 UTF-8 BOM 也要能解析。

    2026-12-26 外部 Agent（Claude Code）实调时踩到：第一条 read_pins 被 BOM
    打成「解析失败」——PowerShell 管道加 BOM 是 Windows 上的老毛病。
    """
    import io
    req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    monkeypatch.setattr(srv.sys, "stdin", io.StringIO("\ufeff" + req + "\n"))
    srv.serve()
    data = json.loads(capsys.readouterr().out.strip().splitlines()[0])
    assert "result" in data and data["id"] == 1
