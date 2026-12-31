"""방문자 집계와 검색 등록 태그 시험 (표준 라이브러리만 사용).

    python3 -m unittest discover -s tests

값은 i18n/site.json 한 곳에만 둔다. 여기 값은 모두 공개 페이지에 그대로 나가는 것이라 비밀값이 아니다.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys

from test_languages import OTHERS, PAGES, ROOT, SLUG, BuildCase

SETTINGS = "i18n/site.json"


class VisitorCount(BuildCase):
    def every_page(self):
        for lang in ("", *(f"{code}/" for code in OTHERS)):
            for name in (*PAGES, f"posts/{SLUG}/index.html"):
                yield f"{lang}{name}"

    def settings(self, **change) -> dict:
        path = self.site / SETTINGS
        data = {**json.loads(path.read_text(encoding="utf-8")), **change}
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return data

    def head(self, rel: str) -> str:
        return (self.site / rel).read_text(encoding="utf-8").split("</head>")[0]

    def test_모든_페이지에서_방문을_한_번씩만_센다(self):
        data = self.settings()
        self.build()
        for rel in self.every_page():
            head = self.head(rel)
            with self.subTest(page=rel):
                self.assertEqual(head.count("static.cloudflareinsights.com/beacon.min.js"), 1)
                self.assertEqual(head.count(data["cloudflare_token"]), 1)
                self.assertEqual(head.count(f"gtag/js?id={data['google_analytics_id']}"), 1)
                self.assertEqual(head.count(f"gtag('config', '{data['google_analytics_id']}')"), 1)
                self.assertEqual(head.count(data["google_verification"]), 1)

    def test_동의가_필요한_나라에서는_분석_쿠키를_먼저_끈다(self):
        data = self.settings()
        self.build()
        head = self.head("index.html")
        consent = re.search(r"gtag\('consent', 'default', (\{.*?\})\);", head)
        self.assertIsNotNone(consent)
        rule = json.loads(consent.group(1))
        self.assertEqual(rule.pop("region"), data["consent_regions"])
        self.assertTrue({"DE", "FR", "GB", "CH"} <= set(data["consent_regions"]))
        self.assertEqual(set(rule.values()), {"denied"})
        self.assertIn("analytics_storage", rule)
        self.assertLess(consent.start(), head.index("gtag('config'"))

    def test_네이버_소유_확인_파일이_있다(self):
        """네이버 확인 값은 40자라 비밀값 검사에 걸린다. 태그 대신 파일로 확인한다."""
        name = self.settings()["naver_file"]
        self.assertRegex(name, r"^naver[0-9a-f]{32}\.html$")
        self.assertEqual((ROOT / name).read_text(encoding="utf-8").strip(), f"naver-site-verification: {name}")

    def test_구글_소유_확인_파일이_있다(self):
        name = self.settings()["google_file"]
        self.assertEqual((ROOT / name).read_text(encoding="utf-8").strip(), f"google-site-verification: {name}")

    def test_아직_없는_값은_태그를_만들지_않는다(self):
        self.settings(naver_verification="", cloudflare_token="", google_analytics_id="")
        self.build()
        head = self.head("en/index.html")
        for word in ("naver-site-verification", "cloudflareinsights", "googletagmanager", "gtag("):
            with self.subTest(word=word):
                self.assertNotIn(word, head)

    def test_네이버_값을_넣으면_모든_페이지에_나온다(self):
        self.settings(naver_verification="0123456789abcdef0123456789abcdef01234567")
        self.build()
        for rel in self.every_page():
            with self.subTest(page=rel):
                self.assertEqual(self.head(rel).count('name="naver-site-verification" content="0123456789abcdef'), 1)

    def test_모양이_다른_값은_빌드를_멈춘다(self):
        for key in ("google_verification", "naver_verification", "google_analytics_id", "cloudflare_token"):
            with self.subTest(key=key):
                before = (self.site / SETTINGS).read_text(encoding="utf-8")
                self.settings(**{key: '"><script>alert(1)</script>'})
                done = subprocess.run([sys.executable, "scripts/build.py"], cwd=self.site, capture_output=True, text=True)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(key, done.stderr)
                (self.site / SETTINGS).write_text(before, encoding="utf-8")

    def test_개인정보_안내가_집계_도구를_밝힌다(self):
        self.build()
        for lang in ("", *(f"{code}/" for code in OTHERS)):
            text = (self.site / f"{lang}privacy.html").read_text(encoding="utf-8").split("<main")[1]
            with self.subTest(lang=lang or "ko"):
                self.assertIn("Cloudflare Web Analytics", text)
                self.assertRegex(text, r"Google (?:Analytics|애널리틱스)")
                self.assertIn("https://tools.google.com/dlpage/gaoptout", text)
                for gone in ("추적 스크립트를 사용하지 않습니다", "does not currently use its own analytics",
                             "не использует собственную аналитику", "没有使用自己的分析工具"):
                    self.assertNotIn(gone, text)
