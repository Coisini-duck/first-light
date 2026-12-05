"""生成初始化代码与最小验证固件。

MVP 目标：输出一段可直接粘进 main.c 的 MX_GPIO_Init() 等价函数，
外加一份"上电自检清单"（每个引脚该看到什么）。
"""


def emit_gpio_init(pins) -> str:
    """按引脚用途生成 GPIO 初始化代码。"""
    raise NotImplementedError("codegen 尚未实现（寒假开发）")


def emit_selfcheck(pins) -> str:
    """生成上电自检清单（Markdown）。"""
    raise NotImplementedError("codegen 尚未实现（寒假开发）")
