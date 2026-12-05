"""首板点亮 · First Light

从嘉立创 EDA 工程到板子跑起来。

流水线：
    parser  → 读工程源文件，得到「器件 / 引脚 / 网络」
    pinmap  → 物理引脚号 → 语义引脚名（PA0 / PC13 …）
    codegen → 生成 MX_GPIO_Init() 等价配置 + 最小验证固件
    agent   → 多模型厂商适配层
"""

__version__ = "0.1.0-dev"
