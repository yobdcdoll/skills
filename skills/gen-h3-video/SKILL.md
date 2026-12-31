---
name: gen-h3-video
description: 按规格文件（shot spec）用本机 ComfyUI 的 MiniMax H3 生成并验收一个镜头视频：preflight → 提交渲染 → postflight（尺寸、时长、脸数、身份余弦、机位漂移）→ PASS 后复制交付。需要出一镜视频、重跑或复检一条镜头时使用；不负责写分镜/提示词、不负责全片剪辑。
metadata:
  version: 1.0.1
---

# gen-h3-video：本地 H3 镜头视频生成与验收

一镜一个 spec 文件，spec 是合同；项目默认值来自 `docs/content/<project>/shot-config.json`。共享运维在 `ops-comfyui`；提示词设计在 `write-h3-prompt`；静帧/抽帧的人眼验收在 `verify-visual`。

## 何时使用

- 按已批准的 spec 生成一条镜头（r2v 或 i2v），或对已有 clip 跑 `check` 复检。
- 不适用：写分镜/提示词、整片剪辑、批量未经批准的镜头、静图（用 `gen-h3-image`）。

## 依赖

- 核心 `shot.py` 与 `ops-comfyui`：只用 Python 标准库 + 机器档案（无需 pip 安装）。
- 验收链 `postflight.py` / `qc_shot.py`：`pip install -r requirements.txt`（opencv-python、numpy、insightface）、`ffmpeg` / `ffprobe`，以及 InsightFace 的 `buffalo_l` 模型（`<项目根>/artifacts/_shared/models/face-swap/buffalo_l` 或 `H3_INSIGHTFACE_DIR`）。
- 解释器与二进制路径读机器档案的 `python` / `ffmpeg` / `ffprobe`（或 `H3_PYTHON` / `FFMPEG` / `FFPROBE`）；`machine.py doctor` 会用档案里的 python 检查这些模块。

## 输入契约

spec 字段见 `references/spec.schema.json`；必填：`project`、`shot`、`type`（`r2v` / `i2v`）；`seed`、`prompt_file`；r2v 需要 `refs`（有序，对应 `<Picture 1..n>`），i2v 需要 `first_frame`。可选：`size`、`seconds`、`trim`、`workflow`、`models`、`ref_image_size`、`acceptance`、`delivery`、`output`。

缺字段就停并回报，不猜；不改 spec 里的数字来让某条通过。

## 命令（从项目仓库根目录运行）

```bash
python <skill>/scripts/shot.py plan  --spec shotlists/shots/<project>/<shot>.json   # 只建图和 preflight，不提交
python <skill>/scripts/shot.py run   --spec shotlists/shots/<project>/<shot>.json   # 全流程
python <skill>/scripts/shot.py check --spec shotlists/shots/<project>/<shot>.json --clip <mp4>
python <skill>/scripts/qc_shot.py <clip.mp4> --name <shot>    # 运动/机位/音频三项目标检查
```

- 默认工作流取自本技能 `assets/workflows/`（`minimax_h3_r2v.json` / `minimax_h3_i2v_continuation.json`）；spec 的 `workflow` 相对项目根解析，项目根找不到时回落到 `assets/workflows/` 下的同名文件，可覆盖。
- `assets/workflows/` 还提供 `minimax_h3_r2v_fasth3.json`（fast H3 r2v）、`minimax_h3_t2v.json` / `minimax_h3_t2v_12step.json` / `minimax_h3_t2v_and_last_png*.json`（文生视频与末帧衔接）、`minimax_h3_multiframe_reference.json`（多帧参考 r2v）；上游模板与 MiniMax 云 API 节点模板在 `references/workflow-templates/`（只作参考，不被 `shot.py` 直接调用）。
- `--root` 指定项目根；`--server auto|keep|stop` 控制服务起停（默认 `auto`，见 `ops-comfyui`）。
- 服务、串行锁、卡死判定与日志取证统一按 `ops-comfyui`，不要绕过 runner 手搭 ComfyUI 命令。
- 按整个 bundle 安装（或与 `ops-comfyui` 同目录安装）；单技能安装时用 `OPS_COMFYUI_DIR` 指向 `ops-comfyui/scripts/`。

## 门槛

- **preflight FAIL**：不提交。修 spec（参考图、尺寸、时长）或报告阻塞项。
- **postflight FAIL**：报告失败项与差值；不放宽阈值、不改交付裁剪、不改 spec 数字。
- 参数经验：露脸镜 ≤3 s（身份窗口），人脸镜短边 768 可消除躯干漂移；参考通常要「同角度 + 正面」两张；2 秒约 16–18 分钟，按 2 秒级设计镜头。
- 输出：`artifacts/<project>/gen/<shot>/v<N>/`（clip + `api.json` + `run.json`），追加 `runs.jsonl`；postflight 报告在 `artifacts/<project>/qc/postflight/<shot>.json` + 抽帧 contact sheet。PASS 且 spec 有 `output` 时复制到 `output`。

## 重试策略（先归因，再改一个变量）

- 失败先归类：参考错 / 提示词错 / 模型偏差 / 工作流环境；只改一个变量重跑。
- 同一变量最多 2 次；到上限就停，返回最接近的一条 + 逐项 PASS/FAIL + 建议（换参考 / 两段式 / 合成）。
- 不连续抽卡；视频单条昂贵，先读 `write-h3-prompt` 的形态决策与 `references/behaviour-image.md`。

## 交付与复盘

- 回复给：clip 路径、seed、尺寸/时长、postflight 逐项结果（PASS/FAIL + 数值）、未决问题；日志只给路径，不贴长输出。
- 新失败模式追加到项目的 `docs/guides/visual-common-sense.md`（若存在），并把经验记入 agent memory；判据连续命中三次才升为硬规则。
