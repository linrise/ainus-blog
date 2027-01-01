#!/usr/bin/env python3
"""인스타그램 4계정(@pickle.diary.{kr,ru,en,cn}) 병렬 자동 발행 스크립트 (표준 라이브러리만 사용).

`assets/uploads/insta-ep*/meta.json` 을 찾아 아직 발행하지 않은 (회차, 언어)만
Meta Graph API v23.0 으로 캐러셀 게시하고, 결과를 `state/published_episodes.json`
원장에 원자적으로 기록한다. 원장에 이미 발행으로 적힌 (회차, 언어)는 절대 다시
게시하지 않는다(멱등·중복 방지).

실행 예:
    python3 scripts/fanout_instagram.py --dry-run
    python3 scripts/fanout_instagram.py --dry-run --episode ep04
    INSTAGRAM_SYSTEM_USER_TOKEN=... python3 scripts/fanout_instagram.py --episode ep04

`--dry-run` 이거나 환경 변수 `INSTAGRAM_SYSTEM_USER_TOKEN` 이 비어 있으면
실제 게시 없이 계획만 출력한다.

환경 변수:
    INSTAGRAM_SYSTEM_USER_TOKEN  Meta 시스템 사용자 영구 토큰. 값은 절대 출력하지 않는다.

## meta.json 스키마 (`assets/uploads/insta-epXX/meta.json`)

    {
      "episode": "ep04",                      # 선택. 없으면 폴더 이름 insta-ep04 → ep04
      "slides": 12,                           # 1..12. 없으면 언어 폴더의 NN.jpg 개수로 추정
      "base_url": "https://blog.ainus.dev/assets/uploads/insta-ep04",
                                              # 선택. 기본값은 위 공개 주소 규칙
      "ig_caption_kr": "…",                   # 필수(언어별). 게시 캡션 원문
      "ig_caption_ru": "…",
      "ig_caption_en": "…",
      "ig_caption_cn": "…",
      "fallback_indices": [1,2,3,4,5,6,7,9,11,12],
                                              # 선택. 10장 제한 오류일 때 쓸 컷 번호(1부터).
                                              # 없으면 1..10
      "asset_dirs": {"kr": "kr"},             # 선택. 언어별 이미지 하위 폴더 이름 (기본 = 언어)
      "accounts": {"kr": "17841466704453438"} # 선택. 계정 ID 덮어쓰기 (기본은 아래 ACCOUNTS)
    }

이미지 주소는 `{base_url}/{asset_dirs[lang]}/{NN}.jpg` (NN 은 01부터 두 자리) 이다.
`title_*`·`naver_title`·`naver_author_note` 는 다른 파이프라인(도전만화)이 읽는
선택 필드이며 이 스크립트는 무시한다.

## 원장 스키마 (`state/published_episodes.json`, schema_version 1)

    {
      "schema_version": 1,
      "updated_at": "2027-01-01T08:45:00Z",
      "episodes": {
        "ep03": {
          "blog": {"url": "https://blog.ainus.dev/posts/…", "commit": "763cde01"},
          "instagram": {
            "kr": {"permalink": "https://www.instagram.com/p/…",
                   "media_id": "…", "media_type": "CAROUSEL_ALBUM",
                   "published_at": "2027-01-01T08:14:52+0000", "slides": 12}
          },
          "naver_challenge": "pending",
          "updated_at": "2027-01-01T08:45:00Z"
        }
      }
    }

`instagram.{lang}` 에 permalink 또는 media_id 가 있으면(문자열이면 permalink 로 보고)
이미 발행된 것으로 보고 건너뛴다. `status` 가 pending/failed/skipped 인 항목은
발행되지 않은 것으로 본다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE_RELPATH = Path("state") / "published_episodes.json"
UPLOADS_RELPATH = Path("assets") / "uploads"
LANGS = ("kr", "ru", "en", "cn")
ACCOUNTS = {
    "kr": "17841466704453438",
    "ru": "17841474769250208",
    "en": "17841464933510466",
    "cn": "17841435377210515",
}
GRAPH_HOST = "https://graph.facebook.com"
GRAPH_VERSION = "v23.0"
SITE_BASE = "https://blog.ainus.dev/assets/uploads"
MAX_SLIDES = 12
FALLBACK_SLIDES = 10
SCHEMA_VERSION = 1
TOKEN_ENV = "INSTAGRAM_SYSTEM_USER_TOKEN"

_SLIDE_HINTS = ("children", "carousel", "slide", "item")
_LIMIT_HINTS = ("too many", "limit", "maximum", "max ", "exceed", "more than", "up to")


class LedgerError(Exception):
    """원장 파일을 읽을 수 없거나 스키마가 다를 때."""


class MetaError(Exception):
    """meta.json 이 스키마에 맞지 않을 때."""


class GraphAPIError(Exception):
    """Graph API 호출 실패."""

    def __init__(self, stage: str, status: int, payload):
        self.stage = stage
        self.status = status
        self.payload = payload
        super().__init__(f"{stage} 실패 http={status} {error_brief(payload)}")


@dataclass
class EpisodeMeta:
    episode: str
    directory: str
    slides: int
    base_url: str
    captions: dict
    fallback_indices: list
    asset_dirs: dict
    accounts: dict

    def image_url(self, lang: str, index: int) -> str:
        folder = self.asset_dirs.get(lang, lang)
        return f"{self.base_url.rstrip('/')}/{folder}/{index:02d}.jpg"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def error_brief(payload) -> str:
    if isinstance(payload, dict):
        err = payload.get("error", payload)
        if isinstance(err, dict):
            return (
                f"code={err.get('code')} subcode={err.get('error_subcode')} "
                f"msg={str(err.get('message'))[:240]}"
            )
    return str(payload)[:240]


def is_slide_count_error(payload) -> bool:
    """캐러셀 장수 제한(예: 최대 10장) 오류인지 보수적으로 판별한다."""
    try:
        text = json.dumps(payload, ensure_ascii=False).lower()
    except (TypeError, ValueError):
        text = str(payload).lower()
    return any(k in text for k in _SLIDE_HINTS) and any(k in text for k in _LIMIT_HINTS)


# ---------------------------------------------------------------------------
# 원장
# ---------------------------------------------------------------------------


def new_ledger() -> dict:
    return {"schema_version": SCHEMA_VERSION, "updated_at": now_iso(), "episodes": {}}


def load_ledger(path) -> dict:
    path = Path(path)
    if not path.exists():
        return new_ledger()
    with path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise LedgerError("지원하지 않는 원장 schema_version 입니다")
    if not isinstance(data.get("episodes"), dict):
        raise LedgerError("원장 episodes 가 객체가 아닙니다")
    return data


def save_ledger_atomic(path, ledger: dict) -> None:
    """같은 폴더의 임시 파일에 쓰고 fsync 후 os.replace 로 원자적으로 바꾼다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(ledger, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def is_published(ledger: dict, episode: str, lang: str) -> bool:
    entry = ((ledger.get("episodes") or {}).get(episode) or {}).get("instagram") or {}
    value = entry.get(lang)
    if not value:
        return False
    if isinstance(value, str):
        return value.startswith("http")
    if isinstance(value, dict):
        if str(value.get("status", "")).lower() in ("pending", "failed", "skipped"):
            return False
        return bool(value.get("permalink") or value.get("media_id"))
    return bool(value)


def record_published(ledger: dict, result: dict) -> None:
    episode = ledger.setdefault("episodes", {}).setdefault(result["episode"], {})
    instagram = episode.setdefault("instagram", {})
    stamp = now_iso()
    instagram[result["lang"]] = {
        "permalink": result.get("permalink"),
        "media_id": result["media_id"],
        "media_type": result.get("media_type"),
        "published_at": result.get("published_at") or stamp,
        "slides": result.get("slides"),
    }
    episode["updated_at"] = stamp
    ledger["updated_at"] = stamp


# ---------------------------------------------------------------------------
# meta.json 탐색
# ---------------------------------------------------------------------------


def normalize_episode(value) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if text.startswith("insta-"):
        text = text[len("insta-"):]
    if text.startswith("ep"):
        text = text[2:]
    if text.isdigit():
        return f"ep{int(text):02d}"
    return "ep" + text


def parse_meta(directory: str, meta: dict, uploads_dir: Path) -> EpisodeMeta:
    episode = normalize_episode(meta.get("episode") or directory)
    if not re.fullmatch(r"ep\d{2,}", episode):
        raise MetaError(f"episode 값이 올바르지 않습니다: {meta.get('episode')!r}")
    base_url = str(meta.get("base_url") or f"{SITE_BASE}/{directory}").rstrip("/")
    if not base_url.startswith("https://"):
        raise MetaError("base_url 은 https:// 로 시작해야 합니다")

    asset_dirs_in = meta.get("asset_dirs") or {}
    if not isinstance(asset_dirs_in, dict):
        raise MetaError("asset_dirs 는 객체여야 합니다")
    asset_dirs = {lang: str(asset_dirs_in.get(lang, lang)) for lang in LANGS}

    slides = meta.get("slides")
    if slides is None:
        detected = 0
        for lang in LANGS:
            folder = uploads_dir / directory / asset_dirs[lang]
            if folder.is_dir():
                detected = max(detected, sum(1 for p in folder.glob("*.jpg") if p.stem.isdigit()))
        slides = detected
    try:
        slides = int(slides)
    except (TypeError, ValueError):
        raise MetaError(f"slides 값이 숫자가 아닙니다: {meta.get('slides')!r}")
    if not 1 <= slides <= MAX_SLIDES:
        raise MetaError(f"slides 는 1..{MAX_SLIDES} 이어야 합니다: {slides}")

    fallback = meta.get("fallback_indices")
    if fallback is None:
        fallback = list(range(1, FALLBACK_SLIDES + 1))
    if not isinstance(fallback, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in fallback):
        raise MetaError("fallback_indices 는 정수 배열이어야 합니다")
    fallback = [i for i in fallback if 1 <= i <= slides]
    if slides > FALLBACK_SLIDES and len(fallback) != FALLBACK_SLIDES:
        raise MetaError(f"fallback_indices 는 {FALLBACK_SLIDES}개여야 합니다 (현재 {len(fallback)}개)")

    captions = {}
    nested = meta.get("captions") if isinstance(meta.get("captions"), dict) else {}
    for lang in LANGS:
        caption = meta.get(f"ig_caption_{lang}")
        if caption is None:
            caption = nested.get(lang)
        if isinstance(caption, str) and caption.strip():
            captions[lang] = caption

    accounts = dict(ACCOUNTS)
    for lang, account in (meta.get("accounts") or {}).items():
        if lang in LANGS and account:
            accounts[lang] = str(account)

    return EpisodeMeta(
        episode=episode,
        directory=directory,
        slides=slides,
        base_url=base_url,
        captions=captions,
        fallback_indices=fallback,
        asset_dirs=asset_dirs,
        accounts=accounts,
    )


def discover_episodes(root) -> tuple[list, list]:
    """`assets/uploads/insta-ep*/meta.json` 을 읽어 (회차 목록, 문제 목록) 을 돌려준다."""
    root = Path(root)
    uploads = root / UPLOADS_RELPATH
    episodes, problems = [], []
    if not uploads.is_dir():
        return episodes, problems
    seen = {}
    for meta_path in sorted(uploads.glob("insta-ep*/meta.json")):
        directory = meta_path.parent.name
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if not isinstance(meta, dict):
                raise MetaError("meta.json 최상위가 객체가 아닙니다")
            parsed = parse_meta(directory, meta, uploads)
        except (MetaError, json.JSONDecodeError, OSError) as exc:
            problems.append({"dir": meta_path.relative_to(root).as_posix(), "error": str(exc)})
            continue
        if parsed.episode in seen:
            problems.append(
                {
                    "dir": meta_path.relative_to(root).as_posix(),
                    "error": f"episode {parsed.episode} 가 이미 {seen[parsed.episode]} 에 있습니다",
                }
            )
            continue
        seen[parsed.episode] = meta_path.relative_to(root).as_posix()
        episodes.append(parsed)
    return episodes, problems


def build_plan(ledger: dict, episodes: list, selected=None) -> tuple[list, list, list]:
    """(발행 예정 목록, 건너뜀 목록, 문제 목록) 을 만든다."""
    planned, skipped, problems = [], [], []
    wants = [normalize_episode(s) for s in (selected or []) if str(s).strip()]
    if wants:
        known = {m.episode for m in episodes}
        for want in wants:
            if want not in known:
                problems.append({"episode": want, "error": "meta.json 이 있는 회차를 찾지 못했습니다"})
        targets = [m for m in episodes if m.episode in wants]
    else:
        targets = list(episodes)

    for meta in targets:
        for lang in LANGS:
            if lang not in meta.accounts:
                continue
            if is_published(ledger, meta.episode, lang):
                skipped.append({"episode": meta.episode, "lang": lang, "reason": "already published"})
                continue
            if not meta.captions.get(lang):
                problems.append({"episode": meta.episode, "lang": lang, "error": f"ig_caption_{lang} 없음"})
                continue
            planned.append({"episode": meta.episode, "lang": lang})
    return planned, skipped, problems


# ---------------------------------------------------------------------------
# Meta Graph API
# ---------------------------------------------------------------------------


class GraphClient:
    """urllib 기반 Graph API 클라이언트. 토큰과 인증 헤더는 절대 출력하지 않는다."""

    def __init__(self, token: str, api_version: str = GRAPH_VERSION, host: str = GRAPH_HOST, timeout: float = 60.0):
        if not token:
            raise ValueError("token 이 필요합니다")
        self._token = token
        self.api_version = api_version
        self.host = host.rstrip("/")
        self.timeout = timeout

    def __repr__(self) -> str:  # 토큰이 repr 로 새지 않게
        return f"GraphClient(host={self.host!r}, version={self.api_version!r})"

    @staticmethod
    def sanitize(obj, token: str):
        """응답·오류 문구에 토큰 문자열이 섞여 있으면 지운다."""
        if isinstance(obj, str):
            return obj.replace(token, "[redacted]") if token else obj
        if isinstance(obj, dict):
            return {k: GraphClient.sanitize(v, token) for k, v in obj.items()}
        if isinstance(obj, list):
            return [GraphClient.sanitize(v, token) for v in obj]
        return obj

    def request(self, method: str, path: str, params=None) -> tuple[int, dict]:
        url = f"{self.host}/{self.api_version}/{str(path).lstrip('/')}"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "User-Agent": "ainus-blog-fanout",
        }
        data = None
        if method == "GET":
            if params:
                url += "?" + urllib.parse.urlencode(params)
        else:
            data = urllib.parse.urlencode(params or {}).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                return resp.status, self.sanitize(payload, self._token)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            try:
                payload = json.loads(body)
            except (ValueError, TypeError):
                payload = {"error": {"message": body[:400]}}
            return exc.code, self.sanitize(payload, self._token)
        except Exception as exc:  # 네트워크·시간초과
            return 0, {"error": {"message": self.sanitize(str(exc), self._token)}}


def wait_container(client, container_id: str, sleep=time.sleep, interval: float = 2.0, timeout: float = 180.0) -> bool:
    started = time.monotonic()
    last = None
    while time.monotonic() - started < timeout:
        status, resp = client.request("GET", container_id, {"fields": "status_code,status"})
        if status != 200:
            raise GraphAPIError("container-status", status, resp)
        last = resp.get("status_code")
        if last == "FINISHED":
            return True
        if last in ("ERROR", "EXPIRED"):
            raise GraphAPIError("container-status", status, resp)
        sleep(interval)
    raise GraphAPIError("container-timeout", 0, {"error": {"message": f"timeout last={last}"}})


def attempt_carousel(client, meta: EpisodeMeta, lang: str, caption: str, indices: list, sleep) -> tuple:
    """(media_id 또는 None, stage, http, payload) 를 돌려준다."""
    ig_id = meta.accounts[lang]
    item_ids = []
    for index in indices:
        status, resp = client.request(
            "POST",
            f"{ig_id}/media",
            {"image_url": meta.image_url(lang, index), "is_carousel_item": "true"},
        )
        if status != 200 or "id" not in resp:
            return None, "item", status, resp
        item_ids.append(resp["id"])
    for item_id in item_ids:
        wait_container(client, item_id, sleep=sleep)
    status, resp = client.request(
        "POST",
        f"{ig_id}/media",
        {"media_type": "CAROUSEL", "children": ",".join(item_ids), "caption": caption},
    )
    if status != 200 or "id" not in resp:
        return None, "carousel", status, resp
    carousel_id = resp["id"]
    wait_container(client, carousel_id, sleep=sleep)
    status, resp = client.request("POST", f"{ig_id}/media_publish", {"creation_id": carousel_id})
    if status != 200 or "id" not in resp:
        return None, "publish", status, resp
    return resp["id"], "publish", status, resp


def publish_language(client, meta: EpisodeMeta, lang: str, sleep=time.sleep) -> dict:
    """한 언어 계정에 캐러셀을 게시한다. 12장 우선, 장수 제한 오류일 때만 10장 폴백."""
    base = {"episode": meta.episode, "lang": lang, "account_id": meta.accounts.get(lang)}
    caption = meta.captions.get(lang, "")
    if not caption:
        return {**base, "status": "failed", "stage": "meta", "error": f"ig_caption_{lang} 없음"}

    def run_attempt(indices):
        try:
            media_id, stage, status, payload = attempt_carousel(client, meta, lang, caption, list(indices), sleep)
        except GraphAPIError as exc:
            return None, exc.stage, exc.status, exc.payload
        return media_id, stage, status, payload

    full = list(range(1, meta.slides + 1))
    media_id, stage, status, payload = run_attempt(full)
    used = full
    fallback_used = False

    if not media_id and len(full) > FALLBACK_SLIDES and is_slide_count_error(payload):
        used = list(meta.fallback_indices)
        fallback_used = True
        media_id, stage, status, payload = run_attempt(used)

    if not media_id:
        return {
            **base,
            "status": "failed",
            "stage": stage,
            "http": status,
            "error": error_brief(payload),
            "slides_requested": len(used),
            "fallback_used": fallback_used,
        }

    permalink = media_type = timestamp = None
    children = None
    for _ in range(10):
        status, resp = client.request(
            "GET", media_id, {"fields": "id,permalink,media_type,timestamp,children.limit(25)"}
        )
        if status == 200 and resp.get("permalink"):
            permalink = resp.get("permalink")
            media_type = resp.get("media_type")
            timestamp = resp.get("timestamp")
            if isinstance(resp.get("children"), dict):
                children = len(resp["children"].get("data", []))
            break
        sleep(2.0)

    return {
        **base,
        "status": "published",
        "media_id": media_id,
        "permalink": permalink,
        "media_type": media_type,
        "published_at": timestamp,
        "slides": len(used),
        "children": children,
        "fallback_used": fallback_used,
    }


def publish_episode(client, meta: EpisodeMeta, langs: list, ledger: dict, state_path, sleep=time.sleep, max_workers: int = 4) -> list:
    """한 회차의 여러 언어를 ThreadPoolExecutor 로 병렬 게시하고, 언어가 끝날 때마다 원장을 원자적으로 저장한다."""
    results = []
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="fanout") as pool:
        futures = {pool.submit(publish_language, client, meta, lang, sleep): lang for lang in langs}
        for future in as_completed(futures):
            lang = futures[future]
            try:
                result = future.result()
            except Exception as exc:  # noqa: BLE001 - 한 언어 실패가 다른 언어를 막지 않게
                result = {"episode": meta.episode, "lang": lang, "status": "failed", "stage": "exception", "error": str(exc)[:300]}
            results.append(result)
            if result.get("status") == "published":
                record_published(ledger, result)
                save_ledger_atomic(state_path, ledger)
    order = {lang: i for i, lang in enumerate(LANGS)}
    results.sort(key=lambda r: order.get(r["lang"], 99))
    return results


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------


def run(root=None, state_path=None, episodes=None, dry_run: bool = False, token=None, client=None, out=None, sleep=time.sleep, max_workers: int = 4) -> dict:
    root = Path(root) if root else ROOT
    state_path = Path(state_path) if state_path else root / STATE_RELPATH
    out = out if out is not None else sys.stdout
    if token is None:
        token = os.environ.get(TOKEN_ENV, "").strip()

    def emit(line: str = "") -> None:
        print(line, file=out, flush=True)

    summary = {
        "dry_run": False,
        "planned": 0,
        "published": 0,
        "skipped": 0,
        "failed": 0,
        "episodes": [],
        "results": [],
        "problems": [],
    }

    try:
        ledger = load_ledger(state_path)
    except (LedgerError, json.JSONDecodeError, OSError) as exc:
        summary["problems"].append({"error": f"원장을 읽지 못했습니다: {exc}"})
        emit(f"[error] 원장을 읽지 못했습니다: {exc}")
        return summary

    metas, problems = discover_episodes(root)
    summary["problems"].extend(problems)
    for problem in problems:
        emit(f"[meta-error] {problem['dir']}: {problem['error']}")

    planned, skipped, plan_problems = build_plan(ledger, metas, episodes)
    summary["problems"].extend(plan_problems)
    for problem in plan_problems:
        where = problem.get("episode", "")
        if problem.get("lang"):
            where += "/" + problem["lang"]
        emit(f"[meta-error] {where}: {problem['error']}")

    meta_by_episode = {m.episode: m for m in metas}
    summary["planned"] = len(planned)
    summary["skipped"] = len(skipped)
    summary["episodes"] = sorted({i["episode"] for i in planned} | {s["episode"] for s in skipped})

    for item in skipped:
        emit(f"[skip] {item['episode']}/{item['lang']} — 이미 발행됨 (원장 기록)")

    effective_dry = bool(dry_run) or not token
    summary["dry_run"] = effective_dry
    if effective_dry and not dry_run:
        emit(f"[notice] {TOKEN_ENV} 이 없어 dry-run 으로만 실행합니다 (실제 게시 없음).")

    if effective_dry:
        emit("== dry-run: 발행 계획 ==")
        for item in planned:
            meta = meta_by_episode[item["episode"]]
            first = meta.image_url(item["lang"], 1)
            emit(
                f"[plan] {meta.episode}/{item['lang']} — {meta.slides}장 캐러셀 → 계정 {meta.accounts[item['lang']]} ({first} …)"
            )
        emit(f"dry-run 요약: 계획 {summary['planned']}건, 건너뜀 {summary['skipped']}건, 문제 {len(summary['problems'])}건")
        return summary

    api = client or GraphClient(token)
    for episode in sorted({item["episode"] for item in planned}):
        meta = meta_by_episode[episode]
        langs = [item["lang"] for item in planned if item["episode"] == episode]
        emit(f"[{episode}] {len(langs)}개 언어 병렬 발행 시작: {', '.join(langs)}")
        results = publish_episode(api, meta, langs, ledger, state_path, sleep=sleep, max_workers=max_workers)
        for result in results:
            summary["results"].append(result)
            if result.get("status") == "published":
                summary["published"] += 1
                note = " [10장 폴백]" if result.get("fallback_used") else ""
                emit(
                    f"[published] {episode}/{result['lang']} {result.get('slides')}장 → {result.get('permalink')} "
                    f"(media_id {result.get('media_id')}){note}"
                )
            else:
                summary["failed"] += 1
                emit(
                    f"[failed] {episode}/{result['lang']} stage={result.get('stage')} "
                    f"http={result.get('http')} {result.get('error')}"
                )
    emit(
        f"발행 요약: 계획 {summary['planned']}건, 발행 {summary['published']}건, "
        f"건너뜀 {summary['skipped']}건, 실패 {summary['failed']}건"
    )
    return summary


def main(argv=None, out=None) -> int:
    parser = argparse.ArgumentParser(description="인스타그램 4계정 병렬 자동 발행 (원장 중복 방지)")
    parser.add_argument("--dry-run", action="store_true", help=f"계획만 출력하고 게시하지 않는다 ({TOKEN_ENV} 이 없으면 자동)")
    parser.add_argument("--episode", action="append", default=[], metavar="EP", help="특정 회차만 처리 (예: ep04, 여러 번 가능)")
    parser.add_argument("--state", default=None, help="원장 경로 (기본: state/published_episodes.json)")
    args = parser.parse_args(argv)

    summary = run(state_path=args.state, episodes=args.episode, dry_run=args.dry_run, out=out)
    if out is None:
        print(
            "SUMMARY "
            + json.dumps(
                {key: summary[key] for key in ("dry_run", "planned", "published", "skipped", "failed")},
                ensure_ascii=False,
            )
        )
    if summary["failed"] or summary["problems"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
