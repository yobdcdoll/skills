#!/usr/bin/env python3
"""Build a Feishu Card 2.0 or Markdown digest from GitHub trending data and deliver it.

本脚本不包含任何个人信息：收件人 open_id、lark-cli 路径、Orca bot 名称都由调用方
通过参数或环境变量提供。

用法:
    # 通过 lark-cli 发送飞书互动卡片
    python3 scripts/send_trending_card.py card.json --user-id ou_xxx
    FEISHU_USER_OPEN_ID=ou_xxx LARK_CLI_BIN=/path/to/lark-cli python3 scripts/send_trending_card.py card.json

    # 通过 Orca bot 私聊发送 Markdown 摘要
    python3 scripts/send_trending_card.py card.json --orca-bot <bot-name>

    # 只预览将发送的内容
    python3 scripts/send_trending_card.py card.json --user-id ou_xxx --dry-run
    python3 scripts/send_trending_card.py card.json --orca-bot <bot-name> --dry-run

环境变量:
    FEISHU_USER_OPEN_ID  收件人 open_id（--user-id 优先）
    LARK_CLI_BIN         lark-cli 可执行文件路径（--lark-bin 优先，默认 lark-cli）
    ORCA_CLI_BIN         orca 可执行文件路径（--orca-bin 优先，默认 orca）
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def render_markdown(data):
    today = data.get("today", [])
    weekly = data.get("weekly", [])
    new_count = data.get("new_count", sum(1 for x in today + weekly if x.get("is_new")))
    date = data.get("date", "")
    meta = data.get("meta", "数据来自 github.com/trending · 仅 AI/ML 相关")
    lines = [
        f"**GitHub AI 趋势日报**（{date}）",
        f"今日 {len(today)} 条 · 本周 {len(weekly)} 条 · 新上榜 {new_count} 条",
    ]
    for label, items in (("今日热门 AI 项目", today), ("本周热门 AI 项目", weekly)):
        lines.append("")
        lines.append(f"**{label}**")
        if not items:
            lines.append("暂无条目")
            continue
        for index, item in enumerate(items, 1):
            new_tag = " 🆕" if item.get("is_new") else ""
            lines.append(
                f"{index}. [{item.get('name', '')}]({item.get('url', '')}) "
                f"⭐ {item.get('stars', '未知')} · +{item.get('added', '未知')}{new_tag}"
            )
            desc = (item.get("desc") or "").strip()
            if desc:
                lines.append(f"   {desc}")
            why = (item.get("why") or "").strip()
            if why:
                lines.append(f"   {why}")
    lines.append("")
    lines.append(meta)
    return "\n".join(lines)


def md_item(i, item):
    name = item["name"]
    url = item["url"]
    stars = item.get("stars", "未知")
    added = item.get("added", "未知")
    desc = item.get("desc", "")
    why = item.get("why", "")
    is_new = item.get("is_new", False)
    tag = " <text_tag color='green'>NEW</text_tag>" if is_new else ""
    lines = [
        f"**{i}. [{name}]({url})** <text_tag color='red'>+{added} stars</text_tag>{tag}",
        f"<font color='grey'>{stars} stars · {desc}</font>",
    ]
    if why:
        lines.append(f"<font color='grey'>{why}</font>")
    return "\n".join(lines)


def section(title, sub, items, border, bg, accent):
    md = "\n\n".join(md_item(i + 1, it) for i, it in enumerate(items))
    return {
        "tag": "interactive_container",
        "width": "fill",
        "has_border": True,
        "border_color": border,
        "background_style": bg,
        "padding": "12px 12px 12px 12px",
        "vertical_spacing": "4px",
        "margin": "0px 0px 12px 0px",
        "behaviors": [{"type": "open_url", "default_url": "https://github.com/trending"}],
        "elements": [
            {"tag": "markdown", "content": f"**<font color='{accent}'>{title}</font>**  <font color='grey'>{sub}</font>"},
            {"tag": "markdown", "content": md},
        ],
    }


def metric(value, label, color, bg):
    return {
        "tag": "column",
        "width": "weighted",
        "weight": 1,
        "background_style": bg,
        "padding": "12px",
        "vertical_spacing": "2px",
        "elements": [
            {"tag": "markdown", "content": f"## <font color='{color}'>{value}</font>", "text_align": "center"},
            {"tag": "markdown", "content": f"<font color='grey'>{label}</font>", "text_align": "center", "text_size": "notation"},
        ],
    }


def build_card(data):
    today = data.get("today", [])
    weekly = data.get("weekly", [])
    new_count = data.get("new_count", sum(1 for x in today + weekly if x.get("is_new")))
    date = data.get("date", "")
    meta = data.get("meta", "数据来自 github.com/trending · 仅 AI/ML 相关")

    metrics = {
        "tag": "column_set",
        "flex_mode": "none",
        "horizontal_spacing": "12px",
        "margin": "0px 0px 12px 0px",
        "columns": [
            metric(len(today), "今日热门 AI 项目", "blue", "blue-50"),
            metric(len(weekly), "本周热门 AI 项目", "violet", "violet-50"),
            metric(new_count, "今日新上榜", "green", "green-50"),
        ],
    }

    footer = {
        "tag": "markdown",
        "content": f"<font color='grey'>{meta}\n{date} · 每日 09:00 自动生成</font>",
        "text_size": "notation",
        "margin": "0px",
    }

    return {
        "schema": "2.0",
        "config": {
            "update_multi": True,
            "width_mode": "default",
            "style": {
                "text_size": {
                    "title": {"default": "heading-2", "pc": "heading-2", "mobile": "heading-3"},
                    "body": {"default": "normal", "pc": "normal", "mobile": "normal"},
                    "caption": {"default": "notation", "pc": "notation", "mobile": "notation"},
                }
            },
        },
        "header": {
            "title": {"tag": "plain_text", "content": "GitHub AI 趋势日报"},
            "subtitle": {"tag": "plain_text", "content": f"{date} · 今日 & 本周 AI 项目精选"},
            "template": "blue",
            "icon": {"tag": "standard_icon", "token": "ai-common_colorful"},
            "text_tag_list": [
                {"tag": "text_tag", "text": {"tag": "plain_text", "content": "AI 日报"}, "color": "blue"},
                {"tag": "text_tag", "text": {"tag": "plain_text", "content": "每日 09:00"}, "color": "neutral"},
            ],
        },
        "body": {
            "direction": "vertical",
            "padding": "12px 12px 20px 12px",
            "elements": [
                metrics,
                section("今日热门 AI 项目", f"Top {len(today)}", today, "blue-100", "blue-50", "blue"),
                section("本周热门 AI 项目", f"Top {len(weekly)}", weekly, "violet-100", "violet-50", "violet"),
                footer,
            ],
        },
    }


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="把 GitHub 趋势 card.json 渲染成飞书互动卡片或 Markdown，并发送给调用方指定的收件人"
    )
    parser.add_argument("card_json", help="card.json 路径")
    parser.add_argument(
        "--user-id",
        default=os.environ.get("FEISHU_USER_OPEN_ID", ""),
        help="飞书收件人 open_id（默认读 FEISHU_USER_OPEN_ID，走 lark-cli 卡片发送）",
    )
    parser.add_argument(
        "--lark-bin",
        default=os.environ.get("LARK_CLI_BIN", "lark-cli"),
        help="lark-cli 可执行文件路径（默认读 LARK_CLI_BIN，否则用 PATH 里的 lark-cli）",
    )
    parser.add_argument(
        "--orca-bot",
        default=os.environ.get("ORCA_BOT_NAME", ""),
        help="通过 Orca bot 私聊发送 Markdown（默认读 ORCA_BOT_NAME）；设置后优先于 lark-cli 卡片",
    )
    parser.add_argument(
        "--orca-bin",
        default=os.environ.get("ORCA_CLI_BIN", "orca"),
        help="orca 可执行文件路径（默认读 ORCA_CLI_BIN，否则用 PATH 里的 orca）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印将要发送的内容（卡片 JSON 或 Markdown），不发送",
    )
    return parser.parse_args(argv)


def send_via_orca_bot(markdown, bot_name, orca_bin):
    env = dict(os.environ)
    handle, temp_path = tempfile.mkstemp(prefix="digest-", suffix=".md", text=True)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(markdown)
        cmd = [
            orca_bin,
            "bot", "post",
            "--bot", bot_name,
            "--to", "owner",
            "--text-file", temp_path,
            "--json",
        ]
        res = subprocess.run(
            cmd, env=env, capture_output=True, text=True, encoding="utf-8"
        )
    finally:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
    print(res.stdout)
    if res.stderr:
        print(res.stderr, file=sys.stderr)
    return res.returncode


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args(argv)
    data = json.loads(Path(args.card_json).read_text(encoding="utf-8"))
    if args.orca_bot:
        markdown = render_markdown(data)
        if args.dry_run:
            print(markdown)
            return 0
        return send_via_orca_bot(markdown, args.orca_bot.strip(), args.orca_bin)

    card = build_card(data)
    content = json.dumps(card, ensure_ascii=False)
    if args.dry_run:
        print(content)
        return 0

    user_id = (args.user_id or "").strip()
    if not user_id:
        print(
            "缺少收件人：请传 --user-id / 设置 FEISHU_USER_OPEN_ID，或传 --orca-bot <name>",
            file=sys.stderr,
        )
        return 2

    env = dict(os.environ)
    env["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
    env["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"
    cmd = [
        args.lark_bin,
        "im", "+messages-send",
        "--user-id", user_id,
        "--msg-type", "interactive",
        "--content", content,
        "--as", "bot",
    ]
    res = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8")
    print(res.stdout)
    if res.stderr:
        print(res.stderr, file=sys.stderr)
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
