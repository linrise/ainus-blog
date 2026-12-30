# 글쓰기 관리자 (/admin/)

`https://blog.ainus.dev/admin/` 에서 글을 쓰는 **Sveltia CMS** 안내입니다.
GitHub 저장소(`linrise/ainus-blog`)에 직접 커밋하는 방식이라 **서버 비용 0원**이고, 별도의 OAuth 서버도 필요 없습니다.

## 1. 로그인 준비 — GitHub 세밀한(fine-grained) 토큰 1개

처음 한 번만 만들면 됩니다. 이 저장소에만 권한을 주는 토큰입니다.

1. GitHub에 로그인한 상태에서 **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token** 로 이동합니다.
   - 관리자 화면의 **"Sign In with Token"** 버튼을 누르면 토큰 생성 페이지 링크가 함께 뜹니다.
2. **Token name**: 아무 이름(예: `blog-cms`)
3. **Expiration**: 원하는 기간(예: 1년) 또는 만료 없음
4. **Resource owner**: `linrise`
5. **Repository access**: `Only select repositories` → **`linrise/ainus-blog` 하나만** 선택
6. **Repository permissions**:
   - **Contents → Read and write** (필수 — 글과 이미지를 읽고 커밋)
   - Metadata → Read-only (자동 포함)
   - Pull requests 권한은 필요 없습니다. (편집 워크플로를 쓰지 않고 초안 스위치 방식을 쓰기 때문입니다.)
7. **Generate token** → 화면에 한 번만 보이는 토큰을 복사합니다.

### 로그인

1. `https://blog.ainus.dev/admin/` 를 엽니다.
2. **Sign In with Token** 을 누르고 복사한 토큰을 붙여넣습니다.
3. 토큰은 이 브라우저의 로컬 저장소(localStorage)에 저장되어 다음부터는 자동 로그인됩니다.

주의:

- 토큰은 **비밀번호와 같습니다.** 채팅·메모·파일에 남기지 말고, 공용 기기에서는 로그아웃하세요.
- 만료된 토큰이나 저장소 권한이 빠진 토큰은 로그인이 실패합니다. 그때는 새 토큰을 만들어 다시 로그인하면 됩니다.
- 토큰이 새어 나갔다고 생각되면 GitHub 설정에서 바로 **Revoke** 하세요.

## 2. 글 쓰기와 공개(초안 → 발행)

- 왼쪽 **연재 글 → 새 글** 에서 제목, 발행일, EP 번호, 요약, 태그, 대표 이미지, 본문을 채우고 **저장**합니다.
- 새 글은 **`초안` 스위치가 기본으로 켜져 있음**(`draft: true`)** 으로 저장됩니다.
  - `draft: true` 인 글은 홈 카드, 글 페이지, `sitemap.xml`, `feed.xml` 어디에도 **나오지 않습니다.**
- 공개하려면 **`초안` 스위치를 끄고 저장**하세요. 저장하면 GitHub Actions가 자동으로 HTML을 빌드해 커밋하고, 1~2분 안에 `blog.ainus.dev`에 반영됩니다.
- 다시 비공개로 돌리려면 `초안`을 켜고 저장하세요. 다음 빌드에서 공개 HTML 페이지도 자동으로 지워집니다.

### 이미지(웹툰 컷) 올리기

- **대표 이미지** 필드에 올리면 `assets/uploads/` 에 저장되고, 글 상단 대표 이미지 + SNS 미리보기(`og:image`) + 검색 구조화 데이터에 함께 쓰입니다.
- 본문 편집기에서 이미지를 넣어도 `assets/uploads/` 에 저장됩니다.
- **대표 이미지 설명(`image_alt`)** 을 꼭 채워 주세요. 이미지 대체 텍스트이자 `og:image:alt` 값입니다.

## 3. 저장하면 무슨 일이 생기나

1. CMS가 `posts/<제목-슬러그>.md` (과 이미지)를 `main` 브랜치에 바로 커밋합니다.
2. `.github/workflows/build.yml` 이 실행되어:
   - `python3 scripts/redact_check.py` — 개인정보·금지 토큰 검사(하나라도 걸리면 **빌드를 멈춥니다**)
   - `python3 scripts/build.py` — 글 HTML, 홈 카드, `sitemap.xml`, `feed.xml` 재생성 (`draft: true` 글은 제외)
   - 바뀐 결과를 봇이 다시 커밋(`[skip ci]`로 무한 반복 방지)
3. GitHub Pages가 다시 배포됩니다.

## 4. 꼭 알아 둘 점 (공개 저장소 경고)

- `linrise/ainus-blog` 는 **공개 저장소**입니다. CMS로 저장한 순간 초안(`draft: true`)도 GitHub 저장소에는 남습니다.
  - 블로그 화면에는 나오지 않지만, 저장소를 직접 보는 사람은 읽을 수 있습니다.
  - **실명·전화번호·주소·이메일·계정·토큰·내부 규칙 같은 민감 정보는 초안에도 쓰지 마세요.**
- 비식별 검사(`redact_check.py`)는 커밋 *이후* Actions에서 돈다는 점을 기억하세요. 걸리면 빌드가 실패해 공개 사이트는 갱신되지 않지만, 이미 커밋된 내용은 저장소에 남습니다. 그런 경우에는 해당 파일을 수정하거나 삭제 커밋을 하세요.

## 5. 운영 메모

- Sveltia CMS 버전은 `admin/index.html` 의 CDN 주소에 고정되어 있습니다(현재 `5.27.1`). 업데이트할 때는 jsDelivr·unpkg 두 URL의 버전 숫자를 같이 바꿔 주세요.
- 편집 워크플로(PR 기반 검토 후 Publish)를 쓰고 싶다면 `admin/config.yml` 에 `publish_mode: editorial_workflow` 를 추가하고, 토큰에 **Pull requests: Read and write** 권한을 더하면 됩니다. 지금은 토큰 권한을 최소화하기 위해 단순 워크플로 + 초안 스위치를 씁니다.
- 설정 파일(`admin/config.yml`)은 브라우저에 그대로 내려가는 공개 파일입니다. 비밀값을 적지 마세요.
