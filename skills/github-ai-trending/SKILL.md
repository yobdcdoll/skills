---
name: github-ai-trending
description: 抓取 GitHub Trending 每日/每周榜单，过滤 AI/ML 项目并按本期新增星排序，输出 Markdown 或 JSON。用户要求生成 GitHub AI 趋势日报、查看今日/本周热门 AI 仓库时使用；只负责取数和过滤，不负责发送。
metadata:
  version: 1.0.0
---

# GitHub AI Trending

把 GitHub Trending 变成可直接消费的 AI 项目日报。脚本只做抓取、过滤、排序和渲染；发到哪个渠道、发给谁，由调用方决定。

## 何时使用

- 用户要“GitHub AI 日报”“今日/本周热门 AI 项目”。
- 需要把趋势数据交给 OpenClaw、Claude Code、Cursor 或其他 agent 再发送。
- 不要用它发送消息，也不要让它读取渠道凭据。

## 依赖

- Python 3
- `requests`：`python3 -m pip install requests`

## 工作流

在技能目录下运行：

```bash
# 纯抓取，不调用 LLM
python3 scripts/github_ai_trending_daily.py --no-llm

# 用 LLM 过滤 AI 项目（推荐）
LLM_API_KEY=... LLM_BASE_URL=https://api.example.com/v1 LLM_MODEL=... \
  python3 scripts/github_ai_trending_daily.py

# JSON 给程序消费，Markdown 给人看
python3 scripts/github_ai_trending_daily.py --format json --output /tmp/trending.json
```

常用参数：

| 参数 | 作用 |
| --- | --- |
| `--format markdown\|json` | 输出格式，默认 `markdown` |
| `--output PATH` | 写入文件；默认 stdout |
| `--top-daily N` / `--top-weekly N` | 条目数，默认 10 / 10 |
| `--no-llm` | 跳过 AI 过滤 |
| `--api-key` / `--base-url` / `--model` | 覆盖环境变量 |
| `--fail-on-llm-error` | LLM 过滤失败时以非零状态退出 |

环境变量：`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`；也兼容 `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_MODEL`。三项不齐时自动跳过 AI 步骤，只输出抓取结果。

## 输出约定

- 报告正文写 stdout（或 `--output` 文件），进度和警告写 stderr。
- Markdown 包含今日 Top N、本周 Top N，以及累计星和本期新增星。
- JSON 包含 `generated_at`、`source`、`llm_filtered`、`fallback_to_all`、`daily`、`weekly`；每条带 `rank`、`name`、`url`、`stars`、`period`、`period_label`、`desc`。
- 排序优先按本期新增星（`X stars today` / `X stars this week`）；解析不到时回退累计星。

## 发送

`scripts/github_ai_trending_daily.py` 不发送任何消息。`scripts/send_trending_card.py` 是可选发送脚本：只做渲染和调用本机已有的投递工具，**不含任何个人信息、open_id、bot 名称、密钥或本机路径**，收件人与通道都由调用方提供。支持两种通道：

```bash
# 预览（lark 通道输出卡片 JSON，orca 通道输出 Markdown）
python3 scripts/send_trending_card.py card.json --dry-run

# 通过 lark-cli 发送飞书互动卡片（需收件人 open_id）
python3 scripts/send_trending_card.py card.json --user-id ou_xxx --lark-bin /path/to/lark-cli
# 也可用环境变量 FEISHU_USER_OPEN_ID / LARK_CLI_BIN

# 通过 Orca bot 的飞书连接器私聊发送 Markdown 摘要
python3 scripts/send_trending_card.py card.json --orca-bot <bot-name>
# 也可用环境变量 ORCA_BOT_NAME；内部调用 orca bot post --bot <name> --to owner
```

card.json 格式：

```json
{
  "date": "YYYY-MM-DD",
  "new_count": 0,
  "meta": "数据来自 github.com/trending · 仅 AI/ML 相关",
  "today": [{"name": "owner/repo", "url": "https://github.com/owner/repo", "stars": "18,170", "added": "1,234", "desc": "...", "why": "...", "is_new": true}],
  "weekly": []
}
```

收件人、app secret、cookie 都不要写进脚本或技能文件；个人默认值请放在调用方或本机 wrapper 里。
