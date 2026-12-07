"""厂商适配层测试。

原则：**CI 里不发网络请求**。用 monkeypatch 替掉 `urlopen`，测协议拼接与错误处理；
真实连通性由 `python scripts/probe_providers.py` 手工验证，结论写进 README。
"""
import io
import json

import pytest

from first_light import agent


# ── 注册表 ────────────────────────────────────────────────
def test_registry_shape():
    # 赛制上限 10 家，注册表先备齐 10 个位置
    assert len(agent.PROVIDERS) == 10
    for name, cfg in agent.PROVIDERS.items():
        assert set(cfg) >= {"base_url", "model", "key_env"}
        assert cfg["base_url"].startswith("https://")
        assert cfg["model"]


def test_unconfirmed_models_are_marked_tbd():
    """模型名没确认的必须显式写 TBD，不能凭印象填一个注定 404 的名字。"""
    tbd = [n for n, c in agent.PROVIDERS.items() if c["model"] == "TBD"]
    assert set(tbd) <= {"qianfan", "spark", "hunyuan", "ark", "minimax"}
    # 已经跑通的四家，模型名必须是实的
    for name in ("deepseek", "zhipu", "qwen", "kimi"):
        assert agent.PROVIDERS[name]["model"] != "TBD"


def test_tbd_model_refuses_to_call(monkeypatch):
    """模型名未确认时，宁可当场报错，也不要发一个必然 404 的请求。"""
    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    # 十家现在都有真实模型名了，这里临时把一家改成 TBD 来验证守卫仍在
    cfg = dict(agent.PROVIDERS["ark"], model="TBD")
    monkeypatch.setitem(agent.PROVIDERS, "ark", cfg)
    with pytest.raises(RuntimeError) as ei:
        agent.chat("ark", "hi")
    msg = str(ei.value)
    assert "模型名未确认" in msg
    assert "list_models.py" in msg      # 告诉用户下一步做什么


def test_verified_and_unverified_are_consistent():
    """已验证的必须在注册表里；未验证的必须给出具体原因，不能空着。"""
    for p in agent.VERIFIED_PROVIDERS:
        assert p in agent.PROVIDERS
    for p, why in agent.UNVERIFIED.items():
        assert p in agent.PROVIDERS
        assert why.strip(), f"{p} 未验证但没写原因"
    # 两边不能重叠
    assert not (set(agent.VERIFIED_PROVIDERS) & set(agent.UNVERIFIED))


# ── 参数与密钥 ────────────────────────────────────────────
def test_unknown_provider_raises():
    with pytest.raises(KeyError):
        agent.chat("no-such-vendor", "hi")


def test_missing_key_raises_with_env_name(monkeypatch):
    monkeypatch.setattr(agent, "_api_key", lambda k: None)
    with pytest.raises(RuntimeError) as ei:
        agent.chat("deepseek", "hi")
    assert "DEEPSEEK_API_KEY" in str(ei.value)


# ── 协议正确性（不发网络） ────────────────────────────────
class _FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_chat_builds_openai_compatible_request(monkeypatch):
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data.decode())
        captured["auth"] = req.get_header("Authorization")
        payload = {"choices": [{"message": {"content": "收到"}}]}
        return _FakeResp(json.dumps(payload).encode())

    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    monkeypatch.setattr(agent.urllib.request, "urlopen", fake_urlopen)

    out = agent.chat("deepseek", "ping", system="你是助手")
    assert out == "收到"
    assert captured["url"].endswith("/chat/completions")
    assert captured["url"].startswith("https://api.deepseek.com/v1")
    assert captured["auth"] == "Bearer sk-test"
    body = captured["body"]
    assert body["model"] == "deepseek-chat"
    assert body["stream"] is False
    assert body["messages"][0] == {"role": "system", "content": "你是助手"}
    assert body["messages"][1] == {"role": "user", "content": "ping"}


def test_chat_http_error_surfaces_status(monkeypatch):
    import urllib.error

    def boom(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {},
                                     io.BytesIO(b'{"error":"bad key"}'))

    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    monkeypatch.setattr(agent.urllib.request, "urlopen", boom)
    with pytest.raises(RuntimeError) as ei:
        agent.chat("deepseek", "hi")
    assert "401" in str(ei.value)


def test_chat_bad_payload_raises(monkeypatch):
    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    monkeypatch.setattr(agent.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResp(b'{"unexpected": 1}'))
    with pytest.raises(RuntimeError) as ei:
        agent.chat("deepseek", "hi")
    assert "结构异常" in str(ei.value)


# ── 推理模型：正文被 reasoning 挤空 ────────────────────────
def test_empty_content_with_reasoning_explains_itself(monkeypatch):
    """glm-5.3-flash 这类推理模型会把 token 烧在 reasoning_content 上，
    预算不够时 content 是空串。**不能返回空串装成功**，要说清原因。"""
    payload = {
        "choices": [{
            "message": {"content": "", "reasoning_content": "思考" * 100, "role": "assistant"},
            "finish_reason": "length",
        }]
    }
    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    monkeypatch.setattr(agent.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResp(json.dumps(payload).encode()))
    with pytest.raises(RuntimeError) as ei:
        agent.chat("zhipu", "hi")
    msg = str(ei.value)
    assert "正文为空" in msg
    assert "max_tokens" in msg          # 给出可操作的建议
    assert "length" in msg              # 带上 finish_reason


def test_empty_content_without_reasoning_still_raises(monkeypatch):
    payload = {"choices": [{"message": {"content": "  "}, "finish_reason": "stop"}]}
    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    monkeypatch.setattr(agent.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResp(json.dumps(payload).encode()))
    with pytest.raises(RuntimeError):
        agent.chat("deepseek", "hi")


def test_max_tokens_is_forwarded(monkeypatch):
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["body"] = json.loads(req.data.decode())
        return _FakeResp(json.dumps(
            {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}).encode())

    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    monkeypatch.setattr(agent.urllib.request, "urlopen", fake_urlopen)

    agent.chat("zhipu", "hi", max_tokens=2048)
    assert captured["body"]["max_tokens"] == 2048

    agent.chat("zhipu", "hi")
    assert captured["body"]["max_tokens"] == 1024   # 默认值不是 256


def test_temperature_is_per_provider(monkeypatch):
    """kimi-k3 只接受 temperature=1，传 0 会 400（invalid temperature）。"""
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["body"] = json.loads(req.data.decode())
        return _FakeResp(json.dumps(
            {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}).encode())

    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    monkeypatch.setattr(agent.urllib.request, "urlopen", fake_urlopen)

    agent.chat("kimi", "hi")
    assert captured["body"]["temperature"] == 1

    agent.chat("deepseek", "hi")
    assert captured["body"]["temperature"] == 0    # 其余厂商仍是 0


def test_kimi_declares_fixed_temperature():
    assert agent.PROVIDERS["kimi"].get("temperature") == 1


def test_retry_on_declared_transient_code(monkeypatch):
    """火山方舟开通后节点传播有延迟：同一模型会间歇 404 ModelNotOpen。
    只对注册表里声明的 retry_codes 重试，且必须最终成功。"""
    import urllib.error
    calls = {"n": 0}

    def flaky(req, timeout=None):
        calls["n"] += 1
        if calls["n"] < 3:
            raise urllib.error.HTTPError(
                req.full_url, 404, "Not Found", {},
                io.BytesIO(b'{"error":{"code":"ModelNotOpen"}}'))
        return _FakeResp(json.dumps(
            {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}).encode())

    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    monkeypatch.setattr(agent.urllib.request, "urlopen", flaky)
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)   # 不真等

    assert agent.chat("ark", "hi") == "ok"
    assert calls["n"] == 3


def test_non_retryable_error_fails_immediately(monkeypatch):
    """没在 retry_codes 里声明的错误不许重试——否则真配置错会被藏起来。"""
    import urllib.error
    calls = {"n": 0}

    def boom(req, timeout=None):
        calls["n"] += 1
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {},
                                     io.BytesIO(b'{"error":"bad key"}'))

    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    monkeypatch.setattr(agent.urllib.request, "urlopen", boom)
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)

    with pytest.raises(RuntimeError):
        agent.chat("ark", "hi")
    assert calls["n"] == 1


def test_providers_without_retry_codes_never_retry(monkeypatch):
    import urllib.error
    calls = {"n": 0}

    def boom(req, timeout=None):
        calls["n"] += 1
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {},
                                     io.BytesIO(b'ModelNotOpen'))

    monkeypatch.setattr(agent, "_api_key", lambda k: "sk-test")
    monkeypatch.setattr(agent.urllib.request, "urlopen", boom)
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)

    with pytest.raises(RuntimeError):
        agent.chat("deepseek", "hi")     # deepseek 没声明 retry_codes
    assert calls["n"] == 1


# ── 探针 ──────────────────────────────────────────────────
def test_probe_ok(monkeypatch):
    monkeypatch.setattr(agent, "chat", lambda *a, **k: "收到")
    r = agent.probe("deepseek")
    assert r["ok"] is True and r["reply"] == "收到" and r["latency_ms"] >= 0


def test_probe_reports_failure_without_raising(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("deepseek: HTTP 429")

    monkeypatch.setattr(agent, "chat", boom)
    r = agent.probe("deepseek")
    assert r["ok"] is False and "429" in r["error"]


def test_probe_all_skips_vendors_without_keys(monkeypatch):
    monkeypatch.setattr(agent, "_api_key", lambda k: None)
    for r in agent.probe_all():
        assert r["ok"] is False
        assert "缺密钥" in r["error"]
