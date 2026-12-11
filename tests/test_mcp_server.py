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


def test_initialize_shape():
    r = rpc("initialize")
    assert r["result"]["serverInfo"]["name"] == "first-light"
    assert "tools" in r["result"]["capabilities"]


def test_tools_list_has_five_tools():
    names = {t["name"] for t in rpc("tools/list")["result"]["tools"]}
    assert names == {"read_pins", "generate", "diagnose", "bench", "verify"}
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
