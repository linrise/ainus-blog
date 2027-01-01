#!/usr/bin/env python3
"""blog.ainus.dev 비식별 검사기 (표준 라이브러리만 사용).

푸시하기 전에 반드시 실행합니다:
    python3 scripts/redact_check.py            # 저장소 전체 검사
    python3 scripts/redact_check.py posts/     # 특정 경로만 검사

다음이 하나라도 남아 있으면 파일:줄과 규칙 이름을 출력하고 exit 1로 끝납니다.
  - 이메일, 휴대폰·유선 전화번호, 도로명 주소
  - 사건번호(예: 2026형제12345, 2026가소1234)
  - API 키·토큰·비밀번호·개인키·JWT·AdSense 게시자 ID
  - 로컬 사용자 경로(/Users/…, /home/…), 내부 IP(10.x, 192.168.x, 100.64~127.x 등)
  - 실명·브랜드명·내부 이름 등 금지 토큰

검사기 자신의 정규식이 걸리지 않도록 scripts/ 디렉터리는 건너뜁니다.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "scripts", "__pycache__"}
TEXT_SUFFIXES = {".md", ".html", ".htm", ".xml", ".txt", ".css", ".js", ".json", ".yml", ".yaml", ".svg"}
EXTRA_FILES = {"CNAME"}

RULES: list[tuple[str, re.Pattern]] = [
    # --- 개인정보 -----------------------------------------------------------
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    ("phone_mobile_kr", re.compile(r"(?<!\d)01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)")),
    ("phone_landline_kr", re.compile(r"(?<!\d)0[2-6][0-9]?[-.\s]\d{3,4}[-.\s]\d{4}(?!\d)")),
    (
        "address_kr",
        re.compile(r"[가-힣]{2,}(?:대로|로)\s*\d+(?:-\d+)?\s*길?\s*\d+(?:-\d+)?|[가-힣]{2,}길\s*\d+(?:-\d+)?"),
    ),
    (
        "case_number_kr",
        re.compile(
            r"(?<![0-9A-Za-z])(?:19|20)\d{2}\s*[가-힣]{0,2}\s*"
            r"(?:형제|가소|가단|가합|고단|고합|고소|구단|구합|허|후|너|노|도|재|정|초|타)\s*\d{1,6}"
        ),
    ),
    # --- 비밀값·키·토큰 -----------------------------------------------------
    ("secret_sk", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}")),
    ("secret_github", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("secret_slack", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("secret_aws", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("secret_google_api", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b")),
    ("secret_private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("secret_jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b")),
    ("secret_bearer", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{16,}")),
    (
        "secret_query_param",
        re.compile(r"(?i)[?&](?:token|key|secret|password|passwd|sig|signature|hmac|apikey|api_key)=[A-Za-z0-9%_.-]{6,}"),
    ),
    ("adsense_pub_id", re.compile(r"ca-pub-\d{6,}")),
    ("hex_secret_40", re.compile(r"(?<![0-9a-fA-F])[0-9a-f]{40}(?![0-9a-fA-F])")),
    ("hex_secret_64", re.compile(r"(?<![0-9a-fA-F])[0-9a-f]{64}(?![0-9a-fA-F])")),
    # --- 내부 경로·IP -------------------------------------------------------
    ("local_path_unix", re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+")),
    ("local_path_windows", re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+")),
    ("local_path_mac_private", re.compile(r"/private/var/folders/")),
    ("ip_private_10", re.compile(r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")),
    ("ip_private_192", re.compile(r"\b192\.168\.\d{1,3}\.\d{1,3}\b")),
    ("ip_private_172", re.compile(r"\b172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b")),
    ("ip_tailscale_100", re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b")),
    # --- 금지 토큰 (실명·브랜드·내부 이름·주소 단서) -------------------------
    # 공개 저장소에 원문이 그대로 남지 않도록 비ASCII 글자는 \u 이스케이프로 적는다.
    (
        "banned_token",
        re.compile(
            "|".join(
                re.escape(tok)
                for tok in (
                    "\ucd5c\uc131\ubbfc",
                    "\uc544\uc774\ub108\uc2a4",
                    "AINUS",
                    "\ud0a4\uca14",
                    "\uc9f1\uad6c",
                    "\uc5f0\ud0c4",
                    "\ubc15\ud544\uc900",
                    "\uc1a1\uc601\uc6b1",
                    "\uc57c\ub098",
                    "@choiseongmin8",
                    "choiseongmin",
                    "ainusteam",
                    "ainus-support",
                    "support.ainus.dev",
                    "SOUL.md",
                    "CLONE.md",
                    "\uc11c\ub300\uad6c\ub85c",
                    "\uad6d\ucc44\ubcf4\uc0c1\ub85c",
                    "\ub300\uad6c \uc11c\uad6c",
                    "\uc6a9\uc774\ube44\uc778\ud6c4\uacfc",
                    "\ub300\uad6c\uc758\ub8cc\uc6d0",
                )
            )
        ),
    ),
]


# GL 연재 글에서만 허용하는 토큰(작품 캐릭터 이름). 다른 페이지와 다른 금지어는 그대로 막는다.
GL_CHAR_TOKEN = "\ud0a4\uca14"  # GL 캐릭터 이름
GL_POST_PAGE = re.compile(
    r"^(?:(?:en|ru|zh)/)?posts/gl[^/]+\.md$"             # 글 원본
    r"|^(?:(?:en|ru|zh)/)?posts/gl[^/]+/index\.html$"   # 빌드된 글 페이지
    r"|^ja/posts/gl[^/]+/index\.html$"                    # 일본어판 정적 글 페이지
)


def iter_files(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for base in paths:
        if base.is_file():
            files.append(base)
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file():
                continue
            if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts[:-1]):
                continue
            if p.suffix.lower() in TEXT_SUFFIXES or p.name in EXTRA_FILES:
                files.append(p)
    return files


def line_no(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def main(argv: list[str]) -> int:
    targets = [Path(a).resolve() for a in argv] if argv else [ROOT]
    files = iter_files(targets)
    findings: list[tuple[str, int, str, str]] = []
    scanned = 0

    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        scanned += 1
        rel = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        gl_post_page = bool(GL_POST_PAGE.match(rel.as_posix()))
        for name, rx in RULES:
            for m in rx.finditer(text):
                if gl_post_page and name == "banned_token" and m.group(0) == GL_CHAR_TOKEN:
                    continue
                snippet = m.group(0).replace("\n", " ")
                if len(snippet) > 70:
                    snippet = snippet[:67] + "..."
                findings.append((str(rel), line_no(text, m.start()), name, snippet))

    if findings:
        print(f"redact_check: 금지 패턴 {len(findings)}건 발견 (검사 파일 {scanned}개)")
        for rel, ln, name, snippet in findings:
            print(f"  ✗ {rel}:{ln} [{name}] {snippet}")
        print("푸시 금지 — 위 항목을 비식별 처리한 뒤 다시 실행하세요.")
        return 1

    print(f"✓ redact_check 통과 — 문제 0건 (검사 파일 {scanned}개)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
