---
name: ops-comfyui
description: 本机 ComfyUI 运维：读取机器档案、doctor 自检、服务起停、提交锁、卡死判定（任务状态 + GPU 占用 + 输出/日志三信号）与失败取证。运行本地 H3 生图/生视频前先确认机器可用；ComfyUI 疑似卡死、要起停服务或迁移到新机器时使用。
metadata:
  version: 1.0.0
---

# ops-comfyui：本机 ComfyUI 运维

所有本机 ComfyUI 任务的共同底座：机器档案、自检、服务生命周期、串行锁、卡死判定。`gen-h3-image` 与 `gen-h3-video` 都依赖它。

## 何时使用

- 在任何 H3 生成任务开始前：先跑 `doctor`。
- ComfyUI 要启动 / 停止 / 看状态，或队列疑似卡住。
- 新机器第一次部署：建机器档案、跑 doctor、出一张 smoke 图。
- 不负责：写提示词（`write-h3-prompt`）、出图/出片参数（各自技能）、验收判据（`verify-visual`）。

## 机器档案（每台机器一份，不入 git 仓库）

- 路径：`$H3_MACHINE` 或 `~/.config/h3/machine.json`（Windows：`%USERPROFILE%\.config\h3\machine.json`）。
- 模板：`references/machine.example.json`。字段：`comfy.{host,exe,cwd,args,log_glob,output_root,reserve_vram,ready_timeout_s,env}`、`gpu.vendor`、`python`、`ffmpeg`、`ffprobe`。
- 环境变量优先于档案：`COMFY_HOST` / `COMFY_EXE` / `COMFY_CWD` / `COMFY_ARGS` / `COMFY_LOG_GLOB` / `COMFY_OUTPUT_ROOT` / `COMFY_RESERVE_VRAM` / `COMFY_READY_TIMEOUT` / `H3_PYTHON` / `FFMPEG` / `FFPROBE`。
- 档案的 `python`（`H3_PYTHON`）、`ffmpeg`、`ffprobe` 会被视频验收脚本实际使用（`shot.py` 起 postflight、`qc_shot.py` 起子检查、抽帧/抽音轨），默认回落到当前解释器与 PATH；`doctor` 会用档案里的 python 检查 cv2/numpy/insightface。
- 项目根（用户仓库，含 `artifacts/`、`docs/content/`）：`--root` > `FILMY_ROOT` / `PROJECT_ROOT` > 当前目录。脚本统一从项目根读产物布局。
- 技能之间以相对目录引用；单独安装时用 `OPS_COMFYUI_DIR` 指向本技能的 `scripts/`。

## 命令（从项目仓库根目录运行）

```bash
python <skill>/scripts/machine.py doctor        # 档案、可执行文件、工作流、依赖、服务状态
python <skill>/scripts/machine.py paths         # 打印解析后的路径
python <skill>/scripts/comfy_server.py status   # 端口 / pid / 队列 / 显存
python <skill>/scripts/comfy_server.py up
python <skill>/scripts/comfy_server.py down     # 队列非空会拒绝；--force 强停
python <skill>/scripts/comfy_health.py --watch  # IDLE / BUSY / BUSY-OR-LOADING / STUCK
python <skill>/scripts/gpu_util.py --samples 3 --interval-sec 30
```

runner（`shot.py`、`comfy_image.py`、`comfy_run.py`）默认 `--server auto`：跑前起服务，跑完只停掉「自己起的」那个。只有连续跑多条时才 `--server keep`，最后必须 `comfy_server.py down`；闲置的 ComfyUI 会在下一条任务上卡死，不要让它挂着过夜。

## 串行纪律

- **一次只排一个任务**；提交前 `/queue` 必须 `running=0 pending=0`。`comfy_run.py` 的提交锁（`artifacts/_shared/tmp/.comfy-serial.lock`）在脚本层保证串行，第二个调用会等待。
- 另一个 worker 正跑长任务时，等锁要等满；需要立即回报时用 `--server keep` 前的 `status` 查看并在回报里说明「GPU 占用中」。
- 客户端被 kill ≠ 任务失败：先查 `<output_dir>/<prefix>/` 与 `/history/<prompt_id>`，再下结论。

## 卡死判定（三条同时成立才判，不看固定时长）

1. `/queue` 里该 task 仍在 `running`，且 `/history/<id>` 未完成；
2. GPU 占用持续偏低：`gpu_util.py --samples 3 --interval-sec 30` 三次都 <10%；
3. 输出和日志都不动：`output/<prefix>/` 无新文件，且 ComfyUI 最新日志 mtime 超过 2 分钟不变。

判定后的动作：`comfy_server.py down --force` → `comfy_server.py up`，再重新提交同一条；只动本项目的 ComfyUI（pidfile 与 8188 端口持有者），不碰别的进程。工作流里不要重复提交到卡死的进程。

常见误判：重启后首次出图要重新加载大模型（视频链路文本编码器约 15.7 GB），可能数分钟无进度——不要重复提交；**可用内存低于 8 GB 不是重启理由**，只影响速度。

## 失败取证

- 长任务用 `python -u ... > run.log`，不要经 `| tail`（管道缓冲会丢日志）。
- 提交后立刻记下 `prompt_id` 与预期输出目录；客户端死掉先去输出目录找。
- `preflight.py --api <api.json> [--rules <json>]` 可离线/在线复核规则：模型名在 `/object_info` 里、LoRA 是否在采样器路径、参考图尺寸策略、4MP 保留显存等。规则默认在 `references/preflight_rules.json`，项目可覆盖。

## 新机器上手顺序

1. 复制 `references/machine.example.json` 到 `~/.config/h3/machine.json`，填本机 ComfyUI 路径与启动参数（GPU 环境变量写进 `comfy.env`）。
2. `python <skill>/scripts/machine.py doctor` —— 所有 FAIL 修完为止。
3. 跑一张固定 smoke 图（见 `gen-h3-image`）确认本机能出图。
4. 建 agent 记忆链接：把 `~/.claude/agent-memory/h3-image-worker`、`h3-video-worker`（以及 `social-media-ops`）链接到技能仓库 `.claude/agent-memory/` 下的同名目录（Windows `mklink /J`，Unix `ln -s`，见 README）。
5. 记录新机器的性能数字与坑到 agent memory（标注机器名），路径类事实只进 machine.json。
