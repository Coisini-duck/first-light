# 演示视频素材（16:9 / 2400×1350）

给两场视频直接用（TRAE 12/25、嘉立创 2027-02-12）。全部由 `scripts/make_video_cards.py` 生成，
HTML 源在同目录，改字后重跑即可。

| 文件 | 内容 | 用在哪一段 |
|---|---|---|
| `png/card1_verify.png` | 一键验收 9/9 + 设计 vs 实测 | 讲"证据"时铺底，压住"只会生成不会验证"的质疑 |
| `png/card2_baud.png` | 零丢失到 1.5 Mbps | 讲带宽上限，顺带交代诚实边界（CH340 自带缓冲） |
| `png/card3_diagnose.png` | 四个真实故障的归因 | **最有说服力的一张**：AI 知道自己为什么错 |
| `png/report_full.png` | 上游实测报告页全图（已裁空白） | 讲数据来源，或当片尾 |

## 重生成

```bash
python scripts/make_video_cards.py
```

Edge 无头截图，`--force-device-scale-factor=2` 出 2 倍图，所以 PNG 是 2400×1350，
在 1080p 时间线里放大不糊。

## 已知坑

- **内容超高会被裁**：body 固定 1200×675，`overflow:hidden`。card1 第一版九行只显示到第七行，
  底部两行和页脚全被切掉。判断方法只有一个：**出图后用眼睛看**，别信"渲染成功"。
- `file://` URL 必须 `quote()`，否则中文路径下 Edge 偶尔一个字节都不写。
- 截图后裁空白：判断"最后一行非白像素"，别按比例估。
