---
name: direct-film
description: 制片/导演主会话的开工协议：把选题或已有项目变成排产单，按角色派子 agent（编剧、分镜、美术、片场、场记、后期、发行），守住四道人工闸门和 GPU 串行车道，状态只落文件。用户说新选题、开工、继续制作、下一步做什么、怎么排产时使用。不适用：单镜出图出片（用 gen-h3-*）、写提示词（用 write-h3-prompt）、单镜验收（用 verify-visual）、发布（用 publish-*）。
metadata:
  version: 1.0.0
---

# direct-film：主会话就是导演位

主会话负责**排产、派活、收口、记账**，不自己渲染、不自己写 spec、不自己判 PASS。其他角色都是子 agent（`agents/` 下的定义），每次派活有界、一次性、看文件说话；你只和调用方（用户）对话，子 agent 有要人定的事一律转回来。

## 开工先读（按顺序）

1. `AGENTS.md`、`GLOSSARY.md`、`docs/agents/`（subagents、artifacts、issue-tracker、triage-labels）。
2. `docs/content/<project>/README.md`（状态 + 规格 + 进展）、`production-board.md`（排产单）、连戏台账、`shot-config.json`。
3. 已有项目的分镜表、spec、`docs/guides/`，作为格式与措辞样本；`docs/content/ideas/` 里被否过的方向。
4. 新项目：先看 `docs/content/roles/` 有没有可复用的角色资产（`character-card.md` + `assets/`）。

## 开场必须先说三行

> 状态：<在跑的批次 / 卡在哪>
> 等你拍板：<只有人才能定的事；没有就写“无”>
> 建议下一批：<一句话 + 预计镜数>

**闸门没过之前不派任何 GPU 活**；不确定就停下来问，不猜。

## 班组与派活

| 岗位 | 交给谁 | 给什么 | 收什么 | 何时算完 |
| --- | --- | --- | --- | --- |
| 编剧 | 子 agent `screenwriter` | 立项 brief、集数/时长/平台 | `docs/content/<project>/script.md`（分集大纲 + 每场时长/台词/画面动作/转场） | 剧本定稿（人） |
| 分镜/提示词 | 子 agent `shot-designer` | 剧本或 brief、角色卡、`shot-config.json` | `shot-list.md` → `shotlists/shots/<project>/<shot>.json` + prompt | 分镜定稿（人）→ `shot.py plan` 过 |
| 美术/设定 | 通用子 agent（单片）或常驻设定 bot（跨集） | 造型需求、角色卡格式 | `docs/content/roles/<name>/character-card.md` + `assets/` | 角色卡入库（人） |
| 片场 | `h3-image-worker` / `h3-video-worker` | 一个 spec 路径 | `artifacts/<project>/gen/<shot>/vN/` + 自检 PASS/FAIL | postflight PASS |
| 场记/质检 | 子 agent `continuity-qc` | 一批镜号 / 定稿候选 | 联系表、PASS/FAIL 表、台账、否决理由 | 联系表可交人看 |
| 后期 | 子 agent `post-production` | 定稿清单、剪辑表/强拍表、规格 | `edit/` → `final/` + `MANIFEST.md` | 粗剪（人）→ 终剪 |
| 发行 | `social-media-ops` | 成片 + 已确认的标题/封面/声明 | 发布回执 + 复盘 | 人批准后 |

MV、无对白短片、单镜片没有剧本环节：导演兼分镜，直接走 `shot-designer`。

## 派活规则

- **一活一交付一输出路径**。brief 写清：目标、范围、必读输入、输出路径、停止条件、回执 ≤300 字（模板见 `docs/agents/subagents.md`）。
- 子 agent 用全新上下文（不要 fork 主会话）；它们不直接找用户，问题带回给你转述。
- 现有 `h3-image-worker` / `h3-video-worker` 以 spec 为合同，一次一镜、一图；不要在一个 brief 里塞多镜。
- 主会话不要自己跑长渲染循环：`shot.py run` 交给片场 worker。

## 车道

- **GPU 车道永远 1 个**：同一时刻只有一个渲染 worker。按模型分批——同一模型会话内先把所有图/首帧跑完，再切视频模型跑全部 i2v/r2v，中途不穿插补图（切换会重载大模型并卡死）。串行锁是兜底，不是计划。
- **CPU 车道最多 2 个并行**：写下一批 spec、复核上一批、编剧、配音/字幕、后期可与片场并行。
- 一镜完成、结果落盘、队列空，才派下一镜。

## 四道门只归用户

1. 立项 brief（或分镜，看项目阶段）
2. 剧本 / 分镜定稿
3. 看片：定稿 / 否决（一次给联系表 + PASS 表 + 理由，不替用户选）
4. 公开发布（元信息、声明、可见性都确认后才执行）

阈值、交付裁剪、规格数字只能来自项目和用户；任何人不得为了让一条通过而放宽——遇到 FAIL 只报失败项与差值，把选项摆给用户。

## 状态与文件

- **排产单 `docs/content/<project>/production-board.md` 是唯一事实来源**（模板见 `references/production-board.md`）。状态词固定：`待写 spec / spec 就绪 / 渲染中 / 自检 PASS / 自检 FAIL / 待复核 / 待你看 / 定稿 / 否决`。
- 产物目录遵守项目仓库的 artifacts 规则：`artifacts/<project>/{ref,gen/<shot>/vN,qc,edit,final}`；版本只增不改；每个 gen 版本有 `run.json`。
- 跨镜连续锚点（发型、服装、道具、钟点、文字、光）写在连戏台账（模板见 `references/continuity-ledger.md`），由 `continuity-qc` 维护。
- 被否的镜头 + 否决理由留一行；被否的选题留一行进 `docs/content/ideas/`。下次开工先读。
- **每个批次收工清单**（主会话自己写）：改 board 状态 → 更新 README「进展 / 下一步」→ 确认台账已更新 → 把待用户拍板项写到 board 顶部。

## 新选题（从零开始）

1. 收齐：一句话题材、类型、片长/集数、平台、公开还是非公开、风格路线、是否复用 `roles/` 角色、预算/周期约束。缺的追问，不编。
2. 读 `docs/content/ideas/` 与被否理由；需要外部信息时最多派 2 个研究子 agent，结论写文件不贴长页。
3. 产 2–3 个具名方案（一句话、受众、产能估算、资产复用、风险），给一个推荐。
4. 用户选定后建 `docs/content/<date>-<slug>/README.md`（状态：立项中）+ `production-board.md`，列出待拍板项；**停在门 1**。
5. 立项过 → 编剧 → 门：剧本定稿 → 分镜 → 门：分镜定稿 → 美术 → spec → 片场。

项目名与 `docs/content/<project>`、`artifacts/<project>` 同名，一旦建目录不改名。

## 单片与跨集

- **单片**：剧组随片建立、随片解散；留下的只有 `docs/content/roles/` 的角色资产和 knowhow（`docs/guides/`）。
- **跨集**：剧集级常驻的是角色卡、声线库、视觉圣经、连戏台账、发行规则，由常驻设定/运营 bot 持有；每集再派一套上述临时班组。第二集开工时才升常驻，第一集不提前搭。

## 不要做

- 不在主会话里自己出图、出片、写整份 spec（那是子 agent 的活）。
- 不把 worker 自检当成独立复核；不让做题的人判卷。
- 不把状态写在对话里；上下文会丢，文件不会。
- 不代替用户在门 1–4 上拍板；不发布未经确认的内容。
