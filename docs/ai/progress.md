# 개선 진행 기록

## 2026-12-13 — 5~8단계 화면 개편

`feat/growth-phases`의 `e579af9a`를 기준으로 작업했다. 수집·공개 기준과 비용은 바꾸지 않았다.

- 5단계에서 검색과 필터를 앞에 배치하고, 추천 한 건을 목록 안에서 강조했다. 나머지는 ‘이번 주 추천’ 필터로 모아 본다. 수집 소요 시간은 갱신 시각을 누르면 표시하며 이전 공개본 안내는 계속 노출한다. 상세에서 비용과 결제 조건을 수치 검증 근거보다 앞에 두었다.
- 6단계에서 혜택과 관심 청약을 한 저장함으로 합쳤다. 변경된 공고를 우선 표시하며 신규 혜택과 현재 마감 임박 건수를 구분한다. 저장 방식은 [브라우저 저장 범위](personalization.md)를 따른다.
- 7단계에서 대표 청약의 관심 등록·공유·일정 다운로드·공식 공고 확인을 바로 제공한다. 추천과 상세에 같은 만원 단위 값을 쓴다. 주택형과 실제 전용면적을 구별하고 동일 단지 거래의 종류·건수·월을 표시한다.
- 8단계에서 880px 이상은 대표 청약과 7일 접수 일정을 나란히 놓았다. 좁은 화면은 세로로 쌓는다. 일정에서 날짜를 고르고 단지명을 누르면 상세 카드로 이동한다. 지도 링크를 단지명에서 분리해 각각 높이 44px 이상으로 만들었다.

12월 13일 03:47 공개 자료와 공식 PDF 5건으로 만든 로컬 조립본에서 측정했다. 아래 수치는 문서 시작점부터 해당 요소까지의 세로 거리이며 운영 통계가 아니다.

| 360px 화면 | 1~4단계 | 5~8단계 |
|---|---:|---:|
| 혜택 검색창 | 874px | 231px |
| 첫 혜택 카드 | 1,045px | 467px |
| 청약 검색창 | 1,373px | 201px |
| 저장함 진입 후 첫 저장 혜택의 화면 내 위치(혜택 1건만 저장) | 952px | 232px |

Python 1,365건, 프런트 단위 152건, Chromium 104건, 타입 검사와 기본·Cloudflare 빌드가 통과했다. 360·390·1440px에서 검색 입력과 삭제 전후 위치, 주간 일정과 상세 이동을 검사했다. 320·360·390·768·880·1440px에서 청약 상세 표와 페이지의 가로 넘침이 없었다. 로컬 360px 홈·청약·저장함에서 axe 자동 검사 위반은 없었다. 실기기 캘린더 가져오기와 배포 후 재방문율은 측정하지 않았다.

## 2026-12-13 — 1~4단계 체크포인트 이후 로컬 검증

[성장 개선안](../2026-12-13-growth-review.md)의 네 단계를 `feat/growth-phases`에서 작업했다. 아래 체크포인트의 청약 필드 호환, 출처 테스트, 검색 공개 제한 및 승인 기록을 반영했다. 운영 배포·검색엔진 색인·유입 효과는 확인하지 않았다.

- 기존 자료와 `dong`, `pdf_prices`, `types[].nearby`가 있는 자료를 함께 처리한다. 재사용한 공고에 전날 비교값을 새 관측치로 붙이지 않는다. PDF로 금액을 보완했던 공고는 요약부터 다시 확인한다. 정정 여부와 모든 필수 비용까지 자동 판정하지 않는다.
- 관심 지역과 접수 마감일을 우선하는 주간 카드에 선정 이유와 접수일을 넣었다. 금액이 있으면 주택형별 공급 최고가와 비교 근거를 만원 단위로 표시한다. 같은 단지의 최근 매매 한 건과 같은 법정동 다른 단지의 매매 중앙값을 구분한다. 가격 차이로 순위를 매기거나 당첨·수익을 예측하지 않는다.
- 타 단지 비교는 같은 시군구와 법정동, 전용면적 정수부 일치, 올해와 준공연도 차이 10년 이내인 매매만 쓴다. 이번 달 포함 6개월의 조회가 모두 유효해야 한다. 같은 단지명·가격·거래일은 한 번만 세며 2~50개 단지에서 3건 이상일 때만 표시한다. 짝수 표본의 중앙값은 만원 미만을 버린다. 표본 부족, 면적 불일치, 해제, 일부 월 실패·부분 응답, 만료 캐시를 모의 API 응답으로 검사했다. 실거래 인증 API와 운영 캐시 적재는 다음 정규 수집에서 확인해야 한다.
- 12월 13일 03:47 공개본과 당시 공식 PDF 5건을 로컬에서 재생하니 공급금액이 있는 주택형이 33개에서 42개로 늘었다. 360px 브라우저로 12곳 중 PDF 금액 출처 5곳을 확인했다. 임의공급 1세대인 서울대벤처타운역 푸르지오의 84A형 공급 최고가와 9월 동일 단지 매매 1건이 구분되어 보였다. 다른 날짜나 PDF 양식의 성공률로 일반화할 수 없다.
- Cloudflare 조립 시 `scripts/indexable.mjs`가 프런트의 공개 검사와 기한 계산을 재사용한다. 명시적으로 승인된 유효 혜택이 있는 홈과 그 상세만 색인을 허용한다. 로컬 조립본은 홈 1개와 혜택 15개가 허용됐고 청약 공유 주소 12개는 색인 금지였다. 실제 브라우저에서 정적 상세 주소 진입, 상세 대화상자와 홈 복귀를 확인했다. 검색 노출은 보장하지 않는다.
- Python 1,365건, 프런트 단위 검사 152건, 타입 검사, 기본·Cloudflare 빌드, Chromium 브라우저 100건, 출처 정의·프런트 정책 동기화 검사 및 `git diff --check` 통과. 검색 공개 검증 때문에 Python 통합 테스트 전에 프로젝트 기준 Node 22.18 이상이 필요하다. 실기기 설치·공유와 운영 반영은 별도다.

## 2026-12-13 — 이전 체크포인트 059b9894

사용자 요청으로 구현을 중단하고 `feat/growth-phases`에 중간 상태를 저장했다. 실제 저장소는 `.maintenance/p0-source`다. 병합·배포하지 않았다. 아래의 1~4단계 기록은 추가 승인 전 상태다.

- 사용자는 홈과 검증된 공개 상세만 검색 허용, 청약홈 공식 PDF 분양가 확인과 인근 매매 비교(기존 일일 50회·300회 각각 유지), 프로젝트 내부에 고정 버전 Chromium 설치를 승인했다. 정책 문서 반영은 남아 있다.
- 승인 후 프로젝트 내 Chromium으로 기존 브라우저 테스트 99건이 통과했다. 이후 청약 수집기와 출처 정의를 변경했으므로 이 결과는 새 필드가 포함된 화면의 검증 결과가 아니다.
- `notice_prices.py`로 12월 13일 공개본에서 가격이 빠진 공고 PDF 5건의 9개 주택형을 로컬 검산했다. `subscriptions.py`에 PDF 보완을 연결하고 `real_trades.py`에 같은 법정동 타 단지의 6개월 매매 중앙값 계산을 작성 중이다. 잠정 기준은 전용면적 정수부 일치, 준공연도 차이 10년 이내, 2개 단지·3건 이상이다. 실제 인증 API로 비교 결과를 확인하지 않았다. 원본 PDF·임시 자료는 커밋하지 않았다.
- 중단 시점 Python 전체 검사 1,359건 중 1건 실패. `tests/test_subscriptions.py:354`의 호스트 기대값에 신규 PDF 전용 `static.applyhome.co.kr`이 없다. 호스트별 접근 제한 확인 후 테스트를 갱신한다.
- **재개 시 첫 작업**은 `frontend/src/subscriptions.ts`의 엄격한 키 검사와 새 필드 `dong`, `pdf_prices`, `types[].nearby`를 맞추는 것이다. 현재는 새 필드가 하나라도 있으면 청약 묶음 전체가 화면에서 빠질 수 있다. 구버전·신버전 혼합, 검산 실패·해제 거래·부분 응답·캐시 만료를 테스트하고 표본·비용·한계를 화면에 표시한다. 가격 차이를 확정 수익으로 해석하지 않는다.
- 검색 공개는 아직 `noindex` 상태다. `scripts/growth_pages.py`와 `scripts/cloudflare_release.py`에서 검증·유효기간·철회 여부를 확인하고 허용 범위만 공개한다. 이후 Python 전체, 프런트 단위·타입·양쪽 빌드, 브라우저, Cloudflare 조립본을 다시 확인한다.

## 2026-12-13 — 신규 유입과 재방문 개선 작업 중

[성장 개선안](../2026-12-13-growth-review.md)을 기준으로 `feat/growth-phases`에 구현했다. 아래는 로컬 검증 결과이며 배포 결과와 구분한다.

- 1단계에서 소개를 줄이고 조건부 수치와 추천 링크를 강조했다. 원문과 비용·조건·기간이 다른 기사는 유지한다. 제목·요약·조건이 같은 복수 원문은 상세에서 함께 보여준다. Cloudflare용 공유 주소는 혜택 지문과 청약 공고 번호로 만들고 소셜 미리보기에 금액을 넣지 않는다. 기존 색인 제한을 유지했다.
- 2단계에서 7일 내 지역·접수 마감 중심 청약 한 곳, 무순위·임의공급·계약취소 재공급 세부 선택, 당첨 발표·계약 등 단계별 종일 일정 다운로드, 주택형별 정확한 공급금액과 매매·권리 거래 구분을 추가했다. 가격과 당첨 가능성은 추천 근거에 넣지 않는다. 공고 PDF 추가 수집과 인근 단지 매매 비교는 승인 전이라 미구현이다.
- 3단계에서 관심 청약 일정 전후 비교, 공급 정보 변경 표시, 저장한 분야의 신규 혜택과 마감 임박 항목, 전주보다 하락한 당일 조사 품목, 한국시간 주말 축제 필터, 홈 화면용 매니페스트를 추가했다. [브라우저 저장 범위](personalization.md)를 함께 갱신했다. 화면 재방문 시 대조하며 푸시 알림이나 자동 캘린더 갱신은 없다.
- 4단계에서 운영 기록과 검토 큐를 제외한 화면용 JSON을 추가했다. 원본은 유지한다. 출처별 고유 공개 URL 수, 검토 큐와 최초 관측 후 경과일, 마지막 성공일을 품질 보고서에 추가했다. 국가유산청 목록에서 허용된 상세 링크가 없는 경우는 실패를 유지하되 파싱 오류와 구분한다.
- 12월 13일 03:47 공개본에서 초가 없는 신청 마감 필드로 인해 혜택 3건이 화면 검사에서 빠졌다. 시간대가 있는 마감 필드만 보완해 12건에서 15건으로 복구했다. 같은 공개본의 원본 642,657바이트와 화면용 263,865바이트를 대조했다. 두 파일의 혜택·청약·장보기·축제·보건소 및 탭 검증 결과가 모두 동일했다.
- 같은 공개본에서 Node 기본 gzip 압축 크기는 118,192바이트에서 55,814바이트로 줄었다. JSON 파싱과 다섯 탭·탭 검증 데이터 변환을 묶어 파일 순서를 번갈아 측정했다. 20회 예열 후 4회씩 실행한 평균 100개를 비교하면 중앙값이 1.26ms에서 0.86ms, 95백분위가 1.34ms에서 0.95ms였다. 로컬 Node 측정이라 실제 CDN 전송과 모바일 첫 카드 표시 시간은 별도 검증이 필요하다.
- 로컬에서 Python 1,359건, 프런트엔드 151건, 타입 검사, 기본·Cloudflare 빌드와 출처 정의 검사 통과. 임시 경로에서 배포본을 조립해 27개 공유 경로와 7개 파일 해시를 비교했다. Vue 서버 렌더링으로 실제 공개본의 청약·장보기·축제·혜택 출력을 확인했다.
- 청약홈 요약 표에서 주택형과 금액을 해당 열로만 연결한다. 공백·만원 표기·소수 면적의 앞뒤 0 차이는 보완하고 주택형별 복수 금액이 충돌하면 가격을 보류한다. 품질 리포트에서 상세 조회 실패, 공급금액 누락과 거래 종류를 따로 센다. 12월 13일 공개본은 42개 주택형 중 33개에 공급금액이 있었으며, 공급금액과 매매가가 모두 있는 주택형은 0개였다.
- Cloudflare 공유 경로가 사라지면 [404 응답 설정](https://developers.cloudflare.com/workers/static-assets/)으로 최신 혜택과 청약 일정 링크를 안내한다. 원래 정보가 종료됐다고 단정하지 않는다. 로컬 조립본의 안내 문구와 설정을 검사했으며 운영 주소의 응답은 미확인이다.
- 미검증 항목은 Chrome 미설치로 실행하지 못한 브라우저 E2E, 실기기 설치와 공유, 운영 배포다. 로컬 수집에서 CU 1건, 세븐일레븐 2건과 행사 9건이 후보로 반환됐지만 러너 복구 여부는 알 수 없다. 성남시 RSS는 TLS 실패가 재현됐다. 국가유산청 12월 서울 5행의 상세 링크는 전부 허용 목록 밖이었다.

## 2026-12-10 — 농식품부 보도자료 수집(농축산물 할인행사)

- 작업 단위와 범위: 브랜치 `claude/serene-keller-7vh6wt`(main `1559d35` 기준). [정책 대응표](policy-map.md) 2026-12-10 항목, [설계](../superpowers/specs/2026-12-10-mafra-press-design.md), [계획](../superpowers/plans/2026-12-10-mafra-press.md).
- 확인된 것: `sale.foodnuri.go.kr` HTTPS는 웹 방화벽 차단(406·연결 끊김), 링크는 http만. 정책브리핑 보도자료 농식품부 1페이지 20건 = 12-05~12-09. 지난 1년 "할인지원" 검색 결과 제목으로 키워드를 대조했다.
- 변경: `sources/mafra_press.json`(새 출처), `sources/_config.json`(`mss_press`·`mof_press` 사이), 생성물 `sources.yaml`·`frontend/src/source-policy.json`, `grocery_discounts.GOVERNMENT_SOURCES`, 테스트 `test_mafra_press.py`(실제 목록·검색 고정 자료 `tests/fixtures/mafra_press/`), `test_grocery_discounts.py`, `test_mss_press.py`(순서 기대값).
- 실제 실행한 검사·결과: 새 테스트가 출처 정의 전에 실패함을 확인. 전체 단위 테스트 1349 통과(건너뜀 1). `source_registry check` ok. 실제 수집 `source_registry probe mafra_press`(요청 2회: robots·목록) 후보 0건(12-10 1페이지에 할인 제목 없음). 프런트 `npm test`·`typecheck`·`build` 통과. E2E는 화면 변경이 없어 돌리지 않았다.
- 미검증: 정규 실행에서 할인 보도자료가 후보→조사→공개 게이트와 장보기 연결까지 가는지(다음 농식품부 할인 발표 때 확인).

## 2026-12-10 — 온누리 특별할인 사람 승인 문구 수정

- 확인된 것: 12-10 03:48 공개본에 사람 승인 항목이 그대로 있고(표시 기한 12-23 17:14), 원문 재확인 첫 기준 저장(`body_status: checked`, `baseline`). 같은 날 공개 화면 점검(`ops_review`)이 조건의 "판매는 12월 10일 00시 30분부터 12월 31일 23시 30분까지"를 오해 소지로 지적했다.
- 변경: `public/verified.json` 조건을 원문대로 "특별 할인 판매는"으로 고치고 검토 메모에 사유를 남겼다. `verified_at`은 그대로다(사실·기간 변경 없음).
- 실제 실행한 검사·결과: `publish.releases` 통과(97건), 전체 단위 테스트 1341 통과(건너뜀 1).
- 미검증: 다음 점검에서 같은 지적이 사라지는지. 원문 재확인 두 번째 비교(`same`)는 12-11 실행에서 본다.

## 2026-12-09 — 보도자료 첨부 HWPX 읽기, 온누리 특별할인 사람 승인 초안

- 작업 단위와 범위: 브랜치 `claude/sweet-hawking-agfv3e`(main `0d7ea30` 기준). [정책 대응표](policy-map.md) 2026-12-09(같은 날 두 번째) 항목.
- 확인된 것: 수동 수집(실행 48236103286)으로 후보 `921a9a5a2f8d4d78eebb1540`이 들어왔고 추가 AI 실행(48251375991) 뒤 공개본에도 없었다. 보도자료 상세 화면 글은 제목·부제·첨부 파일명뿐이고 본문은 첨부 HWPX에 있다.
- 변경: `official_reader.py`(`press_view`·`press_attachment`·`hwpx_text`, 보도자료 게시일), `collectors/body.py`(보도자료 화면 글을 공공누리 안내 앞까지), `operations.py`(재확인 요청 수), `public/verified.json`(사람 승인 초안 1건), 테스트 `test_korea_press_reader.py`(실제 화면 일부 `tests/fixtures/korea_press/view.html`, 실제 첨부의 본문 XML만 담은 `release.hwpx`).
- 실제 실행한 검사·결과: 실제 첨부에서 읽은 글로 승인 항목 인용 7개가 모두 그대로 있음을 확인. `publish.releases` 통과(승인 97건). 재확인 요청 수 테스트가 변경 전 코드에서 실패함을 확인. 전체 단위 테스트 1341 통과(건너뜀 1), `source_registry check` ok. 실제 보도자료(newsId 156792846)를 새 리더로 읽기: 요청 3회(robots·화면·첨부), 글 3,850자, 게시일 2026-12-09, "실시간 인기뉴스" 없음. 프런트는 바꾸지 않아 실행하지 않았다.
- 미검증: 실제 AI 실행에서 첨부 글로 자동 공개 게이트를 통과하는지. 사람 승인 항목은 병합 뒤 수집 실행이 있어야 화면에 나온다. 14일 공개 기한 때문에 12/23 무렵 재확인이 필요하다.

## 2026-12-09 — 중기부 보도자료 수집(디지털 온누리상품권 특별할인 누락)

- 작업 단위와 범위: 브랜치 `claude/sweet-hawking-agfv3e`(main `b5431aa` 기준). [정책 대응표](policy-map.md) 2026-12-09 항목.
- 확인된 것: 12-09 공개본은 03:46 KST 생성(수집 03:21~03:45). 중기부 온누리 특별할인 보도자료는 정책브리핑 보도자료 목록(newsId 156792846, 12-09자)에만 있었고 정책뉴스 1페이지(09시대)에는 없었다. 부처를 거르지 않은 보도자료 목록은 09시대에 그날 104건이었다.
- 변경: `sources/mss_press.json`(새 출처), `sources/_config.json`(`mof_press` 앞), 생성물 `sources.yaml`·`frontend/src/source-policy.json`, `collectors/html.py`(보도자료 상세 주소 `newsId`만, 같은 실행 같은 호스트 robots 재사용), 테스트 `test_mss_press.py`(실제 목록 고정 자료 `tests/fixtures/mss_press/list.html`), `test_html_pages.py`(robots 보관 기대값에 호스트 키).
- 실제 실행한 검사·결과: 새 테스트가 출처 정의 전·robots 재사용 구현 전에 실패함을 확인. 전체 단위 테스트 1330 통과(건너뜀 1). `source_registry check` ok. 실제 수집 `source_registry probe mss_press`(요청 2회: robots·목록) 후보 2건 — 온누리 특별할인, 소상공인 AI 도우미 무료. 프런트 `npm test` 142 통과, `typecheck`·`build` 통과, E2E 97 통과(이 환경의 Chromium, 시스템 Chrome 아님).
- 미검증: 정규 실행에서 후보가 조사·자동 공개 게이트를 통과하는지(행사 시작 12/10 00:30, 다음 정규 수집 12/10 03:20 KST 이후). 기본 95회 안의 남은 예산. 정책브리핑이 짧은 간격 연속 요청을 연결 재설정으로 끊은 것을 두 번 봤다(조사 중 수동 요청).

## 2026-12-08 — 수집 재실행 뒤 주제 카드가 사라지던 문제

- 작업 단위와 범위: 브랜치 `fix/carry-topic-cards`(main `90dee62` 기준). 12-08 16:46 정기 품질 리포트 실패 대응, 사용자가 선택지 2를 골랐다([정책 대응표](policy-map.md) 2026-12-08 항목).
- 변경: `mirror.py`(`restore_topic_cards`), `topic_publication.py`(`CARRIED`·`carried`), `publish.py`(카드가 없을 때 이어받기), `public/topic-publication.json`(`policy_sha256` 재기록), 테스트 `test_topic_publication.py`·`test_mirror.py`.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과. 12-08 03:48 공개본의 카드 4개를 11:12 공개본 사실로 `carried`에 넣으면 4개(주거 지원·문화·체험·저녁에 이용하기·배움·강좌)가 모두 이어진다. 사실을 그대로 대조하면 재확인 시각 차이로 전부 거절되는 것도 확인했다.
- 미검증: 실제 수집 실행에서의 이어받기는 다음 수동·정기 수집 실행에서 본다.

## 2026-12-01 — 발굴 흐름 첫 확인, 발굴 후보를 미확인 후보 중 먼저 조사

- 작업 단위와 범위: 브랜치 `claude/nice-franklin-x7ta5l`(main `e47ce9d` 기준, 이후 `9f8f3ef` 병합). [정책 대응표](policy-map.md) 2026-12-01 항목.
- 확인된 것(12-01 03:46 KST AI 정규 실행, run 46487948450 작업 로그의 `discovery`): 발굴 요청 3·검색 6·새 후보 4·미등록 사이트 34. 유효 후보 16건 중 그날 4건(강서구청 1건 포함)은 미조사, 11-27·11-29 미디어허브 후보 5건은 `rejected_draft`. 30일 미등록 사이트 상위에 `강서스케이트.com`은 없고 `festival.seoul.go.kr`(5)·`culture.seoul.go.kr`(3)이 있다. 실행 성공, 유료 요청 58건·$0.145, `ai-runtime.age` 5.23 MB, 공개 혜택 15→13건, `live_check` 실패 0. Actions 요약(step summary)은 REST API로 읽을 수 없어 작업 로그의 결과 JSON으로 확인했다.
- 변경: `ai_review.review_candidates` 정렬 키 마지막에 발굴 후보 우선, 테스트 `test_ai_review.py`(변경 전 코드에서 실패함을 확인).
- 실제 실행한 검사·결과: 전체 단위 테스트 통과.
- 미검증: 다음 실행에서 그날 발굴 후보가 조사되는지, 강서구청 후보의 조사·게이트 결과. 미디어허브 발굴 후보의 형식 거절 원인, 서울시 축제·문화포털 출처 등록은 따로 판단한다.

## 2026-12-01 — 공개 화면 점검 오탐 줄이기: 코드가 센 날짜, 오탐 거르기, 리포트 묶기

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `e47ce9d` 기준). [정책 대응표](policy-map.md) 2026-12-01 항목.
- 12-01 확인 결과(03:46 KST 정규 실행): 완료, AI 58건 $0.145(발굴 검색 $0.068, 47%). 점검 첫 통과, 지적 10개 모두 오탐. `ai-runtime.age` 5,234,067바이트(16 MiB의 31%, 하루 +90 KB). 회귀 묶음 231건 재생 변화 없음. 혜택 15→13, 청약 추천 규칙 카드(사흘 중 이틀), eshare robots 10회.
- 변경: `ops_review.host`(`ends_in`·`step_status`, 입력 v2), `CODE_FIELDS`, `screen`, `refresh`(`screened`), `ops-review-system.md` v4, `quality_report`(점검 경고 1줄), `ai_usage`(버린 지적 수). 테스트 `test_ops_review`.
- 실제 실행한 검사·결과: 전체 단위 테스트 1293 통과(건너뜀 1). 12-01 지적 10개를 `screen`에 넣으면 7개(`date_not_past` 3, `date_only_quote` 4)가 버려진다.
- 미검증: 날짜 값을 받은 모델이 남은 3종(추천 문장 "끝남", 청약 지난 단계, 요약 날짜)을 덜 내는지, 맞는 지적이 나오는지는 다음 실행부터 일주일 본다.

## 2026-11-30 — 정책브리핑 2페이지 수집, 장보기 할인 매장 단어

- 작업 단위와 범위: 브랜치 `claude/gallant-maxwell-glqxaz`(main `d39a5b2` 기준, 이후 `74da13c` 병합). [정책 대응표](policy-map.md) 2026-11-30 항목.
- 확인된 것: 11-30 03:47 공개본에 `grocery_discounts`가 없다(공개 혜택 15건, 정부 출처 0건). 김장재료 할인 기사(11/3, 할인 10/29~12/2)의 후보 ID `447a6625ccc6a066d6b3bf3c`는 `briefing-data` 공개본 98개 중 11/4~11/5 10개에만 있고(`manual_review`), 11/5 13:12 운영 상태 재구성 뒤 사라졌다. 같은 원문 문장을 실제 장바구니로 `link()`에 넣으면 삼겹살·목심·앞다리에 "최대 40%"로 연결된다(연결 로직은 정상).
- 문제: 정책브리핑 정책뉴스 목록 1페이지(10건)만 읽는데 평일 기사는 10~13건이라 일부를 한 번도 못 보고, 한 번 빠진 후보는 다시 들어오지 않는다. 연결 매장 단어가 "대형·중소형마트"를 읽지 못했다.
- 변경: `collectors/html.py`(`collect`가 robots 보관, `page_url`, `collect_more`), `cli.py`(자치구 2페이지 뒤 `html_extra_pages`), `schema/source.schema.json`·`source_registry.validate`(`html_pages`·`html_page_param`), `sources/government.json`·`sources.yaml`, `grocery_discounts._STORES`. 테스트 `test_html_pages.py`(신규 9건), `test_grocery_discounts.KimjangCaseTests`, `test_auto_release`의 가짜 수집 함수 인자 맞춤.
- 실제 실행한 검사·결과: 전체 단위 테스트 1287 통과(건너뜀 1). `source_registry check` ok. 실제 정책브리핑 실행(요청 3회: robots·1페이지·2페이지)에서 2페이지가 1페이지에 없던 후보 2건(보훈증명서 무료 발급 등)을 더 냈다.
- 미검증: 정규 실행에서 2페이지가 예산 부족으로 `skipped`되는 날이 있는지는 머지 뒤 `report.json` `html_extra_pages`로 본다. 늘어난 후보가 하루 조사 40건 안에서 처리되는지는 `ai-usage.json` research 건수로 본다. 해수부 목록 분량은 네트워크 정책으로 확인하지 못했다.

## 2026-11-30 — 상태 크기 안정 확인, 발굴 검색 흐름을 Actions 요약에 표시

- 작업 단위와 범위: 브랜치 `claude/nice-franklin-x7ta5l`(main `d39a5b2` 기준, 이후 `ec8c8d4` 병합). [정책 대응표](policy-map.md) 2026-11-30 항목.
- 확인된 것(11-30 03:47 KST AI 정규 실행): 실행 성공, 유료 요청 65건·$0.152, 발굴 검색 6회. `ai-runtime.age` 5,128,961 → 5,145,171바이트(하루 약 16 KB, 11-29 낮 추가 실행에서 #104 오래된 후보 정리 114건 뒤). 공개 혜택 14 → 15건, `live_check` 실패 0. 스케이트장은 아직 없다.
- 변경: `discovery_search.funnel`, `ai_usage.markdown`의 "발굴 검색 흐름" 절, `cloud_daily.day_review`가 요약에만 넘김, 테스트 `test_discovery_search.py`.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과.
- 미검증: 다음 AI 실행의 Actions 요약에 이 절이 실제로 나오는지와, 스케이트장이 어느 단계(미등록 사이트·미조사·게이트 보류)에서 멈췄는지.

## 2026-11-30 — 공개 화면 점검: 거절 이유 세분, 프롬프트 v3

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `d39a5b2` 기준, 이후 `74da13c` 병합). [정책 대응표](policy-map.md) 2026-11-30 항목.
- 11-30 확인 결과(03:47 KST 정규 실행): 완료, AI 65건 $0.152(발굴 검색 3건·웹 검색 6회 $0.068). `ai-runtime.age` 5,145,171바이트(16 MiB의 31%, 전날 수동 실행 뒤 +16 KB), 정리 `prompts: 0`. 품질 리포트 통과(경고 3: eshare robots 8회, 청약 추천 규칙 카드, 점검 거절). 혜택 15건, 회귀 묶음 220건 재생 변화 없음. 축제 추천에 부산 해운대 빛축제가 들어감(축제 목록이 전국이라 규칙 위반 아님, 사용자 판단 대기).
- 문제: 점검이 `quote_not_in_field:item.valid_until`·`pick.lines`로 거절. 그날 혜택 2건의 `valid_until`이 빈 값이라 빈 칸 인용으로 추정하나 확인 못 함.
- 변경: `ops_review.review`·`_miss`(거절 이유 코드), `ops-review-system.md` v3(빈 칸·여러 줄·날짜 칸 규칙). 테스트 `test_ops_review`.
- 실제 실행한 검사·결과: 전체 단위 테스트 1277 통과(건너뜀 1).
- 미검증: 다음 실행에서 점검이 통과하는지, 거절되면 어떤 이유 코드가 나오는지.

## 2026-11-29 — 정리 기록에 프롬프트 사본 수

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `7665f3e` 기준).
- 확인 결과(11-29 12:12 KST 수동 실행): `ai-runtime.age` 7,856,503 → 5,128,961바이트. 실행 폴더 3.43 → 1.76 MiB, 파일 2,547 → 1,825개(폴더 383 → 324개, 폴더당 약 1개 감소 = `prompt.txt`). #104 정리: 실행 121·입력 87·원문 156, 오래된 후보 114·원문 목록 152 연결 해제. 품질 리포트 통과(경고 2: culture TLS 4회, eshare robots 6회). 공개 화면 점검은 `already_tried`(하루 1회 기록이 저장돼 작동).
- 문제: `prune`이 지운 프롬프트 사본 수를 세지만 `runtime_report`가 정해진 칸만 옮겨 `prompts`가 빠졌다.
- 변경: `cloud_daily.runtime_report`(`prompts` 포함), `ai_usage.markdown`("오늘 정리" 줄에 프롬프트 사본 수). 테스트 `test_gate_corpus`.
- 실제 실행한 검사·결과: 전체 단위 테스트 1276 통과(건너뜀 1).
- 미검증: 다음 실행의 `ai-usage.json`에 `prompts`가 남는지(사본은 이미 지워져 0이 정상).

## 2026-11-29 — 발굴 검색 매일 동작 확인, 암호화 상태 상한 16 MiB

- 작업 단위와 범위: 브랜치 `claude/nice-franklin-x7ta5l`(main `668a6b4` 기준, 이후 `104c29e` 병합). [정책 대응표](policy-map.md) 2026-11-29 항목.
- 확인된 것(11-29 03:46 KST AI 정규 실행): 실행 성공, 유료 요청 65건·$0.145. 발굴 검색이 다시 웹 검색 6회를 했다(#100 효과). 공개 혜택 14→12건(공유누리 성북구 강좌 2건 빠짐), AI 추천 4개 유지, `live_check` 실패 0. 스케이트장은 아직 없다.
- 문제: `ai-runtime.age` 7,289,476 → 7,856,503바이트. 압축 7,854,399바이트로 사전 검사 7.5 MiB까지 약 10 KB. 실행 기록 383개 중 281개가 참조 중이라 보관 기간으로 줄지 않는다.
- 변경: `cloud_state.MAX_CIPHER` 16 MiB, `MAX_RESPONSE` 24 MiB, `age_state.PREFLIGHT_PACKED` 15 MiB, `quality_report.STATE_CAP`이 `MAX_CIPHER`를 따름, `ai_usage` 문구, 테스트 `test_age_state.py`.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과.
- 미검증: GitHub에 8 MiB 넘는 상태 파일을 실제로 쓰고 읽는 것은 아직 일어나지 않았다(내일 크기는 약 8.4 MB 예상).

## 2026-11-29 — 실행 상태 사전 검사 직전: 프롬프트 사본 정리, 품질 리포트 기준, 점검 거절 위치

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `668a6b4` 기준). [정책 대응표](policy-map.md) 2026-11-29 항목.
- 11-29 확인 결과(03:46 KST 정규 실행): 완료, AI 65건 $0.145(발굴 검색 4건·웹 검색 6회 $0.068). 점검 뒤 다시 저장 `ok`. 공개 화면 점검은 새 문법 시험 통과 뒤 실제 요청($0.0016)까지 갔으나 `quote_not_in_field`로 거절. 추천 4개 모두 AI 문장. 품질 리포트 통과(경고 4: 혜택 14→12, eshare robots 4회, 점검 거절, 실행 상태 94%). 회귀 묶음 195건 재생 변화 없음.
- 문제: `ai-runtime.age` 7,856,503바이트, 사전 검사 한도까지 약 8 KB. 큰 부분은 실행 폴더 3.43 MiB(2,547개), 입력 1.69 MiB(458개), 원문 1.37 MiB. 참조 중: 실행 281/383, 입력 311/458, 원문 609/613.
- 변경: `claude_trial`(실행 폴더에 `prompt.txt`를 쓰지 않음), `runtime_retention.prune`(모든 실행 폴더의 `prompt.txt` 삭제, `prompts` 개수), `quality_report._state`(하루 증가분을 더해 사전 검사 한도를 넘으면 오류), `ops_review.review`(`quote_not_in_field:<종류>.<칸>`). 테스트 `test_runtime_retention`·`test_quality_report`·`test_ops_review`.
- 실제 실행한 검사·결과: 전체 단위 테스트 1267 통과(건너뜀 1). 11-29 공개본에 바뀐 품질 리포트를 돌리면 실행 상태가 오류 1로 나온다.
- 미검증: 프롬프트 사본 삭제로 줄어드는 크기(실행 폴더당 4~9 KB 원본, 압축 기준 약 1 MiB로 추정)와 다음 실행이 사전 검사를 통과하는지는 다음 실행 `runtime`·`retention` 기록으로 확인한다. 줄어드는 양이 부족하면 실행 폴더 분리를 서둘러야 한다.

## 2026-11-29 — 오래된 후보 기록 정리(참조 때문에 남던 기록)

- 작업 단위와 범위: 브랜치 `claude/blissful-ptolemy-lsbmfs`(main 기준). 승인 범위는 [정책 대응표](policy-map.md) 2026-11-29 항목.
- 확인된 것(11-29 03:47 AI 실행, `ai-usage.json` `runtime`): 압축 7,854,399바이트(사전 검사 7,864,320바이트까지 약 1만 바이트). 조사 실행 기록 383개 중 281개, 입력 458개 중 311개, 원문 사본 613개 중 609개를 현재 기록이 가리킨다. 검토 상태가 한 번 조사한 후보를 지우지 않고 원문 사본 목록도 기한이 없어서다. 보관 기간을 더 줄여도 효과가 없다.
- 변경: `runtime_retention.forget_stale`(14일 넘게 조사하지 않은 비공개 후보 행·14일 넘게 읽지 않은 원문 목록 항목 삭제, 정리 전 실행), `config/tuning.json` `runtime.stale_candidate_days` 14(하한 14), 정리 결과를 `.tools/cloud-state/retention.json`에 남겨 `runtime_report.retention`·Actions 요약에 표시, 테스트.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과(1272). 기존 테스트 하나가 원문 목록 시각을 0(1970년)으로 두고 있어 새 규칙으로 지워지므로, 최근 시각으로 바꾸고 기존 비교 항목만 보도록 고쳤다.
- 미검증: 14일 넘은 후보가 몇 건인지는 키가 없어 모른다. 머지 뒤 첫 AI 실행의 `runtime.retention.forgotten`과 `ai-runtime.age` 크기로 본다. 다시 조사되는 후보 수(비용)는 `ai-usage.json` research 건수로 본다.

## 2026-11-29 — 수동 한 사이클 재실행 안내 문서

- 작업 단위와 범위: 브랜치 `claude/gifted-fermat-zzte9d`(main `668a6b4` 기준). 사용자 요청("수동 사이클 실행 방법을 신규 guide 문서를 md 파일로 만들고 readme.md에 업데이트").
- 변경: [수동 한 사이클 재실행 안내](../manual-cycle.md) 추가(보건소·청약(선택) → 수집 수동 실행 → AI `check_only=false`·`refresh_completed_day=true` → 자동 `승인 스냅샷 게시`, 사전 확인·결과 상태·하지 않는 것). `README.md`와 [실행 구조](../architecture.md) §12에 링크. 코드·워크플로·한도는 바꾸지 않았다.
- 근거로 읽은 코드: `cloud_daily.cloud_run`(추가 실행은 오늘 수집 `ready` 확인 뒤에만 소모, 검사 전 `runtime_room`), `cloud_state.refresh_completed_day`(완료된 날·미사용·미정산 없음일 때만), `collection_snapshot.restore`(오늘 스냅샷 1개를 덮어씀 → 최신 수집 사용), `briefing-pages.yml`·`ai-daily.yml` 입력.
- 실제 실행한 검사·결과: 전체 단위 테스트 1265 통과(건너뜀 1, 문서를 참조하는 테스트 확인용). 프런트 변경이 없어 E2E는 돌리지 않았다. 워크플로는 실행하지 않았다.
- 미검증: 문서 순서대로 실제 수동 사이클을 돌려 보지 않았다(오늘 11-29 정규 AI 실행은 03:46 KST 완료, 추가 실행 1회는 미사용으로 보임).

## 2026-11-28 — 마트 출처 제목 키워드에 `페스타`·`고래잇` 추가

- 작업 단위와 범위: 브랜치 `claude/tender-mccarthy-r40z96`(main `04eb11c` 기준). 사용자 요청("키워드 추가부터 진행해줘").
- 배경: 10월 이마트 고래잇페스타는 제목에 "최대 50% 할인"이 있어 `retail` 키워드를 통과했다. 제목이 "‘고래잇 페스타’ 개최"처럼 행사명만 있으면 기존 키워드(할인·행사·쓱데이·혜택·세일·최저가·페스티벌·특가)에 걸리지 않는다. "페스타"는 "페스티벌"의 부분 문자열이 아니다.
- 변경: `sources/retail.json` `keywords`에 `페스타`, `고래잇` 추가, `scripts/generate_sources.py`로 `sources.yaml` 재생성. 테스트 `test_core_sources.test_retail_newsroom_keeps_festa_titles_without_discount_words`(실제 출처 JSON의 키워드로 할인 단어 없는 행사 제목 2건은 통과, 무관한 기사 1건은 제외).
- 영향: 같은 뉴스룸 목록 1페이지의 제목 거르기만 넓어진다. HTTP 수(기본 95·상한 100), robots, 공개 게이트, 조사 프롬프트·fingerprint는 그대로다. 후보가 늘면 하루 조사 40회 안에서 처리된다.
- 실제 실행한 검사·결과: 전체 단위 테스트 1265 통과(건너뜀 1). 프런트는 바뀌지 않아 E2E는 돌리지 않았다.
- 미검증: 이 세션에서 신세계 뉴스룸 접속이 막혀(프록시 403) 12월 고래잇 페스타 기사가 올라왔는지, 실제 제목이 무엇인지 확인하지 못했다. 다음 수집 실행의 `retail` 후보에서 본다. 목록 2페이지 읽기, 롯데마트·홈플러스 출처 추가는 하지 않았다.

## 2026-11-28 — 공개 화면 점검 복구: 점검 뒤 다시 저장, 형식 v2

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `e9f07f4` 기준). [정책 대응표](policy-map.md) 2026-11-28 항목.
- 11-28 확인 결과(03:47 KST 정규 실행): 완료, AI 62건 $0.079(분류 안 된 요청 0). 품질 리포트 통과(오류 0·경고 2). 생활숲이 혜택 목록에서 빠짐. 혜택 추천이 `benefit`으로 집계됨(모델 요약이 고르지 않은 혜택을 언급해 `summary_item` 거절, 규칙 카드). 청약 추천 AI 문장. 회귀 묶음 185건 재생 변화 없음. `ai-runtime.age` 6.95 MiB(87%, #98·#99 효과); 큰 부분은 실행 폴더 3.07 MiB(2,132개), `.tools/ai-inputs/` 1.62 MiB(427개), `cache/ai_review/` 1.33 MiB.
- 원인: 공개 화면 점검 멈춘 이유가 처음 기록됐다(`completed response missing or corrupt`). 점검이 실행 상태 저장 뒤에 돌아 11-26 문법 시험의 통과 기록·응답 캐시가 저장되지 않았고, 원장의 완료 기록 때문에 같은 시험이 매일 멈췄다.
- 변경: `cloud_daily.cloud_run`(점검 뒤 `save_runtime` 한 번 더, `after_review_save`), `age_state.FOLDERS`(`cache/ops_review/`), `wire_format.OPS_REVIEW_WIRE` v2. 테스트 `test_cloud_daily`(점검 뒤 저장 순서, 점검 기록이 실행 상태에 포함).
- 실제 실행한 검사·결과: 전체 단위 테스트 1263 통과(건너뜀 1).
- 미검증: 다음 실행에서 새 문법 시험이 통과하고 점검이 지적 또는 빈 목록으로 끝나는지, `after_review_save`가 `ok`인지. `.tools/ai-inputs/` 정리 필요 여부는 며칠 크기 추이를 보고 따로 제안한다.

## 2026-11-28 — 실행 상태 구성: 참조 중이라 정리되지 않는 수 기록

- 작업 단위와 범위: 브랜치 `claude/blissful-ptolemy-lsbmfs`(main `e9f07f4` 기준).
- 확인된 것(11-28 03:47 AI 실행, `ai-usage.json` `runtime`, `292066c`에서 추가된 기록): 압축 7.29 MB 중 조사 실행 기록(`.tools/claude-trial/live/runs`) 2,132개 파일 약 3.07 MiB, 조사 입력(`.tools/ai-inputs`) 427개 약 1.62 MiB, `cache/ai_review` 1,073개 약 1.33 MiB. 응답 캐시를 분리한 뒤에도 이 셋이 약 6 MiB다.
- 변경: `runtime_retention.referenced_share`(실행 기록·입력·원문 사본마다 저장 수와 현재 기록이 참조하는 수, 숫자만), `cloud_daily.runtime_report`에 `references`로 추가, `ai_usage.markdown`이 Actions 요약에 표로 보인다. 정리 규칙·보관 기간은 바꾸지 않았다.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과(1263).
- 미검증: 실제 참조 비율은 머지 뒤 첫 AI 실행의 `ai-usage.json` `runtime.references`에서 본다. 대부분이 참조 중이면 보관 기간을 더 줄여도 효과가 없고, 오래된 검토 상태가 계속 가리키는 기록을 정리하는 규칙(사람 승인 필요)을 검토한다.

## 2026-11-28 — 보관 1일 효과 확인, 발굴 검색이 응답 캐시에 막힌 문제

- 작업 단위와 범위: 브랜치 `claude/nice-franklin-x7ta5l`(main `e9f07f4` 기준).
- 확인된 것(11-28 03:47 KST AI 정규 실행, `briefing-data` 기준):
  - 실행 성공, 유료 요청 62건·$0.079.
  - `ai-runtime.age` 8,249,985 → 7,289,476바이트(#98 보관 1일 효과, 8 MiB까지 약 1.1 MB).
  - 공개 혜택 12 → 14건, AI 추천 4개 유지, `live_check` 실패 0. 스케이트장은 아직 없다.
- 문제: 발굴 요청이 0건이었다(`ai-usage.json`에 `other` 없음). 원장은 요청 본문 해시를 요청 ID로 쓰고, 같은 본문이 이미 완료됐으면 저장된 응답을 돌려준다(`claude_trial._request`). 발굴 본문은 지역·달·도구 설정뿐이라, 11-27 요청과 11-28 요청이 같았다. 즉 발굴 검색이 한 달에 한 번만 돌게 돼 있었다.
- 변경: `web_search.discovery_text`에 기준일(`today`, 입력 `now`의 날짜)을 넣고, `validate_discovery`가 `now` 형식을 검사한다. 테스트 `test_discovery_search.py`.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과.
- 미검증: 다음 실행에서 발굴 요청 3건·검색 6회가 다시 기록되는지(`ai-usage.json` `other`).

## 2026-11-27 — 정규 실행 확인 후속: 멈춘 이유 기록, 실행 상태 구성 기록

- 작업 단위와 범위: 같은 브랜치 `claude/bold-hamilton-85dxai`에 main `0fba51f`(#96·#97)를 머지(진행 기록 충돌만, 두 절 모두 보존)하고 이어서 고쳤다([정책 대응표](policy-map.md) 2026-11-27 항목).
- 11-27 확인 결과: 공개 완료, AI 77건 $0.159(그중 분류 안 된 요청 3건·웹 검색 6회 $0.068). `ai-runtime.age` 8,249,985바이트(98%)로 다시 상한 근처, 품질 리포트 오류 1(이 상태). 공개 화면 점검 `stopped_before_result`(원장 행 없음, 이유 기록 없음). 청약 추천은 사실 검사(`fact`) 거절로 이틀째 규칙 카드. 회귀 묶음 174건 재생 변화 없음. #95 미머지라 혜택 추천은 여전히 측정으로 집계, 생활숲 공개 중.
- 원인 조사(점검): 11-27 공개본(항목 73개, 23 KB)으로 입력을 만들어 저장·재검증 왕복이 서버 검증과 같음을 확인했다(입력 불일치 아님). 스키마는 고정이고 11-26 문법 시험이 통과했다. 원인은 확정하지 못했다.
- 변경: `ai_review.invoke`(멈춘 이유 `reason`), `ops_review.refresh`(결과에 `reason`), `age_state.runtime_breakdown`, `cloud_daily.runtime_report`·`day_review`, `ai_usage`(`runtime` 행·요약 표·멈춘 이유), `quality_report._runtime_parts`. 테스트 `test_age_state`·`test_ai_review`·`test_ops_review`·`test_gate_corpus`.
- 실제 실행한 검사·결과: 전체 단위 테스트 1253 통과(건너뜀 1).
- 미검증: 다음 AI 일일 실행의 `ai-usage.json`에 `runtime`과 점검 멈춘 이유가 실제로 남는지. 큰 폴더가 보이면 줄이는 방법을 따로 제안한다.

## 2026-11-26 — 첫 운영 확인 후속: 승인 항목 보류 규칙 재적용, 점검 10개 제한, 사용량 분류, 품질 리포트 시점

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `a513d8c` 기준). 11-26 새벽 확인에서 찾은 4건을 사용자가 승인했다([정책 대응표](policy-map.md) 2026-11-26 항목).
- 11-26 확인 결과: 공개 혜택 13건, 품질 리포트 통과(경고 4). 실행 상태 98%→91%, 혜택 추천 AI 문장(adaptive-high, $0.0031), 측정 종료, 새 조사 형식 실패 없음(조사 15건), 회귀 묶음 166건 재생 변화 없음, 정부·문화 출처 회복. 하루 AI 68건 $0.080. 청약 추천은 검사 거절로 규칙 카드.
- 변경: `auto_release.rule_withdrawals`와 `operations.check_auto` 호출, `auto_publish.ORG_APPLY`·`PERSON_APPLY`·`organisation_applies`·`past_text`(decide에도 적용), `ai_usage._kind`(정규 설정), `ops_review`(10개 초과는 자르기, 전부 검사), `ops-review-system.md` v2, `quality-report.yml`(AI 일일 실행 뒤에도), 테스트 `test_rule_withdrawals.py`·`test_ops_review.py`·`test_gate_corpus.py`·`test_auto_publish.py`.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과. 11-26 승인 기록·공개 항목 17건에 새 규칙을 적용하면 생활숲 1건만 철회 대상이다.
- 미검증: 다음 재확인에서 생활숲이 실제로 빠지는지, AI 일일 실행 뒤 품질 리포트가 도는지, 점검이 10개 이하로 통과하는지는 머지 뒤 실행에서 본다.

## 2026-11-27 — 응답 캐시를 실행 상태에서 분리(ai-runtime.age 98%)

- 작업 단위와 범위: 브랜치 `claude/blissful-ptolemy-lsbmfs`(main `0fba51f` 기준). 승인 범위는 [정책 대응표](policy-map.md) 2026-11-27 항목.
- 확인된 것: 11-27 AI 실행 뒤 `ai-runtime.age` 7.87 MiB(상한 8 MiB의 98%). briefing-data 이력으로 11-10 2.09 → 11-24 7.85 → (보관 축소) 11-25 7.28 → 11-26 7.87 MiB. 보관 기간 축소는 참조되지 않은 실행 기록만 지우고, 원장이 가리키는 응답 캐시(하루 약 77건)는 정리 대상이 아니라 계속 쌓인다. 사전 검사 기준(압축 7.5 MiB)을 넘어 11-28 실행이 유료 호출 없이 멈출 수 있었다.
- 변경: `response_archive.py`(반월 암호화 파일 복원·저장, 줄어드는 저장 거부), `cloud_state`(`file_name`으로 `responses-YYYY-MMa|b` 허용, 복원 뒤 응답 복원, `save_runtime`이 응답을 먼저 저장), `age_state.EXCLUDED`(실행 상태 묶음·사전 검사에서 응답 캐시 제외, 이전 묶음 복원은 그대로 허용), `quality_report.sizes_from_git`(반월 파일 크기 표시), 테스트 `test_response_archive.py`.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과. 새 테스트는 이전 묶음의 응답이 반월 파일로 옮겨지고 새 기기에서 되살아나는지, 바뀌지 않은 반월은 다시 쓰지 않는지, 로컬에 없는 응답 때문에 반월이 줄지 않는지, 복원 때 읽지 않은 반월을 덮어쓰지 않는지를 본다.
- 미검증: 키가 없어 실제 응답 캐시 크기는 모른다. `ai-runtime.age`가 얼마나 줄지, 반월 파일이 각각 얼마인지는 머지 뒤 첫 AI 실행의 briefing-data와 품질 리포트에서 본다. 응답 캐시가 생각보다 작으면 다른 참조 자료(검토 상태가 가리키는 실행 기록·원문 사본)가 남은 원인이다.

## 2026-11-27 — 발굴 검색 동작 확인, 실행 상태 다시 한도 근처 → 조사 기록 보관 1일

- 작업 단위와 범위: 브랜치 `claude/nice-franklin-x7ta5l`(main `0fba51f` 기준). [정책 대응표](policy-map.md) 2026-11-27 항목.
- 확인된 것(11-27 03:47 KST AI 정규 실행, `briefing-data` 기준): 실행 성공, 유료 요청 77건·$0.159. 발굴 요청 3건이 웹 검색 6회를 실제로 했다(`other` $0.068). 공개 혜택 13→12건(트레이더스 16주년 행사가 빠짐, 원인 미확인), AI 추천 4개 유지, `live_check` 실패 0. 스케이트장은 아직 공개본에 없다. 발굴 결과 URL·후보 수는 비공개라 확인하지 못했다.
- 문제: `ai-runtime.age` 7,631,716 → 8,249,985바이트(하루 +618 KB, 8 MiB까지 약 138 KB).
- 변경: `config/tuning.json` `runtime.keep_days` 2→1(하한 1), `runtime_retention` 주석, 테스트 `test_runtime_retention.py`.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과.
- 미검증: 다음 실행에서 정리 뒤 사전 검사를 통과하는지, 저장 뒤 크기가 얼마인지.

## 2026-11-26 — 보건소: 체력측정 공지 후보 단어·강서 운동처방실 상시 사업

- 작업 단위와 범위: 브랜치 `claude/blissful-ptolemy-lsbmfs`(main `a513d8c` 기준). 사용자가 구 소식지의 "서울체력장 강서센터" 안내가 왜 안 잡혔냐고 묻고 개선안 A·B를 승인했다([원 승인 이력](../../AGENTS.history.md) 보건소 2026-11-11 절의 2026-11-26 항목).
- 원인(11-26 `briefing-data` 공개본): 강서구보건소 게시판 최근 60일 11건에 체력 관련 공지가 없었다. 구청 공지(`/gs040101`)는 robots 차단이라 읽지 않고, 지면 소식지는 수집 대상이 아니다. 다른 구의 서울체력장 공지도 '무료'가 없으면 `hint`가 꺼져 조사 후보가 아니었다(서대문 11-13 글).
- 변경: `health_notices.HINT`에 체력·체성분·운동처방 추가(채용·합격 공고는 기존 제외 단어로 빠짐). `sources/health_notices.json` `health_programs`에 강서구 `/health/ht020101` "체력측정·운동상담(운동처방실)" 추가, `sources.yaml` 재생성.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과(1244). 이 환경에서 강서구 robots(`Allow: /health`)와 `/health/ht020101` 200 응답을 직접 받아, `check_program` 통과와 `page_text`(main 영역, 1,057자)에 운동처방실 안내가 들어 있음을 확인했다.
- 주의: 이 페이지는 "3층 운동처방실·전화 예약"으로 적혀 있어 소식지의 "2층 서울체력장·손목닥터9988 앱 예약(12/1부터)"과 다르다. AI 보건소 문장은 페이지 본문 그대로를 근거로 쓰므로 옛 안내가 나갈 수 있다. 페이지가 바뀌면 본문 해시가 바뀌어 다시 쓴다.
- 미검증: 다음 보건소 수집 실행에서 이 페이지가 `checked`가 되는지, AI 문장이 붙는지는 머지 뒤 `briefing-data/health-notices.json`·`ai-health-notes.json`에서 본다.

## 2026-11-26 — 장보기 카드별 기준일 표시

- 작업 단위와 범위: 브랜치 `claude/laughing-franklin-4v8jj6`. 프런트만 변경.
- 변경: 장보기 시세 각 줄의 가격 아래에 `MM.DD 기준`을 붙였다. 농·수산물은 조사일(당일 값이 없어 1일전 값을 쓰면 조사일 하루 전, KAMIS "1일전"은 달력 기준 전날), 육류·계란은 축평원 조사일이다. `PriceRow.priceDate` 추가.
- 실제 실행한 검사·결과: `npm test` 142 통과, `npm run typecheck`·`npm run build` 통과, 장보기 E2E 16 통과(카드 기준일 검사 추가), 390·1440px 화면 확인.
- 미검증: 배포 뒤 라이브 화면.

## 2026-11-26 — 첫 정규 실행 확인: 보관 축소 효과, 발굴 검색 0회

- 작업 단위와 범위: 브랜치 `claude/nice-franklin-x7ta5l`(main `8517972` 기준, 이후 `564cd68`·`df95bb7` 병합).
- 확인된 것(11-26 03:47 KST AI 정규 실행, `briefing-data` 공개본 기준):
  - 실행 상태 저장 성공(`ai-status` ok). `ai-runtime.age`는 8,226,620 → 7,631,716바이트로 줄었다.
  - 공개 혜택 12 → 13건, AI 추천 4개 유지, `live_check` 실패 0. 유료 요청 68건, 원장 기준 $0.080.
  - 발굴 검색은 돌았지만 검색이 0회였다. 실행 폴더가 없는 요청(`other`) 3건, 합계 $0.000365로 지역 3곳과 수가 같다. 요청당 약 $0.0001이면 검색 없이 "완료"만 답한 것이다. 모델이 도구를 쓰지 않기로 한 것으로 본다.
- 변경: 발굴 요청에만 `tool_choice: {"type": "any"}`를 넣었다(`claude_trial.ClaudeClient.web_search`). 도구가 `web_search` 하나뿐이라 검색이 강제된다. Haiku 5.5는 강제 `tool_choice`를 받는다(공식 이전 안내). 요청당 `max_uses` 2와 하루 50회·월 원장 상한은 그대로다. 후보 보충 검색(`search_lead`)은 바꾸지 않았다.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과.
- 미검증: 강제 선택으로 실제 검색이 일어나는지와 결과 URL은 다음 AI 실행의 `ai-usage.json`(`other.web_searches`)에서 본다. 스케이트장은 아직 공개본에 없다.

## 2026-11-25 — 효과 없는 호출 정리(E) 사전 측정: 보류, 12월 초 재판단

- 작업 단위와 범위: [개선 단계](improvement-phases.md) E. 사용자가 측정 결과를 보고 "지금은 두기"를 골랐다. 코드·호출 변경 없음.
- 측정 방법: `briefing-data` 공개본 이력(11-20~11-25)과 AI 실행 로그로 종류별 공개 결과를 셌다. `ai-usage.json`은 1일치뿐이고 그날은 분류 버그(PR #86에서 수정) 상태라 쓰지 않았다.
- 결과:
  - 축제 소개 대조(`festival_check`, 하루 약 $0.0003): 6일 동안 공개 메모 0건.
  - 보건소 공지 분류(`notice_triage`, 하루 약 $0.0003): 11-25 공지 129건 중 키워드 규칙(`notice_triage.SUPPORT`)만 쓰면 25건, 모델 판단을 더하면 24건을 접는다. 모델이 바꾼 것은 「식품의 기준 및 규격(고시)」 개정 안내 1건(키워드 `고시`, 모델은 유지). 키워드 없이 접힌 공지는 0건.
  - 주제 카드(`topic`, 하루 약 $0.001): AI 카드는 날마다 0~3개(카드당 항목 1개)였고 규칙 대체(`used_fallback`)가 잦았다. 같은 날 규칙 카드(`basis_cards`)는 3종류 항목 4~7개. 단 규칙 카드는 11-24 확장 낱말 규칙을 소급 적용해 계산했으므로 규칙 쪽에 유리한 비교다.
  - 세 호출 합계 월 약 $0.05. 정리 효과는 비용보다 코드·장애 지점 축소다.
- 다음: 12월 초(12-02 예약 확인)에 `ai-usage.json` 7일치(종류별 비용 대비 공개 결과, 품질 리포트 `AI` 경고)와 AI 공개 화면 점검 결과를 더해 축제 소개 대조 중단·공지 분류 키워드 전환·주제 카드 규칙 전환을 다시 판단한다.

## 2026-11-25 — AI 공개 화면 점검(F)

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `5a97aed` 기준). [개선 단계](improvement-phases.md) F. 승인 범위는 [정책 대응표](policy-map.md) 2026-11-25 다섯 번째 항목.
- 변경: `ops_review.py`(입력 구성·검사·하루 1회 실행), `wire_format`(`ops-review-wire-v1`: ref·field·quote·issue, 자유 문장 없음), `claude_trial.KINDS['ops_review']`·`_validate_ops_review`, 프롬프트 `ops-review-system.md` v1(예시 포함), `cloud_daily.day_review`(공개 뒤 점검 → 그 요청까지 포함한 사용량 → 회귀 묶음), `ai_usage`(그날 행·Actions 요약에 점검 결과), `quality_report`(지적을 경고로), AGENTS.md 일일 상한 한 줄, 테스트 `test_ops_review.py`·예시 검사·문법 시험 목록.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과. 11-25 공개본으로 입력을 만들면 항목 73개(보건소 29·청약 15·축제 13·혜택 12·추천 4), 약 1.5만 자다.
- 미검증: 실제 모델이 무엇을 지적하는지, 인용 검사에 몇 번 걸리는지는 머지 뒤 AI 실행의 `ai-usage.json` `ops_review`와 품질 리포트 경고로 본다. 1주 동안 지적이 사람 판단과 맞는지 확인해 쓸모를 판단한다(E와 같은 기준).

## 2026-11-25 — 의미 판단을 조사 형식으로(C 1단계): 신청 주체·멈춤

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `1037ddf` 기준). [개선 단계](improvement-phases.md) C. 승인 범위는 [정책 대응표](policy-map.md) 2026-11-25 네 번째 항목.
- 변경: `research_guard.SEMANTIC_FIELDS`(`applicant`·`closure`), `wire_format`(값 검사, 두 필드는 빠져도 됨), `docs/ai/schemas/research-extraction-v3.schema.json`(두 필드 분기), `auto_publish.decide`(`not_personal`·`closed_by_source` 보류), `research-system.md` v2, `ai_review`의 지문 연결 상수 제거, 테스트(`test_wire_format.py` 새 필드·이전 응답 호환, `test_auto_publish.py` 보류만 늘어남, 연결 장치 테스트 2건 삭제, 프롬프트 버전 문자열).
- 실제 실행한 검사·결과: 전체 단위 테스트 통과.
- 미검증: 모델이 새 필드를 실제로 얼마나 채우는지, 재조사로 보류가 몇 건 늘어나는지는 머지 뒤 AI 실행의 게이트 회귀 묶음 재생(`ai-usage.json`의 `gate_corpus`)과 보류 사유(`not_personal`·`closed_by_source`)로 본다. 새 스키마 문법 시험은 첫 조사 요청에서 자동으로 돈다.
- 다음: 재조사가 끝나면(4~5일) 정규식 규칙별로 회귀 묶음에서 끄고 켜 영향을 비교한 뒤 겹치는 규칙을 줄인다.

## 2026-11-25 — 운영 조정 값 설정 파일 분리(G)

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `9facf33` 기준, 이후 `8517972` 병합). [개선 단계](improvement-phases.md) G. 승인 범위는 [정책 대응표](policy-map.md) 2026-11-25 세 번째 항목.
- 변경: `config/tuning.json`(값 12개, 승인 범위·단위·이유), `tuning.py`(검사·읽기, 잘못되면 예외), `festival_pick`·`runtime_retention`·`quality_report`·`gate_corpus`·`live_check`·`ai_usage`가 상수 대신 설정을 읽는다. 테스트 `test_tuning.py`(커밋된 파일 유효, 모든 값이 코드에서 쓰이고 그 외 값 없음, 범위 밖·형식 오류 거절, 파일 누락·모르는 이름 예외).
- 실제 실행한 검사·결과: 전체 단위 테스트 통과. 각 모듈이 읽는 값이 분리 전 상수와 같음을 확인했다(동작 변화 없음). main의 보관 축소(조사 2일·검증 1일, PR #89)와 병합하며 그 값을 설정 파일로 옮기고 범위 하한을 그 승인값으로 잡았다.
- 다음: 범위를 바꿀 일이 생기면 대응표에 승인을 남긴 뒤 `min`/`max`를 고친다.

## 2026-11-25 — AI 추가 실행 저장 실패(8 MiB)와 실행 상태 보관 축소

- 작업 단위와 범위: 브랜치 `claude/nice-franklin-x7ta5l`(main `7a5367c` 기준). [정책 대응표](policy-map.md) 2026-11-25 마지막 항목.
- 확인된 것: 수집 재실행(run 45539326917)은 성공했다(공개본 혜택 12건, AI 추천 4개 유지, 자치구 후보 39→66건, 강서구 4→5건). 이어 사용자 요청으로 돌린 AI 추가 실행(run 45551555583, `refresh_completed_day`)은 약 13분 뒤 `cloud_stopped_requires_review`, `ValueError: encrypted state exceeds 8 MiB`로 멈췄다. 실행 전 `ai-runtime.age`는 8,226,620바이트였다. 공개본·`ai-usage.json`은 바뀌지 않았고 오늘 추가 실행 1회는 소진됐다.
- 변경: `runtime_retention.KEEP_DAYS` 3→2, `KEEP_VERIFY_DAYS` 3→1, 테스트 `test_runtime_retention.py`.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과.
- 미검증: 키가 없어 실행 상태를 열어 보지 못했다. 사전 검사(압축 7.5 MiB)를 통과하고도 저장에서 넘친 이유(늘어난 자치구 후보 조사분이 하루 증가량을 키웠는지)는 추정이다. 다음 정규 실행에서 정리 건수·`ai-runtime.age` 크기·발굴 검색 결과(`ai_discovery`)를 본다.

## 2026-11-25 — 목록에 없는 행사 찾기: 자치구 뉴스 범위 확장과 AI 발굴 검색

- 작업 단위와 범위: 브랜치 `claude/nice-franklin-x7ta5l`(main `4914eff` 기준, 이후 `9facf33` 병합). 승인 범위는 [정책 대응표](policy-map.md) 2026-11-25 항목.
- 배경: 강서구 마곡광장 윈터 스케이트장(12-24~2027-01-24, 구청 인스타그램 게시)이 화면에 없었다. 자치구 뉴스는 구별 첫 페이지의 혜택 단어 제목만 받았고, AI 웹 검색은 이미 목록에 있는 후보의 빈 필드만 채웠다. 목록에 없는 행사를 찾는 경로가 없었다.
- 변경: `sources/seoul.json` `district_keywords`, `sources/gangseo.json`·`eunpyeong.json` `district_pages: 2`, 스키마 두 항목, `collectors/districts.py`(`title_words`·`collect_more`), `cli.py`(2페이지는 다른 출처 수집 뒤 남은 예산으로, `ai_discover`), `web_search.py`(발굴 입력 계약·`result_rows`), `claude_trial.py`(발굴 입력 분기, 결과 행에 제목), `discovery_search.py`(새 모듈), `ai_daily.py`(`discover_events` 정책, 기본 켜짐), `age_state.py`(새 캐시 보관), 테스트 `test_discovery_search.py`·`test_ai_review.py` 1건.
- 실제 실행한 검사·결과: `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests` 전체 통과.
- 미검증: 작업 환경의 네트워크 정책이 `mediahub.seoul.go.kr`을 막아, 늘린 키워드·2페이지가 실제 강서구 목록에서 무엇을 더 잡는지 확인하지 못했다. 발굴 검색의 실제 결과(어떤 URL이 나오고 몇 건이 등록 출처인지)와 비용은 머지 뒤 첫 AI 일일 실행의 `report.json` `ai_discovery`와 `ai-usage.json`에서 본다. 스케이트장 안내가 등록 출처(구청·미디어허브)에 올라오지 않았다면 이번 변경으로도 후보가 되지 않고 `source_candidates`에만 남는다.
- 다음: 1주일 동안 `ai_discovery.new_leads`·자동 공개 기여·`source_candidates`를 보고, 자주 나오는 미등록 공식 호스트(예: 구 시설 예약 사이트)를 출처로 등록할지 판단한다. 2페이지가 `http_budget`으로 자주 건너뛰어지는지도 본다.

## 2026-11-25 — 혜택 추천 높은 추론 설정 전환, 요청 설정 측정 종료

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `db4e4f4` 기준). [개선 단계](improvement-phases.md) 2026-11-24 재조정 D. 승인 범위는 [정책 대응표](policy-map.md) 2026-11-25 두 번째 항목.
- 변경: `pick_common.REGULAR_VARIANTS = {'benefit': 'adaptive-high'}`와 `daily_draft`가 그 설정으로 `invoke`, `ai_daily`의 `variant_trial.daily_step` 호출 제거(`measurement: ended`), 테스트 `test_benefit_pick.py`(설정 전달 확인)·`test_ai_daily.py`(측정 요청 없음).
- 실제 실행한 검사·결과: 전체 단위 테스트 통과.
- 미검증: 실제 통과율은 다음 AI 실행부터 `picks.benefit`(source·errors)과 `ai-usage.json`의 `benefit` 비용으로 본다. 1주 동안 규칙 카드 대체가 측정(1/11)보다 잦으면 다시 검토한다.

## 2026-11-25 — 첫 운영 확인 후속: 사용량 분류, 수집 직후 리포트, 실행 상태 용량

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `4914eff` 기준). 11-25 새벽 첫 실행 확인에서 찾은 문제를 사용자가 "진행"으로 승인했다([정책 대응표](policy-map.md) 2026-11-25 항목).
- 확인된 것: 11-24 수정 5가지 모두 공개본에 반영. `ai-corpus.age` 158건(785 KB), `ai-usage.json` 하루 56건 $0.06, 최종 공개본 품질 리포트 통과.
- 변경: `ai_usage._kind`(baseline은 일반 요청), `quality_report`(`--stage collection`, `_state` 크기 검사), `quality-report.yml`(수집 직후 실행에 단계 전달), `runtime_retention.KEEP_DAYS` 3, 테스트.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과. 11-25 수집 직후 공개본(`afcd39f`)에 `--stage collection`으로 돌리면 어제의 오탐 2건이 빠지고 실행 상태 97% 오류만 남는다. 지금 공개본은 실행 상태 98% 오류로 실패한다(실제 위험).
- 미검증: 3일 보관으로 실행 상태가 실제로 얼마나 줄어드는지는 다음 AI 실행의 정리 결과로 확인한다. 07:23 정기 품질 리포트는 11-25에 아직 한 번도 돌지 않았다(GitHub 예약 지연). 정부 출처(korea.kr 정책뉴스)는 페이지를 받았지만 키워드에 맞는 기사 링크가 0개였고 재요청은 연결이 끊겨 원인을 확정하지 못했다.

## 2026-11-24 — 게이트 회귀 묶음과 AI 효과 측정

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `3ecf0c4` 기준). [개선 단계](improvement-phases.md) 2026-11-24 재조정의 B. 승인 범위는 [정책 대응표](policy-map.md) 2026-11-24 네 번째 항목.
- 배경: 회귀 재생 도구(`evaluation.py replay`)는 있었지만 재료가 암호화 실행 상태에 5일만 남고, 당시 판정이 없어 비교가 안 되며, 자동으로 돌지 않았다. AI 종류별 비용과 공개 기여를 나란히 보는 수단도 없었다.
- 변경: `gate_corpus.py`(묶음 쌓기·정리·재생), `ai_usage.py`(종류별 사용량·공개 파일·Actions 요약), `cloud_state.FILES`에 `corpus`, `cloud_daily.day_review`(공개 뒤 실행, 실패해도 그날 결과 유지), `quality_report._ai_value`(종류별 비용 대 공개 결과, 7일 무기여·판정 변경 경고), 테스트 `test_gate_corpus.py`·`test_cloud_daily.py` 2건.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과. 실제 암호화 묶음 생성·재생은 키가 있는 AI 실행에서만 돌아 아직 확인하지 못했다.
- 미검증·다음: 머지 뒤 첫 AI 일일 실행의 Actions 요약에 "AI 사용량"·"자동 공개 게이트 재생" 표가 나오는지, briefing-data에 `ai-corpus.age`·`ai-usage.json`이 생기는지 확인한다. 묶음 크기 증가 속도(며칠치가 6 MiB에 들어가는지)를 1주 관측한다. 7일치가 쌓이면 E(효과 없는 호출 정리)를 판단한다.

## 2026-11-24 — 결과물 품질 리포트(장애를 사람보다 먼저 알리기)

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `52ab1e0` 기준). 같은 날 7건을 모두 사람이 화면에서 찾은 뒤, 구조 피드백의 1번 제안을 사용자가 승인했다([정책 대응표](policy-map.md) 2026-11-24 세 번째 항목).
- 변경: `quality_report.py`(새 검사 모듈, `live_check` 재사용, 추천 재검사는 `tab_picks` 목록과 각 모듈의 `public()`), `quality-report.yml`(수집 뒤·매일 07:23 KST·수동), 테스트 `test_quality_report.py`, verify 스킬에 사용법 한 줄.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과. 11-24 공개본에 돌리면 오류 3(농산물 조사일, 청약 AI 문장 재검사 불통과, 주제 카드 0개)·경고 2(혜택 감소, 트레이더스 요약 날짜 불일치)로 실패한다. 11-11~11-23 날짜별 공개본에도 돌려 보니 11-17 월요일 농산물 누락, 여러 날의 주제 카드 0개, 혜택·청약 추천의 규칙 카드 대체가 나왔다(11-16 이전 청약 섹션 오류는 청약 탭 도입 전이라 해당 없음).
- 미검증: 워크플로는 Actions에서 아직 돌지 않았다(머지 후 수동 실행으로 확인). 공휴일 오탐은 공휴일 목록이 없어 그대로 둔다.
- 다음: 구조 피드백 2번(공통 "지금 유효한가" 레이어)·3번(실제 원문 회귀 묶음)은 설계안으로 따로 승인받는다.

## 2026-11-24 — 주제 카드 낱말 규칙 확장, 수도권 축제 후보 창 21일

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`. 같은 날 공개본 점검 3·7번을 사용자가 선택지로 정했다([정책 대응표](policy-map.md) 2026-11-24 두 번째 항목).
- 변경: `public_topics.py`(learning·culture·shopping 낱말 규칙), `public/topic-publication.json`(`policy_sha256` 재기록), `festival_pick.py`(`METRO_WINDOW_DAYS` 21), `festival-system.md` v4, 테스트 `test_public_topics.py`·`test_festival_pick.py`.
- 실제 실행한 검사·결과: 전체 단위 테스트 통과. 11-24 공개본으로 `approved_snapshot`+`basis_cards`를 돌리면 문화·체험 1건·배움·강좌 3건 카드가 생기고, 축제 후보는 포천·양평빙송어·서울빛초롱·청계천의 빛·해운대가 된다.
- 미검증: 모델이 실제로 이 주제 카드를 고르는지와 축제 추천 문장은 다음 AI 실행에서 본다.
- 같은 브랜치 추가(점검 5번): `auto_publish.py`에 단체·기관만 신청하는 항목 보류(`not_personal`)를 더했다. 테스트는 생활숲 사례와 사람 조건이 섞인 반례("6~7세 유아기관 및 단체", "학교 밖 청소년")를 다룬다. 이미 승인된 생활숲 항목이 실제로 빠지는지는 재조사 시점에 확인해야 한다.

## 2026-11-24 — 장보기 농산물: 월요일 KAMIS 조사가 매번 빠지던 문제

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `00aec7d` 기준). 같은 날 공개본 점검 6번(농산물 조사일 11-20 고정)을 사용자가 "진행"으로 승인했다.
- 원인: `briefing-data` 이력에서 농산물 조사일이 월요일만 매번 금요일로 남았다(11-16·11-23). 11-23(월) KAMIS 일간 페이지를 프로젝트 수집기로 한 번 읽어 보니 "1일전" 열이 없는 9열 표였다(전날이 일요일). `parse_kamis`가 10열 표만 받아 월요일 표 전체를 버렸다.
- 변경: `groceries.py`가 머리글 이름으로 가격 열을 맞춘다(`KAMIS_COLUMNS`, `_kamis_columns`). 열 개수가 10이면 이전과 같고, 9이면 "1일전"만 빠진 경우에만 받아 `day_ago`를 비워 둔다. 다른 머리글 모양은 이전처럼 읽지 않는다. 공개 검사(`_clean_produce`)와 화면은 원래 `day_ago` 없음을 허용한다.
- 실제 실행한 검사·결과: `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests` 전체 통과. 새 테스트는 실제 11-23 페이지의 머리글·첫 행 값을 쓴다.
- 미검증: 수정한 파서로 실제 월요일 페이지를 다시 읽는 확인은 KAMIS가 연결을 끊어 하지 못했다. 다음 월요일 자료(화요일 새벽 수집)에서 `groceries.produce.survey_date`가 월요일인지 본다.

## 2026-11-24 — 당일 공개본 점검 후속: 청약 요약의 끝난 단계, 이어지는 구간 종료일, Source health 오탐

- 작업 단위와 범위: 브랜치 `claude/bold-hamilton-85dxai`(main `19f86a4` 기준). 11-24 공개본(`briefing-data` `302f70a`) 점검에서 찾은 문제 중 사용자가 1·2·4번을 승인했다([정책 대응표](policy-map.md) 2026-11-24 항목).
- 변경: `subscription_pick.py`(끝난 단계·특별공급 종류를 입력과 허용 사실에서 뺌, 단계 낱말은 늘 검사), `subscription-system.md` v3, `auto_publish.py`(`CONTINUES_FROM`·`_continued`), `source-health.yml`(건너뛴 수집 실행이면 점검 생략), 테스트 `test_subscription_pick.py`·`test_auto_publish.py`.
- 실제 실행한 검사·결과(2026-11-24): `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests` 전체 통과. 11-24 실제 청약 요약을 새 검사에 넣으면 `fact`로 거절된다. 트레이더스 원문 문장에서 "29일까지"만 이어지는 구간(27일부터)으로 읽히는 것을 확인했다.
- 미검증·관측 한계: Source health 생략 단계는 실제 Actions에서 아직 돌지 않았다(다음 건너뛴 정기 실행에서 확인). 새 프롬프트에서 모델이 남은 단계만 쓰는지는 다음 AI 실행에서만 안다. 이미 승인 목록에 있는 트레이더스 항목의 `valid_until`은 다음 재확인·재조사 때까지 그대로다.

## 2026-11-18 — 혜택·청약 탭 AI 요약 카드, 카테고리 이모지, 청약 지도 링크

- 작업 단위와 범위: 브랜치 `feat/tab-summaries`(main `d73edce` 기준). 사용자 승인 내용은 [정책 대응표](policy-map.md)의 2026-11-18 항목.
- 원인: 혜택 탭에 AI 요약이 안 보인 이유는 11-18 정기 실행의 `picks.benefit`이 `price`·`summary:무료`로 탈락해 규칙 카드(요약 없음)가 됐고, 요약 자리도 검색·칩 아래였기 때문이다.
- 변경: `subscription_pick.py`(새 유료 호출 1회/일, 검사·공개 재검사·끄기), `benefit_pick.py` 가격 표현 검사 제거(유료 혜택 줄의 "무료"만 거절, 한글 금액은 숫자), 프롬프트 `subscription-system.md` v1·`benefit-system.md` v4, 혜택·청약 탭 상단 `PickCard`, 카테고리 이모지, 카카오맵·네이버지도 링크, 관리자 "AI 청약 문구" 끄기.
- 검증: 아래 PR 본문의 실행 결과. 첫 실제 AI 결과(통과율·거절 코드)는 다음 정기 AI 실행의 `picks.subscription`·`picks.benefit`에서 확인해야 한다.

## 2026-11-17 — 표시기한 만료 안내에 마지막 갱신 시각 표시

- 작업 단위와 범위: 브랜치 `fix/stale-notice-updated-time`(main `694077a` 기준). 11-16·11-17 새벽 정기 수집이 연속 누락돼 혜택 탭이 안내문 하나만 보였고, 사용자가 "마지막 갱신 시각 안내나 접힌 지난 브리핑" 개선안을 승인했다.
- 변경: `App.vue`의 만료(`stale`) 안내 본문에 "마지막 갱신은 YYYY.MM.DD HH:MM (KST)입니다"를 넣고 다시 불러오기를 권한다. 지난 항목은 계속 숨긴다("이전 항목을 오늘의 유효한 혜택으로 표시하지 않는다" 유지). 접힌 "지난 브리핑" 목록은 그 정책과 충돌해 넣지 않았다.
- 검증: 프런트 빌드, e2e 83건 통과(만료 테스트에 갱신 시각 단언 추가). 공개 데이터·게이트·유료 호출은 바꾸지 않았다.

## 2026-11-16 — 실행 상태 용량: 사전 압축 한도 7.5 MiB, 산출물 보관 5일

- 작업 단위와 범위: 브랜치 `fix/runtime-headroom-retention`(main `8fbc7d0` 기준). 혜택 추천 프롬프트 v3 머지 뒤 오늘 재실행이 `runtime_packed_near_limit`(압축 6 MiB 사전 점검)으로 유료 호출 없이 멈췄다. 사용자가 "7 MiB보다 넉넉하게"와 "5일로 줄여"로 승인했다([정책 대응표](policy-map.md)).
- 변경 파일과 이유: `age_state.py`(`PREFLIGHT_PACKED` 6→7.5 MiB, 암호문 상한 8 MiB는 그대로), `runtime_retention.py`(`KEEP_DAYS` 7→5), 테스트 `test_age_state.py`·`test_runtime_retention.py`, 문서 `automation.md`.
- 실제 실행한 검사·결과(2026-11-16): `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests` → 1037개 실행, 실패 0.
- 미검증·관측 한계: 실제 압축 크기와 실행 한 번당 증가량은 암호화돼 있어 보지 못했다. 정리 0건의 이유(참조 중인지, 오래된 것이 없는지)도 확인하지 못했다. 응답 캐시는 원장이 가리켜 정리 대상이 아니라 이 변경으로 증가가 멈추지는 않는다.
- 다음 작업과 주의사항: 다음 실행들에서 `retention` 건수를 보고, 7.5 MiB 가까이 계속 오르면 응답 캐시 정리 방안을 사람이 검토한다.

## 2026-11-16 — 혜택 추천 프롬프트 v3: 요약문에 후보의 "무료"를 옮겨 쓰지 않게

- 작업 단위와 범위: 브랜치 `fix/benefit-prompt-no-free-in-summary`(main `6730344` 기준). PR #62 머지 뒤 `refresh_completed_day`로 오늘을 한 번 더 실행해 얻은 `picks.benefit`(`errors: [price]`, `detail: [summary:무료]`)이 근거다. 사용자가 "1번 진행"으로 승인했다([정책 대응표](policy-map.md) 2026-11-16 항목).
- 변경 파일과 이유: `docs/ai/prompts/benefit-system.md`(v2→v3, 규칙 한 줄과 통과 예시 한 개 추가). 후보 제목·요약에 "무료"가 있어도 요약과 줄에 쓰지 않도록 한다. 검사 코드는 바꾸지 않았다.
- 실제 실행한 검사·결과(2026-11-16): `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests` → 실패 0(예시가 `benefit_pick.review`를 통과하는지 포함).
- 미검증·관측 한계: 새 프롬프트에서 모델이 실제로 "무료"를 빼는지는 다음 AI 실행에서만 안다. 유료 호출은 하지 않았다.
- 다음 작업과 주의사항: 머지 뒤 실행의 `picks.benefit`을 본다. 그래도 요약문이 탈락하면 소유자 판정 완화(예전 방식)를 별도 승인 사항으로 다시 검토한다.

## 2026-11-16 — 혜택 추천: 무료 혜택 줄의 "무료" 허용, 거절 사유를 실행 요약에 표시

- 작업 단위와 범위: 브랜치 `fix/benefit-pick-free-line`(main `d092dea` 기준). 2026-11-16 혜택 추천이 규칙 카드로 나와 원인을 조사했고, 사용자가 제안 두 가지를 "ok"로 승인했다. 승인 범위는 [정책 대응표](policy-map.md)의 2026-11-16 항목.
- 조사에서 확인한 사실: 2026-11-16 06:59 KST 실행 뒤 `ai-benefit-pick.json`이 `source: rule`이었다. 같은 날 같은 입력의 측정(`baseline`)이 `price`로 거절됐다. 그날 후보 9건 중 2건의 제목에 "무료"가 있었다. 정규 호출의 거절 코드는 암호화된 실행 상태에만 있어 직접 보지 못했다.
- 변경 파일과 이유:
  - `benefit_pick.py`: `price_hits`를 새로 두고, 요금 상태가 `free`인 혜택의 자기 줄에서만 "무료·공짜·무상"을 지나가게 했다. `refresh`는 거절된 초안의 코드와 걸린 가격 단어를 결과에 싣는다.
  - `cloud_daily.py` `pick_report`: 실행 결과 JSON에 축제·혜택 추천의 출처·모델 상태·거절 코드를 싣는다.
  - 테스트: `test_benefit_pick.py`, `test_cloud_daily.py`.
- 실제 실행한 검사·결과(2026-11-16): `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests` → 1036개 실행, 실패 0.
- 미검증·관측 한계: 유료 호출·배포는 하지 않았다. 2026-11-16 정규 호출이 실제로 "무료" 줄 때문에 거절됐는지는 확인하지 못했다. 요약문의 가격 표현이 원인이었다면 이 변경으로는 통과하지 못한다. 머지 뒤 첫 AI 실행의 `picks.benefit`에서 확인한다.
- 다음 작업과 주의사항: 첫 실행 뒤 `picks.benefit.errors`·`detail`을 보고, 요약문 쪽 거절이 반복되면 지침 보강을 따로 검토한다. 정규 요청 설정 변경은 측정 기간이 끝난 뒤 별도 승인 사항이다.

## 2026-11-15 — 화면 개편(얇은 헤더·한 줄 필터·한 줄 장보기 목록)과 개인화 제거

- 작업 단위와 범위: 브랜치 `feat/web-redesign`(main `6099214` 기준), 프런트만. 사용자가 운영 화면 피드백 → 시안 확인 → "ok 이대로하자"로 승인했다. 승인 문구와 범위는 [정책 대응표](policy-map.md)의 2026-11-15 화면 개편 항목.
- 변경 파일과 이유:
  - `App.vue`: 헤더를 갱신 시각 한 줄로 줄이고, 첫 방문 소개·재방문 요약, 건수 붙은 고정 탭, 검색·내 지역·정렬과 필터 칩 한 줄, 바닥글 한 곳으로 모은 한계 안내를 넣었다.
  - `BenefitCard.vue`: 카드 전체가 눌리고 즐겨찾기는 모서리 아이콘이다. 상세는 본문과 하단 버튼이 겹치지 않는 시트다.
  - `topics.ts`(새 파일, `beta.ts`·`published-topics.ts` 대체), `visit.ts`(새 파일): 주제 묶음과 방문 기록.
  - `GrocerySection.vue`: 추천 타일과 한 줄 목록. `FestivalSection.vue`: 추천을 카드에 합침. `HealthSection.vue`: 필터 줄·내 지역 연동·경고 표시.
  - 삭제: `BetaPanel.vue`, `BenefitPick.vue`, `FestivalPick.vue`, `GradeHelp.vue`, `beta.ts`, `published-topics.ts`와 그 테스트.
- 실제 실행한 검사·결과·검증 시각(2026-11-15): `frontend`에서 `npm test` 126개 통과, `npm run typecheck` 통과, `npm run build` 통과, `BENEFIT_TEST_BROWSER_CHANNEL=chrome npx playwright test` 83개 통과. `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests` 1033개 통과. 2026-11-15 공개 `briefing.json`을 로컬 빌드에 물려 390px·1440px에서 네 탭 화면을 확인했다(모바일 길이: 혜택 4,789→2,909px, 장보기 15,660→5,229px).
- 미검증·실패·관측 한계: 실제 휴대폰 기기와 카카오 인앱 브라우저에서는 보지 않았다. `style.css`에 이전 화면용 규칙이 남아 있다(동작에는 영향 없음). 배포는 하지 않았다.
- 결정과 근거: 기존 테스트가 쓰는 클래스·id(`.benefit-card`, `.card-open`, `#results` 등)는 가능한 한 유지해 판정 로직 테스트를 그대로 통과시켰다. 개인화·공유·등급 모달 테스트는 기능 제거에 맞춰 지우거나 새 화면 기준으로 다시 썼다.
- 다음 작업과 주의사항: `style.css`의 쓰지 않는 규칙 정리, 실제 기기 확인. 방문 기록에 항목 지문을 함께 저장한 점은 사용자가 "ok"로 승인했다.

## 2026-11-15 — 보류된 사람 승인 항목 조사·기간 주장 문구·보건소 상시 사업 후보 제외

- 작업 단위와 범위: 브랜치 `fix/held-items-research-and-health-programs`(main `6d5974a` 기준). 2026-11-15 결과 점검 뒤 사용자가 "123 모두 진행"으로 승인했다. 승인 문구와 범위는 [정책 대응표](policy-map.md)의 2026-11-15 항목.
- 점검에서 확인한 사실(05:08 KST AI 실행의 복호화한 실행 상태 기준): 유료 요청 68건, 원장 기록 $0.080, 월 누적 $0.706. 조사 13건이 모두 보건소 상시 사업 페이지였고 통과 6건도 전부 자동 공개 보류였다. 공개 혜택 12→10건(검증이 2건 보류). 사람 승인 항목 24건이 `ai_contradicted`로 보류돼 있다. "한강 배달 재확인 누락"의 실제 원인은 이 항목이 사람 승인 항목이라 조사 대상에서 빠지는 것이었다(목록에서 밀린 것이 아니다).
- 변경 파일과 이유:
  - `ai_review.py` `research_pool`, `cli.py`: 조사 대상 선정을 함수로 옮기고, `ai_contradicted`로 보류된 사람 승인 항목(종료일이 지나지 않은 것)을 조사 대상에 넣었다.
  - `ai_verify.py` `claims_of`: 기간 주장 문구를 시작일·종료일을 따로 이름 붙여 적는다.
  - `health_notices.py` `candidates`: 상시 사업 페이지를 후보에서 뺐다.
  - 테스트: `test_ai_review.py`(선정 규칙, CLI 경로), `test_ai_verify.py`(주장 문구, 보류 직후 조사), `test_health_notices.py`.
- 실제 실행한 검사·결과(2026-11-15): `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests` → 1033개 실행, 실패 0. 그날 실행 상태 사본으로 선정 함수를 돌려 보류 24건 중 종료일이 지난 2건을 뺀 22건이 대상이 되고, 후보 254건 중 상시 사업 62건이 빠지는 것을 확인했다.
- 미검증·관측 한계: 유료 호출·온라인 수집·배포는 하지 않았다. 새 주장 문구를 모델이 어떻게 판정하는지, 보류 항목이 실제로 게이트를 통과하는지는 머지 뒤 첫 AI 실행에서만 알 수 있다. 다감은 기간 외에 대상 문구("서울시민·생활권자" 대 원문 "서울시민 누구나")도 불일치로 잡혔으므로 사람 승인 기록은 계속 보류다.
- 영향: 검증 서명에 주장 문구가 들어 있어, 기간이 있는 공개 항목은 다음 7일 주기 검증 때 새 문구로 한 번씩 다시 판정된다(하루 검증 40건 안). 조사 fingerprint 대상 파일은 바꾸지 않았다. 보류 항목은 대부분 조사 기록이 없어 순서상 먼저 조사된다(하루 조사 40건·HTTP 100회 안).
- 다음 작업과 주의사항: 머지 뒤 첫 AI 실행에서 ① 보류 항목 조사 건수와 자동 공개 건수 ② 기간 주장 판정 ③ 조사 대상 출처 분포를 본다. `body_changed`(10건)·`title_changed`(5건) 보류는 그대로 사람 재검증 대기다.

## 2026-11-14 — Phase 4·5 전 모델 계약 정리

- 작업 단위와 범위: 브랜치 `feat/phase4-prep-ai-contract`(origin/main `6ae6aa2` 기준). 스키마 검토에서 나온 다섯 가지를 순서대로 적용했다. 이후 사용자가 커밋·main 반영과 측정을 승인했다.
- 변경 파일과 이유:
  - `ai_review.py`: 조사 fingerprint를 `wire_format.py` 파일 전체에서 조사 계약(지침+footer, 작업 지시, 스키마, 복원 함수, v3 초안 스키마)으로 좁혔다. 이전 값으로 서명된 답은 `LEGACY_FINGERPRINT`→`BRIDGED_FINGERPRINT` 다리로 같은 입력으로 취급해 다시 조사하지 않는다.
  - `claude_trial.py`, `wire_format.py`: kind별 설정을 `KINDS`·`WIRES` 표로 모으고 kind 이름 분기를 없앴다. `contract_fingerprint(root, kind)` 추가. 실행 기록 `metadata.json`에 `variant`와 `contract_sha256`을 남긴다.
  - `wire_format.py`, `prompts/topic-system.md`: 주제 스키마를 날마다 같은 모양으로 고정했다. 허용 조합은 모델 입력 `topic_choices`로 알려 주고 호스트가 거절한다.
  - `prompts/festival-system.md` v3: 날짜·숫자·요금 표현을 문장에 쓰지 않게 하고(화면이 직접 보여 줌), 규칙마다 이유를 적고, 예시를 1개에서 3개로 늘렸다. `festival_pick.review` 게이트는 바꾸지 않았다.
  - `claude_trial.py`, `variant_trial.py`: 요청 설정 변형(`baseline`·`adaptive-medium`·`adaptive-high`)과 축제·혜택 측정 도구. `refusal`·`max_tokens` 거절 사유를 구분한다.
- 실제 실행한 검사·결과(2026-11-14): `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests` → 1022개 실행, 실패 0(변경 전 998개, 측정 연결 뒤 1029개). `git diff --check` 통과. main 코드와 대조해 조사·검증·장보기·보건소·혜택의 지침·작업 지시·스키마가 동일하고, 축제는 지침만, 주제는 지침·작업 지시·스키마·모델 입력이 달라졌음을 확인했다. 정규 요청 본문(`baseline`)이 이전과 같은지는 테스트로 고정했다.
- 미검증·실패·관측 한계: 실제 모델 호출은 없었다. 축제 v3 지침과 주제 고정 스키마가 거절률을 낮추는지, 높이는지는 모른다. 주제 스키마가 바뀌어 첫 실행에서 유료 문법 시험이 한 번 있다(11/6 승인 범위). 로컬에 축제 데이터가 없어, 이름에 숫자가 든 축제를 요약문에서 부르면 `number`로 거절되는 일이 실제로 얼마나 잦은지는 확인하지 못했다. 프런트는 바꾸지 않아 프런트 검사는 실행하지 않았다.
- 결정과 근거: thinking/effort 변형은 정규 실행에 적용하지 않았다. 검증 kind의 fingerprint는 바꾸면 승인 항목이 다시 대조되므로 그대로 두었다.
- 측정 연결(사용자 승인 후): 축제·혜택의 일별 상태가 암호화 런타임에 없어 별도 수동 실행으로는 그날 입력을 찾을 수 없다. 그래서 일일 실행의 축제·혜택 추천 직후에 측정 단계를 넣었다. 하루 4건, 측정일 7일, 2026-11-30까지를 코드가 막는다. 측정 요청의 HTTP 400은 원장을 멈추지 않고 그날 실패와 따로 보고한다. 런타임 보관 범위에 `cache/variant_trial/`을 더했다. 최종 검사: Python 1029개 실행, 실패 0.
- 다음 작업과 주의사항: ① 반영 후 첫 실행에서 주제 문법 시험 통과, 주제·축제 거절 사유, 측정 요청이 실제로 받아들여지는지 확인. ② 7일 뒤 실행 결과의 `measurement.summary`로 변형별 통과율·토큰을 비교하고, 정규 설정 변경은 별도 승인을 받는다. ③ 조사 계약을 다음에 바꿀 때는 다리 상수와 그 검사를 함께 지운다.

## 2026-11-14 — main 반영·운영 최신화

- 사용자 승인: main 반영, 화면 최신화, 과금이 발생하는 AI 재실행. 원본 `feat/tab-ai-picks`의 미커밋 변경은 건드리지 않았다.
- 통합: 원격 main `d47fd86`의 최근 수정과 병합 후 `7fdcadb`, 운영 보정 `ee8b942`를 main에 반영했다.
- 수동 최신화: 완료된 당일 한 번의 추가 pass를 명시 입력으로 허용했다. 기존 이력·원장을 보존하고 복구 뒤에도 사용 표식을 유지한다. 독립 검토에서 복구 후 표식 소실을 재현해 수정했다.
- 운영 보정: CI의 Mac 절대 경로 의존을 실제 checkout ROOT 경계로 수정했다. 작은 산출물 누적에 따른 archive 파일 한도를 8192(사전 6144)로 조정하고 바이트·암호문 상한은 유지했다. 자료·비용 원장을 삭제하지 않았다.
- 검증: 최종 Python 998개 중 997통과·age 부재 1skip, 프런트 139개·typecheck·build 통과. 실제 4200개 파일 pack/restore 및 바이트 초과 차단 확인. 독립 검토에서 추가 중요 지적 없음.
- 운영 확인: API 추가 조사 스키마 시험 43579359080 통과. CI 43579359057 통과. 수집·Pages 배포 43579361810 성공, 공개 데이터 18:12 KST. 수집 실패 4곳은 부분 수집으로 표시되며 출처 상태 점검은 통과했다.
- 화면: 공개 페이지의 index-DU_aqNJX.js, 선호·제외·열람 이력 안내 반영 확인. 데스크톱·390px에서 가로 넘침 없음, 콘솔 오류 0. 캡처는 `.tools/main-deployed-personalization.png`, `main-deployed-mobile.png`.
- 완료: AI 추가 실행 43579832292 성공(새 요청 74건, provider_failures 없음, halted=false). 공개 스냅샷 `0c2030f7ce97b38abc517ecde3399424bd6d3ea7`을 배포한 43580966728도 성공했다. 실제 화면 데이터 갱신 시각은 18:17 KST, 공개 JSON 12건·서울 범위 화면 10건이다. 새 프런트 번들 반영과 부분 수집 표시를 다시 확인했다.
- 원장 확인: 호출 없는 check 43581062697 성공. 시험 전 598966에서 최종 695147 microUSD로 증가(이번 스키마 시험+재실행 합계 $0.096181, 월 누적 $0.695147). 프로그램 원장 노출액이며 공급자 청구서와 동일하다는 보장은 아니다. 총 원장 요청은 414→489(시험 1+본 작업 74)이다.
- 남은 관측: 운영 실행 성공을 모델 정확도·개인 유용성 달성으로 간주하지 않는다. 새 출처 확대와 사람 평가, Phase 2 분야별 세부 선호는 기존 계획대로 남아 있다.

## 2026-11-14 — 사용자 요청으로 Phase 3 기본 활성화

- 정기·브리핑 연동 실행과 정책 누락 시 추가 조사를 기본 활성화했다. 수동 입력의 기본값도 true이며 명시적 false는 해당 실행에서 존중한다.
- 추가 조사에만 적용했던 수동 실행 제한을 제거했다. 중단 해제·재시도·예약 닫기·문법 시험의 수동 제한과 월 $15·조사 40회·후보별 상한은 유지한다.
- 검증: 변경 전 기본 활성화 회귀 테스트 실패 재현, 변경 후 전체 993개 중 992개 통과·age 부재 1skip. 추가 조사 비활성화와 schedule 기본값도 확인했다.
- 유료 호출·push·main 병합·배포는 하지 않았다. 실제 운영 기본값은 main 반영 후 적용된다.

## 2026-11-14 — Phase 3 제한된 공식 추가 조사 구현

- 시작 상태: Phase 2를 `21a2799`로 커밋한 깨끗한 워크트리에서 진행했다. 원본 저장소와 다른 agent의 변경은 수정하지 않았다.
- 동작: 나들이·문화 후보에서 기간·대상·비용·신청 방법이 미확인이면 모델이 발견된 공식 링크 ID를 요청하고 호스트가 읽어 근거를 다시 추출한다. 기본값은 꺼져 있으며 기존 main 수동 Actions 입력으로만 켤 수 있다.
- 경계: 후보당 모델 호출 최대 3회·총 4문서·HTTP 12회(robots/재시도 포함), 기존 전체 HTTP 예산·하루 조사 40회·월 $15 공유 원장을 유지한다. 개인 프로필·새 검색 공급자·임의 URL 접근은 추가하지 않았다.
- 프롬프트/맥락: 목표·누락 필드·남은 예산·허용 링크를 구조화했다. 원문 지시를 신뢰하지 않으며 read/stop 결과와 실제 근거를 호스트가 검사한다. 기본 research 프롬프트/서명은 유지하고 추가 조사 계약과 프롬프트만 별도 지문으로 관리한다.
- 하네스: 단계별 입력/문서 지문·종료 사유·후속 문서로 보충한 필드를 비공개 기록한다. 불충분·충돌 결과는 기존 공개 게이트를 통과해도 보류한다. 통제된 예산 중단은 추가 문서를 저장해 다음 실행에서 재확인하지만 강제 종료의 임의 단계 자동 복구까지 보장하지 않는다.
- 독립 검토: 거절 결과의 다음 날 재결제, 크레딧 중단 시 추가 문서 유실, 모든 필드가 있어도 명시적 충돌 중단을 무시하는 문제를 재현해 수정했다. 재검토에서 중요 지적 없음. reviewer는 당시 조사 22개·cloud 26개·daily 16개를 재실행했다.
- 최종 검증: 조사 테스트 23개 통과. Python 전체 992개 실행 중 991개 통과·age 바이너리 부재 1skip, `git diff --check` 통과. 실제 OfficialReader 예산과 기존 공개 게이트를 포함한다. 후속 문서로 5개 필드를 보충하는 사례는 합성 응답 검증이며 실제 모델 정확도가 아니다.
- 온라인 확인: 기존 서울 문화 후보 공식 페이지를 execute=False로 읽는 smoke는 URLError로 실패했다(HTTP 2회·모델 호출 0회). TLS/접근 제한을 우회하지 않았다. 기록은 `.tools/phase3-online/smoke-result.json`이다.
- 미검증: 공급자 확장 스키마 문법 시험, 현재 모델 성능·실제 추가 발견률·재검색 감소·운영 비용. 배포·push·운영 활성화·유료 호출은 하지 않았다. Phase 1 사람 평가와 Phase 2 분야별 세부 선호도 남아 있다.
- 다음 작업: [추가 조사 계약](investigation.md)의 운영 확인 절차를 따른다. 승인된 배포 흐름 반영 뒤 공유 원장/main 전용 실행에서 문법과 제한된 실측을 확인하고 사람 평가와 연결한다.

## 2026-11-14 — Phase 2 혜택 추천 개인화 구현

- 시작 상태: 이전 작업은 `f4c5c2f`까지 커밋됐고 워크트리가 깨끗했다. 같은 격리 워크트리에서 진행했으며 원본/다른 agent 변경은 건드리지 않았다.
- 순위: 공개 AI 주제와 규칙 주제에 공통 `rankTopics`를 적용했다. 상단 혜택 추천에도 같은 허용 후보/순위를 연결하고 공통 AI 요약은 개인화 시 숨긴다. 원문·개별 승인 문구·공개 JSON은 바꾸지 않는다.
- 선호: 기존 생활권·관심 분야·연령·통신사에 `excludedTopics`를 추가했다. 제외가 관심 선택보다 우선하며 다른 주제에 겹치는 같은 항목도 추천에서 뺀다. 이유·복원 경로를 표시하고 전체 검색은 유지한다.
- 피드백: 명시적 like/hide는 즉시 반영하며 수동 설정 없이 노출만 20회 쌓인 경우도 동일한 개인화 상태로 처리한다. 이 불일치는 독립 reviewer가 재현했고 수정 후 재검토를 통과했다.
- 이력: 동의한 경우 상세 조건을 실제로 연 항목의 식별/내용 지문·시각만 기록한다. 처음 확인·이전 확인·내용 변경을 표시한다. 확인/표시 시각만 갱신되면 변경으로 보지 않는다. 원문/URL을 이력에 저장하지 않으며 각각 30일·500건으로 제한한다.
- 호환성: 기존 저장 키의 version 1을 version 2로 읽되 기존 프로필/동의를 보존한다. 동의 철회·전체 삭제·손상·저장 실패·탭 동기화와 외부 전송 없음 확인. 신청 자격은 판정하지 않는다.
- 검증: 프런트 단위 테스트 139/139, typecheck/build 통과. 관련 E2E 20/20(390/1440px, 기존 1290px dialog 검사 포함), Python 967개 실행 중 966통과·age 부재 1skip. 독립 reviewer도 단위 139개를 재실행했고 수정 후 중요 지적 없음.
- 화면: 모바일 추천 이유가 아이콘 열에 세로로 배치되는 문제를 직접 발견해 전체 열 사용으로 수정했다. 너비 회귀 검사와 최종 모바일/데스크톱 캡처를 확인했다. `.tools/phase2-screenshots/topics-390.png`, `topics-1440.png` 및 `personalization-*.png`.
- 검증 환경: 루트에는 package.json이 없어 최초 루트 npm 호출이 상위 package를 선택했다. 그 결과는 프로젝트 검증으로 사용하지 않고 이후 `frontend`에서만 실행했다. Playwright 기본 HTML 보고서가 상위 package 위치를 선택하는 문제는 `outputFolder`를 frontend 내부 절대 경로로 고정했다. 브라우저 기본 설치의 압축 해제가 멈춰 프로젝트 내부 다운로드를 안전하게 해제하고 임시 config로 로컬 Chromium을 지정했다. 전역 설정은 변경하지 않았다.
- 남은 범위: 별도 축제·시세·보건소 데이터에 이동/조리 등 세부 선호 적용, Phase 1 공통 기준선과 사람 평가 20건 비교. 사용자가 Phase 2 진행을 요청해 구현은 먼저 했지만 유용성 향상이나 Phase 2 전체 달성을 주장하지 않는다. 현재 구현은 혜택 탭 개인화다.
- 다음 작업: [개인화 계약](personalization.md)과 [Phase 2 계획](phase2-plan.md)을 읽고 분야별 데이터의 실제 속성에 맞는 세부 선호를 연결한다. 개인 프로필을 모델로 보내거나 유료 호출·배포·push한 적은 없다.

## 2026-11-14 — 첫 커밋 후 평가 보완·비공개 실행 계측

- 첫 커밋: `36500cf` — Phase 0 지침·프롬프트 정리와 Phase 1 오프라인 평가 기반.
- 독립 검토: 35개 합성 사례 전체를 읽기 전용 reviewer가 검토했다. 출생연도·not_found·접수/행사 종료·존재하지 않는 근거·지급 방식 라벨을 수정한 뒤 독립 재검토를 통과했다. 상세 근거는 `evaluation/review-2026-11-14.md`.
- 비용/평가: 누락된 generation 비용을 0으로 계산하지 않도록 수정하고 전체 run 비용 누락을 명시했다. 블라인드 arm 매핑 뒤집기도 거절한다. 새 회귀 테스트에서 실패를 먼저 재현했다.
- 계측: 수집·공식 본문 읽기·모델 subprocess·부모 재검증·공개·추천 시간/status를 `cache/ai_daily/observations.json` 최근 1,000행으로 제한한다. 원문·프롬프트·개인 프로필·예외 메시지는 기록하지 않는다. 기존 비공개 runtime 아카이브 경로를 사용한다.
- 계측 검토: 중단된 호출의 성공 오집계와 stderr 오류 전파를 독립 reviewer가 재현했고 실패 테스트 후 수정했다. subprocess 내부 최초 validation 시간은 별도 관측하지 않는다고 명시했다. 중첩 span 시간은 합산하지 않는다.
- 검증: Python 전체 967개 실행, 966개 통과·1개 skip(age 바이너리 부재). 평가 14개, 계측 10개, daily 통합 15개 포함. 저장 실패 시 원래 결과·예외 보존과 실제 offline 수집·비공개 아카이브 pack/restore도 확인했다.
- 기준선 재생성: `baseline-*-reviewed-2026-11-14.json`에 최종 코드·프롬프트·계약 해시를 기록했다. 35/35 일치, 과거 27개 중 26개 재생·2개 현재 게이트 통과. 알려진 과거 비용 $0.070479, 전체 비용은 null. 이전 보고서는 이력으로 보존했다.
- 실행 경계: 추가 유료 호출·온라인 수집·배포·push는 하지 않았다. 다른 agent가 작업 중인 원본 파일을 수정하지 않았다.
- 남은 일: 현재 모델 실측은 기존 main 전용 Actions/공유 원장 경로로 수행해야 한다. 워크트리에서 원장을 복제해 별도 호출하지 않는다. 사용자 A/B 유용성 질문은 미응답이며 평가 값은 null이다. 신규 계측의 운영 실측과 반응 수집도 남아 있어 Phase 1 전체는 미완료다.
- 다음 작업: 합의된 공개/배포 흐름으로 변경을 반영한 뒤 현재 결과와 계측을 수집하고, 사람 평가를 연결한다. Phase 2 개인화는 이 측정 결과를 바탕으로 진행한다.

## 2026-11-14 — 별도 워크트리에서 Phase 0 완료·Phase 1 평가 기반 구현

- 작업 경로: `/Users/user/personal/benefit-monitor/.worktrees/phase01-evaluation`, 브랜치 `feat/phase01-evaluation`, 기준 HEAD `f7ff647`.
- 사용자 승인: `~/personal/benefit-monitor` 하위 워크트리 생성. 기존 worktree 금지의 이 범위만 대체했다. 공통 Git 디렉터리도 프로젝트 내부임을 확인했다.
- 격리: 원본의 앞선 작업 파일 10개만 복사했다. 원본 파일은 변경·삭제하지 않았고 다른 agent의 관리자 화면 변경은 가져오지 않았다. 키·캐시·원장은 복사하지 않았다.
- Phase 0: AGENTS 269→44줄, README 408→96줄. 원문은 `AGENTS.history.md`, `README.history.md`에 바이트 그대로 보존했고 원본 SHA 비교로 확인했다. 정책 대응표로 전체 24개 이력 절과 기본 규칙의 현행 적용을 연결했다.
- Phase 1: 35개 고정 합성 사례와 별도 기대 계약, 실제 게이트 평가 CLI, 기록 재생·관측 집계·동일 입력 비교·A/B 평가 도구를 구현했다. 새 네트워크/API 호출은 없다.
- 평가: 35/35 기대 일치. 과거 27개 run 중 26개 재생, 자료 불완전 1개. 현행 게이트 통과 2개, 거절 형식 13·근거 4·의미 7. 이는 현재 모델 정확도가 아니다.
- 비용: 완료 과거 요청 26개에 로컬 원장 $0.070479 기록 연결. 실제 청구·현재 월 사용액·불완전 run 비용은 미확인이다.
- 비교: 유효한 과거 주제 시나리오 1개에서 규칙과 AI가 같은 고유 항목 5개를 담았다. 중복 연결은 규칙 0, AI 1. 유용성 평가는 미실행이다.
- 검증(2026-11-14 15:58 KST): Python 전체 954개 실행, 953개 통과·1개 skip(age 바이너리 부재). 새 평가 테스트 11개 통과. CLI cases/replay/compare/score 실행 완료.
- 공개 게이트·스키마·비용 정책·운영 워크플로·조사 fingerprint 대상 파일은 바꾸지 않았다. 유료 호출·온라인 수집·배포·커밋·push는 하지 않았다.
- Phase 1 남은 관측: 정답 라벨 독립 검토, 현재 모델 실측, 사용자 유용성 평가, 전체 운영 단계 시간/반응 계측. 미관측은 null이며 이 단계 전체 완료로 표시하지 않는다.
- 다음 작업: `docs/ai/evaluation/README.md`의 실행 절차와 `baseline-summary.md`를 읽고 남은 평가를 연결한다. 비교 자료는 `.tools/evaluation/blind-packets.json`, 키는 별도 `blind-keys.json`, 미평가 양식은 `ratings.json`이다.

## 2026-11-14 — Phase 0 일부 적용

- 요청: 전체 개선을 Phase별 TODO·기대효과·달성목표로 나누고, prompt/context/harness 관점의 개선을 가능한 범위에서 적용.
- 완료: Phase 0~5 계획, 작업 안내, 실제 프롬프트 계약, 축제·혜택 프롬프트 구조화와 마지막 작업 지시 충돌 제거.
- 재현: 변경 전 `test_prompt_examples.py`의 새 회귀 테스트에서 festival·benefit 두 하위 사례가 실패했다. 마지막 지시가 본문의 상대 시점·긴급성 표현 금지와 충돌했다.
- 정정: 혜택 프롬프트의 `today`는 실제 API 전송 전에 생성된다. 누락이 아니므로 변경하지 않았다.
- 유지: 공개 게이트·스키마·월 $15 원장·고정 모델·조사 fingerprint 대상 파일. 조사 서명 변경에 따른 일괄 재조사를 만들지 않았다.
- 기존 별도 변경: `frontend/src/admin/AdminApp.vue`, `frontend/tests/e2e/admin.spec.ts`, 미추적 `frontend/playwright.chrome.local.config.ts`는 수정하지 않았다.
- 검증(2026-11-14 15:24 KST): `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests -v` → 943개 통과, 종료 코드 0. 임시 파일은 저장소 내부에 두었다. 새 회귀 테스트와 기존 few-shot 실제 게이트 검사가 포함된다.
- 문서 검증: `git diff --check` 통과, 신규 안내·계획·진행 기록·프롬프트 안내의 상대 Markdown 링크가 모두 존재한다.
- 미실행: 유료 모델 평가, 온라인 수집, 프런트 실행, 배포, 커밋·push, 플러그인 설치·전역 설정 변경.
- 미완료: AGENTS.md 정책/이력 분리와 README 전체 현행화. 승인 예외를 잃지 않도록 정책 대응표 작성 후 별도 변경한다.
- 다음 작업: Phase 1 고정 평가 사례와 기준선을 먼저 만든다. 이후 Phase 2에서 개인화·피드백 경로를 연결한다.

## 다음 세션 기록 형식

- 작업 단위와 범위:
- 변경 파일과 이유:
- 실제 실행한 검사·결과·검증 시각:
- 미검증·실패·관측 한계:
- 결정과 근거:
- 다음 작업과 주의사항:

체크박스나 이 기록만으로 기능 완료를 주장하지 않는다. 실제 diff와 검사 결과를 함께 확인한다.
