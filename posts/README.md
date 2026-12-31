# posts/

글 원본(`posts/<slug>.md`, 프런트매터 포함)과 빌드 결과(`posts/<slug>/index.html`)가 이 디렉터리에 있습니다.

- 글 원본: `posts/<slug>.md` (`templates/post-template.md` 참고, 관리자 화면 `/admin/`에서도 작성 가능)
- 빌드 결과: `posts/<slug>/index.html` (`python3 scripts/build.py`가 생성)
- `draft: true` 인 초안은 화면·홈 카드·`sitemap.xml`·`feed.xml`에서 제외되고, 이전에 공개했던 글을 초안으로 되돌리면 예전 `posts/<slug>/index.html`도 빌드가 지웁니다.
- **이 저장소는 공개 저장소입니다.** 초안도 GitHub에는 커밋되므로 실명·연락처·토큰 같은 민감 정보는 초안에도 쓰지 않습니다.
- 아직 승인되지 않았거나 민감한 메모는 저장소 밖에 두세요.
- 이 `README.md`는 빌드 대상에서 제외됩니다(`_`로 시작하는 파일도 제외).
