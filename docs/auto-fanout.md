# 인스타 4계정 자동 팬아웃 (GitHub Actions)

`blog.ainus.dev` 저장소(`linrise/ainus-blog`)의 `main`에 새 회차 자료가 올라오면
`.github/workflows/auto-fanout.yml`이 `scripts/fanout_instagram.py`를 실행해
`@pickle.diary.{kr,ru,en,cn}` 네 계정에 캐러셀을 **병렬(4스레드)**로 게시한다.
이미 나간 것은 `state/published_episodes.json` 원장을 보고 건너뛰므로
재실행·재푸시에도 **중복 게시되지 않는다**.

## 1. 회차별 `meta.json` 형식

새 회차는 `assets/uploads/insta-epXX/` 아래에 4개 언어 이미지와 함께
`meta.json` 한 개를 둔다(이 파일이 `main`에 푸시되면 워크플로가 돈다).

```
assets/uploads/insta-ep04/
  meta.json
  kr/01.jpg ... 12.jpg
  ru/01.jpg ... 12.jpg
  en/01.jpg ... 12.jpg
  cn/01.jpg ... 12.jpg
```

```json
{
  "episode": "ep04",
  "slides": 12,
  "base_url": "https://blog.ainus.dev/assets/uploads/insta-ep04",
  "ig_caption_kr": "승인된 한국어 캡션 원문",
  "ig_caption_ru": "…",
  "ig_caption_en": "…",
  "ig_caption_cn": "…",
  "fallback_indices": [1, 2, 3, 4, 5, 6, 7, 9, 11, 12],
  "title_kr": "…", "title_en": "…", "title_ru": "…", "title_zh": "…",
  "naver_title": "…", "naver_author_note": "…"
}
```

| 필드 | 필수 | 설명 |
| --- | --- | --- |
| `episode` | 선택 | `ep04` 형식. 없으면 폴더 이름 `insta-ep04`에서 뽑는다. |
| `slides` | 선택 | 1~12. 없으면 언어 폴더의 `NN.jpg` 개수로 추정. |
| `base_url` | 선택 | 공개 이미지 기준 주소. 기본값 `https://blog.ainus.dev/assets/uploads/insta-epXX`. |
| `ig_caption_{kr,ru,en,cn}` | **필수** | 언어별 게시 캡션 원문. 빠진 언어는 게시하지 않고 오류로 보고한다. |
| `fallback_indices` | 선택 | 12장 등이 장수 제한(최대 10장)으로 거절될 때만 쓰는 컷 번호(1부터). 없으면 `1..10`. 평소에는 시도하지 않는다. |
| `asset_dirs` | 선택 | 언어별 이미지 하위 폴더 이름(기본은 언어 코드 그대로). |
| `accounts` | 선택 | 계정 ID 덮어쓰기. 기본값은 아래 표. |
| `title_*`, `naver_*` | 선택 | 도전만화 등 다른 갈래가 읽는 값. 인스타 스크립트는 무시한다. |

이미지 주소는 `{base_url}/{언어}/{NN}.jpg`(01부터 두 자리)다.
기본 계정 ID: `kr 17841466704453438` · `ru 17841474769250208` ·
`en 17841464933510466` · `cn 17841435377210515`.

## 2. 중복 방지 원장 `state/published_episodes.json`

```json
{
  "schema_version": 1,
  "updated_at": "2027-01-01T08:39:51Z",
  "episodes": {
    "ep03": {
      "blog": {"url": "https://blog.ainus.dev/posts/ep03-one-minute-inbox/", "commit": "763cde01"},
      "instagram": {
        "kr": {"permalink": "https://www.instagram.com/p/DhpWWA5gLCh/",
               "media_id": "18403559707167560", "media_type": "CAROUSEL_ALBUM",
               "published_at": "2027-01-01T08:14:52+0000", "slides": 12}
      },
      "naver_challenge": "pending",
      "updated_at": "2027-01-01T08:39:51Z"
    }
  }
}
```

- `instagram.{kr,ru,en,cn}`에 `permalink` 또는 `media_id`가 있으면 발행 완료로 보고 건너뛴다.
- 스크립트는 언어 하나가 게시될 때마다 원장을 임시 파일 + `os.replace`로 원자적으로 저장한다.
- 이미 EP.01·EP.03은 실제 게시 결과로 채워 두었다. 원장을 지우거나 되돌리지 말 것.
- 워크플로는 원장이 바뀐 경우에만 `chore: 인스타 발행 원장 갱신 [skip ci]` 커밋을 `main`에 푸시한다.

## 3. 워크플로 동작

- **트리거**: `main`에 `assets/uploads/insta-ep*/meta.json`이 푸시될 때, 또는 수동 실행(`Actions → 인스타 자동 팬아웃 → Run workflow`, 입력 `episode`·`dry_run`).
- **토큰이 없을 때**: 저장소 시크릿 `INSTAGRAM_SYSTEM_USER_TOKEN`이 비어 있으면 실패(빨강)로 끝나지 않고 안내 문구(`::notice`)와 함께 dry-run 계획만 출력한다.
- **dry-run**: `--dry-run` 또는 토큰이 없으면 게시 없이 `[plan]`/`[skip]` 목록만 출력한다. 로컬에서도 `python3 scripts/fanout_instagram.py --dry-run`으로 확인할 수 있다.
- **특정 회차만**: `python3 scripts/fanout_instagram.py --episode ep04` (수동 실행 입력 `episode`).
- **게시 순서**: 12장 전체를 먼저 시도하고, Graph API가 장수 제한 오류를 돌려줄 때만 `fallback_indices` 10장으로 다시 시도한다. 그 밖의 오류는 폴백하지 않고 실패로 기록한다.
- **안전**: 토큰과 인증 헤더는 로그·오류 문구에 남기지 않는다.

## 4. 저장소 시크릿 1개 (직접 추가)

Meta 시스템 사용자 영구 토큰을 GitHub에 한 번 넣어야 실제 게시가 켜진다.
토큰은 볼트의 `INSTAGRAM_SYSTEM_USER_TOKEN` 값과 같다(채팅·문서·커밋에 붙여넣지 말 것).

1. GitHub에서 `linrise/ainus-blog` → **Settings → Secrets and variables → Actions**
2. **New repository secret**
3. Name: `INSTAGRAM_SYSTEM_USER_TOKEN`
4. Secret: 볼트의 같은 이름 값을 앱의 볼트 화면에서 열어 복사해 붙여넣는다.
5. 저장한 뒤 **Actions → 인스타 자동 팬아웃 → Run workflow**에서 `dry_run=false`로 한 번 시험 실행해 확인한다.

> 지금 쓰는 `BLOG_ADMIN_GITHUB_PAT`은 `Contents` 권한만 있어 시크릿을 대신 넣을 수 없다.
> 시크릿 쓰기는 추가 권한과 별도 확인이 필요하므로 자동으로 넣지 않았다.

## 5. 네이버 도전만화(Branch B) 연결

같은 `meta.json`의 `naver_title`·`naver_author_note`(및 `title_*`)를 맥북의 우체국
(postoffice) 자동화 봇이 읽어, KR 원본을 가로 690px 규격으로 변환한 뒤 작가 계정의
`네이버 CREATOR'S` 화면에서 다음 회차를 등록하는 갈래다. 지금은 `meta.json`에 값만
남겨 두면 되고, 아래 한 가지가 풀리면 원장의 `naver_challenge: "pending"` 항목부터
이어서 처리한다.

- **남은 조건**: 화면 자동화의 안전 필터가 `comic.naver.com` 업로드 화면의 초록색
  **`만들기`** 버튼을 삭제 계열 동작으로 오탐 차단한다. 이 버튼에 한해 예외(허용)가
  적용되면 우체국 봇이 `만들기` → 회차 등록까지 무인으로 진행할 수 있다.
- 예외가 적용되면 `EP.03`(대기 중, `naver_challenge: "pending"`, `downloads/ep03_naver/`
  690px 12장)부터 올리고, 성공 시 원장의 `naver_challenge`를 게시 URL·회차 번호로 바꾼다.

## 6. 확인 명령

```
python3 scripts/fanout_instagram.py --dry-run     # 지금은 계획 0건 · 건너뜀 8건이어야 함
python3 -m unittest discover -s tests             # 기존 + 팬아웃 시험
python3 scripts/redact_check.py                   # 금지 패턴 0건
```
