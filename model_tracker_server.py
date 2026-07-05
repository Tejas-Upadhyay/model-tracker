#!/usr/bin/env python3
"""
Model Release Tracker — Server Edition
Fetches RSS feeds from AI labs and pushes a notification via ntfy.sh
when new models are released.

Usage:
  python3 model_tracker_server.py
  python3 model_tracker_server.py --dry-run

Config (env vars):
  TRACKER_NTFY_TOPIC   - ntfy.sh topic (required)
  TRACKER_STATE_DIR    - state dir (default: ~/.model_tracker)
"""

import json
import os
import re
import ssl
import sys
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

# ── Config ──────────────────────────────────────────────────────────
NTFY_TOPIC = os.environ.get("TRACKER_NTFY_TOPIC", "")
STATE_DIR = Path(os.environ.get("TRACKER_STATE_DIR", Path.home() / ".model_tracker"))
DRY_RUN = "--dry-run" in sys.argv

FEEDS = [
    ("Hugging Face",       "https://huggingface.co/blog/feed.xml"),
    ("OpenAI",             "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_openai_research.xml"),
    ("Google AI",          "https://blog.google/technology/ai/rss/"),
    ("Meta AI",            "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_meta_ai.xml"),
    ("Mistral AI",         "https://raw.githubusercontent.com/alan-turing-institute/ai-rss-feeds/refs/heads/main/feeds/mistral-news.xml"),
    ("Anthropic",          "https://raw.githubusercontent.com/taobojlen/anthropic-rss-feed/main/anthropic_news_rss.xml"),
    ("Anthropic Research", "https://raw.githubusercontent.com/alan-turing-institute/ai-rss-feeds/refs/heads/main/feeds/anthropic-research.xml"),
    ("DeepMind",           "https://deepmind.google/blog/rss.xml"),
]

MODEL_KW = [
    "model", "llm", "release", "launch", "announce", "gpt", "claude",
    "gemini", "llama", "mistral", "falcon", "phi", "qwen", "deepseek",
    "yi-", "command", "granite", "olmo", "dbrx", "mixtral",
]


def fetch(url, timeout=15):
    for attempt in range(3):
        try:
            ctx = ssl.create_default_context()
            if attempt == 0:
                try:
                    import certifi
                    ctx = ssl.create_default_context(cafile=certifi.where())
                except ImportError:
                    continue
            elif attempt == 1:
                ctx = ssl.create_default_context()
            else:
                ctx = ssl._create_unverified_context()

            req = urllib.request.Request(
                url,
                headers={"User-Agent": "ModelTracker/2.0"},
            )
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                return r.read()
        except (ssl.SSLError, urllib.error.URLError):
            continue
    return None


def parse(content):
    root = ET.fromstring(content)
    entries = []

    if root.tag == "{http://www.w3.org/2005/Atom}feed":
        ns = {"a": "http://www.w3.org/2005/Atom"}
        for e in root.findall("a:entry", ns):
            title = e.findtext("a:title", "", ns)
            link_el = e.find("a:link", ns)
            link = link_el.get("href", "") if link_el is not None else ""
            pub = e.findtext("a:published", "", ns) or e.findtext("a:updated", "", ns)
            entries.append({"title": title, "link": link, "pub": pub, "desc": e.findtext("a:summary", "", ns)})
    else:
        for item in root.findall(".//item"):
            entries.append({
                "title": item.findtext("title", ""),
                "link": item.findtext("link", ""),
                "pub": item.findtext("pubDate", "") or item.findtext("dc:date", ""),
                "desc": item.findtext("description", ""),
            })

    return entries


def is_model(entry):
    text = (entry["title"] + " " + entry["desc"]).lower()
    return any(kw in text for kw in MODEL_KW)


def load_state():
    f = STATE_DIR / "state.json"
    if f.exists():
        return json.loads(f.read_text())
    return {"seen": []}


def save_state(state):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    (STATE_DIR / "state.json").write_text(json.dumps(state, indent=2))


def push_ntfy(title, body, tags=None):
    """Push a notification via ntfy.sh."""
    if not NTFY_TOPIC:
        print("ERROR: TRACKER_NTFY_TOPIC not set")
        return False

    data = body.encode("utf-8")
    headers = {
        "Title": title,
        "Tags": tags or "robot",
        "Markdown": "yes",
        "Content-Type": "text/plain",
    }
    req = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=data,
        headers=headers,
    )
    try:
        ctx = ssl.create_default_context()
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            pass
        with urllib.request.urlopen(req, context=ctx, timeout=10) as resp:
            print(f"ntfy.sh: {resp.status}")
            return True
    except Exception as e:
        print(f"ntfy.sh failed: {e}")
        return False


def main():
    if not NTFY_TOPIC:
        print("ERROR: Set TRACKER_NTFY_TOPIC env var to your ntfy.sh topic")
        sys.exit(1)

    state = load_state()
    seen = set(state.get("seen", []))
    new = []

    for name, url in FEEDS:
        print(f"  {name}...", end=" ", flush=True)
        raw = fetch(url)
        if raw is None:
            print("FAIL")
            continue
        entries = parse(raw)
        print(f"{len(entries)} entries")

        for e in entries:
            eid = e["link"] or e["title"]
            if not eid or not is_model(e):
                continue
            if eid not in seen:
                seen.add(eid)
                new.append((name, e))

    state["seen"] = list(seen)
    state["last_run"] = datetime.now(timezone.utc).isoformat()
    save_state(state)

    if not new:
        print(f"\nNo new model releases. ({len(seen)} total tracked)")
        return

    # Build notification
    body_lines = []
    for source, e in new[:5]:
        date = e["pub"][:10] if len(e["pub"]) >= 10 else e["pub"]
        body_lines.append(f"**[{source}]** [{e['title']}]({e['link']}) ({date})")

    if len(new) > 5:
        body_lines.append(f"\n… and {len(new) - 5} more")

    body = "\n\n".join(body_lines)

    title = f"{len(new)} new model release(s)"
    tags = "robot,newspaper"

    if DRY_RUN:
        print("\n─" * 50)
        print(f"ntfy.sh/{NTFY_TOPIC}")
        print(f"Title: {title}")
        print("─" * 50)
        print(body)
        print("─" * 50)
    else:
        push_ntfy(title, body, tags)
        print(f"\nNotification pushed ({len(new)} new, {len(seen)} total)")


if __name__ == "__main__":
    main()
