#!/usr/bin/env python3
"""blog.ainus.dev 정적 빌드 스크립트 (표준 라이브러리만 사용).

posts/*.md (한국어 원문)와 posts/<언어>/*.md (번역)를 읽어 다음을 다시 쓴다.
  - posts/<slug>/index.html : 글 페이지 (목차·읽는 시간·이전/다음 글)
  - index.html              : <!-- POSTS:START --> ~ <!-- POSTS:END --> 카드 목록,
                              <!-- TAGS:START --> ~ <!-- TAGS:END --> 태그 필터
  - 손으로 쓰는 한국어 페이지 : <!-- LANG:HEAD:… --> 언어별 주소, <!-- LANG:NAV:… --> 언어 메뉴
  - <언어>/…                : 첫 화면·소개·문의·개인정보(i18n/<언어>/*.html)와 번역 글
  - sitemap.xml, feed.xml, <언어>/feed.xml

번역은 한국어 원문이 공개돼 있고, 번역 자신도 초안이 아니며, 제목과 본문이 있을 때만 공개한다.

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
DEFAULT_LANG = "ko"
# 언어별 화면 글자. 첫 번째가 원문이고, 여기에 적힌 순서가 언어 메뉴 순서다.
UI: dict[str, dict] = json.loads((ROOT / "i18n" / "ui.json").read_text(encoding="utf-8"))
LANGS = list(UI)
OTHER_LANGS = [lang for lang in LANGS if lang != DEFAULT_LANG]
# 검색 등록과 방문자 집계 값. 비어 있으면 그 태그를 만들지 않는다.
SITE_TAGS: dict = json.loads((ROOT / "i18n" / "site.json").read_text(encoding="utf-8"))
SITE_TAG_SHAPES = {
    "google_verification": r"[A-Za-z0-9_-]{20,80}",
    "naver_verification": r"[A-Za-z0-9]{20,80}",
    "google_analytics_id": r"G-[A-Z0-9]{6,14}",
    "cloudflare_token": r"[0-9a-f]{32}",
}
# 손으로 쓰는 페이지의 마지막 수정일 (sitemap 의 lastmod)
PAGES_UPDATED = "2026-12-31"
KST = timezone(timedelta(hours=9))

ADSENSE_PLACEHOLDER = """  <!-- Google AdSense: 승인 후 발급받은 게시자 ID로 아래 스니펫의 주석을 해제하세요.
       실제 ca-pub-… ID가 준비되기 전에는 스니펫을 넣지 않습니다.
  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-YOUR_ADSENSE_ID" crossorigin="anonymous"></script>
  -->"""

NAV_ITEMS = [
    ("index.html", "home"),
    ("about.html", "about"),
    ("privacy.html", "privacy"),
    ("contact.html", "contact"),
]
# 언어별 인스타그램 계정 접미사 (블로그 zh ↔ 인스타그램 cn).
INSTAGRAM_SUFFIX = {"ko": "kr", "en": "en", "ru": "ru", "zh": "cn"}
# 네이버 도전만화는 한국어 연재만 있어 한국어 페이지(원문)에만 건다.
NAVER_COMIC_URL = "https://comic.naver.com/challenge/list?titleId=859803"


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def lang_prefix(lang: str) -> str:
    """원문은 예전 주소 그대로, 번역은 앞에 언어를 붙인다."""
    return "" if lang == DEFAULT_LANG else f"{lang}/"


def lang_paths(tail: str, langs: list[str] = LANGS) -> dict[str, str]:
    """같은 내용의 언어별 경로. 언어 메뉴와 hreflang 이 함께 쓴다."""
    return {lang: f"/{lang_prefix(lang)}{tail}" for lang in LANGS if lang in langs}


def lang_head_html(paths: dict[str, str], rel: str) -> str:
    """검색 로봇에게 알리는 언어별 주소와, 방문자를 자기 언어로 보내는 스크립트."""
    lines = [
        f'  <link rel="alternate" hreflang="{UI[lang]["html_lang"]}" href="{SITE_URL}{path}">'
        for lang, path in paths.items()
    ]
    lines.append(f'  <link rel="alternate" hreflang="x-default" href="{SITE_URL}{paths[DEFAULT_LANG]}">')
    lines.append(f'  <script src="{rel}assets/lang.js"></script>')
    return "\n".join(lines)


def site_tag(key: str) -> str:
    """설정값 하나. 모양이 다르면 페이지에 넣지 않고 빌드를 멈춘다."""
    value = SITE_TAGS[key]
    if value and not re.fullmatch(SITE_TAG_SHAPES[key], value):
        raise SystemExit(f"i18n/site.json 의 {key} 모양이 이상합니다")
    return value


def visitor_head_html() -> str:
    """검색 등록 확인 태그와 방문자 집계 스크립트. 모든 페이지의 머리에 한 번씩 들어간다."""
    lines = [
        f'  <meta name="{name}-site-verification" content="{value}">'
        for name, value in (("google", site_tag("google_verification")), ("naver", site_tag("naver_verification")))
        if value
    ]
    if token := site_tag("cloudflare_token"):
        lines.append('  <script type="module" src="https://static.cloudflareinsights.com/beacon.min.js" '
                     f"data-cf-beacon='{{\"token\": \"{token}\"}}'></script>")
    if ga := site_tag("google_analytics_id"):
        denied = {name: "denied" for name in ("analytics_storage", "ad_storage", "ad_user_data", "ad_personalization")}
        consent = json.dumps({**denied, "region": SITE_TAGS["consent_regions"]})
        lines += [
            f'  <script async src="https://www.googletagmanager.com/gtag/js?id={ga}"></script>',
            "  <script>window.dataLayer = window.dataLayer || []; function gtag(){dataLayer.push(arguments);}",
            f"  gtag('consent', 'default', {consent}); gtag('js', new Date()); gtag('config', '{ga}');</script>",
        ]
    return "\n".join(lines)


def lang_nav_html(lang: str, paths: dict[str, str], rel: str) -> str:
    """언어 메뉴. 번역이 없는 글에서는 그 언어의 첫 화면으로 보낸다."""
    links = []
    for code in LANGS:
        path = paths.get(code, f"/{lang_prefix(code)}")
        href = (rel + path.lstrip("/")) or "./"
        cur = ' aria-current="true"' if code == lang else ""
        html_lang = UI[code]["html_lang"]
        links.append(
            f'    <a href="{href}" lang="{html_lang}" hreflang="{html_lang}" data-lang="{code}"{cur}>{UI[code]["name"]}</a>'
        )
    body = "\n".join(links)
    return f"""<nav class="lang-nav" aria-label="{UI[lang]['lang_label']}">
  <div class="wrap lang-nav-inner">
{body}
  </div>
</nav>"""


def head_html(*, lang: str, paths: dict[str, str], title: str, description: str,
              canonical_path: str, rel: str, home: str,
              og_type: str = "website", image: str = "", image_alt: str = "",
              extra_head: str = "") -> str:
    og_alternates = "".join(
        f'  <meta property="og:locale:alternate" content="{UI[code]["og_locale"]}">\n'
        for code in paths if code != lang
    )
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
<html lang="{UI[lang]['html_lang']}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta name="author" content="{SITE_NAME}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{canonical}">
{lang_head_html(paths, rel)}
{visitor_head_html()}
  <meta property="og:type" content="{og_type}">
  <meta property="og:site_name" content="{SITE_NAME}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:locale" content="{UI[lang]['og_locale']}">
{og_alternates}{og_image_meta}  <meta name="twitter:card" content="{twitter_card}">
  <meta name="twitter:title" content="{esc(title)}">
  <meta name="twitter:description" content="{esc(description)}">
{twitter_image_meta}  <meta name="theme-color" content="#ff6699" media="(prefers-color-scheme: light)">
  <meta name="theme-color" content="#121311" media="(prefers-color-scheme: dark)">
  <link rel="alternate" type="application/rss+xml" title="{SITE_NAME} RSS" href="{home}feed.xml">
  <link rel="stylesheet" href="{rel}assets/style.css">
{ADSENSE_PLACEHOLDER}
{extra_head}</head>"""


def header_html(lang: str, paths: dict[str, str], rel: str, home: str, current: str = "") -> str:
    ui = UI[lang]
    links = []
    for href, key in NAV_ITEMS:
        cur = ' aria-current="page"' if key == current else ""
        links.append(f'      <a href="{home}{href}"{cur}>{ui["nav"][key]}</a>')
    nav = "\n".join(links)
    return f"""<a class="skip-link" href="#content">{ui['skip']}</a>
{lang_nav_html(lang, paths, rel)}
<header class="site-header">
  <div class="wrap header-inner">
    <a class="brand" href="{home}index.html" aria-label="{ui['home_label'].format(site=SITE_NAME)}">
      <span class="brand-mark" aria-hidden="true">&gt;_</span>
      <span class="brand-text">{SITE_NAME}</span>
    </a>
    <nav class="site-nav" aria-label="{ui['nav_label']}">
{nav}
    </nav>
  </div>
</header>"""


def footer_html(lang: str, home: str) -> str:
    ui = UI[lang]
    ig = INSTAGRAM_SUFFIX[lang]
    links = []
    if lang == DEFAULT_LANG:
        links.append(f"<a href=\"{NAVER_COMIC_URL}\" rel=\"noopener noreferrer\">{ui['channels_naver']}</a>")
    links.append(f"<a href=\"https://www.instagram.com/pickle.diary.{ig}/\" rel=\"noopener noreferrer\">@pickle.diary.{ig}</a>")
    channels = " · ".join(links)
    return f"""<footer class="site-footer">
  <div class="wrap footer-inner">
    <p>© 2026 {SITE_NAME} · <a href="{home}feed.xml">RSS</a> · <a href="https://github.com/linrise/ainus-blog">GitHub</a></p>
    <p class="footer-note">{ui['footer_note']}</p>
    <p class="footer-channels">{ui['channels_note']} {channels}</p>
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


def count_chars(text: str, lang: str) -> int:
    """읽는 시간을 재는 글자 수. 원문은 예전 기준(한글·영문·숫자)을 그대로 쓴다."""
    pattern = r"[가-힣A-Za-z0-9]" if lang == DEFAULT_LANG else r"[^\W_]"
    return len(re.findall(pattern, text))


def load_posts(lang: str = DEFAULT_LANG) -> list[dict]:
    prefix = lang_prefix(lang)
    posts = []
    for path in sorted((POSTS_DIR / prefix).glob("*.md")):
        if path.name.startswith("_") or path.name.lower() == "readme.md":
            continue
        raw = path.read_text(encoding="utf-8")
        meta, body = parse_front_matter(raw)
        if is_draft(meta):
            print(f"건너뜀(초안): posts/{prefix}{path.name}")
            continue
        if lang != DEFAULT_LANG and not (meta.get("title") and body.strip()):
            print(f"건너뜀(제목이나 본문이 빈 번역): posts/{prefix}{path.name}")
            continue
        slug = path.stem
        url_slug = quote(slug)
        body_html, toc = render_markdown(body)
        plain = re.sub(r"`[^`]*`", "", body)
        plain = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", plain)
        plain = re.sub(r"\*\*|\[|\]|\([^)]*\)", "", plain)
        chars = count_chars(plain, lang)
        read_min = max(1, round(chars / UI[lang]["per_minute"]))
        date_str = meta.get("date", "1970-01-01")
        dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=KST)
        tags = [t.strip() for t in meta.get("tags", "").split(",") if t.strip()]
        episode = int(meta["episode"]) if meta.get("episode") else None
        image_path = resolve_asset_path(meta.get("image", ""))
        image_url = asset_url(image_path)
        posts.append({
            "lang": lang,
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
            "url": f"{SITE_URL}/{prefix}posts/{url_slug}/",
            "url_path": f"/{prefix}posts/{url_slug}/",
            "image": meta.get("image", ""),
            "image_path": image_path,
            "image_url": image_url,
            "image_alt": meta.get("image_alt", meta.get("title", "")),
        })
    posts.sort(key=lambda p: (p["dt"], p["episode"] or 0))
    return posts


def load_all_posts() -> dict[str, list[dict]]:
    """언어별 공개 글. 원문이 공개되지 않은 번역은 뺀다. 글마다 언어별 주소(paths)를 붙인다."""
    by_lang = {lang: load_posts(lang) for lang in LANGS}
    originals = {p["slug"] for p in by_lang[DEFAULT_LANG]}
    for lang in OTHER_LANGS:
        for p in by_lang[lang]:
            if p["slug"] not in originals:
                print(f"건너뜀(공개된 원문 없음): posts/{lang_prefix(lang)}{p['path'].name}")
        by_lang[lang] = [p for p in by_lang[lang] if p["slug"] in originals]
    published = {lang: {p["slug"] for p in posts} for lang, posts in by_lang.items()}
    for posts in by_lang.values():
        for p in posts:
            langs = [lang for lang in LANGS if p["slug"] in published[lang]]
            p["paths"] = lang_paths(f"posts/{p['url_slug']}/", langs)
    return by_lang


def ep_label(post: dict) -> str:
    return f"EP.{post['episode']:02d}" if post["episode"] else UI[post["lang"]]["post"]


def date_label(post: dict) -> str:
    y, m, d = post["date"].split("-")
    return UI[post["lang"]]["date_format"].format(y=y, m=m, d=d)


def post_jsonld(post: dict) -> dict:
    """글 페이지용 Schema.org 구조화 데이터 (BlogPosting + BreadcrumbList).

    작성자·발행자 이름은 실명 대신 사이트 이름만 쓰는 익명 표기다.
    """
    lang = post["lang"]
    home_url = f"{SITE_URL}/{lang_prefix(lang)}"
    article: dict = {
        "@type": "BlogPosting",
        "@id": post["url"] + "#article",
        "headline": post["title"],
        "description": post["description"],
        "datePublished": post["date"],
        "dateModified": post["date"],
        "inLanguage": UI[lang]["html_lang"],
        "mainEntityOfPage": post["url"],
        "url": post["url"],
        "author": {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL + "/"},
        "publisher": {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL + "/"},
        "isPartOf": {"@type": "Blog", "@id": home_url + "#blog", "name": f"{SITE_NAME} — {UI[lang]['tagline']}"},
    }
    if lang != DEFAULT_LANG:
        article["translationOfWork"] = {"@id": f"{SITE_URL}{post['paths'][DEFAULT_LANG]}#article"}
    if post["image_url"]:
        article["image"] = [post["image_url"]]
    if post["tags"]:
        article["keywords"] = ", ".join(post["tags"])
    crumbs = {
        "@type": "BreadcrumbList",
        "@id": post["url"] + "#breadcrumb",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": UI[lang]["series"], "item": home_url},
            {"@type": "ListItem", "position": 2, "name": post["title"], "item": post["url"]},
        ],
    }
    return {"@context": "https://schema.org", "@graph": [article, crumbs]}


# ---------------------------------------------------------------------------
# 글 페이지
# ---------------------------------------------------------------------------

def post_page_html(post: dict, prev_post: dict | None, next_post: dict | None) -> str:
    lang = post["lang"]
    ui = UI[lang]
    home = "../../"  # 이 언어의 첫 화면
    rel = home if lang == DEFAULT_LANG else home + "../"  # 저장소 맨 위 (assets 가 있는 곳)
    canonical_path = post["url_path"]
    toc_items = "\n".join(
        f'        <li><a href="#{sid}">{render_inline(title)}</a></li>'
        for sid, title in post["toc"]
    )
    toc_html = ""
    if post["toc"]:
        toc_html = f"""      <nav class="toc" aria-label="{ui['toc']}">
        <p class="toc-title">{ui['toc']}</p>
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

    nav_parts = [f'<a href="../../index.html">← {ui["back"]}</a>']
    if prev_post:
        nav_parts.append(
            f'<a class="post-nav-prev" href="../{prev_post["url_slug"]}/">{ui["prev"]} · {esc(ep_label(prev_post))}</a>'
        )
    if next_post:
        nav_parts.append(
            f'<a class="post-nav-next" href="../{next_post["url_slug"]}/">{ui["next"]} · {esc(ep_label(next_post))}</a>'
        )
    post_nav = "\n        ".join(nav_parts)

    jsonld = json.dumps(post_jsonld(post), ensure_ascii=False)
    extra_head = f'  <script type="application/ld+json">{jsonld}</script>\n'

    head = head_html(
        lang=lang,
        paths=post["paths"],
        home=home,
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
{header_html(lang, post["paths"], rel, home, current="home")}
<main id="content" class="wrap post-layout">
  <article class="post">
    <header class="post-header">
      <p class="eyebrow"><span class="badge badge-ep">{esc(ep)}</span><span>{esc(ui['tagline'])}</span></p>
      <h1>{esc(post['title'])}</h1>
      <p class="post-desc">{esc(post['description'])}</p>
      <div class="post-meta">
        <time datetime="{post['date']}">{date_label(post)}</time>
        <span>{ui['read_long'].format(n=post['read_min'])}</span>
      </div>
      <ul class="tag-list" aria-label="{ui['tags']}">{tags_html}</ul>
    </header>
{hero_html}{toc_html}    <div class="post-body">
{post['body_html']}
    </div>
    <footer class="post-footer">
      <p class="post-note">{ui['post_note']}</p>
      <nav class="post-nav" aria-label="{ui['post_nav']}">
        {post_nav}
      </nav>
    </footer>
  </article>
</main>
{footer_html(lang, home)}
<script src="{rel}assets/app.js" defer></script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# 홈 카드 / 태그 필터 / sitemap / feed
# ---------------------------------------------------------------------------

def card_html(post: dict) -> str:
    ui = UI[post["lang"]]
    tags = "".join(f"<li>{esc(t)}</li>" for t in post["tags"])
    tag_attr = "|".join(post["tags"])
    return f"""<article class="card" data-post-card data-tags="{esc(tag_attr)}">
  <div class="card-meta">
    <span class="badge badge-ep">{esc(ep_label(post))}</span>
    <time datetime="{post['date']}">{date_label(post)}</time>
    <span>{ui['read_short'].format(n=post['read_min'])}</span>
  </div>
  <h3 class="card-title"><a href="posts/{post['url_slug']}/">{esc(post['title'])}</a></h3>
  <p class="card-desc">{esc(post['description'])}</p>
  <ul class="tag-list" aria-label="{ui['tags']}">{tags}</ul>
</article>"""


def tag_buttons_html(posts: list[dict], lang: str = DEFAULT_LANG) -> str:
    ui = UI[lang]
    seen: list[str] = []
    for p in posts:
        for t in p["tags"]:
            if t not in seen:
                seen.append(t)
    if not seen:
        return f'<span class="muted">{ui["tags_empty"]}</span>'
    btns = [f'<button type="button" data-tag="*" aria-pressed="true">{ui["all"]}</button>']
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


def fill_home(text: str, posts: list[dict], lang: str) -> str:
    """첫 화면의 카드 목록과 태그 필터를 채운다."""
    if posts:
        cards = "\n".join(card_html(p) for p in sorted(posts, key=lambda p: p["dt"], reverse=True))
    else:
        cards = PENDING_CARD if lang == DEFAULT_LANG else ""
    text = replace_region(text, "<!-- POSTS:START -->", "<!-- POSTS:END -->", cards)
    return replace_region(text, "<!-- TAGS:START -->", "<!-- TAGS:END -->", tag_buttons_html(posts, lang))


def write_index_cards(posts: list[dict]) -> None:
    index_path = ROOT / "index.html"
    text = index_path.read_text(encoding="utf-8")
    index_path.write_text(fill_home(text, posts, DEFAULT_LANG), encoding="utf-8")


# ---------------------------------------------------------------------------
# 언어: 손으로 쓰는 한국어 페이지에 메뉴 넣기 / 번역 페이지 만들기
# ---------------------------------------------------------------------------

def page_tail(name: str) -> str:
    """주소에 쓰는 뒷부분. 첫 화면은 파일 이름을 드러내지 않는다."""
    return "" if name == "index.html" else name


def write_default_lang_regions() -> None:
    for name, _ in NAV_ITEMS:
        path = ROOT / name
        paths = lang_paths(page_tail(name))
        text = path.read_text(encoding="utf-8")
        text = replace_region(text, "<!-- LANG:HEAD:START -->", "<!-- LANG:HEAD:END -->", lang_head_html(paths, "") + "\n" + visitor_head_html())
        text = replace_region(text, "<!-- LANG:NAV:START -->", "<!-- LANG:NAV:END -->", lang_nav_html(DEFAULT_LANG, paths, ""))
        path.write_text(text, encoding="utf-8")


def page_jsonld(lang: str, key: str, title: str, description: str, url: str) -> dict:
    html_lang = UI[lang]["html_lang"]
    if key != "home":
        kind = {"about": "AboutPage", "contact": "ContactPage"}.get(key, "WebPage")
        return {
            "@context": "https://schema.org", "@type": kind, "@id": url + "#webpage", "url": url,
            "name": title, "description": description, "inLanguage": html_lang,
            "isPartOf": {"@id": SITE_URL + "/#website"},
        }
    return {
        "@context": "https://schema.org", "@type": "Blog", "@id": url + "#blog", "url": url,
        "name": title, "description": description, "inLanguage": html_lang,
        "isPartOf": {"@id": SITE_URL + "/#website"},
    }


def unlink_missing_posts(text: str, slugs: set[str]) -> str:
    """이 언어로 공개되지 않은 글을 가리키는 예고 링크는 글자만 남긴다."""
    def repl(m: re.Match) -> str:
        return m.group(0) if m.group(1) in slugs else f'<span class="r-title">{m.group(2)}</span>'
    return re.sub(r'<a class="r-title" href="posts/([^"/]+)/">(.*?)</a>', repl, text)


def write_translated_pages(lang: str, posts: list[dict]) -> None:
    rel, home = "../", ""
    out_dir = ROOT / lang
    out_dir.mkdir(exist_ok=True)
    for name, key in NAV_ITEMS:
        meta, body = parse_front_matter((ROOT / "i18n" / lang / name).read_text(encoding="utf-8"))
        body = unlink_missing_posts(body.strip(), {p["url_slug"] for p in posts})
        if key == "home":
            body = fill_home(body, posts, lang)
        paths = lang_paths(page_tail(name))
        description = meta.get("description") or UI[lang]["description"]
        jsonld = json.dumps(
            page_jsonld(lang, key, meta["title"], description, SITE_URL + paths[lang]), ensure_ascii=False)
        head = head_html(
            lang=lang, paths=paths, title=meta["title"], description=description,
            canonical_path=paths[lang], rel=rel, home=home,
            extra_head=f'  <script type="application/ld+json">{jsonld}</script>\n',
        )
        script = f'<script src="{rel}assets/app.js" defer></script>\n' if key == "home" else ""
        (out_dir / name).write_text(
            f"{head}\n<body>\n{header_html(lang, paths, rel, home, current=key)}\n{body}\n"
            f"{footer_html(lang, home)}\n{script}</body>\n</html>\n",
            encoding="utf-8",
        )


def write_sitemap(by_lang: dict[str, list[dict]]) -> None:
    urls = []
    for lang in LANGS:
        posts = sorted(by_lang[lang], key=lambda p: p["dt"], reverse=True)
        base = f"{SITE_URL}/{lang_prefix(lang)}"
        urls.append((base, max([PAGES_UPDATED] + [p["date"] for p in posts])))
        urls += [(base + name, PAGES_UPDATED) for name, key in NAV_ITEMS if key != "home"]
        urls += [(p["url"], p["date"]) for p in posts]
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


def write_feed(posts: list[dict], lang: str = DEFAULT_LANG) -> None:
    ui = UI[lang]
    prefix = lang_prefix(lang)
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
        f"    <title>{SITE_NAME} — {esc(ui['tagline'])}</title>\n"
        f"    <link>{SITE_URL}/{prefix}</link>\n"
        f"    <description>{esc(ui['description'])}</description>\n"
        f"    <language>{ui['html_lang']}</language>\n"
        f'    <atom:link href="{SITE_URL}/{prefix}feed.xml" rel="self" type="application/rss+xml"/>\n'
        f"    <lastBuildDate>{latest}</lastBuildDate>\n"
        + "\n".join(items) + "\n"
        "  </channel>\n"
        "</rss>\n"
    )
    (ROOT / prefix / "feed.xml").write_text(xml, encoding="utf-8")


def cleanup_stale_pages(posts_dir: Path, published_slugs: set[str]) -> None:
    """초안으로 바뀌었거나 삭제된 글의 예전 공개 HTML을 치운다."""
    if not posts_dir.is_dir():
        return
    removed: list[str] = []
    for child in sorted(posts_dir.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if child.name in published_slugs or (posts_dir == POSTS_DIR and child.name in OTHER_LANGS):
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


def write_posts(lang: str, posts: list[dict]) -> None:
    posts_dir = ROOT / lang_prefix(lang) / "posts"
    for idx, post in enumerate(posts):
        prev_post = posts[idx - 1] if idx > 0 else None
        next_post = posts[idx + 1] if idx + 1 < len(posts) else None
        out_dir = posts_dir / post["slug"]
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(post_page_html(post, prev_post, next_post), encoding="utf-8")
        print(f"built {lang_prefix(lang)}posts/{post['slug']}/index.html  "
              f"({post['chars']}자, 약 {post['read_min']}분, 목차 {len(post['toc'])}개)")
    cleanup_stale_pages(posts_dir, {p["slug"] for p in posts})


def main() -> int:
    by_lang = load_all_posts()
    for lang, posts in by_lang.items():
        write_posts(lang, posts)
        if lang != DEFAULT_LANG:
            write_translated_pages(lang, posts)
        write_feed(posts, lang)
    write_index_cards(by_lang[DEFAULT_LANG])
    write_default_lang_regions()
    write_sitemap(by_lang)
    counts = " · ".join(f"{lang} {len(posts)}편" for lang, posts in by_lang.items())
    print(f"첫 화면 카드 · sitemap.xml · feed.xml 갱신 완료 ({counts})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
