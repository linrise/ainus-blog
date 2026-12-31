"""언어 자동 이동(assets/lang.js) 시험. node 로 진짜 스크립트를 돌린다.

순서: 직접 고른 언어 → 브라우저 언어 → 기기 시간대 → 영어
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHROME = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/143.0 Safari/537.36"
ALL = ("ko", "en", "ru", "zh")
HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const c = JSON.parse(process.argv[2]);
const code = {ko: "ko", en: "en", ru: "ru", zh: "zh-Hans"};
const path = l => (l === "ko" ? "/" : "/" + l + "/") + c.tail;
const links = c.available.map(l => ({hreflang: code[l], href: "https://blog.ainus.dev" + path(l)}));
links.push({hreflang: "x-default", href: "https://blog.ainus.dev" + path("ko")});
let moved = null, onClick = null;
const store = c.stored ? {"blog-lang": c.stored} : {};
const localStorage = {
  getItem: k => { if (c.storageBlocked) throw new Error("blocked"); return k in store ? store[k] : null; },
  setItem: (k, v) => { if (c.storageBlocked) throw new Error("blocked"); store[k] = v; },
};
const location = {origin: "https://blog.ainus.dev", pathname: path(c.page), search: c.search, hash: c.hash,
                  replace: u => { moved = u; }};
const document = {documentElement: {lang: code[c.page]}, referrer: c.referrer,
  querySelectorAll: () => links, addEventListener: (n, f) => { if (n === "click") onClick = f; }};
const ctx = {document, location, navigator: {languages: c.languages, language: c.languages[0], userAgent: c.ua}, URL,
  Intl: {DateTimeFormat: () => ({resolvedOptions: () => ({timeZone: c.zone})})}};
Object.defineProperty(ctx, "localStorage", {get() { if (c.storageBlocked) throw new Error("blocked"); return localStorage; }});
ctx.window = ctx;
vm.runInNewContext(fs.readFileSync(c.script, "utf8"), ctx);
if (c.click) onClick({target: {closest: () => ({getAttribute: () => c.click})}});
console.log(JSON.stringify({moved, stored: store["blog-lang"] || null}));
"""


@unittest.skipUnless(shutil.which("node"), "node 가 없어 건너뜀")
class AutoLanguage(unittest.TestCase):
    def run_js(self, **kw):
        case = {"page": "ko", "tail": "", "available": ALL, "languages": ["ko-KR"], "zone": "Asia/Seoul",
                "stored": None, "referrer": "", "search": "", "hash": "", "ua": CHROME,
                "storageBlocked": False, "click": None, "script": str(ROOT / "assets/lang.js"), **kw}
        r = subprocess.run(["node", "-e", HARNESS, "x", json.dumps(case)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_브라우저_언어를_먼저_본다(self):
        for languages, want in ((["ko-KR", "en-US"], None), (["en-US", "ko"], "/en/"), (["ru-RU", "en"], "/ru/"),
                                (["zh-CN"], "/zh/"), (["zh-TW", "en"], "/zh/"), (["zh-Hans-SG"], "/zh/"),
                                (["kk-KZ", "ru-RU", "en"], "/ru/"), (["fr-FR", "en-US"], "/en/")):
            with self.subTest(languages=languages):
                self.assertEqual(self.run_js(languages=languages)["moved"], want)

    def test_접속_위치가_달라도_브라우저_언어가_이긴다(self):
        # VPN 이나 여행으로 위치가 바뀌어도 언어 설정은 그대로다
        self.assertIsNone(self.run_js(languages=["ko-KR"], zone="America/New_York")["moved"])
        self.assertEqual(self.run_js(languages=["ru-RU"], zone="Asia/Seoul")["moved"], "/ru/")

    def test_아는_언어가_없으면_시간대로_고른다(self):
        for zone, want in (("Asia/Seoul", None), ("Asia/Almaty", "/ru/"), ("Europe/Moscow", "/ru/"),
                           ("Asia/Shanghai", "/zh/"), ("Asia/Taipei", "/zh/"), ("Asia/Tokyo", "/en/"),
                           ("Europe/Berlin", "/en/"), ("", "/en/")):
            with self.subTest(zone=zone):
                self.assertEqual(self.run_js(languages=["ja-JP"], zone=zone)["moved"], want)

    def test_직접_고른_언어가_가장_먼저다(self):
        self.assertIsNone(self.run_js(languages=["en-US"], stored="ko")["moved"])
        self.assertEqual(self.run_js(languages=["ko-KR"], stored="ru")["moved"], "/ru/")

    def test_언어_메뉴를_누르면_기억하고_자동_이동은_기억하지_않는다(self):
        self.assertEqual(self.run_js(page="en", languages=["en-US"], click="ko")["stored"], "ko")
        self.assertIsNone(self.run_js(languages=["en-US"])["stored"])

    def test_언어가_붙은_주소로_바로_온_사람은_옮기지_않는다(self):
        for page in ("en", "ru", "zh"):
            self.assertIsNone(self.run_js(page=page, languages=["ko-KR"])["moved"])
            self.assertIsNone(self.run_js(page=page, languages=["ko-KR"], stored="ko")["moved"])

    def test_블로그_안에서_누른_링크는_그대로_연다(self):
        self.assertIsNone(self.run_js(languages=["en-US"], tail="privacy.html",
                                      referrer="https://blog.ainus.dev/en/privacy.html")["moved"])
        self.assertEqual(self.run_js(languages=["en-US"], referrer="https://www.google.com/")["moved"], "/en/")

    def test_글_주소와_물음표와_샵_뒤를_지킨다(self):
        got = self.run_js(languages=["ru"], tail="posts/ep01-invitation-code/", search="?a=1", hash="#sec-3")
        self.assertEqual(got["moved"], "/ru/posts/ep01-invitation-code/?a=1#sec-3")

    def test_번역이_없는_언어로는_보내지_않는다(self):
        self.assertIsNone(self.run_js(languages=["ru-RU"], zone="Europe/Moscow", available=("ko",))["moved"])
        self.assertEqual(self.run_js(languages=["ru-RU", "en"], available=("ko", "en"))["moved"], "/en/")

    def test_검색_로봇은_옮기지_않는다(self):
        for ua in ("Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
                   "Mozilla/5.0 (compatible; Yeti/1.1; +https://naver.me/spd)",
                   "Mozilla/5.0 (compatible; YandexBot/3.0)", "Baiduspider/2.0"):
            with self.subTest(ua=ua):
                self.assertIsNone(self.run_js(languages=["en-US"], ua=ua)["moved"])

    def test_로봇처럼_보이는_진짜_사람은_옮긴다(self):
        for ua in (CHROME + " CUBOT X30", CHROME + " YaBrowser/25.1", CHROME + " baidubrowser",
                   CHROME + " KAKAOTALK 25.1", CHROME + " DaumApps/5"):
            with self.subTest(ua=ua):
                self.assertEqual(self.run_js(languages=["en-US"], ua=ua)["moved"], "/en/")

    def test_저장소가_막힌_브라우저에서도_움직인다(self):
        self.assertEqual(self.run_js(languages=["ru"], storageBlocked=True)["moved"], "/ru/")
        self.run_js(page="en", languages=["en"], storageBlocked=True, click="ko")


if __name__ == "__main__":
    unittest.main()
