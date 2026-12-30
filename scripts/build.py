#!/usr/bin/env python3
"""blog.ainus.dev 정적 빌드 스크립트 (표준 라이브러리만 사용).

posts/*.md (프런트매터 포함)를 읽어 다음을 다시 쓴다.
  - posts/<slug>/index.html : 글 페이지 (목차·읽는 시간·이전/다음 글)
  - index.html              : <!-- POSTS:START --> ~ <!-- POSTS:END --> 카드 목록,
                              <!-- TAGS:START --> ~ <!-- TAGS:END --> 태그 필터
  - sitemap.xml, feed.xml

사용법:
    python3 scripts/build.py
"""
from __future__ import annotations

import html
import json
import re
import struct
import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
POSTS_DIR = ROOT / "posts"
SITE_URL = "https://blog.ainus.dev"
SITE_NAME = "blog.ainus.dev"
SITE_TAGLINE = "AI 자동화 · 맥북 서버 운영 연대기"
SITE_DESCRIPTION = (
    "2026년 11월, 오픈 채팅방 초대 코드에서 시작해 AI 비서와 함께 지금까지. "
    "실제 운영에서 겪은 AI 자동화·맥북 서버·트러블슈팅을 시간순으로 기록합니다."
)
KST = timezone(timedelta(hours=9))

ADSENSE_PLACEHOLDER = """  <!-- Google AdSense: 승인 후 발급받은 게시자 ID로 아래 스니펫의 주석을 해제하세요.
       실제 ca-pub-… ID가 준비되기 전에는 스니펫을 넣지 않습니다.
  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-YOUR_ADSENSE_ID" crossorigin="anonymous"></script>
  -->"""

NAV_ITEMS = [
    ("index.html", "글", "home"),
    ("about.html", "소개", "about"),
    ("privacy.html", "개인정보", "privacy"),
    ("contact.html", "문의", "contact"),
]


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def head_html(*, title: str, description: str, canonical_path: str, rel: str,
              og_type: str = "website", image: str = "", image_alt: str = "",
              extra_head: str = "") -> str:
    canonical = SITE_URL + canonical_path
    twitter_card = "summary_large_image" if image else "summary"
    og_image_meta = ""
    twitter_image_meta = ""
    if image:
        og_image_meta = (
            f'  <meta property="og:image" content="{esc(image)}">\n'
            f'  <meta property="og:image:alt" content="{esc(image_alt)}">\n'
        )
        twitter_image_meta = (
            f'  <meta name="twitter:image" content="{esc(image)}">\n'
            f'  <meta name="twitter:image:alt" content="{esc(image_alt)}">\n'
        )
    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta name="author" content="{SITE_NAME}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{canonical}">
  <meta property="og:type" content="{og_type}">
  <meta property="og:site_name" content="{SITE_NAME}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:locale" content="ko_KR">
{og_image_meta}  <meta name="twitter:card" content="{twitter_card}">
  <meta name="twitter:title" content="{esc(title)}">
  <meta name="twitter:description" content="{esc(description)}">
{twitter_image_meta}  <meta name="theme-color" content="#ff6699" media="(prefers-color-scheme: light)">
  <meta name="theme-color" content="#121311" media="(prefers-color-scheme: dark)">
  <link rel="alternate" type="application/rss+xml" title="{SITE_NAME} RSS" href="{rel}feed.xml">
  <link rel="stylesheet" href="{rel}assets/style.css">
{ADSENSE_PLACEHOLDER}
{extra_head}</head>"""


def header_html(rel: str, current: str = "") -> str:
    links = []
    for href, label, key in NAV_ITEMS:
        cur = ' aria-current="page"' if key == current else ""
        links.append(f'      <a href="{rel}{href}"{cur}>{label}</a>')
    nav = "\n".join(links)
    return f"""<a class="skip-link" href="#content">본문으로 건너뛰기</a>
<header class="site-header">
  <div class="wrap header-inner">
    <a class="brand" href="{rel}index.html" aria-label="{SITE_NAME} 홈">
      <span class="brand-mark" aria-hidden="true">&gt;_</span>
      <span class="brand-text">{SITE_NAME}</span>
    </a>
    <nav class="site-nav" aria-label="주요 메뉴">
{nav}
    </nav>
  </div>
</header>"""


def footer_html(rel: str) -> str:
    return f"""<footer class="site-footer">
  <div class="wrap footer-inner">
    <p>© 2026 {SITE_NAME} · <a href="{rel}feed.xml">RSS</a> · <a href="https://github.com/linrise/ainus-blog">GitHub</a></p>
    <p class="footer-note">직접 운영하며 겪은 AI 자동화·맥북 서버 트러블슈팅 기록. 개인정보는 비식별 처리합니다.</p>
  </div>
</footer>"""


# ---------------------------------------------------------------------------
# 마크다운 (이 블로그에서 쓰는 부분집합만: 제목·문단·목록·표·인용·코드·굵게·링크)
# ---------------------------------------------------------------------------

def render_inline(text: str) -> str:
    tokens: list[str] = []

    def put(fragment: str) -> str:
        tokens.append(fragment)
        return f"\x00T{len(tokens) - 1}\x00"

    def code_repl(m: re.Match) -> str:
        return put(f"<code>{html.escape(m.group(1), quote=False)}</code>")

    text = re.sub(r"`([^`]+)`", code_repl, text)

    def image_repl(m: re.Match) -> str:
        alt = html.escape(m.group(1), quote=True)
        url = html.escape(m.group(2), quote=True)
        return put(
            f'<img src="{url}" alt="{alt}" loading="lazy" decoding="async">'
        )

    def link_repl(m: re.Match) -> str:
        label = html.escape(m.group(1), quote=False)
        url = html.escape(m.group(2), quote=True)
        return put(f'<a href="{url}">{label}</a>')

    text = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", image_repl, text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link_repl, text)
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\x00T(\d+)\x00", lambda m: tokens[int(m.group(1))], text)
    return text


def split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def is_table_sep(line: str) -> bool:
    return bool(re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$", line))


def is_block_start(lines: list[str], i: int) -> bool:
    line = lines[i]
    if re.match(r"^(#{2,3})\s+", line):
        return True
    if line.startswith("```"):
        return True
    if line.startswith("> "):
        return True
    if re.match(r"^[-*]\s+", line) or re.match(r"^\d+\.\s+", line):
        return True
    if re.match(r"^-{3,}\s*$", line):
        return True
    if line.strip().startswith("|") and i + 1 < len(lines) and is_table_sep(lines[i + 1]):
        return True
    return False


def render_markdown(body: str) -> tuple[str, list[tuple[str, str]]]:
    lines = body.splitlines()
    out: list[str] = []
    toc: list[tuple[str, str]] = []
    i, n, sec = 0, len(lines), 0

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        # fenced code
        m = re.match(r"^```([\w+-]*)\s*$", line)
        if m:
            lang = m.group(1)
            i += 1
            buf: list[str] = []
            while i < n and not re.match(r"^```\s*$", lines[i]):
                buf.append(lines[i])
                i += 1
            i += 1  # closing fence
            code = html.escape("\n".join(buf), quote=False)
            lang_attr = f' class="language-{esc(lang)}"' if lang else ""
            label = f'<figcaption>{esc(lang)}</figcaption>' if lang else ""
            out.append(f'<figure class="code-block">{label}<pre><code{lang_attr}>{code}</code></pre></figure>')
            continue

        # heading
        hm = re.match(r"^(#{2,3})\s+(.*)$", line)
        if hm:
            level = len(hm.group(1))
            title = hm.group(2).strip()
            if level == 2:
                sec += 1
                sid = f"sec-{sec}"
                toc.append((sid, title))
                out.append(f'<h2 id="{sid}">{render_inline(title)}</h2>')
            else:
                out.append(f"<h3>{render_inline(title)}</h3>")
            i += 1
            continue

        # table
        if line.strip().startswith("|") and i + 1 < n and is_table_sep(lines[i + 1]):
            header = split_row(line)
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1
            thead = "".join(f"<th>{render_inline(c)}</th>" for c in header)
            tbody = "".join(
                "<tr>" + "".join(f"<td>{render_inline(c)}</td>" for c in r) + "</tr>"
                for r in rows
            )
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{thead}</tr></thead>'
                f"<tbody>{tbody}</tbody></table></div>"
            )
            continue

        # blockquote
        if line.startswith("> "):
            buf = []
            while i < n and lines[i].startswith("> "):
                buf.append(lines[i][2:].strip())
                i += 1
            out.append(f"<blockquote><p>{render_inline(' '.join(buf))}</p></blockquote>")
            continue

        # unordered list
        if re.match(r"^[-*]\s+", line):
            items = []
            while i < n and re.match(r"^[-*]\s+", lines[i]):
                items.append(re.sub(r"^[-*]\s+", "", lines[i]).strip())
                i += 1
            out.append("<ul>" + "".join(f"<li>{render_inline(it)}</li>" for it in items) + "</ul>")
            continue

        # ordered list
        if re.match(r"^\d+\.\s+", line):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i]):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i]).strip())
                i += 1
            out.append("<ol>" + "".join(f"<li>{render_inline(it)}</li>" for it in items) + "</ol>")
            continue

        # horizontal rule
        if re.match(r"^-{3,}\s*$", line):
            out.append("<hr>")
            i += 1
            continue

        # paragraph
        buf = [line.strip()]
        i += 1
        while i < n and lines[i].strip() and not is_block_start(lines, i):
            buf.append(lines[i].strip())
            i += 1
        out.append(f"<p>{render_inline(' '.join(buf))}</p>")

    return "\n".join(out), toc


# ---------------------------------------------------------------------------
# 글 메타데이터
# ---------------------------------------------------------------------------

def parse_front_matter(raw: str) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", raw, re.S)
    if not m:
        raise SystemExit("front matter(---)가 없습니다.")
    meta: dict = {}
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, val = line.partition(":")
        if not sep:
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        meta[key.strip()] = val
    return meta, m.group(2)


def png_size(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as fh:
            head = fh.read(24)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", head[16:24])
            return int(w), int(h)
    except OSError:
        pass
    return None


def is_draft(meta: dict) -> bool:
    """프런트매터의 draft 값이 참이면 비공개(초안)로 본다."""
    return str(meta.get("draft", "")).strip().lower() in {"true", "yes", "1", "on"}


def resolve_asset_path(value: str) -> str:
    """image 값을 저장소 루트 기준 경로(assets/...) 또는 외부 URL로 정규화한다.

    CMS가 저장하는 `/assets/uploads/x.png`(public_folder)와 예전 방식인
    `ep01-comic.png`(assets/ 바로 아래 파일명) 둘 다 지원한다.
    """
    val = value.strip()
    if not val:
        return ""
    if val.startswith(("http://", "https://")):
        return val
    if val.startswith("/"):
        return val.lstrip("/")
    if val.startswith("assets/"):
        return val
    return f"assets/{val}"


def asset_url(path: str) -> str:
    """저장소 기준 경로를 사이트 절대 URL로 바꾼다 (og:image·JSON-LD용)."""
    if not path:
        return ""
    if path.startswith(("http://", "https://")):
        return path
    return f"{SITE_URL}/{quote(path)}"


def load_posts() -> list[dict]:
    posts = []
    for path in sorted(POSTS_DIR.glob("*.md")):
        if path.name.startswith("_") or path.name.lower() == "readme.md":
            continue
        raw = path.read_text(encoding="utf-8")
        meta, body = parse_front_matter(raw)
        if is_draft(meta):
            print(f"건너뜀(초안): posts/{path.name}")
            continue
        slug = path.stem
        url_slug = quote(slug)
        body_html, toc = render_markdown(body)
        plain = re.sub(r"`[^`]*`", "", body)
        plain = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", plain)
        plain = re.sub(r"\*\*|\[|\]|\([^)]*\)", "", plain)
        chars = len(re.findall(r"[가-힣A-Za-z0-9]", plain))
        read_min = max(1, round(chars / 450))
        date_str = meta.get("date", "1970-01-01")
        dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=KST)
        tags = [t.strip() for t in meta.get("tags", "").split(",") if t.strip()]
        episode = int(meta["episode"]) if meta.get("episode") else None
        image_path = resolve_asset_path(meta.get("image", ""))
        image_url = asset_url(image_path)
        posts.append({
            "slug": slug,
            "url_slug": url_slug,
            "path": path,
            "meta": meta,
            "title": meta.get("title", slug),
            "description": meta.get("description", ""),
            "date": date_str,
            "dt": dt,
            "episode": episode,
            "tags": tags,
            "body_html": body_html,
            "toc": toc,
            "chars": chars,
            "read_min": read_min,
            "url": f"{SITE_URL}/posts/{url_slug}/",
            "url_path": f"/posts/{url_slug}/",
            "image": meta.get("image", ""),
            "image_path": image_path,
            "image_url": image_url,
            "image_alt": meta.get("image_alt", meta.get("title", "")),
        })
    posts.sort(key=lambda p: (p["dt"], p["episode"] or 0))
    return posts


def ep_label(post: dict) -> str:
    return f"EP.{post['episode']:02d}" if post["episode"] else "글"


def post_jsonld(post: dict) -> dict:
    """글 페이지용 Schema.org 구조화 데이터 (BlogPosting + BreadcrumbList).

    작성자·발행자 이름은 실명 대신 사이트 이름만 쓰는 익명 표기다.
    """
    article: dict = {
        "@type": "BlogPosting",
        "@id": post["url"] + "#article",
        "headline": post["title"],
        "description": post["description"],
        "datePublished": post["date"],
        "dateModified": post["date"],
        "inLanguage": "ko",
        "mainEntityOfPage": post["url"],
        "url": post["url"],
        "author": {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL + "/"},
        "publisher": {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL + "/"},
        "isPartOf": {"@type": "Blog", "@id": SITE_URL + "/#blog", "name": f"{SITE_NAME} — {SITE_TAGLINE}"},
    }
    if post["image_url"]:
        article["image"] = [post["image_url"]]
    if post["tags"]:
        article["keywords"] = ", ".join(post["tags"])
    crumbs = {
        "@type": "BreadcrumbList",
        "@id": post["url"] + "#breadcrumb",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "연재 글", "item": SITE_URL + "/"},
            {"@type": "ListItem", "position": 2, "name": post["title"], "item": post["url"]},
        ],
    }
    return {"@context": "https://schema.org", "@graph": [article, crumbs]}


# ---------------------------------------------------------------------------
# 글 페이지
# ---------------------------------------------------------------------------

def post_page_html(post: dict, prev_post: dict | None, next_post: dict | None) -> str:
    rel = "../../"
    canonical_path = post["url_path"]
    toc_items = "\n".join(
        f'        <li><a href="#{sid}">{render_inline(title)}</a></li>'
        for sid, title in post["toc"]
    )
    toc_html = ""
    if post["toc"]:
        toc_html = f"""      <nav class="toc" aria-label="목차">
        <p class="toc-title">목차</p>
        <ol>
{toc_items}
        </ol>
      </nav>
"""

    hero_html = ""
    if post["image_url"]:
        dims = None
        if not post["image_path"].startswith(("http://", "https://")):
            img_src = f"{rel}{quote(post['image_path'])}"
            dims = png_size(ROOT / post["image_path"])
        else:
            img_src = post["image_url"]
        dim_attr = f' width="{dims[0]}" height="{dims[1]}"' if dims else ""
        hero_html = f"""      <figure class="post-hero">
        <img src="{esc(img_src)}" alt="{esc(post['image_alt'])}"{dim_attr} loading="lazy" decoding="async">
      </figure>
"""

    tags_html = "".join(f"<li>{esc(t)}</li>" for t in post["tags"])
    ep = ep_label(post)

    nav_parts = ['<a href="../../index.html">← 연재 목록</a>']
    if prev_post:
        nav_parts.append(
            f'<a class="post-nav-prev" href="../{prev_post["url_slug"]}/">이전 글 · {esc(ep_label(prev_post))}</a>'
        )
    if next_post:
        nav_parts.append(
            f'<a class="post-nav-next" href="../{next_post["url_slug"]}/">다음 글 · {esc(ep_label(next_post))}</a>'
        )
    post_nav = "\n        ".join(nav_parts)

    jsonld = json.dumps(post_jsonld(post), ensure_ascii=False)
    extra_head = f'  <script type="application/ld+json">{jsonld}</script>\n'

    head = head_html(
        title=f"{post['title']} — {SITE_NAME}",
        description=post["description"],
        canonical_path=canonical_path,
        rel=rel,
        og_type="article",
        image=post["image_url"],
        image_alt=post["image_alt"],
        extra_head=extra_head,
    )

    return f"""{head}
<body>
{header_html(rel, current="home")}
<main id="content" class="wrap post-layout">
  <article class="post">
    <header class="post-header">
      <p class="eyebrow"><span class="badge badge-ep">{esc(ep)}</span><span>{esc(SITE_TAGLINE)}</span></p>
      <h1>{esc(post['title'])}</h1>
      <p class="post-desc">{esc(post['description'])}</p>
      <div class="post-meta">
        <time datetime="{post['date']}">{post['date'].replace('-', '.')}</time>
        <span>읽는 데 약 {post['read_min']}분</span>
      </div>
      <ul class="tag-list" aria-label="태그">{tags_html}</ul>
    </header>
{hero_html}{toc_html}    <div class="post-body">
{post['body_html']}
    </div>
    <footer class="post-footer">
      <p class="post-note">이 글은 실제 운영 기록을 비식별 처리해 재구성했습니다.</p>
      <nav class="post-nav" aria-label="글 이동">
        {post_nav}
      </nav>
    </footer>
  </article>
</main>
{footer_html(rel)}
<script src="{rel}assets/app.js" defer></script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# 홈 카드 / 태그 필터 / sitemap / feed
# ---------------------------------------------------------------------------

def card_html(post: dict) -> str:
    tags = "".join(f"<li>{esc(t)}</li>" for t in post["tags"])
    tag_attr = "|".join(post["tags"])
    return f"""<article class="card" data-post-card data-tags="{esc(tag_attr)}">
  <div class="card-meta">
    <span class="badge badge-ep">{esc(ep_label(post))}</span>
    <time datetime="{post['date']}">{post['date'].replace('-', '.')}</time>
    <span>약 {post['read_min']}분</span>
  </div>
  <h3 class="card-title"><a href="posts/{post['url_slug']}/">{esc(post['title'])}</a></h3>
  <p class="card-desc">{esc(post['description'])}</p>
  <ul class="tag-list" aria-label="태그">{tags}</ul>
</article>"""


def tag_buttons_html(posts: list[dict]) -> str:
    seen: list[str] = []
    for p in posts:
        for t in p["tags"]:
            if t not in seen:
                seen.append(t)
    if not seen:
        return '<span class="muted">첫 편이 공개되면 이곳에서 태그로 글을 걸러 볼 수 있습니다.</span>'
    btns = ['<button type="button" data-tag="*" aria-pressed="true">전체</button>']
    for t in seen:
        btns.append(f'<button type="button" data-tag="{esc(t)}" aria-pressed="false">{esc(t)}</button>')
    return "\n        ".join(btns)


PENDING_CARD = """<article class="card card-pending">
  <div class="card-meta">
    <span class="badge badge-ep">EP.01</span>
    <span>준비 중</span>
  </div>
  <h3 class="card-title">오픈 채팅방 초대 코드에서 시작된 이야기</h3>
  <p class="card-desc">첫 편은 승인을 거쳐 공개됩니다. EP.01부터 2026년 11월에서 현재까지의 기록을 차례대로 연재합니다.</p>
</article>"""


def replace_region(text: str, start: str, end: str, new: str) -> str:
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if not pattern.search(text):
        raise SystemExit(f"구간을 찾을 수 없습니다: {start} ... {end}")
    return pattern.sub(lambda m: start + "\n" + new + "\n" + end, text, count=1)


def write_index_cards(posts: list[dict]) -> None:
    index_path = ROOT / "index.html"
    text = index_path.read_text(encoding="utf-8")
    if posts:
        cards = "\n".join(card_html(p) for p in sorted(posts, key=lambda p: p["dt"], reverse=True))
    else:
        cards = PENDING_CARD
    text = replace_region(text, "<!-- POSTS:START -->", "<!-- POSTS:END -->", cards)
    text = replace_region(text, "<!-- TAGS:START -->", "<!-- TAGS:END -->", tag_buttons_html(posts))
    index_path.write_text(text, encoding="utf-8")


def write_sitemap(posts: list[dict]) -> None:
    latest = max(["2026-12-30"] + [p["date"] for p in posts])
    urls = [
        (f"{SITE_URL}/", latest),
        (f"{SITE_URL}/about.html", "2026-12-30"),
        (f"{SITE_URL}/privacy.html", "2026-12-30"),
        (f"{SITE_URL}/contact.html", "2026-12-30"),
    ]
    urls += [(p["url"], p["date"]) for p in sorted(posts, key=lambda p: p["dt"], reverse=True)]
    body = "\n".join(
        f"  <url>\n    <loc>{loc}</loc>\n    <lastmod>{mod}</lastmod>\n  </url>"
        for loc, mod in urls
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{body}\n</urlset>\n"
    )
    (ROOT / "sitemap.xml").write_text(xml, encoding="utf-8")


def rfc822(dt: datetime) -> str:
    return format_datetime(dt.replace(hour=9, minute=0, second=0, microsecond=0))


def write_feed(posts: list[dict]) -> None:
    items = []
    for p in sorted(posts, key=lambda p: p["dt"], reverse=True):
        items.append(
            "    <item>\n"
            f"      <title>{esc(p['title'])}</title>\n"
            f"      <link>{p['url']}</link>\n"
            f'      <guid isPermaLink="true">{p["url"]}</guid>\n'
            f"      <pubDate>{rfc822(p['dt'])}</pubDate>\n"
            f"      <category>{esc(', '.join(p['tags']))}</category>\n"
            f"      <description>{esc(p['description'])}</description>\n"
            "    </item>"
        )
    latest = rfc822(max((p["dt"] for p in posts), default=datetime(2026, 12, 30, tzinfo=KST)))
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        f"    <title>{SITE_NAME} — {esc(SITE_TAGLINE)}</title>\n"
        f"    <link>{SITE_URL}/</link>\n"
        f"    <description>{esc(SITE_DESCRIPTION)}</description>\n"
        "    <language>ko</language>\n"
        f'    <atom:link href="{SITE_URL}/feed.xml" rel="self" type="application/rss+xml"/>\n'
        f"    <lastBuildDate>{latest}</lastBuildDate>\n"
        + "\n".join(items) + "\n"
        "  </channel>\n"
        "</rss>\n"
    )
    (ROOT / "feed.xml").write_text(xml, encoding="utf-8")


def cleanup_stale_pages(published_slugs: set[str]) -> None:
    """초안으로 바뀌었거나 삭제된 글의 예전 공개 HTML을 치운다."""
    removed: list[str] = []
    for child in sorted(POSTS_DIR.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if child.name in published_slugs:
            continue
        page = child / "index.html"
        if page.exists():
            page.unlink()
            removed.append(child.name)
        try:
            child.rmdir()  # 비어 있을 때만 지워진다
        except OSError:
            pass
    if removed:
        print("삭제한 이전 글 페이지: " + ", ".join(removed))


def main() -> int:
    posts = load_posts()

    for idx, post in enumerate(posts):
        prev_post = posts[idx - 1] if idx > 0 else None
        next_post = posts[idx + 1] if idx + 1 < len(posts) else None
        out_dir = POSTS_DIR / post["slug"]
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(post_page_html(post, prev_post, next_post), encoding="utf-8")
        print(f"built posts/{post['slug']}/index.html  ({post['chars']}자, 약 {post['read_min']}분, 목차 {len(post['toc'])}개)")

    cleanup_stale_pages({p["slug"] for p in posts})
    write_index_cards(posts)
    write_sitemap(posts)
    write_feed(posts)
    print(f"index.html 카드 {len(posts)}개 · sitemap.xml · feed.xml 갱신 완료")
    return 0


if __name__ == "__main__":
    sys.exit(main())
