# 혜택 페이지 Cloudflare 운영 전환

기존 수집·AI 공개 승인·긴급 철회 워크플로가 전용 Worker의 정적 자산을 배포합니다. Worker는 `ktslab.xyz/benefit-monitor`와 그 하위 경로를 맡습니다. `game-hub`는 기존 라우트에서 허브를 계속 제공합니다. 공개 산출물은 기존 공개 브리핑과 Vue 앱이며, 관리 화면은 로컬의 기본 프런트 빌드 또는 개발 서버를 사용합니다.

## 최초 배포와 병행 운영

1. Cloudflare 계정에서 Workers Free 한도와 `ktslab.xyz`의 기존 라우트를 확인합니다. 기존 허브 라우트가 있는 상태에서 두 좁은 경로만 전용 Worker로 배정합니다. `workers.dev`와 버전별 프리뷰는 끕니다.
2. GitHub의 `cloudflare-benefit` Environment를 만들고 배포 가능 브랜치를 `main`으로 제한합니다. `CLOUDFLARE_ACCOUNT_ID`와 `CLOUDFLARE_API_TOKEN`을 해당 Environment의 Secrets에 연결합니다. 토큰은 대상 계정의 Worker 편집과 대상 존의 라우트 배정에 필요한 권한만 부여합니다.
3. GitHub Actions 저장소 변수 `BENEFIT_CLOUDFLARE_ENABLED=true`를 설정합니다. 최초 배포에만 `BENEFIT_CLOUDFLARE_BOOTSTRAP=true`를 설정합니다. 이 변수는 새 주소의 릴리스 파일이 아직 404일 때만 최초 배포를 허용합니다. 첫 검증 성공 후 제거합니다.
4. Pages는 병행 게시합니다. 허브 홈, 혜택 HTML·브리핑, 관리 화면 비노출, 정기 수집, AI 승인본, 긴급 철회 각 경로를 확인합니다. 허브를 다시 배포한 뒤에도 좁은 라우트와 혜택 데이터가 유지되는지 확인합니다.
5. 병행 검증을 마치고 허브 링크와 운영 점검 주소를 전환합니다. 기존 Pages 주소에서 새 주소 안내가 표시되는지 실제로 확인한 뒤 `BENEFIT_GITHUB_PAGES_DISABLED=true`를 설정하고 GitHub 설정에서 Pages 공개를 종료합니다. Pages를 종료하면 기존 주소에서도 안내가 사라집니다. 종료 후 다음 게시 실행이 Cloudflare 운영 주소 검증까지 통과하는지 확인합니다.
6. 광고는 도메인 승인, 루트 `ads.txt`, 개인정보처리방침, 적용되는 동의 요건을 확인한 뒤 별도로 진행합니다.

## 배포 실패와 코드 롤백

배포 직전 현재 `briefing-data`의 브리핑과 철회 목록이 준비 시점의 것인지 확인합니다. 이미 같은 번호나 더 높은 번호의 릴리스가 공개됐다면 배포를 중단합니다. 배포가 성공하면 공개 주소의 릴리스, HTML의 배포 식별자와 앱 진입점, JSON·Markdown의 해시를 검증합니다. 배포 직후 404, 이전 릴리스, 서로 다른 버전의 파일이 응답하면 최대 2분 동안 다시 조회합니다. 로그에 예상·관측 릴리스 번호와 달라진 필드를 기록합니다. 동일 번호의 다른 릴리스나 더 높은 번호가 응답하면 즉시 실패 처리합니다. 변경 충돌로 중단된 경우 현재 상태로 새 게시 실행을 시작합니다. 철회는 관리 화면에서 현재 철회 목록을 적용하는 워크플로 실행을 사용합니다.

UI 롤백이 필요하면 `main`의 UI 코드만 되돌린 뒤 `apply_takedowns=true`로 새 게시를 실행합니다. 이 실행은 현재 브리핑에서 철회와 만료를 반영합니다. Cloudflare의 이전 배포 버전에는 당시 브리핑도 포함되므로 Worker 전체 롤백은 과거 브리핑을 복원합니다. 새 배포가 끝나면 공개 URL에서 릴리스 번호와 철회 상태를 확인합니다.

릴리스 확인 주소는 `https://ktslab.xyz/benefit-monitor/release.json`입니다. 운영 점검 명령은 `python3 -m benefit_monitor.live_check`이며 기본값은 Cloudflare의 공개 브리핑 주소입니다.
