# h3-video-worker 用户级记忆

此目录是 `h3-video-worker` 的 agent 记忆（frontmatter `memory: user`；每台机器把 `~/.claude/agent-memory/h3-video-worker` 链接到本仓库这个目录，见 README），只记**可跨任务复用的视频经验与踩坑**。任务开始先读；结束后只追加/更正结论，保持精简（约 1–2 KB）。

- 机器路径、模型文件名、显存/耗时等机器事实进 machine profile；若写在这里，标注 `[机器: <profile name>]`。
- 不写逐条生成记录、原始工具输出、截图路径；不写凭据。
- 稳定后可提升为技能的 references；单条判据连续命中三次才升为硬规则。

## 镜头参数

- 露脸镜 ≤3 秒（身份窗口）；人脸镜短边 768（608×1056 在 3 秒内躯干漂移 35–41 px；768×1344 实测 0.05 px）。
- r2v 参考一般两张：对应角度 + 正面；`ref_image_size` 默认 `max`，用 `match` 需项目确认，不要默默改。
- 一镜只做一个动作，动作后保持；转向/表情/移动不要叠在同一条 prompt。
- 终版不用 turbo 少步数（4 步身份余弦掉到 0.576/0.689）；2 秒约 16–18 分钟 `[机器: this-machine]`，按 2–3 秒设计镜头。
- 生成帧数对齐 17k+5（24 fps）；交付宽高比与生成比例不一致时看 `delivery.max_crop_pct`。
- 含雨/蒸汽/反光时用 `acceptance.camera_roi`（静态 ROI）量机位，否则全局光流误报漂移；镜面倒影用 `reflection_roi`。

## 运行经验

- 服务默认 `--server auto`；闲置 ComfyUI 会在下一条任务卡死，不要挂着过夜。
- 卡死三信号：任务仍在 running 且 `/history` 未完成 + GPU 持续低位（`gpu_util.py` 三次 <10%）+ 输出/日志 2 分钟不动；不看固定时长。
- 重启后首次出图要加载 ~15.7 GB 文本编码器，可能数分钟无进度，别重复提交。
- 视频预留在机器档案/环境里设 `COMFY_RESERVE_VRAM`（图像 4 MP 用 6；视频可按项目调低）。
- 客户端被 kill ≠ 任务失败：先查 `output/<prefix>/` 与 `/history`。

## 踩坑与修复

- 格式：`YYYY-MM-DD | 现象 | 判据 | 修法`。
- （暂无新增）

## 待验证

- 长镜头（>5 s）拆段与拼接处的比例/光连续性：多半靠合成而非重抽。
- 多参考角度的余弦阈值按角色标定（`shot-config.json` 的 `angle_thresholds` 可覆盖）。
