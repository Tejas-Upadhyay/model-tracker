#!/usr/bin/env python3
"""
Model Release Tracker
Fetches RSS/Atom feeds from major AI labs and updates an Obsidian note.
"""

import json
import os
import re
import ssl
import time
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import certifi

VAULT_DIR = Path("/Users/hz256598/Second Brain")
STATE_FILE = VAULT_DIR / ".model_tracker_state.json"
OUTPUT_FILE = VAULT_DIR / "04-Technical/Model Release Tracker.md"

FEEDS = [
    {
        "name": "Hugging Face",
        "url": "https://huggingface.co/blog/feed.xml",
        "type": "rss",
    },
    {
        "name": "OpenAI",
        "url": "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_openai_research.xml",
        "type": "rss",
    },
    {
        "name": "Google AI",
        "url": "https://blog.google/technology/ai/rss/",
        "type": "rss",
    },
    {
        "name": "Meta AI",
        "url": "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_meta_ai.xml",
        "type": "rss",
    },
    {
        "name": "Mistral AI",
        "url": "https://raw.githubusercontent.com/alan-turing-institute/ai-rss-feeds/refs/heads/main/feeds/mistral-news.xml",
        "type": "rss",
    },
    {
        "name": "Anthropic",
        "url": "https://raw.githubusercontent.com/taobojlen/anthropic-rss-feed/main/anthropic_news_rss.xml",
        "type": "rss",
    },
    {
        "name": "Anthropic Research",
        "url": "https://raw.githubusercontent.com/alan-turing-institute/ai-rss-feeds/refs/heads/main/feeds/anthropic-research.xml",
        "type": "rss",
    },
    {
        "name": "DeepMind",
        "url": "https://deepmind.google/blog/rss.xml",
        "type": "rss",
    },
]

MODEL_KEYWORDS = [
    "model", "llm", "release", "launch", "announce", "gpt", "claude",
    "gemini", "llama", "mistral", "falcon", "phi", "qwen", "deepseek",
    "yi-", "command", "granite", "olmo", "dbrx", "mixtral",
]


def load_state():
    if STATE_FILE.exists():
        with open(STATE_FILE) as f:
            return json.load(f)
    return {"seen": {}, "last_run": None}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def fetch_feed(url, timeout=15):
    ctx = ssl.create_default_context(cafile=certifi.where())
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 ModelTracker/1.0"
            )
        },
    )
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read()


def parse_feed(content, feed_type):
    root = ET.fromstring(content)
    entries = []

    if feed_type == "atom":
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall("atom:entry", ns):
            title = entry.findtext("atom:title", "", ns)
            link_el = entry.find("atom:link", ns)
            link = link_el.get("href", "") if link_el is not None else ""
            updated = entry.findtext("atom:updated", "", ns)
            summary = entry.findtext("atom:summary", "", ns)
            published = entry.findtext("atom:published", "", ns)
            entries.append({
                "title": title,
                "link": link,
                "updated": updated,
                "published": published or updated,
                "summary": summary,
            })
    else:
        for item in root.findall(".//item"):
            title = item.findtext("title", "")
            link = item.findtext("link", "")
            pub_date = item.findtext("pubDate", "")
            desc = item.findtext("description", "")
            entries.append({
                "title": title,
                "link": link,
                "updated": pub_date,
                "published": pub_date,
                "summary": desc,
            })

    return entries


def is_model_related(entry):
    text = (entry["title"] + " " + entry["summary"]).lower()
    return any(kw in text for kw in MODEL_KEYWORDS)


def guess_model_name(entry):
    text = entry["title"]
    patterns = [
        r"\b(GPT-\d+(?:\.\d+)?(?:-[a-zA-Z0-9]+)?)\b",
        r"\b(Claude\s*\d+(?:\s*\.\d+)?(?:\s*[a-zA-Z]+)?)\b",
        r"\b(Gemini\s*\d+(?:\s*\.\d+)?(?:\s*[a-zA-Z]+)?)\b",
        r"\b(Llama\s*\d+(?:\s*\.\d+)?)\b",
        r"\b(Mistral\s*\d+(?:\s*[a-zA-Z]+)?)\b",
        r"\b(Falcon\s*\d+(?:\.\d+)?)\b",
        r"\b(Phi-\d+(?:\.\d+)?)\b",
        r"\b(Qwen\s*\d+(?:\.\d+)?(?:-[a-zA-Z0-9]+)?)\b",
        r"\b(DeepSeek[-\s]*[a-zA-Z0-9]+)\b",
        r"\b(Yi[-\s]*[a-zA-Z0-9]+)\b",
        r"\b(Command\s*[a-zA-Z0-9+]+)\b",
        r"\b(Granite\s*\d+(?:\.\d+)?)\b",
        r"\b(OLMo\s*\d+(?:\.\d+)?)\b",
        r"\b(DBRX)\b",
        r"\b(Mixtral\s*\d+(?:x\d+)?(?:[a-zA-Z]+)?)\b",
        r"releases?\s+['\"]?([A-Za-z0-9-]+(?:\s+[A-Za-z0-9-]+)?\s*\d*(?:\.\d+)?)['\"]?",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None


def format_date(date_str):
    if not date_str:
        return "Unknown"
    try:
        parsed = None
        for fmt in [
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%S.%fZ",
            "%a, %d %b %Y %H:%M:%S %z",
            "%a, %d %b %Y %H:%M:%S %Z",
            "%Y-%m-%d",
        ]:
            try:
                parsed = datetime.strptime(date_str.replace("GMT", "+0000"), fmt)
                break
            except ValueError:
                try:
                    parsed = datetime.strptime(date_str, fmt)
                    break
                except ValueError:
                    continue
        if parsed:
            return parsed.strftime("%Y-%m-%d")
    except Exception:
        pass
    return date_str[:10] if len(date_str) >= 10 else date_str


def generate_markdown(new_entries, all_seen):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        "---",
        "type: technical",
        "status: active",
        f"created: {datetime.now().strftime('%Y-%m-%d')}",
        "tags:",
        "  - ai/model-tracker",
        "  - ai/releases",
        "---",
        "",
        "# AI Model Release Tracker",
        "",
        f"Last updated: **{now}**",
        "",
        "Monitors RSS feeds from major AI labs for new model announcements.",
        "",
        "## Sources",
    ]

    for feed in FEEDS:
        lines.append(f"- [{feed['name']}]({feed['url']})")
    lines.append("")

    if new_entries:
        lines.append("## New Releases")
        lines.append("")
        for entry in new_entries:
            model = guess_model_name(entry)
            date = format_date(entry["published"])
            model_tag = f" **({model})**" if model else ""
            lines.append(f"- [{entry['title']}]({entry['link']}) - {date}{model_tag}")
        lines.append("")
        lines.append("---")
        lines.append("")

    if all_seen:
        lines.append("## All Tracked Releases")
        lines.append("")
        sorted_entries = sorted(all_seen, key=lambda e: e["published"], reverse=True)
        for entry in sorted_entries[:50]:
            model = guess_model_name(entry)
            date = format_date(entry["published"])
            model_tag = f" **({model})**" if model else ""
            lines.append(f"- [{entry['title']}]({entry['link']}) - {date}{model_tag}")
        lines.append("")

    lines.append("---")
    lines.append(f"_{len(all_seen)} releases tracked total._")

    return "\n".join(lines)


def main():
    state = load_state()
    seen_ids = state.get("seen", {})
    all_entries = []
    new_entries = []

    for feed in FEEDS:
        print(f"Fetching {feed['name']}...")
        try:
            content = fetch_feed(feed["url"])
            entries = parse_feed(content, feed["type"])
            print(f"  -> {len(entries)} entries")
        except Exception as e:
            print(f"  -> Error: {e}")
            continue

        for entry in entries:
            entry_id = entry["link"] or entry["title"]
            if not entry_id:
                continue

            if is_model_related(entry):
                all_entries.append(entry)
                if entry_id not in seen_ids:
                    seen_ids[entry_id] = {
                        "first_seen": datetime.now(timezone.utc).isoformat(),
                        "title": entry["title"],
                    }
                    new_entries.append(entry)

    state["seen"] = seen_ids
    state["last_run"] = datetime.now(timezone.utc).isoformat()
    save_state(state)

    markdown = generate_markdown(new_entries, all_entries)
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w") as f:
        f.write(markdown)

    print(f"\nDone! {len(new_entries)} new, {len(all_entries)} total tracked.")
    print(f"Updated: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
