# 案例 03 · 全样本回归（6 样本，含 1 个按设计拦截）

```bash
export PYTHONPATH=src
python scripts/regress.py
```

## 预期结果（实测，退出码 0）

```
拦 samples\555_badge\badge4.net                   未识别              guard   按设计拦截（型号不支持）
✅ samples\555_badge\pins.json                    STM32F103C8      emit
✅ samples\cubemx_demo\demo.ioc                   STM32F103C8      emit
✅ samples\f103_diag\pins.json                    STM32F103C8      emit
✅ samples\f103_diag_revb\pins.json               STM32F103C8      emit
✅ samples\two_page_f103\pins.json                STM32F103C8      emit

样本 6 个：通过 6（其中按设计拦截 1），失败 0
```

**为什么「被拦截」这一条是 ✅**：`badge4.net` 是一块 CH32V203（RISC-V）的板子，
引脚名与 STM32F103 完全相同，按 STM32 生成会「编得过、烧不进」—— 所以被拦在生成之前。
**拒绝路径也算验收**（见 `docs/testcases.md` 第八节 RC-01…RC-12）。

完整输出：`expected_output.txt`（569 字节）
