"""多模型厂商适配层。

赛事规则：兼容性加分按"同一任务实测通过的厂商数"计，同一厂商只计一次。
当前已验证：DeepSeek、月之暗面 Kimi。
"""

VERIFIED_PROVIDERS = ["deepseek", "kimi"]


def chat(provider: str, prompt: str) -> str:
    raise NotImplementedError("agent 适配层尚未实现")
