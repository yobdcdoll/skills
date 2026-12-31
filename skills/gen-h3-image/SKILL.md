---
name: gen-h3-image
description: 用本机 ComfyUI 的 MiniMax H3 生成或编辑一张静图（T2I / Image Edit）：接受 brief 与 prompt 文件，按 4 MP 画布出图并做前置检查与锚点验收。需要出一张图、改一张参考图、或首次在机器上做 smoke 出图时使用；不适合视频、批量扩镜、换脸。
metadata:
  version: 1.0.1
---

# gen-h3-image：本地 H3 静图生成 / 编辑

一次交付一张图：文生图（T2I）或参考图编辑（Edit）。共享运维（机器档案、服务起停、串行锁、卡死判定）在 `ops-comfyui`；提示词设计在 `write-h3-prompt`；验收判据在 `verify-visual`。

## 何时使用

- 按已写好的 brief/prompt 生成或编辑一张静图。
- 新机器做 smoke 验证。
- 不适用：视频镜头（用 `gen-h3-video`）、写提示词或选形态（用 `write-h3-prompt`）、批量、换脸、提交 git。

## 依赖

- 脚本只用 Python 标准库与 `ops-comfyui/scripts/` 的共享模块（`comfy_run`、`comfy_server`、`preflight`、`artifacts`、`machine`）。
- 按整个 bundle 安装（或与 `ops-comfyui` 同目录安装）；单技能安装时用 `OPS_COMFYUI_DIR` 指向 `ops-comfyui/scripts/`。
- ComfyUI 安装、模型与日志路径读机器档案 `~/.config/h3/machine.json`。

## 输入契约

调用方给一个 brief（字段见 `write-h3-prompt/references/brief.schema.json`），至少包含：

- `type`: `t2i` 或 `edit`
- `goal`: 一句话说明这张图要成立什么
- `size`: `[W, H]`，两边都是 32 的倍数，面积 ≥4 MP
- `refs`: Edit 必填，每张写 `path` 与「允许改的区域 / 必须保持的区域」
- `anchors`: 至少 2 条可量化的验收关系（见 `verify-visual/references/anchor-template.md`）
- `prompt_file`: 已写好的提示词文件路径
- `output`: `artifacts/<project>/gen/<shot>/v<N>/<name>.png`
- `retry_cap`: 默认 2

缺 `anchors`、缺参考图或尺寸不在 4 MP 档位时：**停下并在回报里写明缺什么**，不要自己猜。

## 开工顺序

1. 读 `ops-comfyui` 的 SKILL：先跑 `machine.py doctor`，FAIL 就停并报告。
2. 读 brief 与 prompt；检查参考图（Edit 时先裁到目标比例，不要靠模型拉伸）。
3. 提交前自动跑 preflight（模型名、LoRA 路径、参考尺寸、4 MP reserve-vram）；FAIL 不提交。
4. 出图后用 `verify-visual` 自检，再决定是否重试。

## 命令（从项目仓库根目录运行）

```bash
# T2I（默认工作流 assets/workflows/minimax_h3_image_t2i.json）
python <skill>/scripts/comfy_image.py --project <slug> --prefix <shot> --version 1 \
  --prompt-file <prompt.txt> --width 1760 --height 2368 --seed <seed>

# Edit（指定 edit 工作流与参考图）
python <skill>/scripts/comfy_image.py --workflow <skill>/assets/workflows/minimax_h3_image_edit.json \
  --project <slug> --prefix <shot> --version 1 --prompt-file <prompt.txt> \
  --image <ref.png> --width 1760 --height 2368 --seed <seed>
```

- 画布比例**必须显式传** `--width/--height`（不传会落到工作流默认尺寸，静默改比例）。
- 参考图**先裁成目标比例再上传**；身份参考用头肩 1:1 裁切（脸占约 40%）。
- 纯色背景只用一张参考；**禁止同时两张 4 MP 参考**（会卡死/污染背景）；第二张参考先缩到短边约 832。
- 所有工作流都强制关掉 Prompt Enhancer（runner 短路开关）；不要改工作流文件。
- `assets/workflows/` 另有 `minimax_h3_t2i.json`（标准 H3 图像 T2I）；上游图像模板（含角色换装）、MiniMax 云 API 图像节点模板、Qwen-Image 2.1 与 2× 放大工作流在 `references/workflow-templates/`（只作参考）。
- 4 MP 落点：3:4 1760×2368；2:3 1664×2496；1:1 2048×2048；21:9 3136×1344；9:16 1536×2720。

## 重试（先归因，再改一个变量）

| 归因 | 表现 | 改什么 |
| --- | --- | --- |
| 参考错 | 结构/比例被参考带跑，或参考缺元素 | 换参考或裁参考 |
| 提示词错 | 参考对了但模型没照做 | 只改一处措辞或结构锚点 |
| 模型偏差 | 同类问题反复出现（见 `write-h3-prompt/references/behaviour-image.md`） | 换形态（T2I↔Edit）或接受并留后期 |
| 工作流/环境 | 尺寸不对、白图、超时 | 修参数，不重抽 |

- 每次只改一个变量；同一变量最多试 2 次；到上限就停，返回最接近的一张 + 逐项 PASS/FAIL + 建议（换参考 / 两段式 / 合成）。
- 不连续抽卡；不为「更好看」多跑。服务卡死按 `ops-comfyui` 三信号处理。

## 交付

- 产物：`artifacts/<project>/gen/<shot>/v<N>/<name>.png` + `run.json`（runner 自动写；prompt 文件、seed、尺寸、参考图路径可复现）。
- 回报（≤300 字）：输出路径与实际尺寸、锚点逐项 PASS/FAIL/unknown（带 `[测]/[看]/[推]`）、最大残留问题与建议。
- 复盘：新失败模式按「现象 → 判据 → 修法」追加到项目 `docs/guides/visual-common-sense.md`（若存在），并把经验写进 agent memory；判据连续命中三次才升为硬规则。
