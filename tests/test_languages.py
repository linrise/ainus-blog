"""4개국어 빌드 시험 (표준 라이브러리만 사용).

    python3 -m unittest discover -s tests

저장소를 임시 폴더에 복사해 진짜 빌드를 돌리고, 나온 파일을 읽어 확인한다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://blog.ainus.dev"
SLUG = "ep01-invitation-code"
OTHERS = ("en", "ru", "zh")
PAGES = ("index.html", "about.html", "contact.html", "privacy.html")
HTML_LANG = {"ko": "ko", "en": "en", "ru": "ru", "zh": "zh-Hans"}


class Page(HTMLParser):
    """시험에 필요한 것만 모으는 작은 해석기."""

    def __init__(self, text: str):
        super().__init__()
        self.lang = ""
        self.canonical = ""
        self.alternates: dict[str, str] = {}
        self.links: list[str] = []
        self.switch: dict[str, str] = {}
        self.current: list[str] = []
        self.head_scripts: list[str] = []
        self._in_head = False
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "head":
            self._in_head = True
        elif tag == "link":
            if a.get("rel") == "canonical":
                self.canonical = a["href"]
            elif a.get("rel") == "alternate" and a.get("hreflang"):
                self.alternates[a["hreflang"]] = a["href"]
            else:
                self.links.append(a.get("href", ""))
        elif tag == "script" and a.get("src"):
            self.links.append(a["src"])
            if self._in_head:
                self.head_scripts.append(a["src"])
        elif tag == "img":
            self.links.append(a.get("src", ""))
        elif tag == "a":
            self.links.append(a.get("href", ""))
            if a.get("data-lang"):
                self.switch[a["data-lang"]] = a["href"]
                if a.get("aria-current"):
                    self.current.append(a["data-lang"])

    def handle_endtag(self, tag):
        if tag == "head":
            self._in_head = False


class BuildCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="blog-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.site = self.tmp / "site"
        shutil.copytree(ROOT, self.site, ignore=shutil.ignore_patterns(".git", "__pycache__"))

    def build(self):
        r = subprocess.run([sys.executable, "scripts/build.py"], cwd=self.site,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def page(self, rel: str) -> Page:
        return Page((self.site / rel).read_text(encoding="utf-8"))

    def edit(self, rel: str, old: str, new: str):
        p = self.site / rel
        text = p.read_text(encoding="utf-8")
        self.assertIn(old, text)
        p.write_text(text.replace(old, new, 1), encoding="utf-8")


class TranslatedPages(BuildCase):
    def test_모든_언어에_글과_고정_페이지가_생긴다(self):
        self.build()
        for lang in OTHERS:
            for name in (*PAGES, f"posts/{SLUG}/index.html"):
                with self.subTest(lang=lang, page=name):
                    page = self.page(f"{lang}/{name}")
                    self.assertEqual(page.lang, HTML_LANG[lang])
                    path = name[: -len("index.html")] if name.endswith("index.html") else name
                    self.assertEqual(page.canonical, f"{SITE}/{lang}/{path}")

    def test_한국어_주소와_본문은_그대로다(self):
        before = (ROOT / f"posts/{SLUG}/index.html").read_text(encoding="utf-8")
        self.build()
        after = (self.site / f"posts/{SLUG}/index.html").read_text(encoding="utf-8")
        body = re.compile(r"<main.*?</main>", re.S)
        self.assertEqual(body.search(before).group(0), body.search(after).group(0))
        self.assertEqual(self.page(f"posts/{SLUG}/index.html").canonical, f"{SITE}/posts/{SLUG}/")

    def test_번역_페이지에_한국어_화면_글자가_남지_않는다(self):
        self.build()
        for lang in OTHERS:
            for name in (*PAGES, f"posts/{SLUG}/index.html"):
                text = (self.site / lang / name).read_text(encoding="utf-8")
                text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
                text = text.replace("한국어", "")  # 언어 메뉴의 자기 이름
                with self.subTest(lang=lang, page=name):
                    # 완성된 글자만 본다. 글자 모양을 말하는 'ㄱ'은 번역문에도 필요하다.
                    self.assertEqual(re.findall(r"[가-힣]+", text), [])

    def test_두_번_빌드해도_결과가_같다(self):
        self.build()
        first = {p.relative_to(self.site): p.read_bytes() for p in self.site.rglob("*") if p.is_file()}
        self.build()
        second = {p.relative_to(self.site): p.read_bytes() for p in self.site.rglob("*") if p.is_file()}
        self.assertEqual(first, second)


class LanguageLinks(BuildCase):
    def all_pages(self):
        yield from PAGES
        yield f"posts/{SLUG}/index.html"
        for lang in OTHERS:
            for name in PAGES:
                yield f"{lang}/{name}"
            yield f"{lang}/posts/{SLUG}/index.html"

    def test_모든_페이지가_네_언어를_서로_가리킨다(self):
        self.build()
        for rel in self.all_pages():
            page = self.page(rel)
            with self.subTest(page=rel):
                self.assertEqual(set(page.alternates), {"ko", "en", "ru", "zh-Hans", "x-default"})
                self.assertEqual(page.alternates["x-default"], page.alternates["ko"])
                self.assertIn(page.canonical, page.alternates.values())

    def test_언어_메뉴는_같은_글의_다른_언어로_간다(self):
        self.build()
        for rel in self.all_pages():
            page = self.page(rel)
            with self.subTest(page=rel):
                self.assertEqual(set(page.switch), {"ko", *OTHERS})
                for lang, href in page.switch.items():
                    target = urljoin(f"{SITE}/{rel}", href)
                    self.assertEqual(target, page.alternates[HTML_LANG[lang]])
                here = rel.split("/")[0] if rel.split("/")[0] in OTHERS else "ko"
                self.assertEqual(page.current, [here])

    def test_모든_페이지가_언어_스크립트를_한_번_부른다(self):
        self.build()
        for rel in self.all_pages():
            page = self.page(rel)
            with self.subTest(page=rel):
                self.assertEqual(len([s for s in page.head_scripts if s.endswith("assets/lang.js")]), 1)

    def test_안쪽_링크가_모두_진짜_파일로_간다(self):
        self.build()
        for rel in self.all_pages():
            for href in self.page(rel).links:
                url = urlparse(urljoin(f"{SITE}/{rel}", href))
                if url.netloc != "blog.ainus.dev" or url.scheme not in ("http", "https"):
                    continue
                path = unquote(url.path).lstrip("/")
                target = self.site / path
                if path == "" or path.endswith("/"):
                    target = target / "index.html"
                with self.subTest(page=rel, href=href):
                    self.assertTrue(target.is_file(), f"{rel} → {href}")

    def test_번역_페이지의_안쪽_링크는_그_언어에_머문다(self):
        self.build()
        for lang in OTHERS:
            for name in (*PAGES, f"posts/{SLUG}/index.html"):
                rel = f"{lang}/{name}"
                page = self.page(rel)
                for href in page.links:
                    if href in page.switch.values():
                        continue
                    url = urlparse(urljoin(f"{SITE}/{rel}", href))
                    if url.netloc != "blog.ainus.dev" or url.path.startswith("/assets/"):
                        continue
                    if name == "privacy.html" and url.path == "/privacy.html":
                        continue  # 원문 안내
                    with self.subTest(page=rel, href=href):
                        self.assertTrue(url.path.startswith(f"/{lang}/"), href)


class ChannelLinks(BuildCase):
    """네이버 도전만화 링크는 한국어 페이지에만, 인스타 링크는 언어별 자기 계정만 건다."""
    NAVER = "https://comic.naver.com/challenge/list?titleId=859803"
    IG = {
        "ko": "https://www.instagram.com/pickle.diary.kr/",
        "en": "https://www.instagram.com/pickle.diary.en/",
        "ru": "https://www.instagram.com/pickle.diary.ru/",
        "zh": "https://www.instagram.com/pickle.diary.cn/",
    }

    def all_pages(self):
        for name in (*PAGES, f"posts/{SLUG}/index.html", "posts/new-year-2027/index.html"):
            yield name
        for lang in OTHERS:
            for name in (*PAGES, f"posts/{SLUG}/index.html", "posts/new-year-2027/index.html"):
                yield f"{lang}/{name}"

    def test_네이버_도전만화_링크는_한국어_페이지에만_있다(self):
        self.build()
        for rel in self.all_pages():
            text = (self.site / rel).read_text(encoding="utf-8")
            with self.subTest(page=rel):
                if rel.split("/")[0] in OTHERS:
                    self.assertNotIn("titleId=859803", text)
                    self.assertNotIn("comic.naver.com", text)
                else:
                    self.assertIn(self.NAVER, text)

    def test_인스타그램_링크는_자기_언어_계정으로_간다(self):
        self.build()
        for rel in self.all_pages():
            lang = rel.split("/")[0] if rel.split("/")[0] in OTHERS else "ko"
            text = (self.site / rel).read_text(encoding="utf-8")
            with self.subTest(page=rel):
                self.assertIn(self.IG[lang], text)
                for other in set(self.IG.values()) - {self.IG[lang]}:
                    self.assertNotIn(other, text)


class Withholding(BuildCase):
    """공개하지 않기로 한 글이 다른 언어로 새어 나가지 않는다."""

    def assert_gone(self, lang: str):
        self.assertFalse((self.site / lang / "posts" / SLUG / "index.html").exists())
        self.assertNotIn(f"/{lang}/posts/{SLUG}/", (self.site / "sitemap.xml").read_text(encoding="utf-8"))
        self.assertNotIn(SLUG, (self.site / lang / "feed.xml").read_text(encoding="utf-8"))
        self.assertNotIn(f"posts/{SLUG}/", (self.site / lang / "index.html").read_text(encoding="utf-8"))

    def test_한국어를_초안으로_돌리면_번역도_내려간다(self):
        self.build()
        self.edit(f"posts/{SLUG}.md", "draft: false", "draft: true")
        self.build()
        for lang in OTHERS:
            with self.subTest(lang=lang):
                self.assert_gone(lang)

    def test_번역_하나만_초안이면_그_언어만_내려간다(self):
        self.build()
        self.edit(f"posts/ru/{SLUG}.md", "draft: false", "draft: true")
        self.build()
        self.assert_gone("ru")
        page = self.page(f"posts/{SLUG}/index.html")
        self.assertEqual(set(page.alternates), {"ko", "en", "zh-Hans", "x-default"})
        # 번역이 없는 언어를 고르면 그 언어의 첫 화면으로 간다
        self.assertEqual(urljoin(f"{SITE}/posts/{SLUG}/", page.switch["ru"]), f"{SITE}/ru/")

    def test_제목이나_본문이_빈_번역은_공개하지_않는다(self):
        for name, text in (("본문", '---\ntitle: "x"\ndate: 2026-12-30\ndraft: false\n---\n\n'),
                           ("제목", "---\ndate: 2026-12-30\ndraft: false\n---\n\nhello\n")):
            with self.subTest(빈_것=name):
                (self.site / f"posts/en/{SLUG}.md").write_text(text, encoding="utf-8")
                self.build()
                self.assert_gone("en")

    def test_원문이_없는_번역은_공개하지_않는다(self):
        src = (self.site / f"posts/en/{SLUG}.md").read_text(encoding="utf-8")
        (self.site / "posts/en/only-english.md").write_text(src, encoding="utf-8")
        self.build()
        self.assertFalse((self.site / "en/posts/only-english").exists())

    def test_번역_원고를_지우면_예전_페이지도_사라진다(self):
        self.build()
        (self.site / f"posts/en/{SLUG}.md").unlink()
        self.build()
        self.assert_gone("en")


class MachineFiles(BuildCase):
    def test_사이트맵에_네_언어가_모두_있다(self):
        self.build()
        root = ET.fromstring((self.site / "sitemap.xml").read_text(encoding="utf-8"))
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [e.text for e in root.findall("s:url/s:loc", ns)]
        self.assertEqual(len(locs), len(set(locs)))
        for prefix in ("", "en/", "ru/", "zh/"):
            for tail in ("", "about.html", "contact.html", "privacy.html", f"posts/{SLUG}/"):
                self.assertIn(f"{SITE}/{prefix}{tail}", locs)

    def test_언어마다_RSS가_있다(self):
        self.build()
        for prefix, lang in (("", "ko"), ("en/", "en"), ("ru/", "ru"), ("zh/", "zh-Hans")):
            root = ET.fromstring((self.site / f"{prefix}feed.xml").read_text(encoding="utf-8"))
            with self.subTest(lang=lang):
                self.assertEqual(root.findtext("channel/language"), lang)
                self.assertIn(f"{SITE}/{prefix}posts/{SLUG}/", [link.text for link in root.findall("channel/item/link")])

    def test_화면_글자는_모든_언어에_빠짐없이_있다(self):
        ui = json.loads((ROOT / "i18n/ui.json").read_text(encoding="utf-8"))
        self.assertEqual(list(ui), ["ko", *OTHERS])
        for lang in OTHERS:
            self.assertEqual(set(ui[lang]), set(ui["ko"]), lang)
            self.assertEqual(set(ui[lang]["nav"]), set(ui["ko"]["nav"]), lang)

    def test_번역문의_구조가_원문과_같다(self):
        def shape(path: Path) -> dict:
            text = path.read_text(encoding="utf-8")
            return {k: len(re.findall(p, text, re.M)) for k, p in
                    {"제목": r"^## ", "대사": r"^> ", "그림": r"^!\["}.items()}
        for src in (ROOT / "posts").glob("ep*.md"):
            for lang in OTHERS:
                tr = ROOT / "posts" / lang / src.name
                if tr.exists():
                    with self.subTest(lang=lang, post=src.name):
                        self.assertEqual(shape(tr), shape(src))

    def test_글자가_든_그림은_자기_언어_것을_쓴다(self):
        for lang in OTHERS:
            for md in (ROOT / "posts" / lang).glob("*.md"):
                for src in re.findall(r"/assets/uploads/[^\s)\"]+", md.read_text(encoding="utf-8")):
                    path = ROOT / src.lstrip("/")
                    own = path.with_name(f"{path.stem}.{lang}{path.suffix}")
                    with self.subTest(lang=lang, image=src):
                        self.assertTrue(path.is_file())
                        self.assertFalse(own.exists(), f"{own.name} 이 있는데 쓰지 않는다")


if __name__ == "__main__":
    unittest.main()
