# 수동 한 사이클 재실행 안내

새벽 정규 실행과 별개로, 필요할 때 **스크립트 자료 조사(수집) → AI 조사 → AI 정리·필터링 → AI 최종본 → 페이지 게시**를 한 번 더 돌리는 방법입니다. 새 코드나 입력을 추가하지 않고 이미 있는 워크플로 입력만 사용합니다. 정책 원문은 [작업 지침](../AGENTS.md)과 [정책 대응표](ai/policy-map.md)(2026-11-14 `refresh_completed_day` 승인)가 우선합니다.

## 한눈에 보기

| 순서 | 워크플로 | 입력 | 하는 일 | 비용 |
| --- | --- | --- | --- | --- |
| (선택) 0-1 | `Health notices` (`health-notices.yml`) | 없음 | 보건소 공지 다시 수집 | 무료 |
| (선택) 0-2 | `Subscriptions` (`subscriptions.yml`) | 없음 | 청약 일정·실거래 다시 수집 | 무료 |
| 1 | `Daily benefit briefing` (`briefing-pages.yml`) | 없음 | 혜택·축제·장보기 목록 수집, 공개 JSON 조립, Pages 배포, AI용 수집 스냅샷 업로드 | 무료 |
| 2 | `AI daily trial` (`ai-daily.yml`) | `check_only` **끔**, `refresh_completed_day` **켬** | 1의 수집 스냅샷으로 원문 검증·추가 조사·탭 검증·추천 문장 작성, 공개 판정 | 유료(월 $30 원장 안) |
| 3 | `Daily benefit briefing` (자동, 실행 이름 `승인 스냅샷 게시`) | 2가 자동 요청 | AI 결과가 들어간 스냅샷을 재검증해 배포 | 무료 |

사람이 누르는 것은 1과 2 두 번입니다. 3은 2가 끝나면 자동으로 이어집니다.

```text
[0 보건소·청약(선택)] → [1 수집] ──workflow_run──▶ AI daily trial (자동, 오늘 이미 완료면 아무것도 안 함)
                          │
                          └─ 끝난 뒤 사람이 ─▶ [2 AI daily trial: refresh_completed_day] ─▶ [3 승인 스냅샷 게시] ─▶ 화면
```

## 먼저 확인할 것

1. **오늘 정규 AI 실행이 이미 끝났는지.** `refresh_completed_day`는 *완료된 오늘*에만 쓸 수 있습니다.
   - 끝났으면(보통 05:00 KST 이후): 아래 1 → 2를 실행합니다.
   - 아직 안 끝났으면: 2는 실패합니다(`manual refresh requires a completed day not already refreshed`). 1만 실행하면 수집 완료가 AI 실행을 자동으로 깨워 **그날의 정규 실행**이 돌고 게시까지 이어집니다.
2. **오늘 추가 실행을 이미 썼는지.** 추가 실행은 **하루 1회**입니다. 실패한 추가 실행도 1회로 셉니다(예: 2026-11-25 실행 상태 크기 초과). 두 번째 요청은 거절됩니다.
3. **미정산 예약·중단 상태가 없는지.** 원장에 결과 없는 예약(`reserved`)이 있거나 실험이 중단(`halted`) 상태면 추가 실행이 거절됩니다. 이때는 추가 실행 대신 [정책 대응표](ai/policy-map.md)의 복구 절차(`close_unresolved_reservation`, `resume_reviewed_halt`)를 따릅니다. 초기화나 재전송으로 해결하지 않습니다.

## 실행 순서

### 0. (선택) 보건소·청약 다시 수집

새 보건소 공지나 청약 일정까지 반영하려면 1보다 먼저 실행합니다. 새벽 순서(보건소 → 청약 → 수집)와 같습니다. 사람이 누른 수동 실행은 "오늘 이미 성공" 게이트를 거치지 않으므로 그대로 다시 수집합니다. 각각의 별도 요청 예산(보건소 100, 청약 일정 50, 실거래 300)은 그대로입니다.

```bash
gh workflow run health-notices.yml --ref main
```

```bash
gh workflow run subscriptions.yml --ref main
```

### 1. 수집 실행

GitHub → Actions → **Daily benefit briefing** → Run workflow → 브랜치 `main`, 입력은 모두 기본값(끔·빈칸) 그대로 → Run.

```bash
gh workflow run briefing-pages.yml --ref main
```

- 실행 이름이 `수집`으로 보이면 맞습니다. 약 7~8분 걸립니다.
- 이 실행만으로도 새 수집 결과(기존 승인 목록 기준)가 화면에 배포됩니다.
- 끝나면 `AI daily trial`이 `workflow_run`으로 자동 실행됩니다. 오늘 정규 실행이 이미 끝났다면 `already_completed_today`로 바로 끝나며 비용이 들지 않습니다. 정상입니다.

### 2. AI 추가 실행

**1이 성공으로 끝난 뒤** 실행합니다.

GitHub → Actions → **AI daily trial** → Run workflow → 브랜치 `main` → 다음처럼 설정 → Run.

| 입력 | 값 |
| --- | --- |
| `check_only` | **끔** (기본은 켬이라 반드시 해제) |
| `refresh_completed_day` | **켬** |
| `investigate_missing_conditions` | 켬(기본). 추가 조사를 빼려면 끔 |
| 그 밖의 복구 입력(`resume_reviewed_halt`, `grammar_probe_only`, `close_unresolved_reservation`, `retry_rejected_day`) | 모두 끔. 함께 켜면 거절됩니다 |

```bash
gh workflow run ai-daily.yml --ref main -f check_only=false -f refresh_completed_day=true
```

- 1이 아직 도는 중이면 `waiting_for_existing_refresh`로 끝나고 **추가 실행 1회는 쓰이지 않습니다.** 1이 끝난 뒤 다시 누르면 됩니다.
- 같은 동시성 그룹이라 1이 자동으로 깨운 AI 실행이 먼저 돌고 있으면 그 뒤에 대기했다가 시작합니다.
- 평소 약 12~16분 걸립니다. 하는 일은 정규 실행과 같습니다: 원문 검증(최대 40)·추가 조사(최대 40)·탭 검증(최대 20)·주제·장보기·보건소 문장·축제·혜택·청약 추천·공개 화면 점검. 월 원장 상한과 후보별 상한은 그대로이고, 카테고리별 당일 결과 캐시를 지우거나 모든 답변을 강제로 다시 만들지는 않습니다. 같은 요청 본문은 저장된 응답을 재사용하므로 원문이 바뀌지 않은 후보는 비용이 거의 들지 않습니다.
- 기존 완료 기록과 원장은 보존되고, 오늘 기록에 `manual_refresh_of`가 붙습니다.

### 3. 게시 확인

2가 `completed`로 끝나면 `Daily benefit briefing`이 실행 이름 `승인 스냅샷 게시`로 자동 실행되어 Pages에 배포합니다. 이 실행을 사람이 다시 누르지 않습니다.

## 결과 확인

| 무엇을 | 어떻게 |
| --- | --- |
| 순서대로 돌았는지 | `gh run list --limit 8` → `수집` → `AI daily trial`(자동, 바로 끝남) → `AI daily trial`(수동) → `승인 스냅샷 게시` |
| AI 실행 결과 | 수동 `AI daily trial` run 로그 마지막 JSON의 `status`, `new_requests`, `picks`, `delivery` |
| 화면 데이터 | `python3 -m benefit_monitor.live_check` (배포 전 `--save`, 배포 후 `--before`로 비교, [verify 스킬](../.claude/skills/verify/SKILL.md)) |
| 비용·품질 | `briefing-data`의 `ai-usage.json`, `Quality report` 워크플로(AI 실행 뒤 자동) |
| 화면 | 운영 주소 홈 위쪽 "오늘 데이터 준비 …" 줄의 크롤링·AI·게시 시각 |

2의 결과 상태별 뜻:

| 상태 | 뜻 | 할 일 |
| --- | --- | --- |
| `completed` | 추가 실행 완료, 게시 요청함 | 3 확인 |
| `completed_with_provider_failure` | 일부 요청 거절·실패, 받은 결과는 게시 | run 로그의 실패 코드 확인 |
| `credit_exhausted` | 크레딧 소진, 받은 결과만 게시 | 사용자가 직접 충전(자동 충전 없음) |
| `waiting_for_existing_refresh` | 오늘 수집이 아직 끝나지 않음 | 1 완료 뒤 2를 다시 |
| `runtime_too_large` | 실행 상태가 크기 한도 근처, 유료 호출 없음 | [진행 기록](ai/progress.md)의 실행 상태 정리 항목 확인 |
| `trial_budget_limit` | 월 상한 도달 | 다음 달 자동 재개 |
| `cloud_stopped_requires_review` | 조건 불충족(완료 안 된 날, 이미 추가 실행함, 미정산 예약 등) 또는 실행 중 오류 | 로그의 `reason` 확인, 필요하면 복구 절차 |

## 하지 않는 것

- 하루 두 번 이상의 추가 실행, 자동·예약 추가 실행, 실패 시 자동 재시도(승인 범위 밖).
- 원장·실행 상태 초기화나 같은 요청 재전송으로 실패를 덮기.
- `승인 스냅샷 게시`(`deploy_approved_snapshot`)를 임의 값으로 직접 실행하기.
- 수집 성공을 혜택 사실 확인이나 개인 자격 확인으로 해석하기.

관련 문서: [실행 구조](architecture.md)(§7 AI 실행 안쪽, §12 수동 실행 입력) · [제한된 추가 조사와 실행 경계](ai/investigation.md)
