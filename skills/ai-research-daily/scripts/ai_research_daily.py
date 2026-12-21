#!/usr/bin/env python3
"""
Anthropic & OpenAI 研究更新日报。

抓取两家公司自己运营的研究发布渠道（官网研究页 / 官方 RSS / 自建研究站点），
按日期窗口过滤、去重、对比 seen.json 标注首次出现，输出 Markdown 或 JSON。

脚本只负责取数、去重和渲染，不包含任何发送逻辑，也不读取任何密钥；
发到哪个渠道、发给谁，由调用方（Orca / Claude Code / 其他 agent）决定。

渠道:
    Anthropic Research          https://www.anthropic.com/research
    Transformer Circuits        https://transformer-circuits.pub/feed.xml
    Anthropic Alignment Blog    https://alignment.anthropic.com/
    Anthropic Alignment Reports https://alignment.anthropic.com/reports/
    OpenAI News (Research/安全) https://openai.com/news/rss.xml
    OpenAI Deployment Safety    https://deploymentsafety.openai.com/rss.xml

用法:
    python3 scripts/ai_research_daily.py
    python3 scripts/ai_research_daily.py --format json --lookback-days 7
    python3 scripts/ai_research_daily.py --seen "$TEMP/orca-ai-research-daily/seen.json"
"""
import argparse
import email.utils
import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from urllib.parse import urljoin

import requests

ANTHROPIC_RESEARCH_URL = "https://www.anthropic.com/research"
TRANSFORMER_CIRCUITS_FEED = "https://transformer-circuits.pub/feed.xml"
ALIGNMENT_BLOG_URL = "https://alignment.anthropic.com/"
ALIGNMENT_REPORTS_URL = "https://alignment.anthropic.com/reports/"
OPENAI_NEWS_FEED = "https://openai.com/news/rss.xml"
OPENAI_DEPLOYMENT_SAFETY_FEED = "https://deploymentsafety.openai.com/rss.xml"

OPENAI_RESEARCH_CATEGORIES = {
    "Research",
    "Publication",
    "Science",
}
OPENAI_SAFETY_CATEGORIES = {
    "Safety",
    "Safety and Alignment",
    "Safety & Alignment",
}
OPENAI_CATEGORIES = OPENAI_RESEARCH_CATEGORIES | OPENAI_SAFETY_CATEGORIES

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

ISO_DATE_RE = re.compile(r"(20\d\d-\d\d-\d\d)")
LONG_DATE_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+(\d{1,2}),?\s+(20\d\d)"
)
MONTHS = {
    "January": 1,
    "February": 2,
    "March": 3,
    "April": 4,
    "May": 5,
    "June": 6,
    "July": 7,
    "August": 8,
    "September": 9,
    "October": 10,
    "November": 11,
    "December": 12,
}


def fetch(url, timeout=25):
    resp = requests.get(url, timeout=timeout, headers=HEADERS)
    resp.raise_for_status()
    return resp.text


def clean_text(value, limit=320):
    if not value:
        return ""
    text = html.unescape(re.sub(r"<[^>]+>", " ", value))
    text = re.sub(r"\s+", " ", text).strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def parse_iso_date(value):
    if not value:
        return None
    match = ISO_DATE_RE.search(str(value))
    if match:
        return match.group(1)
    return None


def parse_long_date(value):
    if not value:
        return None
    match = LONG_DATE_RE.search(value)
    if not match:
        return None
    month = MONTHS[match.group(1)]
    return date(int(match.group(3)), month, int(match.group(2))).isoformat()


def parse_rfc822_date(value):
    if not value:
        return None
    try:
        return email.utils.parsedate_to_datetime(value).date().isoformat()
    except Exception:
        return parse_iso_date(value)


def normalize_url(url):
    return (url or "").strip().split("#")[0].rstrip("/")


def title_key(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def make_item(source, channel, title, url, published, summary="", category=""):
    return {
        "source": source,
        "channel": channel,
        "title": clean_text(title, 0),
        "url": url.strip(),
        "published": published or "",
        "summary": clean_text(summary),
        "category": clean_text(category, 60),
    }


def fetch_anthropic_research(timeout):
    page = fetch(ANTHROPIC_RESEARCH_URL, timeout)
    # Next.js RSC 负载里的 JSON 被转义过，先还原引号再按平衡括号切出对象。
    unescaped = page.replace('\\"', '"')
    pattern = re.compile(
        r'\{"_id":"[^"]+","_type":"article","articleType":"research"'
    )
    items = []
    seen_urls = set()
    for match in pattern.finditer(unescaped):
        start = match.start()
        depth = 0
        end = None
        for offset, ch in enumerate(unescaped[start : start + 40000]):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = start + offset + 1
                    break
        if end is None:
            continue
        try:
            obj = json.loads(unescaped[start:end])
        except Exception:
            continue

        slug = obj.get("slug")
        slug_current = slug.get("current") if isinstance(slug, dict) else None
        linked = (obj.get("linkedUrl") or "").strip()
        if slug_current:
            url = "https://www.anthropic.com/research/" + slug_current
        elif linked.startswith("http"):
            url = linked
        elif linked.startswith("/"):
            url = "https://www.anthropic.com" + linked
        elif linked:
            url = "https://www.anthropic.com/" + linked
        else:
            continue

        key = normalize_url(url)
        if key in seen_urls:
            continue
        seen_urls.add(key)

        summary = obj.get("summary") or obj.get("seoDescription") or ""
        items.append(
            make_item(
                "Anthropic",
                "Anthropic Research",
                obj.get("title") or "",
                url,
                parse_iso_date(obj.get("publishedOn")),
                summary,
                (obj.get("topicTag") or {}).get("name", "")
                if isinstance(obj.get("topicTag"), dict)
                else "",
            )
        )
    return items


def fetch_transformer_circuits(timeout):
    raw = fetch(TRANSFORMER_CIRCUITS_FEED, timeout)
    root = ET.fromstring(raw)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    items = []
    for entry in root.findall("a:entry", ns):
        title = entry.findtext("a:title", default="", namespaces=ns)
        link = entry.find("a:link", ns)
        url = link.attrib.get("href", "") if link is not None else ""
        if not title or not url:
            continue
        updated = entry.findtext("a:updated", default="", namespaces=ns)
        category_el = entry.find("a:category", ns)
        category = category_el.attrib.get("term", "") if category_el is not None else ""
        summary = entry.findtext("a:summary", default="", namespaces=ns)
        items.append(
            make_item(
                "Anthropic",
                "Transformer Circuits",
                title,
                url,
                parse_iso_date(updated),
                summary,
                category,
            )
        )
    return items


def fetch_alignment_page(page_url, channel, timeout, today, lookback_days):
    page = fetch(page_url, timeout)
    # 以 <div class="date">Month YYYY</div> 分节，解析每条 <a class="note">。
    sections = re.split(r'<div\s+class="date"[^>]*>\s*([^<]+?)\s*</div>', page)
    items = []
    fetch_cutoff = today - timedelta(days=max(lookback_days + 40, 60))
    page_fetches = 0
    # sections[0] 是头部；之后成对出现 (heading, body)
    for index in range(1, len(sections) - 1, 2):
        heading = sections[index].strip()
        body = sections[index + 1]
        month_match = re.match(r"([A-Za-z]+)\s+(\d{4})", heading)
        if not month_match or month_match.group(1) not in MONTHS:
            continue
        month = MONTHS[month_match.group(1)]
        year = int(month_match.group(2))

        for anchor in re.finditer(
            r'<a\s+href="([^"]+)"\s+class="note"[^>]*>(.*?)</a>', body, re.S
        ):
            href, inner = anchor.group(1), anchor.group(2)
            title_match = re.search(r"<h3[^>]*>(.*?)</h3>", inner, re.S)
            desc_match = re.search(
                r'<div\s+class="description"[^>]*>(.*?)</div>', inner, re.S
            )
            meta_match = re.search(
                r'<div\s+class="meta"[^>]*>(.*?)</div>', inner, re.S
            )
            if not title_match:
                continue
            title = clean_text(title_match.group(1), 0)
            summary = clean_text(desc_match.group(1) if desc_match else "")
            url = urljoin(page_url, href)
            published = parse_long_date(meta_match.group(1)) if meta_match else None
            published = published or parse_long_date(inner)

            if not published:
                month_start = date(year, month, 1)
                # 只对近期文章额外抓详情页拿准确日期，避免每轮抓全部历史。
                if month_start >= fetch_cutoff and page_fetches < 24:
                    page_fetches += 1
                    try:
                        detail = fetch(url, timeout)
                        published = parse_long_date(detail)
                    except Exception:
                        published = None
                if not published:
                    # 页面没有精确日期时退回到月份粒度（YYYY-MM）。
                    published = f"{year:04d}-{month:02d}"

            items.append(
                make_item("Anthropic", channel, title, url, published, summary)
            )
    return items


def fetch_openai_news(timeout):
    raw = fetch(OPENAI_NEWS_FEED, timeout)
    root = ET.fromstring(raw)
    items = []
    for item in root.findall("./channel/item"):
        category = clean_text(item.findtext("category") or "", 60)
        if category not in OPENAI_CATEGORIES:
            continue
        title = clean_text(item.findtext("title") or "", 0)
        url = (item.findtext("link") or "").strip()
        if not title or not url:
            continue
        published = parse_rfc822_date(item.findtext("pubDate"))
        summary = item.findtext("description") or ""
        channel = (
            "OpenAI Safety & Alignment"
            if category in OPENAI_SAFETY_CATEGORIES
            else "OpenAI Research"
        )
        items.append(
            make_item("OpenAI", channel, title, url, published, summary, category)
        )
    return items


def fetch_openai_deployment_safety(timeout):
    raw = fetch(OPENAI_DEPLOYMENT_SAFETY_FEED, timeout)
    root = ET.fromstring(raw)
    items = []
    for item in root.findall("./channel/item"):
        title = clean_text(item.findtext("title") or "", 0)
        url = (item.findtext("link") or "").strip()
        if not title or not url:
            continue
        items.append(
            make_item(
                "OpenAI",
                "OpenAI Deployment Safety Hub",
                title,
                url,
                parse_rfc822_date(item.findtext("pubDate")),
                "",
                "System Card",
            )
        )
    return items


def dedupe_items(items):
    """按 URL 和标题去重；保留先出现的（来源顺序即优先级）。"""
    seen_urls = set()
    seen_titles = set()
    result = []
    for item in items:
        url_key = normalize_url(item["url"]).lower()
        t_key = title_key(item["title"])
        if url_key in seen_urls or (t_key and t_key in seen_titles):
            continue
        seen_urls.add(url_key)
        if t_key:
            seen_titles.add(t_key)
        result.append(item)
    return result


def load_seen(path):
    if not path:
        return set()
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return set()
    except Exception as exc:
        print(f"读取 seen 文件失败，按空记录处理: {exc}", file=sys.stderr)
        return set()
    if isinstance(data, dict):
        urls = data.get("urls", [])
    elif isinstance(data, list):
        urls = data
    else:
        urls = []
    return {normalize_url(u).lower() for u in urls if isinstance(u, str)}


def save_seen(path, seen_urls):
    if not path:
        return
    payload = {
        "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "urls": sorted(seen_urls),
    }
    with open(path, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
    print(f"已更新 {path}（{len(seen_urls)} 条）", file=sys.stderr)


def collect(timeout, today, lookback_days, seen_urls):
    sources = [
        ("Anthropic Research", ANTHROPIC_RESEARCH_URL, fetch_anthropic_research),
        (
            "Transformer Circuits",
            TRANSFORMER_CIRCUITS_FEED,
            fetch_transformer_circuits,
        ),
        (
            "Anthropic Alignment Blog",
            ALIGNMENT_BLOG_URL,
            lambda t: fetch_alignment_page(
                ALIGNMENT_BLOG_URL, "Anthropic Alignment Blog", t, today, lookback_days
            ),
        ),
        (
            "Anthropic Alignment Reports",
            ALIGNMENT_REPORTS_URL,
            lambda t: fetch_alignment_page(
                ALIGNMENT_REPORTS_URL,
                "Anthropic Alignment Reports",
                t,
                today,
                lookback_days,
            ),
        ),
        ("OpenAI Research & Safety", OPENAI_NEWS_FEED, fetch_openai_news),
        (
            "OpenAI Deployment Safety Hub",
            OPENAI_DEPLOYMENT_SAFETY_FEED,
            fetch_openai_deployment_safety,
        ),
    ]

    all_items = []
    statuses = []
    for name, url, func in sources:
        print(f"抓取 {name} ...", file=sys.stderr)
        try:
            items = func(timeout)
            statuses.append(
                {"name": name, "url": url, "ok": True, "items": len(items), "error": None}
            )
            print(f"  {len(items)} 条", file=sys.stderr)
            all_items.extend(items)
        except Exception as exc:
            statuses.append(
                {
                    "name": name,
                    "url": url,
                    "ok": False,
                    "items": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            print(f"  失败: {exc}", file=sys.stderr)

    cutoff = today - timedelta(days=lookback_days)
    cutoff_iso = cutoff.isoformat()
    cutoff_month = cutoff.strftime("%Y-%m")
    window_items = []
    for item in dedupe_items(all_items):
        published = item.get("published") or ""
        if len(published) == 7:
            # 月份粒度（YYYY-MM）：只要月份落在窗口内就算候选，靠 seen 去重。
            if published < cutoff_month:
                continue
        elif published and published < cutoff_iso:
            continue
        key = normalize_url(item["url"]).lower()
        item["is_new"] = key not in seen_urls
        window_items.append(item)

    window_items.sort(
        key=lambda x: (x.get("published") or "", x.get("source") or "", x["title"]),
        reverse=True,
    )
    return window_items, statuses


def render_markdown(items, statuses, today, lookback_days, now):
    lines = [
        f"🧪 **Anthropic & OpenAI 研究更新日报**（{now}）",
        "",
        f"统计窗口：最近 {lookback_days} 天 · 共 {len(items)} 条 · 首次出现 {sum(1 for i in items if i['is_new'])} 条",
        "",
    ]
    for source, label in (("Anthropic", "Anthropic"), ("OpenAI", "OpenAI")):
        group = [i for i in items if i["source"] == source]
        lines.append(f"## {label}（{len(group)}）")
        lines.append("")
        if not group:
            lines.append("_窗口内无更新_")
            lines.append("")
            continue
        for item in group:
            new_tag = " 🆕" if item.get("is_new") else ""
            lines.append(
                f"- **{item['published'] or '日期未知'}** · {item['channel']} · "
                f"[{item['title']}]({item['url']}){new_tag}"
            )
            if item.get("summary"):
                lines.append(f"  {item['summary']}")
        lines.append("")

    failed = [s for s in statuses if not s["ok"]]
    if failed:
        lines.append("**抓取异常：**")
        lines.append("")
        for status in failed:
            lines.append(f"- {status['name']}: {status['error']}")
        lines.append("")

    lines.extend(
        [
            "---",
            "数据来源：anthropic.com/research · transformer-circuits.pub · alignment.anthropic.com · openai.com/news · deploymentsafety.openai.com",
        ]
    )
    return "\n".join(lines).rstrip()


def render_json(items, statuses, today, lookback_days):
    anthropic_count = sum(1 for i in items if i["source"] == "Anthropic")
    openai_count = sum(1 for i in items if i["source"] == "OpenAI")
    return json.dumps(
        {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "date": today.isoformat(),
            "lookback_days": lookback_days,
            "counts": {
                "total": len(items),
                "new": sum(1 for i in items if i.get("is_new")),
                "anthropic": anthropic_count,
                "openai": openai_count,
            },
            "items": items,
            "sources": statuses,
        },
        ensure_ascii=False,
        indent=2,
    )


def write_output(text, output):
    text = text.rstrip() + "\n"
    if output:
        with open(output, "w", encoding="utf-8") as file:
            file.write(text)
        print(f"已写入 {output}", file=sys.stderr)
    else:
        sys.stdout.write(text)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="抓取 Anthropic 与 OpenAI 官方研究更新并输出去重后的日报（不发送）"
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="输出格式（默认 markdown）",
    )
    parser.add_argument("--output", help="输出文件路径；不指定则写到 stdout")
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=7,
        help="回看天数（默认 7）",
    )
    parser.add_argument(
        "--seen",
        help="去重记录 seen.json 路径；不存在则视为首次运行",
    )
    parser.add_argument(
        "--no-update-seen",
        action="store_true",
        help="不把本次条目写回 --seen 文件（只看不改）",
    )
    parser.add_argument("--timeout", type=int, default=25, help="单次请求超时秒数")
    return parser.parse_args(argv)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args(argv)
    today = datetime.now().astimezone().date()
    seen_urls = load_seen(args.seen)

    items, statuses = collect(args.timeout, today, args.lookback_days, seen_urls)

    if not any(status["ok"] for status in statuses):
        print("所有来源都抓取失败", file=sys.stderr)
        return 1

    if args.seen and not args.no_update_seen:
        updated = set(seen_urls)
        updated.update(normalize_url(item["url"]).lower() for item in items)
        save_seen(args.seen, updated)

    if args.format == "json":
        text = render_json(items, statuses, today, args.lookback_days)
    else:
        now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
        text = render_markdown(items, statuses, today, args.lookback_days, now)

    write_output(text, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
