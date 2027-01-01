"""인스타 4계정 자동 팬아웃 시험 (표준 라이브러리만 사용, 실제 HTTP 호출 없음).

    python3 -m unittest discover -s tests

- `state/published_episodes.json` 원장 시드(EP.01·EP.03)와 `meta.json` 스키마
- `ep01`·`ep03` 이 원장 때문에 건너뛰어지는지(멱등·중복 방지)
- mock `ep99` 의 dry-run 계획 출력
- 4개 언어 `ThreadPoolExecutor(max_workers=4)` 병렬 실행과 원자적 원장 저장
- 10장 폴백은 장수 제한 오류일 때만 일어나는지
- 토큰·인증 정보가 결과·repr 로 새지 않는지
"""
from __future__ import annotations

import importlib.util
import io
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "fanout_instagram.py"
LEDGER = ROOT / "state" / "published_episodes.json"
LANGS = ("kr", "ru", "en", "cn")

_spec = importlib.util.spec_from_file_location("fanout_instagram", SCRIPT)
fanout = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("fanout_instagram", fanout)
_spec.loader.exec_module(fanout)


def write_meta(root: Path, episode: str, slides: int = 12, langs=LANGS, **extra) -> Path:
    folder = root / "assets" / "uploads" / f"insta-{episode}"
    folder.mkdir(parents=True, exist_ok=True)
    meta = {
        "episode": episode,
        "slides": slides,
        "base_url": f"https://blog.ainus.dev/assets/uploads/insta-{episode}",
        **{f"ig_caption_{lang}": f"{episode} caption {lang}" for lang in langs},
        **extra,
    }
    path = folder / "meta.json"
    path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return path


def make_repo(tmp: str, episodes=("ep99",), slides: int = 12) -> Path:
    root = Path(tmp)
    (root / "state").mkdir(parents=True, exist_ok=True)
    shutil.copy(LEDGER, root / "state" / "published_episodes.json")
    for ep in episodes:
        write_meta(root, ep, slides=slides)
    return root


class FakeGraph:
    """urllib 대신 Graph API 응답을 흉내 낸다. 네트워크 호출은 없다."""

    def __init__(self, slide_limit: bool = False, fail_langs=None, barrier: threading.Barrier | None = None, delay: float = 0.0):
        self.slide_limit = slide_limit
        self.fail_langs = fail_langs or {}
        self.barrier = barrier
        self.delay = delay
        self.lock = threading.Lock()
        self.calls: list[tuple[str, str, dict]] = []
        self.item_seq = 0
        self.children: dict[str, list] = {}
        self.media: dict[str, str] = {}
        self.active = 0
        self.max_active = 0
        self._first_item_seen: set[str] = set()

    @staticmethod
    def _lang_for(ig_id: str) -> str | None:
        for lang, account in fanout.ACCOUNTS.items():
            if account == ig_id:
                return lang
        return None

    def request(self, method, path, params=None):
        params = dict(params or {})
        with self.lock:
            self.calls.append((method, path, params))
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                time.sleep(self.delay)
            return self._handle(method, path, params)
        finally:
            with self.lock:
                self.active -= 1

    def _handle(self, method, path, params):
        if method == "POST" and path.endswith("/media") and params.get("is_carousel_item") == "true":
            lang = self._lang_for(path.split("/")[0])
            with self.lock:
                self.item_seq += 1
                seq = self.item_seq
                first = lang not in self._first_item_seen
                self._first_item_seen.add(lang)
            if first and self.barrier is not None:
                self.barrier.wait(timeout=5)
            return 200, {"id": f"item-{lang}-{seq}"}
        if method == "POST" and path.endswith("/media") and params.get("media_type") == "CAROUSEL":
            lang = self._lang_for(path.split("/")[0])
            if lang in self.fail_langs:
                status, payload = self.fail_langs[lang]
                return status, payload
            children = params.get("children", "").split(",") if params.get("children") else []
            if self.slide_limit and len(children) > 10:
                return 400, {"error": {"code": 100, "error_subcode": 33, "message": "(#100) Param children: number of children must not exceed 10."}}
            with self.lock:
                self.children[lang] = children
            return 200, {"id": f"carousel-{lang}"}
        if method == "POST" and path.endswith("/media_publish"):
            creation = params.get("creation_id", "")
            lang = creation.split("-")[-1]
            with self.lock:
                media_id = f"media-{lang}-{len(self.media) + 1}"
                self.media[media_id] = lang
            return 200, {"id": media_id}
        if method == "GET" and (path.startswith("item-") or path.startswith("carousel-")):
            return 200, {"status_code": "FINISHED", "status": "ready"}
        if method == "GET" and path.startswith("media-"):
            lang = self.media.get(path, "kr")
            return 200, {
                "id": path,
                "permalink": f"https://www.instagram.com/p/TEST-{lang}/",
                "media_type": "CAROUSEL_ALBUM",
                "timestamp": "2027-01-02T00:00:00+0000",
                "children": {"data": [{"id": c} for c in self.children.get(lang, [])]},
            }
        return 404, {"error": {"message": f"unexpected {method} {path}"}}

    def count_item_creations(self, lang: str) -> int:
        account = fanout.ACCOUNTS[lang]
        return sum(
            1
            for method, path, params in self.calls
            if method == "POST" and path == f"{account}/media" and params.get("is_carousel_item") == "true"
        )

    def count_carousels(self, lang: str) -> int:
        account = fanout.ACCOUNTS[lang]
        return sum(
            1
            for method, path, params in self.calls
            if method == "POST" and path == f"{account}/media" and params.get("media_type") == "CAROUSEL"
        )


class LedgerSeedTest(unittest.TestCase):
    def setUp(self):
        self.ledger = json.loads(LEDGER.read_text(encoding="utf-8"))

    def test_schema_and_version(self):
        self.assertEqual(self.ledger["schema_version"], 1)
        self.assertTrue(self.ledger["updated_at"])
        self.assertIn("ep01", self.ledger["episodes"])
        self.assertIn("ep03", self.ledger["episodes"])

    def test_ep01_seed(self):
        ep = self.ledger["episodes"]["ep01"]
        self.assertIs(ep["blog"], True)
        expected = {
            "kr": ("https://www.instagram.com/p/Dhm7_B-GHPq/", "18033977999700140"),
            "ru": ("https://www.instagram.com/p/Dhm8JkwGEVy/", "18121923539167062"),
            "en": ("https://www.instagram.com/p/DhmzNfjj7qB/", "18061364492813187"),
            "cn": ("https://www.instagram.com/p/Dhm8eB0GF8i/", "18160875115493999"),
        }
        for lang, (permalink, media_id) in expected.items():
            with self.subTest(lang=lang):
                self.assertEqual(ep["instagram"][lang]["permalink"], permalink)
                self.assertEqual(ep["instagram"][lang]["media_id"], media_id)
                self.assertEqual(ep["instagram"][lang]["slides"], 10)
        self.assertIn("titleId=859803", ep["naver_challenge"]["url"])
        self.assertEqual(ep["naver_challenge"]["no"], 1)
        self.assertTrue(ep["updated_at"])

    def test_ep03_seed(self):
        ep = self.ledger["episodes"]["ep03"]
        self.assertEqual(ep["blog"]["url"], "https://blog.ainus.dev/posts/ep03-one-minute-inbox/")
        self.assertEqual(ep["blog"]["commit"], "763cde01")
        expected = {
            "kr": ("https://www.instagram.com/p/DhpWWA5gLCh/", "18403559707167560"),
            "ru": ("https://www.instagram.com/p/DhpWe9gHMaU/", "18135490123881543"),
            "en": ("https://www.instagram.com/p/DhpWnj1Eihf/", "18119960501155104"),
            "cn": ("https://www.instagram.com/p/DhpWvmwic_S/", "18117137276303801"),
        }
        for lang, (permalink, media_id) in expected.items():
            with self.subTest(lang=lang):
                self.assertEqual(ep["instagram"][lang]["permalink"], permalink)
                self.assertEqual(ep["instagram"][lang]["media_id"], media_id)
                self.assertEqual(ep["instagram"][lang]["slides"], 12)
        self.assertEqual(ep["naver_challenge"], "pending")
        self.assertTrue(ep["updated_at"])

    def test_every_seeded_pair_counts_as_published(self):
        for episode in ("ep01", "ep03"):
            for lang in LANGS:
                with self.subTest(episode=episode, lang=lang):
                    self.assertTrue(fanout.is_published(self.ledger, episode, lang))

    def test_unpublished_entries_are_not_published(self):
        for value in (None, "", "pending", {"status": "pending"}, {"status": "failed"}, {}, {"permalink": ""}):
            ledger = {"episodes": {"ep99": {"instagram": {"kr": value}}}}
            with self.subTest(value=value):
                self.assertFalse(fanout.is_published(ledger, "ep99", "kr"))
        ledger = {"episodes": {"ep99": {"instagram": {"kr": "https://www.instagram.com/p/X/"}}}}
        self.assertTrue(fanout.is_published(ledger, "ep99", "kr"))

    def test_repo_meta_files_match_ledger(self):
        for episode, slides in (("ep01", 10), ("ep03", 12)):
            meta_path = ROOT / "assets" / "uploads" / f"insta-{episode}" / "meta.json"
            with self.subTest(episode=episode):
                self.assertTrue(meta_path.is_file())
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                self.assertEqual(meta["episode"], episode)
                self.assertEqual(meta["slides"], slides)
                self.assertEqual(meta["base_url"], f"https://blog.ainus.dev/assets/uploads/insta-{episode}")
                for lang in LANGS:
                    self.assertTrue(meta[f"ig_caption_{lang}"].strip())

    def test_repo_metas_load_without_problems(self):
        episodes, problems = fanout.discover_episodes(ROOT)
        self.assertEqual(problems, [])
        self.assertEqual([m.episode for m in episodes], ["ep01", "ep03"])
        self.assertEqual({m.episode: m.slides for m in episodes}, {"ep01": 10, "ep03": 12})
        ep03 = [m for m in episodes if m.episode == "ep03"][0]
        self.assertEqual(ep03.fallback_indices, [1, 2, 3, 4, 5, 6, 7, 9, 11, 12])


class DryRunTest(unittest.TestCase):
    def test_real_repo_dry_run_skips_ep01_and_ep03(self):
        out = io.StringIO()
        summary = fanout.run(root=ROOT, dry_run=True, out=out)
        self.assertTrue(summary["dry_run"])
        self.assertEqual(summary["planned"], 0)
        self.assertEqual(summary["skipped"], 8)
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(summary["problems"], [])
        text = out.getvalue()
        for episode in ("ep01", "ep03"):
            for lang in LANGS:
                self.assertIn(f"[skip] {episode}/{lang}", text)
        self.assertNotIn("[plan]", text)

    def test_mock_ep99_dry_run_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp, episodes=("ep01", "ep03", "ep99"), slides=12)
            before = (root / "state" / "published_episodes.json").read_bytes()
            out = io.StringIO()
            summary = fanout.run(root=root, dry_run=True, out=out)
            text = out.getvalue()
            self.assertTrue(summary["dry_run"])
            self.assertEqual(summary["planned"], 4)
            self.assertEqual(summary["skipped"], 8)
            self.assertEqual(summary["failed"], 0)
            self.assertEqual(summary["problems"], [])
            for lang in LANGS:
                self.assertIn(f"[plan] ep99/{lang}", text)
                self.assertIn(f"[skip] ep01/{lang}", text)
                self.assertIn(f"[skip] ep03/{lang}", text)
            self.assertIn("12장 캐러셀", text)
            self.assertEqual((root / "state" / "published_episodes.json").read_bytes(), before)

    def test_missing_token_forces_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp)
            graph = FakeGraph()
            out = io.StringIO()
            summary = fanout.run(root=root, dry_run=False, token="", client=graph, out=out)
            self.assertTrue(summary["dry_run"])
            self.assertEqual(summary["planned"], 4)
            self.assertEqual(graph.calls, [])
            self.assertIn(fanout.TOKEN_ENV, out.getvalue())
            self.assertIn("dry-run", out.getvalue())

    def test_episode_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp, episodes=("ep01", "ep99"))
            out = io.StringIO()
            summary = fanout.run(root=root, episodes=["ep99"], dry_run=True, out=out)
            self.assertEqual(summary["planned"], 4)
            self.assertEqual(summary["skipped"], 0)
            out = io.StringIO()
            summary = fanout.run(root=root, episodes=["ep01"], dry_run=True, out=out)
            self.assertEqual(summary["planned"], 0)
            self.assertEqual(summary["skipped"], 4)
            self.assertEqual(summary["problems"], [])

    def test_unknown_episode_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp, episodes=("ep99",))
            out = io.StringIO()
            summary = fanout.run(root=root, episodes=["ep42"], dry_run=True, out=out)
            self.assertEqual(summary["planned"], 0)
            self.assertEqual(len(summary["problems"]), 1)
            self.assertIn("ep42", out.getvalue())

    def test_missing_caption_is_reported_and_others_planned(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp, episodes=())
            path = write_meta(root, "ep98", slides=10, langs=("kr", "en", "cn"))
            meta = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("ig_caption_ru", meta)
            out = io.StringIO()
            summary = fanout.run(root=root, dry_run=True, out=out)
            self.assertEqual(summary["planned"], 3)
            self.assertEqual(len(summary["problems"]), 1)
            self.assertIn("ig_caption_ru", out.getvalue())

    def test_meta_slides_detected_from_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp, episodes=())
            folder = root / "assets" / "uploads" / "insta-ep07"
            for lang in LANGS:
                (folder / lang).mkdir(parents=True)
                for i in range(1, 8):
                    (folder / lang / f"{i:02d}.jpg").write_bytes(b"fake")
            (folder / "meta.json").write_text(
                json.dumps({"ig_caption_kr": "a", "ig_caption_ru": "b", "ig_caption_en": "c", "ig_caption_cn": "d"}),
                encoding="utf-8",
            )
            episodes, problems = fanout.discover_episodes(root)
            self.assertEqual(problems, [])
            self.assertEqual(len(episodes), 1)
            self.assertEqual(episodes[0].episode, "ep07")
            self.assertEqual(episodes[0].slides, 7)

    def test_invalid_meta_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp, episodes=())
            write_meta(root, "ep97", slides=13)
            episodes, problems = fanout.discover_episodes(root)
            self.assertEqual(episodes, [])
            self.assertEqual(len(problems), 1)
            self.assertIn("slides", problems[0]["error"])

    def test_normalize_episode(self):
        cases = {"ep04": "ep04", "ep4": "ep04", "EP04": "ep04", "4": "ep04", "insta-ep04": "ep04", "": ""}
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(fanout.normalize_episode(raw), expected)


class LivePublishTest(unittest.TestCase):
    def test_parallel_publish_records_ledger_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp)
            state = root / "state" / "published_episodes.json"
            graph = FakeGraph(barrier=threading.Barrier(4, timeout=5), delay=0.01)
            out = io.StringIO()
            summary = fanout.run(root=root, token="fake-token-for-tests", client=graph, out=out)

            self.assertFalse(summary["dry_run"])
            self.assertEqual(summary["planned"], 4)
            self.assertEqual(summary["published"], 4)
            self.assertEqual(summary["failed"], 0)
            self.assertEqual(summary["skipped"], 0)
            self.assertEqual(graph.max_active, 4)
            for lang in LANGS:
                self.assertIn(f"[published] ep99/{lang} 12장", out.getvalue())
                self.assertEqual(len(graph.children[lang]), 12)

            ledger = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(set(ledger["episodes"]["ep99"]["instagram"]), set(LANGS))
            for lang in LANGS:
                entry = ledger["episodes"]["ep99"]["instagram"][lang]
                self.assertEqual(entry["permalink"], f"https://www.instagram.com/p/TEST-{lang}/")
                self.assertTrue(entry["media_id"].startswith("media-"))
                self.assertEqual(entry["slides"], 12)
                self.assertEqual(entry["media_type"], "CAROUSEL_ALBUM")
            self.assertEqual(ledger["schema_version"], 1)
            # 원자적 저장: 임시 파일이 남지 않는다.
            self.assertEqual(sorted(p.name for p in state.parent.iterdir()), ["published_episodes.json"])

    def test_second_run_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp)
            fanout.run(root=root, token="fake-token-for-tests", client=FakeGraph(), out=io.StringIO())
            again = FakeGraph()
            out = io.StringIO()
            summary = fanout.run(root=root, token="fake-token-for-tests", client=again, out=out)
            self.assertEqual(summary["planned"], 0)
            self.assertEqual(summary["published"], 0)
            self.assertEqual(summary["skipped"], 4)
            self.assertEqual(again.calls, [])
            self.assertIn("[skip] ep99/kr", out.getvalue())

    def test_fallback_to_ten_only_on_slide_limit_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp)
            write_meta(root, "ep99", slides=12, fallback_indices=[1, 2, 3, 4, 5, 6, 7, 9, 11, 12])
            graph = FakeGraph(slide_limit=True)
            out = io.StringIO()
            summary = fanout.run(root=root, token="fake-token-for-tests", client=graph, out=out)

            self.assertEqual(summary["published"], 4)
            self.assertEqual(summary["failed"], 0)
            for result in summary["results"]:
                with self.subTest(lang=result["lang"]):
                    self.assertTrue(result["fallback_used"])
                    self.assertEqual(result["slides"], 10)
                    self.assertEqual(result["children"], 10)
            self.assertEqual(graph.count_item_creations("kr"), 12 + 10)
            self.assertEqual(graph.count_carousels("kr"), 2)
            self.assertEqual(len(graph.children["kr"]), 10)
            self.assertIn("10장 폴백", out.getvalue())
            ledger = json.loads((root / "state" / "published_episodes.json").read_text(encoding="utf-8"))
            self.assertEqual(ledger["episodes"]["ep99"]["instagram"]["kr"]["slides"], 10)

    def test_non_size_error_does_not_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp)
            graph = FakeGraph(fail_langs={"ru": (400, {"error": {"code": 10, "message": "Application does not have permission"}})})
            out = io.StringIO()
            summary = fanout.run(root=root, token="fake-token-for-tests", client=graph, out=out)

            self.assertEqual(summary["published"], 3)
            self.assertEqual(summary["failed"], 1)
            self.assertEqual(graph.count_carousels("ru"), 1)
            self.assertEqual(graph.count_item_creations("ru"), 12)
            self.assertIn("[failed] ep99/ru", out.getvalue())
            ledger = json.loads((root / "state" / "published_episodes.json").read_text(encoding="utf-8"))
            self.assertNotIn("ru", ledger["episodes"]["ep99"]["instagram"])
            self.assertEqual(set(ledger["episodes"]["ep99"]["instagram"]), {"kr", "en", "cn"})

            # 실패한 언어만 다음 실행에서 다시 시도된다.
            retry = FakeGraph()
            summary2 = fanout.run(root=root, token="fake-token-for-tests", client=retry, out=io.StringIO())
            self.assertEqual(summary2["planned"], 1)
            self.assertEqual(summary2["published"], 1)
            self.assertEqual(summary2["results"][0]["lang"], "ru")
            ledger2 = json.loads((root / "state" / "published_episodes.json").read_text(encoding="utf-8"))
            self.assertEqual(set(ledger2["episodes"]["ep99"]["instagram"]), set(LANGS))

    def test_ten_slide_episode_never_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(tmp, slides=10)
            graph = FakeGraph(slide_limit=False)
            summary = fanout.run(root=root, token="fake-token-for-tests", client=graph, out=io.StringIO())
            self.assertEqual(summary["published"], 4)
            self.assertEqual(graph.count_carousels("kr"), 1)
            for result in summary["results"]:
                self.assertFalse(result["fallback_used"])
                self.assertEqual(result["slides"], 10)


class SafetyTest(unittest.TestCase):
    def test_slide_count_error_detection(self):
        self.assertTrue(fanout.is_slide_count_error({"error": {"message": "(#100) Param children: number of children must not exceed 10"}}))
        self.assertTrue(fanout.is_slide_count_error({"error": {"message": "Too many carousel items"}}))
        self.assertFalse(fanout.is_slide_count_error({"error": {"code": 10, "message": "Application does not have permission"}}))
        self.assertFalse(fanout.is_slide_count_error({"error": {"code": 190, "message": "Invalid OAuth access token"}}))

    def test_token_is_sanitized_and_hidden_from_repr(self):
        token = "fake-token-value-1234567890"
        client = fanout.GraphClient(token)
        self.assertNotIn(token, repr(client))
        self.assertNotIn("Authorization", repr(client))
        payload = {"error": {"message": f"bad credential {token} rejected"}}
        cleaned = json.dumps(fanout.GraphClient.sanitize(payload, token))
        self.assertNotIn(token, cleaned)
        self.assertIn("[redacted]", cleaned)

    def test_failed_result_never_contains_token(self):
        token = "fake-token-value-1234567890"

        class FailingClient:
            def request(self, method, path, params=None):
                payload = fanout.GraphClient.sanitize(
                    {"error": {"code": 190, "message": f"Invalid token {token}"}}, token
                )
                return 400, payload

        meta = fanout.parse_meta("insta-ep99", {
            "episode": "ep99",
            "slides": 10,
            "ig_caption_kr": "c", "ig_caption_ru": "c", "ig_caption_en": "c", "ig_caption_cn": "c",
        }, ROOT / "assets" / "uploads")
        result = fanout.publish_language(FailingClient(), meta, "kr")
        self.assertEqual(result["status"], "failed")
        self.assertNotIn(token, json.dumps(result, ensure_ascii=False))
        self.assertIn("[redacted]", result["error"])

    def test_ledger_rejects_unknown_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "published_episodes.json"
            path.write_text(json.dumps({"schema_version": 99, "episodes": {}}), encoding="utf-8")
            with self.assertRaises(fanout.LedgerError):
                fanout.load_ledger(path)


class RepoWiringTest(unittest.TestCase):
    def test_workflow_triggers_and_secret_handling(self):
        workflow = (ROOT / ".github" / "workflows" / "auto-fanout.yml").read_text(encoding="utf-8")
        self.assertIn('"assets/uploads/insta-ep*/meta.json"', workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("episode:", workflow)
        self.assertIn("dry_run:", workflow)
        self.assertIn("INSTAGRAM_SYSTEM_USER_TOKEN", workflow)
        self.assertIn("scripts/fanout_instagram.py --dry-run", workflow)
        self.assertIn("state/published_episodes.json", workflow)
        self.assertIn("git push origin HEAD:main", workflow)

    def test_docs_exist(self):
        doc = (ROOT / "docs" / "auto-fanout.md").read_text(encoding="utf-8")
        for needle in ("meta.json", "ig_caption_kr", "fallback_indices", "published_episodes.json",
                       "INSTAGRAM_SYSTEM_USER_TOKEN", "만들기"):
            with self.subTest(needle=needle):
                self.assertIn(needle, doc)


if __name__ == "__main__":
    unittest.main()
