#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["jinja2>=3.1.6", "markdown-it-py>=4.4.0", "tzdata>=2026.6"]
# ///

import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime
from email.utils import format_datetime
from html import escape, unescape
from itertools import groupby
from pathlib import Path
from zoneinfo import ZoneInfo
import calendar
import shutil

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parent
GENERATOR = ROOT / "generator.json"
CONFIG = ROOT / "config.json"
TEMPLATES = ROOT / "templates"
STATIC = ROOT / "static" 
POSTS = ROOT / "posts"
OUTPUT = ROOT / "public"
CACHE = ROOT / ".cache" / "posts.json"  #

LOCAL_URL = "http://localhost:8000"

settings = json.loads(GENERATOR.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Post:
    timestamp: int
    html: str

    @property
    def date(self) -> datetime:
        return datetime.fromtimestamp(self.timestamp, ZoneInfo(settings["timezone"]))

    @property
    def month(self) -> str:
        return f"{self.date:%Y/%m}"

    @property
    def url(self) -> str:
        return f"{self.date:%Y/%m/%d}/{self.timestamp}.html"

    @property
    def summary(self) -> str:
        """Plain-text start of the post, used as its feed title."""
        text = " ".join(unescape(re.sub(r"<[^>]+>", "", self.html)).split())
        if len(text) > 80:
            text = text[:80].rsplit(" ", 1)[0] + " …"
        return text or f"{self.date:%d.%m.%Y %H:%M}"



QUOTE_TAG = re.compile(r"\[(name|time|color)=([^\[\]\n]+)\]")


def quote_tag_rule(state, silent: bool) -> bool:
    """Render the HackMD tags [name=Mi] and [time=...]; [color=...] is dropped."""
    match = QUOTE_TAG.match(state.src, state.pos)
    if not match:
        return False
    if not silent:
        kind, value = match[1], escape(match[2].strip())
        token = state.push("html_inline", "", 0)
        token.meta = {"quote_tag": kind}
        if kind != "color":
            dash = "— " if kind == "name" else ""
            token.content = f'<small>{dash}<span class="{kind}">{value}</span></small>'
    state.pos = match.end()
    return True


def signature_rule(state) -> None:
    """Put signatures on their own line."""
    for token in state.tokens:
        children = token.children or []
        for previous, child in zip(children, children[1:]):
            if previous.type == "softbreak" and "quote_tag" in child.meta:
                previous.type = "hardbreak"


def load_posts() -> tuple[list[Post], int]:
    markdown = MarkdownIt()
    markdown.inline.ruler.before("link", "quote_tag", quote_tag_rule)
    markdown.core.ruler.after("inline", "signature", signature_rule)
    build_script = Path(__file__).read_bytes()  # changes here invalidate the cache
    old_cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    cache: dict[str, str] = {}
    rendered = 0
    posts: dict[int, Post] = {}
    for path in sorted(POSTS.rglob("*.md")):
        name = path.relative_to(ROOT)
        if not (path.stem.isascii() and path.stem.isdigit()):
            sys.exit(f"error: {name}: filename must be a unix timestamp")
        timestamp = int(path.stem)
        if timestamp in posts:
            sys.exit(f"error: {name}: duplicate timestamp")
        source = path.read_bytes()
        key = hashlib.md5(build_script + source).hexdigest()
        html = old_cache.get(key)
        if html is None:
            html = markdown.render(source.decode("utf-8"))
            rendered += 1
        cache[key] = html
        posts[timestamp] = Post(timestamp, html)
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return sorted(posts.values(), key=lambda p: p.timestamp, reverse=True), rendered


def group_days(posts: list[Post]) -> list[tuple[date, list[Post]]]:
    return [(day, list(group)) for day, group in groupby(posts, key=lambda p: p.date.date())]


def month_name(month: str) -> str:
    year, number = month.split("/")
    return f"{calendar.month_name[int(number)]} {year}"


def group_years(months: list[tuple[str, list[Post]]]) -> list[tuple[str, list[dict]]]:
    return [
        (year, [{"path": m, "name": month_name(m), "count": len(posts)} for m, posts in group])
        for year, group in groupby(months, key=lambda m: m[0].split("/")[0])
    ]


def render_feed(posts: list[Post], base_url: str) -> str:
    atom = "http://www.w3.org/2005/Atom"
    ET.register_namespace("atom", atom)
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")

    def add(parent: ET.Element, tag: str, text: str, **attributes: str) -> None:
        ET.SubElement(parent, tag, attributes).text = text

    add(channel, "title", settings["title"])
    add(channel, "link", f"{base_url}/")
    add(channel, "description", settings["title"])
    add(channel, "language", settings["lang"])
    add(channel, "lastBuildDate", format_datetime(datetime.now(ZoneInfo(settings["timezone"]))))
    ET.SubElement(
        channel, f"{{{atom}}}link",
        href=f"{base_url}/feed.xml", rel="self", type="application/rss+xml",
    )
    for post in posts[:settings["feed_items"]]:
        item = ET.SubElement(channel, "item")
        add(item, "title", post.summary)
        add(item, "link", f"{base_url}/{post.url}")
        # Independent of the URL, so moving the blog does not resend old posts.
        add(item, "guid", f"slopblog-{post.timestamp}", isPermaLink="false")
        add(item, "pubDate", format_datetime(post.date))
        add(item, "description", post.html)
    ET.indent(rss)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(rss, encoding="unicode") + "\n"



def main() -> None:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))

    base_url = settings["base_url"]

    posts, rendered = load_posts()

    templates = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        keep_trailing_newline=True,
    )
    templates.globals.update(
        lang=settings["lang"],
        title=settings["title"],
        config=config,
    )
    files: dict[str, str] = {}

    def add_page(target: str, template: str, subject: str = "", **context: object) -> None:
        files[target] = templates.get_template(template).render(
            root="../" * target.count("/"),
            page_title=f"{settings["title"]} – {subject}" if subject else settings["title"],
            github_issue_url=settings["github_repo"] + "/issues/new",
            **context,
        )

    months = [(m, list(group)) for m, group in groupby(posts, key=lambda p: p.month)]
    for i, (month, entries) in enumerate(months):
        context = {
            "days": group_days(entries),
            "older": months[i + 1][0] if i + 1 < len(months) else None,
            "newer": months[i - 1][0] if i > 0 else None,
        }
        add_page(f"{month}/index.html", "posts.html", month_name(month), month=None, **context)
        if i == 0: 
            add_page("index.html", "posts.html", month=month, **context)

    for post in posts:
        add_page(
            post.url, "posts.html", f"{post.date:%d.%m.%Y}",
            days=group_days([post]), older=None, newer=None, month=post.month,
        )

    add_page("archive.html", "archive.html", "Archiv", years=group_years(months))
    files["feed.xml"] = render_feed(posts, base_url)

    # Write to disk
    written = 0
    removed = 0
    for target, text in files.items():
        path = OUTPUT / target
        data = text.encode("utf-8")
        if path.is_file() and path.read_bytes() == data:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        written += 1

    for path in sorted(OUTPUT.rglob("*"), reverse=True):
        if path.is_dir() and not path.is_symlink():
            if not any(path.iterdir()):
                path.rmdir()
        elif path.relative_to(OUTPUT).as_posix() not in files:
            path.unlink()
            removed += 1

    shutil.rmtree(OUTPUT / STATIC.name, ignore_errors=True)
    shutil.copytree(STATIC, OUTPUT / STATIC.name, dirs_exist_ok=True)

    print(
        f"{len(posts)} post(s), {rendered} rendered, {len(posts) - rendered} cached; "
        f"{written} file(s) written, {removed} removed -> {OUTPUT}"
    )
    if base_url == LOCAL_URL:
        print(
            f"warning: feed.xml links to {LOCAL_URL}; set base_url in "
            f"{GENERATOR.name} before publishing",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
