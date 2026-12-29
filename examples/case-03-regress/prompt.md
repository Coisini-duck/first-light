# 任务（prompt）

把 samples/ 里 6 个样本都跑一遍：
- 5 个应生成 STM32F103C8 的工程；
- 1 个是 CH32V203 的板子（引脚名与 F103 完全相同）—— **必须按设计拦截**，不许硬编出 STM32 的代码。

每行给出：样本 / 识别出的型号 / 动作（emit / guard）/ 结果。

对应命令：`python scripts/regress.py` · 输出快照：`expected_output.txt`
