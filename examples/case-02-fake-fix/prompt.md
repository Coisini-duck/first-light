# 任务（prompt）

main.c 里有个「编译能过、上板才炸」的问题：中断 ISR 访问了非 volatile 全局 `g_flag`。
我改完了，给你 before → after 两棵树。

别只看告警数：告诉我每条是真修、没修完、修出新问题，还是假修。
如果告警是少了，但靠删函数 / 删代码 / 加抑制注释换来的 —— 判 SUSPECT，不算修好。

对应命令：`python scripts/demo_fake_fix.py` · 输出快照：`expected_output.txt`
