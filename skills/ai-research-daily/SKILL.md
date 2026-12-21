---
name: ai-research-daily
description: 抓取 Anthropic 与 OpenAI 官方研究渠道的最新发布（Claude 研究页、Transformer Circuits、对齐博客/报告、OpenAI Research/Safety、Deployment Safety），按时间窗口过滤并对比 seen.json 去重，输出 Markdown 或 JSON。用户要求订阅 AI 实验室研究更新、生成 Anthropic/OpenAI 研究日报时使用；只负责取数和去重，不负责发送。
metadata:
  version: 1.0.0
---

# AI Research Daily

把 Anthropic 和 OpenAI 自己发布的研究内容变成可直接消费的每日更新摘要。脚本只做抓取、过滤、去重和渲染；发到哪个渠道、发给谁，由调用方决定。

## 何时使用

- 用户要“Anthropic/OpenAI 研究更新”“AI 实验室研究日报”“订阅这几家的研究发布”。
- 需要把官方研究发布整理后交给 Orca、Claude Code、Cursor 或其他 agent 再发送。
- 不要用它发送消息，也不要让它读取渠道凭据。

## 抓取渠道

| 公司 | 渠道 | 来源 |
| --- | --- | --- |
| Anthropic | Anthropic Research | <https://www.anthropic.com/research> |
| Anthropic | Transformer Circuits | <https://transformer-circuits.pub/feed.xml> |
| Anthropic | Anthropic Alignment Blog / Reports | <https://alignment.anthropic.com/> |
| OpenAI | OpenAI Research / Safety & Alignment / Science | <https://openai.com/news/rss.xml> 按 category 过滤 |
| OpenAI | OpenAI Deployment Safety Hub（System Card） | <https://deploymentsafety.openai.com/rss.xml> |

## 依赖

- Python 3
- `requests`：`python3 -m pip install requests`

## 工作流

在技能目录下运行：

```bash
# Markdown 日报（默认回看 7 天）
python3 scripts/ai_research_daily.py

# JSON 给程序消费，并维护 seen.json（首次出现的条目标 is_new=true）
python3 scripts/ai_research_daily.py --format json --lookback-days 7 \
  --seen "$TEMP/orca-ai-research-daily/seen.json" --output "$TEMP/orca-ai-research-daily/raw.json"

# 只看不改去重记录
python3 scripts/ai_research_daily.py --seen "$TEMP/orca-ai-research-daily/seen.json" --no-update-seen
```

常用参数：

| 参数 | 作用 |
| --- | --- |
| `--format markdown\|json` | 输出格式，默认 `markdown` |
| `--output PATH` | 写入文件；默认 stdout |
| `--lookback-days N` | 回看天数，默认 7 |
| `--seen PATH` | 去重记录 seen.json；不存在视为首次运行 |
| `--no-update-seen` | 不把本次条目写回 seen 文件 |
| `--timeout N` | 单次请求超时秒数，默认 25 |

## 输出约定

- 报告正文写 stdout（或 `--output` 文件），进度和警告写 stderr。
- Markdown 按 Anthropic / OpenAI 分组，每条含日期、渠道、标题链接、摘要和 🆕 标记；失败来源单独列出。
- JSON 包含 `generated_at`、`date`、`lookback_days`、`counts`（`total`/`new`/`anthropic`/`openai`）、`items`、`sources`。
- `items` 每条带 `source`、`channel`、`title`、`url`、`published`、`summary`、`category`、`is_new`。
- 日期通常是 `YYYY-MM-DD`；对齐博客个别文章页面没有精确日期时退回 `YYYY-MM`（月份粒度）。
- 单个来源失败不影响其他来源；全部来源失败时以非零状态退出。

## 发送

`scripts/ai_research_daily.py` 不发送任何消息，也不读取任何密钥。`scripts/send_research_card.py` 是可选发送脚本：只做渲染和调用本机已有的投递工具，**不含任何个人信息、open_id、bot 名称、密钥或本机路径**，收件人与通道都由调用方提供。支持两种通道：

```bash
# 预览（lark 通道输出卡片 JSON，orca 通道输出 Markdown）
python3 scripts/send_research_card.py card.json --dry-run

# 通过 lark-cli 发送飞书互动卡片（需收件人 open_id）
python3 scripts/send_research_card.py card.json --user-id ou_xxx --lark-bin /path/to/lark-cli
# 也可用环境变量 FEISHU_USER_OPEN_ID / LARK_CLI_BIN

# 通过 Orca bot 的飞书连接器私聊发送 Markdown 摘要
python3 scripts/send_research_card.py card.json --orca-bot <bot-name>
# 也可用环境变量 ORCA_BOT_NAME；内部调用 orca bot post --bot <name> --to owner
```

card.json 格式：

```json
{
  "date": "YYYY-MM-DD",
  "new_count": 0,
  "meta": "数据来自 Anthropic 与 OpenAI 官方研究渠道",
  "anthropic": [{"title": "...", "url": "...", "published": "YYYY-MM-DD", "channel": "...", "summary": "...", "is_new": true}],
  "openai": []
}
```

收件人、app secret、cookie 都不要写进脚本或技能文件；个人默认值请放在调用方或本机 wrapper 里。
