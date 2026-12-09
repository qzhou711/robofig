# 本地小视觉模型打标签测试（2026-12-08）

环境：Oracle A1，2 核 Neoverse-N1，11GB，llama.cpp（CPU，dotprod），图片长边 768px。
样本：8 张（CoRL / RSS / SIGGRAPH，含 2 张效率主题），结果见 results/。

| 模型 | 每张耗时 | 图像+提示 处理 | 生成 | 内存 |
|---|---|---|---|---|
| Qwen3-VL-2B Q4_K_M | ~50 s | ~20 tok/s | ~9 tok/s | ~2 GB |
| Qwen3-VL-4B Q4_K_M | ~100 s | ~11 tok/s | ~4.3 tok/s | ~3.5 GB |

## 质量

- 一句话描述：2B 可用，4B 好（能说出 2x2 网格、颜色编码模块等结构）。
- shows_efficiency_number：两个模型都把 FAST / Oat-VLA 判对，其余判否 —— 可用。
- figure_role：两个模型全部输出 teaser_concept —— 提示里写了 "Figure 1 (teaser)" 造成偏置，需改提示。
- layout：4B 大致合理，2B 一般。
- visual_elements / topics：数组内重复值严重；主题常错（UniRig→safety，手术机器人→safety）。
- aesthetic_score：全是 4–5，无区分度 —— 本地小模型不适合打审美分。
- design_takeaways：2B 基本是套话；4B 较具体，有参考价值。

## 初步结论

- 主题标签改用文本（标题+摘要+图注）做，不靠看图。
- 本地 4B 适合：描述、版式、元素、效率数字检测（需改提示 + 数组去重）。
- 审美分、精细设计点评：本地小模型做不好，交给云端大模型或人工收藏。
- 全量 ~2000 张：4B 约 55 小时（2 核）；扩到 4 核约减半。
