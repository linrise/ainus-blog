# blog.ainus.dev

AI 자동화·맥북 서버 운영 연대기를 시간순(EP.01부터)으로 연재하는 정적 블로그입니다.
GitHub Pages(무료)로 서빙하며, 빌드 도구 없이 표준 라이브러리 파이썬 스크립트 두 개만 씁니다.

## 구조

- `index.html`, `about.html`, `privacy.html`, `contact.html`, `404.html` — 고정 페이지
- `posts/*.md` — 글 원본(프런트매터 포함)
- `posts/<slug>/index.html` — 빌드 결과 글 페이지 (커밋 대상)
- `assets/` — 스타일시트·최소 스크립트·이미지
- `scripts/build.py` — 마크다운 → HTML, 홈 카드·태그 필터·`sitemap.xml`·`feed.xml` 갱신
- `scripts/redact_check.py` — 비식별 검사(실패 시 푸시 금지)
- `templates/post-template.md` — 새 글 템플릿
- `CNAME`, `robots.txt`, `.nojekyll` — GitHub Pages·검색엔진 설정

## 새 글 추가

글은 **발행 전 승인 게이트**를 통과한 것만 `posts/`에 둡니다. 승인된 글만 `posts/<slug>.md`로 넣고 빌드·푸시합니다.

1. `templates/post-template.md`를 복사해 `posts/<slug>.md` 작성 (`episode: N`이 EP 번호가 됩니다)
2. `python3 scripts/redact_check.py` — 통과(exit 0) 확인
3. `python3 scripts/build.py` — 글 HTML, 홈 카드, `sitemap.xml`, `feed.xml` 재생성
4. `python3 scripts/redact_check.py` — 다시 통과 확인 후 커밋·푸시

## 비식별 규칙

`scripts/redact_check.py`가 다음 패턴을 차단합니다: 이메일, 전화번호, 도로명 주소, 사건번호, API 키·토큰·비밀값, AdSense 게시자 ID, 로컬 사용자 경로, 내부 IP, 금지된 이름·브랜드 토큰.

## 라이선스

글과 코드 모두 블로그 운영자가 작성했습니다. 인용 시 출처 링크를 남겨 주세요.
