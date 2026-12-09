"""规则判不出的引脚，交给大模型判断。

分工（这条边界不能松）
--------------------
- **禁区**（SWD/USB/OSC/BOOT/POWER/RESET）：只由规则定，**模型没有发言权**。
  模型再自信也不能把 PA13 配成 GPIO，否则板子锁死。
- **规则能认的**：也轮不到模型。它只在"规则 UNKNOWN"的引脚上工作。
- **模型只做一件事**：给中文名、非标准命名的引脚定方向与上下拉。

为什么需要这一层
----------------
国内工程里网络名常写中文（`蜂鸣器`、`按键1`、`电源指示`），正则一个都匹配不上。
这类名字对人是一眼的事，对规则是无解的——正好是语言模型的强项。

降级：没有 API key、模型超时、返回不是合法 JSON → **原样返回规则结果**，
调用方行为不变，不会因为模型挂了就生成不了代码。
"""
from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Dict, List, Optional, Tuple

from .roles import Role, assign

SYSTEM = (
    "你是嵌入式硬件工程师。任务：判断 STM32 GPIO 引脚该配置成什么。\n"
    "只输出 JSON 数组，不要任何解释文字、不要 markdown 代码块。\n"
    "role 只能取这四个之一：GPIO_OUT（驱动负载，如 LED/蜂鸣器/继电器/片选）、"
    "GPIO_IN（读开关量，如按键/限位/传感器数字输出）、"
    "ADC（模拟量，如电位器/热敏电阻/电池电压检测）、NC（未连接）。\n"
    "pull 只能取：GPIO_NOPULL / GPIO_PULLUP / GPIO_PULLDOWN。按键类默认上拉。\n"
    "每条格式：{\"pin\":\"PA0\",\"role\":\"GPIO_OUT\",\"pull\":\"GPIO_NOPULL\",\"why\":\"20字内理由\"}"
)

_ROLE_TO_MODE: Dict[str, Tuple[str, str]] = {
    "GPIO_OUT": ("GPIO_MODE_OUTPUT_PP", "GPIO_NOPULL"),
    "GPIO_IN":  ("GPIO_MODE_INPUT", "GPIO_NOPULL"),
    "ADC":      ("GPIO_MODE_ANALOG", "GPIO_NOPULL"),
}
_VALID_PULL = {"GPIO_NOPULL", "GPIO_PULLUP", "GPIO_PULLDOWN"}


def build_prompt(unknown: List[Role]) -> str:
    lines = ["下列引脚的方向，规则判断不出来（网络名是中文或非标准写法）。请逐个判断：", ""]
    for r in unknown:
        lines.append(f"- 引脚 {r.semantic} | 网络名：{r.net or '(空)'}")
    lines.append("")
    lines.append("只输出 JSON 数组，pin 字段用上面给的引脚名的端口部分（如 PA0）。")
    return "\n".join(lines)


def parse_reply(text: str) -> Dict[str, dict]:
    """从模型回复里抽出 {引脚: 决定}。抽不出就返回空 dict，不抛异常。"""
    if not text:
        return {}
    # 去掉 ```json ``` 围栏
    t = re.sub(r"```(?:json)?", "", text).strip()
    # 取第一个完整的 JSON 数组
    start = t.find("[")
    if start < 0:
        return {}
    depth = 0
    end = -1
    for i, ch in enumerate(t[start:], start):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                end = i
                break
    if end < 0:
        return {}
    try:
        items = json.loads(t[start:end + 1])
    except Exception:
        return {}
    out: Dict[str, dict] = {}
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        pin = str(it.get("pin", "")).strip().upper()
        role = str(it.get("role", "")).strip().upper()
        if not pin or role not in (_ROLE_TO_MODE.keys() | {"NC"}):
            continue
        pull = str(it.get("pull", "")).strip().upper()
        if pull not in _VALID_PULL:
            pull = _ROLE_TO_MODE.get(role, ("", "GPIO_NOPULL"))[1]
        out[pin] = {"role": role, "pull": pull, "why": str(it.get("why", ""))[:60]}
    return out


def refine(pins, provider: str = "deepseek", timeout: int = 60,
           max_tokens: int = 1500, chat_fn=None) -> Tuple[List[Role], List[Role], dict]:
    """先规则、再模型。返回 (可配置角色, 禁区, 报告)。

    Args:
        chat_fn: 便于测试注入；默认用 `first_light.agent.chat`。

    模型失败一律降级：`report["llm"]` 会写明失败原因，角色表退回规则结果。
    """
    usable, banned, unknown = assign(pins)
    report: dict = {
        "rule_total": len(usable),
        "banned": len(banned),
        "unknown_before": len(unknown),
        "unknown_after": len(unknown),
        "llm": "skipped",
        "provider": provider,
        "decisions": {},
    }
    if not unknown:
        report["llm"] = "not-needed"
        return usable, banned, report

    if chat_fn is None:
        from ..agent import chat as chat_fn  # 延迟导入：没配 key 也能跑规则层

    prompt = build_prompt(unknown)
    try:
        reply = chat_fn(provider, prompt, system=SYSTEM,
                        timeout=timeout, max_tokens=max_tokens)
    except Exception as e:                       # 网络/密钥/超时
        report["llm"] = f"error: {type(e).__name__}: {e}"
        return usable, banned, report

    decisions = parse_reply(reply)
    if not decisions:
        report["llm"] = "error: 回复里没有可解析的 JSON 数组"
        report["raw"] = reply[:300]
        return usable, banned, report

    by_pin: Dict[str, Role] = {}
    for r in usable:
        m = re.match(r"^P([A-K])(\d{1,2})", r.semantic.upper())
        if m:
            by_pin[f"P{m.group(1)}{int(m.group(2))}"] = r

    applied = 0
    out: List[Role] = []
    for r in usable:
        key = None
        m = re.match(r"^P([A-K])(\d{1,2})", r.semantic.upper())
        if m:
            key = f"P{m.group(1)}{int(m.group(2))}"
        d = decisions.get(key) if key else None
        if not d:
            out.append(r)
            continue
        if d["role"] == "NC":
            report["decisions"][key] = "NC（不生成）"
            applied += 1
            continue
        mode, pull_def = _ROLE_TO_MODE[d["role"]]
        pull = d["pull"] or pull_def
        out.append(replace(r, role=d["role"], mode=mode, pull=pull,
                           reason=f"模型判断：{d['why'] or d['role']}", source="llm"))
        report["decisions"][key] = f"{d['role']}（{d['why'][:20]}）"
        applied += 1

    report["llm"] = f"ok: 采纳 {applied}/{len(unknown)}"
    report["unknown_after"] = sum(1 for r in out if r.role == "UNKNOWN")
    return out, banned, report
