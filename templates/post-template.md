---
title: "EP.00 — 새 글 제목을 여기에"
date: 2026-01-01
episode: 2
draft: true
tags: 연대기, AI 비서
description: "목록 카드와 검색·SNS 미리보기에 쓰일 한두 문장 요약."
image: /assets/uploads/ep02-comic.png
image_alt: "EP.02 4컷 생활툰 설명"
---

첫 문단: 독자가 바로 파악할 수 있게 누가·언제·무엇을 했는지 한 번에 적습니다.

## 첫 번째 소제목

본문 단락. **굵게**는 한 문단에 한 번 정도만, `인라인 코드`는 명령·경로·식별자에 씁니다. 링크는 [설명](https://example.com) 형식입니다.

### 세부 소제목

- 목록 항목은 `- ` 로 시작합니다.
- 줄바꿈 없이 한 줄로 씁니다.
- 항목이 길어지면 문단으로 빼는 편이 읽기 좋습니다.

1. 번호 목록이 필요하면 `1. ` 로 시작합니다.
2. 순서가 있는 절차에만 씁니다.

| 시각 | 한 일 |
| --- | --- |
| 00:00 | 표는 첫 줄이 머리글, 둘째 줄이 `---` 구분선입니다. |
| 00:01 | 칸 안에서도 **굵게**와 `코드`를 쓸 수 있습니다. |

> 인용·강조 상자가 필요할 때 `> ` 를 씁니다.

```python
# 코드 블록은 ``` 뒤에 언어 이름을 적으면 됩니다.
def hello(name: str) -> str:
    return f"hello, {name}"
```

## 마무리

정리 문단과 다음 편 예고를 적습니다.

## 다음 편 예고 — EP.03

다음 편에서 다룰 내용을 한두 문장으로 소개합니다.

<!--
작성 후 체크리스트:
1. 실명·전화번호·주소·이메일·핸들·사건번호·API 키/토큰·내부 경로·내부 IP·내부 전용 규칙이 없는가
   (image는 대표 이미지이자 og:image·구조화 데이터의 image로 쓰이고, image_alt는 og:image:alt로 쓰인다)
2. python3 scripts/redact_check.py  → exit 0
3. python3 scripts/build.py        → posts/<slug>/index.html, index.html 카드, sitemap.xml, feed.xml 갱신
   (draft: true 인 글은 빌드에서 빠진다. 공개할 때만 draft: false 로 바꾼다)
4. python3 scripts/redact_check.py  → 다시 exit 0 확인 후 커밋·푸시
-->
