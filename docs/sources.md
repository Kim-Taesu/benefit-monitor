# 출처 정의 관리 — 2026-11-06

출처 하나는 `sources/<id>.json` 파일 하나다. 수집 설정(`collect`)과 유지보수 안내(`runbook`)를 함께 둔다. 형식은 [schema/source.schema.json](../schema/source.schema.json)이 정한다.

운영 코드가 읽는 `sources.yaml`은 생성물이다. 직접 고치지 않는다.

```sh
python3 -m benefit_monitor.source_registry check        # 모든 정의를 스키마로 검사
python3 -m benefit_monitor.source_registry show <id>    # 출처 하나의 정의·runbook
python3 -m benefit_monitor.source_registry probe <id>   # 실제 수집해 후보 제목 확인(공식 HTTP, 기본 10회 한도)
python3 scripts/generate_sources.py                     # sources.yaml 다시 만들기
```

`python -m unittest`가 `sources.yaml`이 정의와 다르면 실패한다.

## 파일 구성

| 칸 | 뜻 |
|---|---|
| `status` | `active` 운영 수집, `excluded` 정책상 수집 안 함, `deferred` 아직 연결 안 함 |
| `reason` | excluded·deferred의 판정 이유. 같은 조사를 반복하지 않게 남긴다 |
| `collect` | 예전 `sources.yaml` 항목에서 id·name을 뺀 것. 오타 키는 거절된다 |
| `runbook.checked_at` | 접근 정보를 실제로 확인한 마지막 날(KST). 확인 없이 바꾸지 않는다 |
| `runbook.access` | robots, 화면 방식(서버 HTML·RSS·XML·검색 POST·자바스크립트 전용), 상세 접근(GET·POST 전용), 조건 위치(글·이미지) |
| `runbook.extraction` | 목록에서 제목·주소·기간을 읽는 방법 |
| `runbook.pitfalls` | 알려진 함정과 일부러 하지 않는 것 |
| `runbook.manual_check`, `on_failure` | 사람이 확인하는 방법과 실패 때 할 일 |
| `runbook.code` | 관련 코드 경로. 테스트가 존재를 확인한다 |
| `runbook.history` | 날짜별 변경 기록 |

모르는 값은 `unknown`으로 둔다. 추측으로 채우지 않는다.

## 목록 수집의 통신 진단과 장애 경고

[공통 설정](../sources/_config.json)의 `collection_network`와 각 출처의 `collect.network`를 수정한 후 `python3 scripts/generate_sources.py`로 반영한다. 목록 요청의 통신 시간만 확인하려면 해당 출처의 `collect` 안에 다음 항목을 넣는다.

```json
{
  "network": {
    "diagnostics": true,
    "deferred_retry": false
  }
}
```

- 두 옵션의 기본값은 모두 `false`다. `diagnostics`는 공통 목록 수집 경로의 `collection_http` 기록을 켠다. 리다이렉트 시 `connections`는 연결 수, 단계별 시간은 마지막 연결 기준이며 `elapsed_ms`는 요청 시도 전체 시간이다.
- `deferred_retry`는 첫 robots 또는 공유누리 첫 목록의 일시 장애에 대해 기존 두 번째 시점을 뒤로 옮긴다. `retry_delay_seconds`는 최초 실패 후 기다릴 최소 초이며 현재 5초다. 5초 미만은 허용하지 않는다. 요청 횟수와 예산은 바뀌지 않는다.
- `timeout_groups`의 그룹별 목록은 서로 다른 활성 출처 ID 2개 이상으로 구성한다. 그룹 전체가 시간 초과로 실패하면 경고한다. 진단을 켜도 그룹 구성은 유지된다. 출처를 비활성화할 때는 해당 그룹에서도 제거한다.
- 출처 점검은 실제 수집 단계의 실행 ID와 시간 범위를 공개본과 대조한다. `report_mismatch`가 뜨면 개별 출처 판정을 보류한다. 실제 수집을 생략한 실행은 점검도 생략한다.

## 출처 추가·변경

1. `sources/<id>.json`을 만든다. 가장 비슷한 출처 파일을 복사해 시작한다.
2. 운영 수집이면 `sources/_config.json`의 `source_order`에 id를 넣는다. 순서가 생성물 순서다.
3. `python3 -m benefit_monitor.source_registry probe <id>`로 실제 후보를 본다.
4. `python3 scripts/generate_sources.py`와 `python3 scripts/generate_source_policy.py`를 실행하고 테스트를 돌린다.

제외할 때는 `status`를 `excluded`로 바꾸고 `collect`를 지우고 `reason`을 쓴다. 파일은 지우지 않는다.

## 국립현대미술관·국립중앙박물관 전시 검토

AI 일일 실행이 끝나면 GitHub Actions의 `AI daily trial` 실행 요약에서 **전시 후보 처리 결과**를 확인한다. 검증과 조사는 별도 단계다. 조사 순번은 전체 후보 중의 순서이며, 후보 하나에 여러 요청이 필요할 수 있다. 공개본 포함 여부는 배포 전에 생성한 파일을 기준으로 한다.

전시명과 후보 ID를 대조할 때는 아래 명령으로 각 기관의 현재 목록을 조회한다. 목록에서 내려간 전시는 조회되지 않을 수 있다. 실행 요약에는 전시명, 원문 주소, 모델 답변을 기록하지 않는다.

```sh
python3 -m benefit_monitor.source_registry probe mmca
python3 -m benefit_monitor.source_registry probe museum
```

| 표시 | 의미 |
|---|---|
| `verify_limit`, `research_limit`, `http_limit` | 검증·조사·공식 페이지 요청 한도 때문에 해당 단계에 도달하지 못했다. |
| `official_fetch_failed`, `investigation_reread_failed` | 공식 상세 페이지 또는 이전 조사 근거를 읽지 못했다. |
| `insufficient_evidence`, `cost_missing` | 필수 근거나 비용 조건 확인이 부족하다. 확인되지 않은 항목은 요약에 함께 표시한다. |
| `validated_draft` | 조사 초안이 형식 검사를 통과했다. 자동 공개 기준 통과 여부와 공개본 포함 여부는 따로 확인한다. |
| 기존 결과 재사용 | 원문 재검사 뒤 저장된 결과를 사용했다. |

기존 검증 대상과 철회·재판정 후보의 순서를 유지한다. 아직 조사하지 않은 후보 중에서는 발굴 검색 후보, 두 기관 전시, 그 밖의 후보 순으로 처리한다. 유료 여부는 순서에 영향을 주지 않는다.

일일 AI 실행과 `check_only` 결과의 `exhibitions`에서 마지막 저장일(`day`)과 기관별 검토 대기 건수(`pending`), 검증(`verify`)·조사(`research`) 결과별 건수를 확인할 수 있다. 두 단계는 같은 대기 후보를 각각 집계하므로 합산하지 않는다. `check_only`는 저장된 보고서를 사용하며 유료 생성 요청을 보내지 않는다. `unavailable`은 보고서가 없거나 읽지 못한 상태다. 후보 ID와 순번은 기존 실행 요약에서만 확인한다.

검증 상태 파일(`cache/ai_verify/state.json`)은 기존 암호화 백업에 포함한다. 이전 백업에 파일이 없으면 이전 검증 이력을 추정하지 않는다. 검증 기록이 없는 후보도 조사 결과가 있을 수 있다. 후보 분류 후 공개 항목으로 바뀌면 분류 이력을 공개 검증 이력으로 쓰지 않는다.

### 전시 조사 지연과 HTTP 한도

`exhibitions.http`의 `public_http_requests`는 실행 전체 사용량이고 `request_limit`은 상한이다. 단계별 수치는 검증 전 수집·재확인(`before_verify`), 검증(`verify`), 발굴 등 조사 준비(`discovery`), 조사(`research`), 이후 재확인(`after_research`) 순서로 집계한다. 이전 보고서에 없는 수치는 생략한다. `http_limit`은 조사 차례가 오기 전에 요청 한도를 소진한 경우다. `request_budget`은 읽는 도중 실행 전체 또는 개별 후보의 요청 한도에 닿은 경우다.

`official_fetch_failed`와 `investigation_reread_failed`에는 확인 가능한 경우에만 실패 유형을 붙인다. `timeout`, `tls`, `http_429`, `robots_denied`, `cooldown`, `content_type` 등을 구분한다. 과거 보고서의 `HTTPError`만으로는 상태 코드를 알 수 없다. 상세 주소나 오류 본문은 내보내지 않는다.

2026-12-21 운영 AI 실행에서 두 차례 모두 전시 10건이 HTTP 한도 때문에 조사 순번에 도달하지 못했다. 같은 날 로컬에서 두 기관의 상세 11건을 읽는 데 robots 확인을 포함해 13회가 들었다. 2026-12-21 승인에 따라 당일 수집 스냅샷을 재사용하는 AI 실행에만 총 120회를 허용한다. 추가 20회는 실행 전체가 공유하므로 전시 전용으로 예약되지 않는다. 일반 실행은 최대 100회, 일반 수집 기본값은 95회다. `check_only` 결과의 `http_limits`는 배포된 설정이고 `exhibitions.http`는 마지막 실행의 실제 기록이다.

청약의 `number` 거절은 `picks.subscription.detail`에서 요약(`summary`)과 개별 줄(`line`)을 구분한다. `check_only`에서는 저장된 최근 실행의 `subscription_number`로 확인한다. 유형은 순위 약칭, 블록, 회차, 날짜, 수량·면적, 금액 등의 패턴으로 분류한다. `unavailable`은 거절 기록은 있으나 초안을 재검사하지 못한 경우다. 이 분류는 자동 승인이나 문장 교정에 사용하지 않는다.

## 일일 출처 상태 검사

`Source health` workflow는 공개 브리핑 수집이 끝날 때마다 실행됩니다(`workflow_run`, push 실행은 제외). `briefing-data` 브랜치의 `briefing.json`에서 출처별 상태를 읽고, 출처 정의의 `monitoring.expect`와 비교합니다. 수동 실행도 됩니다.

| expect | 이번 수집에서 실패하면 | 이번 수집에서 성공하면 |
|---|---|---|
| `working` | **CI 실패** | 통과 |
| `known_failing` | 통과(표에 남음) | 경고: 복구됐으니 `working`으로 바꾸라는 안내 |
| `manual` | 통과 | 자동 수집기가 없는데 상태가 바뀌면 경고 |

이런 경우에도 CI가 실패합니다.
- 보고에 `working` 출처가 없음
- 서울 구 목록 중 하나라도 수집 실패
- 공개 상태가 `collection_failed`
- 보고 시각이 이번 수집 시작보다 이르거나 30시간보다 오래됨

`known_failing`·`manual`에는 `since`와 `reason`이 필요합니다. 이 검사는 브리핑 실행과 분리되어 있어, 출처가 실패해도 공개 배포와 AI 일일 실행은 막지 않습니다. 오래된 승인 snapshot을 다시 배포한 수동 실행 뒤에는 보고 시각 검사로 실패할 수 있습니다.

```sh
python3 -m benefit_monitor.source_check --briefing <briefing.json>
```
