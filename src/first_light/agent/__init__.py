"""多模型厂商适配层。

赛事规则：兼容性加分按「同一任务**实测通过**的厂商数」计，同一厂商只计一次。

**所以这里的口径是「跑通才算」，不是「写了适配就算」。**
`VERIFIED_PROVIDERS` 只放真正调通过的厂商；没有密钥或调不通的一律放进
`UNVERIFIED` 并写明原因，不写成"开发中"含糊过去。

设计取舍：
- 只用标准库 `urllib`，不引入 `requests` / `openai`——这个项目的全部依赖
  就是 Python 标准库，装依赖的成本会让评委懒得跑。
- 这几家国内厂商都用 OpenAI 兼容的 `/chat/completions` 协议，所以适配层很薄：
  真正会不同的是 base_url、模型名、密钥变量名。
- **不做无差别重试与流式**。这是个探针，不是聊天客户端；失败就如实抛错，
  吞掉错误会让「实测通过」这个结论失去意义。
  唯一的例外是**厂商声明为暂时性**的错误码（火山方舟的 `ModelNotOpen` 是节点传播延迟，
  两次请求会一次失败一次成功），这种在注册表里用 `retry_codes` 显式列出才重试——
  不能写成"出错就重试"，那会把真配置错藏起来。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

# ── 厂商表 ────────────────────────────────────────────────────
PROVIDERS: Dict[str, dict] = {
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        # deepseek-chat 不在 /models 返回里，但作为别名仍可用（2026-12-07 实测 200）
        "model": "deepseek-chat",
        "key_env": "DEEPSEEK_API_KEY",
        "console": "https://platform.deepseek.com",
        "note": "国内直连；/models 只列 deepseek-flash / deepseek-v4-pro，但 deepseek-chat 别名有效",
    },
    "kimi": {
        "base_url": "https://api.moonshot.cn/v1",
        "model": "kimi-k3",
        "key_env": "MOONSHOT_API_KEY",
        # kimi-k3 只接受 temperature=1，传 0 会 400（invalid temperature）
        "temperature": 1,
        "console": "https://platform.kimi.com",   # 老域名 platform.moonshot.cn 已跳转
        "note": "月之暗面；控制台在 platform.kimi.com，API 仍是 api.moonshot.cn（账号只有 kimi-k3 / k3.1-pro）",
    },
    "zhipu": {
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-5.3-flash",
        "key_env": "ZHIPU_API_KEY",
        "console": "https://open.bigmodel.cn",
        "note": "智谱；glm-4-flash 已下线，现用 glm-5.3-flash（账号实测可用的 13 个模型之一）",
    },
    "qwen": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-flash",
        "key_env": "DASHSCOPE_API_KEY",
        "console": "https://bailian.console.aliyun.com",
        "note": "阿里通义；账号可用 195 个模型（含别家），这里只用通义自家的 qwen-flash",
    },
    "minimax": {
        # 2026-12-07 实测：api.minimaxi.com/v1 可用（老域名 api.minimax.chat 也活着）
        "base_url": "https://api.minimaxi.com/v1",
        "model": "MiniMax-M3.1-Flash",
        "key_env": "MINIMAX_API_KEY",
        "console": "https://platform.minimaxi.com",
        # 现状：密钥有效、/models 能列 10 个模型，但调用返回 402 insufficient_balance
        # → 不是配置问题，是账户余额为 0。充值才能验证，先挂着。
        "note": "MiniMax；**账户余额不足（402）**，鉴权与模型列表正常，充值后可跑 T1",
    },
    # ── 以下四家：端点已验证可达（401/404 = 活着），但模型名未确认 ──
    # 按技能要求，**不凭印象写模型名**。model="TBD" 时 chat() 会直接报错
    # 并让你先跑 scripts/list_models.py，而不是发一个注定 404 的请求。
    "qianfan": {
        "base_url": "https://qianfan.baidubce.com/v2",
        # 千帆账号里 29 个模型，大半是 qwen/deepseek/glm/minimax 的。
        # 只用百度自家的 ernie，否则等于拿别家的模型给百度记一次分。
        "model": "ernie-5.5-flash-preview",
        "key_env": "QIANFAN_API_KEY",
        "console": "https://console.bce.baidu.com/qianfan",
        "note": "百度千帆；只测自家 ernie 系列（qn/glm/ds 都是代理，不算百度）",
    },
    "spark": {
        # 2026-12-07 实测：讯飞星辰 MaaS 平台（不是开放平台 console.xfyun.cn）
        #   base_url  https://maas-api.cn-huabei-1.xf-yun.com/v1
        #   模型名必须是全小写 spark-x2.5（写 Spark-X2.5 会 400 no category route）
        #   鉴权 Bearer <ak-xxx>（MaaS 平台的 API Key，不是 APIPassword）
        # 现状：调用返回 403 code=11200「lacks an active order」→ 页面上要点「开通后付费服务」
        "base_url": "https://maas-api.cn-huabei-1.xf-yun.com/v1",
        "model": "spark-x2.5",
        "key_env": "SPARK_API_KEY",
        "console": "https://maas.xfyun.cn",
        "note": "讯飞星辰 MaaS；**403 未开通后付费**（模型名 spark-x2.5 已验证正确）",
    },
    "hunyuan": {
        # 2026-12-07 实测：TokenHub 的 key 必须走 TokenHub 域名，
        # 老域名 api.hunyuan.cloud.tencent.com 会 401 Incorrect API key
        #   base_url  https://tokenhub.tencentmaas.com/v1（中国大陆）
        #   备用      https://tokenhub.tencentcloudapi.com/v1（就近接入）
        "base_url": "https://tokenhub.tencentmaas.com/v1",
        # 160 个模型里大半是 glm/kimi/deepseek/minimax，混元自家是 hy 系列
        "model": "hy4-flash",
        "key_env": "HUNYUAN_API_KEY",
        "console": "https://console.cloud.tencent.com/tokenhub/apikey",
        "note": "腾讯混元 Hy4（TokenHub，sk- 开头）；只测 hy 系列，其余是代理",
    },
    "ark": {
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        # 2026-12-07 实测：直接填 /models 返回的模型 ID 即可，**不需要 ep- 接入点**
        # ⚠ Seedance 系列（视频）开通有 200 元门槛；Seed-2.1（文本）没有
        # ⚠ 开通后各节点传播有延迟：同一模型同一地域，连着两次请求会一次
        #   ModelNotOpen、一次成功。用 retry_codes 兜住，不当作配置错误。
        "model": "doubao-seed-2-1-lite-260915",
        "key_env": "ARK_API_KEY",
        "console": "https://console.volcengine.com/ark/region:cn-beijing/openManagement",
        "retry_codes": ["ModelNotOpen"],
        "retry_times": 4,
        "retry_delay": 3,
        "note": "火山方舟/豆包；只测 doubao-seed 系列（glm/kimi/ds 是代理）；开通后需重试才稳定",
    },
    "siliconflow": {
        "base_url": "https://api.siliconflow.cn/v1",
        # 硅基流动自己不造模型，只代理别家。这里默认挑一个 Kimi 的模型，
        # 是为了在没有 Kimi 官方密钥时也能验证「Kimi 的模型能过 T1」。
        # ⚠ 这**不等于 Kimi 官方 API 已验证**，记录里必须写清楚。
        "model": "moonshotai/Kimi-K2.7-Code",
        "key_env": "SILICONFLOW_API_KEY",
        "console": "https://cloud.siliconflow.cn",
        "note": "聚合平台（代理 92 个模型）；算不算独立厂商待问主办方",
    },
}

# 已验证/未验证**不再手写**——从 docs/verified/*.json 派生。
# 之前手写列表已经漂过两次（把没有密钥的 Kimi 写成已验证、智谱明明跑通了还挂在未验证），
# 所以改成"记录在就算数，记录不在就不算"。
_VERIFIED_DIR = Path(__file__).resolve().parents[3] / "docs" / "verified"


def _load_verified() -> List[str]:
    """读验证记录：只有 pass=True 且任务对得上的才算。"""
    out: List[str] = []
    if not _VERIFIED_DIR.is_dir():
        return out
    for f in sorted(_VERIFIED_DIR.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("task") == "T1-gpio-mode" and d.get("pass") is True:
            name = d.get("provider")
            if name in PROVIDERS and name not in out:
                out.append(name)
    return out


VERIFIED_PROVIDERS: List[str] = _load_verified()

# 聚合平台：自己不造模型，只代理别家。跑通能证明适配层通用，
# 但**算不算"独立厂商"要问主办方**，不能直接当加分项。
PLATFORMS: set = {"siliconflow"}

_HERMES_ENV = Path.home() / "AppData" / "Local" / "hermes" / ".env"


def _api_key(key_env: str) -> Optional[str]:
    """先查环境变量，再回落到 Hermes 的 .env。"""
    v = os.environ.get(key_env)
    if v:
        return v.strip()
    if _HERMES_ENV.exists():
        for line in _HERMES_ENV.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith(key_env + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


# 放在 _api_key 之后，才能判断"是缺密钥还是没跑过"
UNVERIFIED: Dict[str, str] = {
    name: ("有密钥，但还没跑过 T1" if _api_key(cfg["key_env"]) else f"缺 {cfg['key_env']}")
    for name, cfg in PROVIDERS.items()
    if name not in VERIFIED_PROVIDERS
}


def chat(provider: str, prompt: str, system: Optional[str] = None,
         timeout: int = 60, max_tokens: int = 1024) -> str:
    """调一次 `/chat/completions`，返回模型回复正文。

    失败抛 `RuntimeError`，消息里带厂商与 HTTP 状态——这样 probe 的失败原因才说得清楚。

    `max_tokens` 默认给 1024 而不是 256：**推理模型（glm-5.x、deepseek-reasoner）
    会先花大量 token 在 `reasoning_content` 上**，上限给小了正文会被截空，
    看起来像"模型没回答"，实际是预算不够。
    """
    if provider not in PROVIDERS:
        raise KeyError(f"未知厂商 {provider!r}，支持：{sorted(PROVIDERS)}")
    cfg = PROVIDERS[provider]
    key = _api_key(cfg["key_env"])
    if not key:
        raise RuntimeError(f"{provider}: 缺密钥 {cfg['key_env']}")
    if cfg["model"] in ("", "TBD"):
        raise RuntimeError(
            f"{provider}: 模型名未确认（{cfg['model']}）。先跑：\n"
            f"  python scripts/list_models.py --provider {provider}\n"
            f"再把真实模型名填进 PROVIDERS[{provider!r}]['model']"
        )

    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt})

    body = json.dumps({
        "model": cfg["model"],
        "messages": msgs,
        # 个别模型把 temperature 钉死（kimi-k3 只收 1），按厂商配置，默认 0
        "temperature": cfg.get("temperature", 0),
        "max_tokens": max_tokens,
        "stream": False,
    }).encode()

    req = urllib.request.Request(
        cfg["base_url"].rstrip("/") + "/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json"},
        method="POST",
    )
    # 个别厂商的"未开通/未生效"是**暂时性**的（火山方舟节点传播延迟：
    # 同一模型同一地域，两次请求会一次 404 ModelNotOpen、一次成功）。
    # 只对注册表里显式声明的 retry_codes 重试，其余错误立刻抛出——
    # 无限重试会把真正的配置错误藏起来。
    retry_codes = cfg.get("retry_codes") or []
    attempts = cfg.get("retry_times", 1) if retry_codes else 1
    delay = cfg.get("retry_delay", 2)

    last_err = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            retryable = any(c in detail for c in retry_codes)
            if retryable and attempt + 1 < attempts:
                last_err = RuntimeError(f"{provider}: HTTP {e.code} — {detail}")
                time.sleep(delay)
                continue
            raise RuntimeError(f"{provider}: HTTP {e.code} — {detail}") from e
        except Exception as e:
            raise RuntimeError(f"{provider}: {type(e).__name__} — {e}") from e
    else:
        raise last_err or RuntimeError(f"{provider}: 重试 {attempts} 次仍失败")

    try:
        msg = data["choices"][0]["message"]
        content = msg.get("content") or ""
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"{provider}: 响应结构异常 — {str(data)[:200]}") from e

    if not content.strip():
        # 推理模型把预算烧在 reasoning 上是常见情形，要说清楚而不是返回空串
        reasoning = (msg.get("reasoning_content") or "").strip()
        finish = data["choices"][0].get("finish_reason")
        hint = (f"（{len(reasoning)} 字推理内容被截断，finish_reason={finish}；"
                f"试着调大 max_tokens）") if reasoning else f"（finish_reason={finish}）"
        raise RuntimeError(f"{provider}: 正文为空 {hint}")

    return content


def probe(provider: str, timeout: int = 45) -> dict:
    """探针：问一个必须用中文回答的问题，量延迟。"""
    t0 = time.time()
    try:
        reply = chat(provider, "只回答两个字：收到。", timeout=timeout)
        return {"provider": provider, "ok": True,
                "latency_ms": int((time.time() - t0) * 1000),
                "reply": reply.strip()[:40]}
    except Exception as e:
        return {"provider": provider, "ok": False, "error": str(e)}


def probe_all(timeout: int = 45) -> List[dict]:
    """依次探所有有密钥的厂商；没有密钥的直接标缺密钥，不发请求。"""
    out = []
    for name, cfg in PROVIDERS.items():
        if not _api_key(cfg["key_env"]):
            out.append({"provider": name, "ok": False,
                        "error": f"缺密钥 {cfg['key_env']}"})
            continue
        out.append(probe(name, timeout=timeout))
    return out
