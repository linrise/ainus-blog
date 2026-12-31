# blog.ainus.dev

AI 자동화·맥북 서버 운영 연대기를 시간순(EP.01부터)으로 연재하는 정적 블로그입니다.
GitHub Pages(무료)로 서빙하며, 빌드 도구 없이 표준 라이브러리 파이썬 스크립트 두 개만 씁니다.

## 구조

- `index.html`, `about.html`, `privacy.html`, `contact.html`, `404.html` — 고정 페이지(각 페이지별 title·description·canonical·OG/Twitter Card·JSON-LD 포함)
- `posts/*.md` — 글 원본(프런트매터 포함, `draft: true`는 비공개)
- `posts/<slug>/index.html` — 빌드 결과 글 페이지 (커밋 대상)
- `posts/en|ru|zh/*.md` — 번역 원고, `i18n/` — 언어별 화면 글자(`ui.json`)와 고정 페이지 번역
- `en/`, `ru/`, `zh/` — 빌드 결과 번역 페이지 (손으로 고치지 않는다)
- `admin/` — **Sveltia CMS 관리자 화면**(`/admin/`)과 설정(`config.yml`), 사용 안내(`README.md`)
- `assets/` — 스타일시트·최소 스크립트
- `assets/uploads/` — CMS에서 올린 이미지(대표 이미지·웹툰 컷) 저장소
- `scripts/build.py` — 마크다운 → HTML(SEO 메타·JSON-LD 포함), 홈 카드·태그 필터·`sitemap.xml`·`feed.xml` 갱신
- `scripts/redact_check.py` — 비식별 검사(실패 시 푸시 금지)
- `tests/` — 빌드·언어 이동 시험(`python3 -m unittest discover -s tests`)
- `.github/workflows/build.yml` — 글·이미지가 바뀔 때만 도는 최소 빌드 워크플로
- `templates/post-template.md` — 새 글 템플릿
- `i18n/site.json` — 검색 등록 확인 값과 방문자 집계 값(공개 값). 비우면 그 태그를 만들지 않는다
- `robots.txt`, `CNAME`, `.nojekyll` — GitHub Pages·검색엔진 설정 (`robots.txt`는 `/admin/` 크롤링 차단, `sitemap.xml` 안내)

## 관리자 화면에서 글쓰기 (`https://blog.ainus.dev/admin/`)

GitHub 저장소에 직접 커밋하는 무료 Git 기반 CMS(**Sveltia CMS**, Decap 호환)입니다.
별도 서버나 OAuth 프록시 없이 **GitHub 세밀한(fine-grained) 개인 액세스 토큰**으로 로그인하므로 **비용은 0원**입니다.

1. GitHub에서 `linrise/ainus-blog` 저장소 하나에만 권한을 준 이 저장소 전용 토큰을 만듭니다.
   - Repository permissions: **Contents → Read and write** (Metadata는 자동으로 포함)
   - Pull requests 권한은 필요 없습니다.
2. `https://blog.ainus.dev/admin/` → **Sign In with Token** → 토큰 붙여넣기 (한 번만 하면 브라우저에 저장됩니다).
3. **연재 글 → 새 글**에서 제목·발행일·EP 번호·요약·태그·대표 이미지·본문을 쓰고 저장합니다.
   - 새 글은 `초안(draft)` 스위치가 기본으로 켜져 있어 사이트에 나오지 않습니다.
   - 공개하려면 `초안`을 끄고 저장하면, GitHub Actions가 빌드해 1~2분 안에 배포됩니다.
4. 이미지는 `assets/uploads/`에 올라가고, 대표 이미지는 글 상단 이미지·`og:image`·구조화 데이터에 함께 쓰입니다.

자세한 토큰 발급 절차와 주의 사항은 [`admin/README.md`](admin/README.md)에 있습니다.

> **공개 저장소 주의:** CMS가 저장하는 초안은 사이트에는 나오지 않지만 GitHub 저장소에는 남습니다. 실명·연락처·토큰 같은 민감 정보는 초안에도 쓰지 마세요.

## 새 글 추가 (명령줄로 할 때)

1. `templates/post-template.md`를 복사해 `posts/<slug>.md` 작성 (`episode: N`이 EP 번호, 공개하려면 `draft: false`)
2. `python3 scripts/redact_check.py` — 통과(exit 0) 확인
3. `python3 -m unittest discover -s tests` — 시험 통과 확인
4. `python3 scripts/build.py` — 글 HTML, 홈 카드, `sitemap.xml`, `feed.xml` 재생성 (`draft: true` 글은 제외)
5. `python3 scripts/redact_check.py` — 다시 통과 확인 후 커밋·푸시

글·업로드 파일이 `main`에 푸시되면 `.github/workflows/build.yml`이 자동으로 비식별 검사 → 시험 → 빌드 → 결과 커밋(`[skip ci]`)까지 수행합니다. Actions 실행 횟수를 줄이려고 `posts/**/*.md`, `i18n/**`, `assets/uploads/**`, 스크립트·시험·워크플로 변경에만 반응합니다.

## 4개국어 (한국어 · English · Русский · 中文)

- 한국어가 원문이고 주소는 예전 그대로입니다. 번역은 `/en/`, `/ru/`, `/zh/` 아래에 있습니다.
- 번역 원고는 원문과 **같은 파일 이름**으로 `posts/<언어>/<slug>.md`에 둡니다.
- 번역은 원문이 공개돼 있고, 번역 자신도 `draft: false`이며, 제목과 본문이 있을 때만 나옵니다. 원문을 초안으로 돌리면 번역도 함께 내려갑니다.
- 고정 페이지(소개·문의·개인정보)의 한국어를 고치면 `i18n/<언어>/`의 번역도 함께 고칩니다.
- 언어 자동 이동(`assets/lang.js`)은 언어가 붙지 않은 주소에서만 합니다.
  순서는 직접 고른 언어 → 브라우저 언어 → 기기 시간대 → 영어입니다. 검색 로봇은 옮기지 않습니다.

## SEO

- 페이지마다 고유한 `<title>`·`<meta name="description">`·`<link rel="canonical">`·`<meta name="robots" content="index, follow">`
- Open Graph(`og:type`, `og:site_name`, `og:title`, `og:description`, `og:url`, 언어별 `og:locale`, 대표 이미지가 있으면 `og:image`·`og:image:alt`)와 Twitter Card(이미지가 있으면 `summary_large_image`, 없으면 `summary`)
- 구조화 데이터(`application/ld+json`): 홈은 `WebSite`+`Blog`, 글은 `BlogPosting`+`BreadcrumbList`(작성자·발행자는 실명 없이 사이트 이름만 사용), 소개·개인정보·문의는 `WebPage` 계열
- 언어별 주소는 `hreflang`(`ko`, `en`, `ru`, `zh-Hans`, `x-default`)으로 서로 가리킵니다
- `sitemap.xml`·`feed.xml`(언어마다 하나)은 발행 글만 포함하고 `/admin/`은 제외, `robots.txt`는 크롤링 허용 + `/admin/` 차단
- `/admin/`은 `noindex, nofollow`

## 비식별 규칙

`scripts/redact_check.py`가 다음 패턴을 차단합니다: 이메일, 전화번호, 도로명 주소, 사건번호, API 키·토큰·비밀값, AdSense 게시자 ID, 로컬 사용자 경로, 내부 IP, 금지된 이름·브랜드 토큰.

## 라이선스

글과 코드 모두 블로그 운영자가 작성했습니다. 인용 시 출처 링크를 남겨 주세요.
