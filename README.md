# Clawhome

一组可复用的 agent skills，同时以 marketplace 形式提供给 Claude Code、Cursor 和 Codex。

## 包含的 skills

| Skill | 用途 |
| --- | --- |
| `exam-clean` | 把试卷/作业照片还原成干净、可打印的空白卷 PDF |
| `gen-knowledge-video` | 把任意知识点/技能点做成旁白、画面、字幕逐句对齐的教学视频；可选不可见个人水印 |
| `github-ai-trending` | 抓取 GitHub Trending，过滤 AI 项目并按本期新增星排序，输出 Markdown/JSON（只取数，不发送） |
| `hackernews-daily` | 抓取 Hacker News 今日/本周热门，可选中文解读，输出 Markdown/JSON（只取数，不发送） |
| `ai-research-daily` | 抓取 Anthropic 与 OpenAI 官方研究渠道的最新发布，按时间窗口过滤并去重，输出 Markdown/JSON（只取数，不发送） |
| `biliup` | 用 biliup CLI 登录、上传、查询和管理 B 站稿件；支持频控处理与 README 链接回填（需本机 biliup 与 B 站登录） |
| `publish-xhs` | 用 agent-browser 持久登录 profile 发布视频笔记到小红书创作服务平台，含上传、标题/正文、状态核验 |
| `publish-douyin` | 用 agent-browser 持久登录 profile 发布视频到抖音创作者中心，含上传、标题/描述、等待发布完成与状态核验 |
| `youtube-download` | 用 yt-dlp 下载 YouTube 视频轨/音频轨、自动字幕和元数据（含代理、bot-check、断点续传）；不做合并/转码 |
| `ffmpeg-media` | 用 ffmpeg/ffprobe 对任意来源的视频/音频文件做后处理：合并音视频轨、remux、裁剪、转码、烧字幕、抽音频与校验 |
| `release-plugin` | 发布前检查、bump 版本、提交并推送 skill 改动（不负责更新已安装插件） |
| `write-h3-prompt` | 设计 H3 图像/视频提示词与镜头规格：形态决策、参考图分工、几何锚点、模型实测行为与表情动作单元 |
| `gen-h3-image` | 用本机 ComfyUI 的 MiniMax H3 生成/编辑一张静图（T2I / Edit），自动 preflight + 锚点验收 |
| `gen-h3-video` | 按 shot spec 用本机 ComfyUI 的 MiniMax H3 生成并 postflight 验收一镜视频 |
| `verify-visual` | 验收静图与视频抽帧：几何锚点、投影反推、1:1 裁剪、物理/功能自洽判据、证据分级 |
| `ops-comfyui` | 本机 ComfyUI 运维：机器档案、doctor 自检、服务起停、串行锁、卡死三信号判定 |
| `direct-film` | 制片/导演主会话开工协议：新选题、排产单、按角色派子 agent、人工闸门与 GPU 串行车道、状态落文件 |

## Agents

`agents/` 下是与 skills 配套的专用 agent 定义（Claude Code 子 agent，独立上下文）：

| Agent | 用途 | 预载 skills | 记忆 |
| --- | --- | --- | --- |
| `social-media-ops` | 自媒体视频运营：排期与时段建议、发布执行（B 站 / 小红书 / 抖音）、审核自查、封面、标签/话题、AI 内容声明、发布后数据复盘 | `biliup`、`publish-xhs`、`publish-douyin` | 用户级 `~/.claude/agent-memory/social-media-ops/`（链接自本仓库 `.claude/agent-memory/social-media-ops/`；仅平台经验与踩坑）；发布台账在用户目录 `~/.claude/social-media-ops/publish-ledger.tsv` |
| `h3-image-worker` | 本地 H3 静图执行 worker：一次一张（T2I / Edit），preflight + 锚点验收后交付 | `gen-h3-image`、`verify-visual`、`ops-comfyui` | 用户级 `~/.claude/agent-memory/h3-image-worker/`（链接自本仓库副本；模型行为、踩坑与待验证） |
| `h3-video-worker` | 本地 H3 视频执行 worker：按 shot spec 一次一镜，postflight 验收后交付 | `gen-h3-video`、`verify-visual`、`ops-comfyui` | 用户级 `~/.claude/agent-memory/h3-video-worker/`（链接自本仓库副本；镜头参数、踩坑与待验证） |
| `screenwriter` | 编剧：把立项 brief 写成可拆镜的剧本与分集大纲（场次、时长估计、台词、画面动作、转场） | — | 无（状态写在项目 `script.md`） |
| `shot-designer` | 分镜与提示词设计：写 `shot-list.md` 与每镜 shot spec + prompt，过 `shot.py plan`；不渲染 | `write-h3-prompt`、`verify-visual` | 无（状态写在 `shotlists/` 与 `shot-list.md`） |
| `continuity-qc` | 场记与质检：独立复核已交付镜头、出联系表、维护连戏台账与否决理由；只读不生成 | `verify-visual` | 无（状态写在 `qc/` 与 `continuity.md`） |
| `post-production` | 后期：按剪辑表合片、配音/音乐/字幕/后期字、调色颗粒、交付 `final/MANIFEST.md` | `ffmpeg-media` | 无（状态写在 `edit/` 与 `final/`） |

### Agent 记忆（user 级）

`social-media-ops`、`h3-image-worker`、`h3-video-worker` 三个 agent 用 `memory: user`：记忆在 `~/.claude/agent-memory/<agent>/MEMORY.md`，同一台机器的所有项目共享；仓库里的 `.claude/agent-memory/<agent>/` 是跨机器同步的副本。每台机器安装后建一次目录链接：

```bash
# Windows（管理员或开启开发者模式；cmd）
mklink /J "%USERPROFILE%\.claude\agent-memory\social-media-ops" "%CD%\.claude\agent-memory\social-media-ops"
mklink /J "%USERPROFILE%\.claude\agent-memory\h3-image-worker" "%CD%\.claude\agent-memory\h3-image-worker"
mklink /J "%USERPROFILE%\.claude\agent-memory\h3-video-worker" "%CD%\.claude\agent-memory\h3-video-worker"

# macOS / Linux（在仓库根目录）
ln -s "$PWD/.claude/agent-memory/<agent>" "$HOME/.claude/agent-memory/<agent>"
```

没有 git 检出、只有插件缓存时，把仓库 `.claude/agent-memory/<agent>/MEMORY.md` 复制到 `~/.claude/agent-memory/<agent>/` 即可；需要跨机器同步时再回填仓库。

剧组子 agent（`screenwriter`、`shot-designer`、`continuity-qc`、`post-production`）不设 agent 记忆：它们每次全新上下文开工，状态写在项目文件（排产单、剧本、分镜、台账、`qc/`、`edit/`、`final/`）里，由主会话按 `direct-film` 协议调度。

## Claude Code

```bash
claude plugin marketplace add yobdcdoll/skills

# 一次装齐十七个技能（插件名前缀 yobdcdoll-skills:）
claude plugin install yobdcdoll-skills@skills

# 或按需单独安装
claude plugin install exam-clean@skills
claude plugin install gen-knowledge-video@skills
claude plugin install github-ai-trending@skills
claude plugin install hackernews-daily@skills
claude plugin install ai-research-daily@skills
claude plugin install biliup@skills
claude plugin install release-plugin@skills
claude plugin install publish-xhs@skills
claude plugin install publish-douyin@skills
claude plugin install youtube-download@skills
claude plugin install ffmpeg-media@skills
claude plugin install write-h3-prompt@skills
claude plugin install gen-h3-image@skills
claude plugin install gen-h3-video@skills
claude plugin install verify-visual@skills
claude plugin install ops-comfyui@skills
claude plugin install direct-film@skills
```

## Codex

```bash
codex plugin marketplace add yobdcdoll/skills

# 一次装齐十七个技能
codex plugin add yobdcdoll-skills@skills

# 或按需单独安装
codex plugin add exam-clean@skills
codex plugin add gen-knowledge-video@skills
codex plugin add github-ai-trending@skills
codex plugin add hackernews-daily@skills
codex plugin add ai-research-daily@skills
codex plugin add biliup@skills
codex plugin add release-plugin@skills
codex plugin add publish-xhs@skills
codex plugin add publish-douyin@skills
codex plugin add youtube-download@skills
codex plugin add ffmpeg-media@skills
codex plugin add write-h3-prompt@skills
codex plugin add gen-h3-image@skills
codex plugin add gen-h3-video@skills
codex plugin add verify-visual@skills
codex plugin add ops-comfyui@skills
codex plugin add direct-film@skills
```

## Cursor

Cursor 从仓库根目录的 `.cursor-plugin/marketplace.json` 读取插件目录。

1. 打开 Cursor Dashboard 的 **Plugins & MCPs**。
2. 在 **Team Marketplaces** 中选择 **Add Marketplace**。
3. 使用 **Import from Repo**，填入 `https://github.com/yobdcdoll/skills`。

Team marketplace 需要 Cursor Teams 或 Enterprise 套餐。公开分发可把同一仓库提交到
[Cursor Marketplace](https://cursor.com/marketplace/publish)。

## 本地 H3 图像 / 视频（MiniMax H3 on ComfyUI）

这一组技能与 agent 都复用同一套本机运维（`ops-comfyui`）。每台机器做一次配置：

1. 复制 `skills/ops-comfyui/references/machine.example.json` 到 `~/.config/h3/machine.json`，填本机 ComfyUI 的 `exe`、`cwd`、`args`、`log_glob`、`comfy.env`（如 `HIP_VISIBLE_DEVICES`）。
2. 在项目仓库根目录跑 `python <skill>/scripts/machine.py doctor`，把所有 FAIL 修完。
3. 用 `gen-h3-image` 出一张 smoke 图确认可用。

流程：`write-h3-prompt`（设计 brief/spec + prompt）→ `h3-image-worker` / `h3-video-worker`（制作）→ `verify-visual`（验收）；worker 经验记入各自用户级 `~/.claude/agent-memory/<agent>/MEMORY.md`（链接自本仓库副本），机器路径只进 `machine.json`。技能只用 `AGENTS.md` + `SKILL.md` 通用格式，不提供 Cursor `.mdc` 规则。

安装与依赖：H3 这五个技能按整个 bundle 安装（`claude plugin install yobdcdoll-skills@skills`，或五个技能一起装）；单装某个生成技能时要同时装 `ops-comfyui` 并用 `OPS_COMFYUI_DIR` 指向其 `scripts/`。核心运维与图像脚本只用 Python 标准库；视频验收需要 `skills/gen-h3-video/requirements.txt`（opencv-python、numpy、insightface）、ffmpeg/ffprobe 与 InsightFace `buffalo_l` 模型，路径在 `machine.json` 的 `python` / `ffmpeg` / `ffprobe` 配置。

## 日报脚本

`github-ai-trending` 和 `hackernews-daily` 的取数脚本只负责抓取和整理数据，输出 Markdown 或 JSON，**不包含发送逻辑**；`github-ai-trending` 和 `ai-research-daily` 另带一个可选的飞书卡片发送脚本（不含任何个人信息/收件人 ID，需调用方传入）。发到哪个渠道、发给谁，由 OpenClaw 或其他调用方决定。

```bash
# GitHub AI Trending
python3 skills/github-ai-trending/scripts/github_ai_trending_daily.py --format markdown

# Hacker News
python3 skills/hackernews-daily/scripts/hackernews_daily.py --format json --output /tmp/hn.json

# AI Research Daily（Anthropic + OpenAI 官方研究渠道）
python3 skills/ai-research-daily/scripts/ai_research_daily.py --lookback-days 7 --format markdown
```

需要 AI 过滤/中文解读时，通过环境变量提供任意 OpenAI 兼容接口：

```bash
LLM_API_KEY=... LLM_BASE_URL=https://api.example.com/v1 LLM_MODEL=... \
  python3 skills/github-ai-trending/scripts/github_ai_trending_daily.py
```

未配置 LLM 时会跳过 AI 步骤，只输出抓取结果。进度和警告写到 stderr，报告正文写到 stdout（或 `--output` 指定的文件）。

## Marketplace manifests

- Claude Code / Codex：`.claude-plugin/marketplace.json`
- Cursor：`.cursor-plugin/marketplace.json`
- 根目录的 `.claude-plugin/plugin.json` / `.cursor-plugin/plugin.json` 是打包插件 `yobdcdoll-skills`；每个 skill 目录还包含各自的 manifest，用于单独安装。

更新已安装的插件时，需要提升对应插件清单中的 `version`。
