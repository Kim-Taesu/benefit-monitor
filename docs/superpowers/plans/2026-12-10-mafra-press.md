# 농식품부 보도자료 출처(`mafra_press`) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 정책브리핑 보도자료 목록을 농식품부로 거른 1페이지를 하루 한 번 읽어 농축산물 할인 보도자료를 후보로 넣고, 장보기 할인 연결 출처에 더한다.

**Architecture:** `mss_press`와 같은 설정형 HTML 출처다. 수집 코드(`collectors/html.py`)는 바꾸지 않고, 출처 정의·순서·장보기 연결 출처 집합·생성물·문서만 바꾼다.

**Tech Stack:** Python 표준 라이브러리, unittest.

**Spec:** `docs/superpowers/specs/2026-12-10-mafra-press-design.md`

## Global Constraints

- 허용 호스트 `www.korea.kr`만. robots·TLS 그대로, 기본 수집 HTTP 95 안에서 하루 목록 1회.
- 공개 게이트·조사 프롬프트·`policy_sha256` 대상 파일은 바꾸지 않는다.
- `sources.yaml`·`frontend/src/source-policy.json`은 `scripts/generate_sources.py`로만 만든다.
- 문서는 한국어.

## Review Focus

- 김장·성수품처럼 "할인"이 제목에 없는 할인 발표: `search.html` 고정 자료로 김장대책·추석 성수품·환급행사 제목이 후보가 되는지 확인한다.
- 같은 실행에서 `government`·`mss_press` 뒤에 오면 robots를 다시 받지 않는다.
- 키워드 없는 날은 빈 성공, 링크가 없는 페이지는 실패(`allow_empty`).
- 장보기 연결은 `mafra_press` 항목에도 기존 조건(날짜·품목·전국)을 그대로 적용한다.
- 투자·예산·행사 참석 보도자료는 후보가 되지 않는다(오늘 1페이지 20건 → 0건).

---

### Task 1: `mafra_press` 출처와 장보기 연결

**Files:**
- Create: `sources/mafra_press.json`, `tests/test_mafra_press.py`, `tests/fixtures/mafra_press/list.html`, `tests/fixtures/mafra_press/search.html`
- Modify: `sources/_config.json`(`mss_press` 뒤, `mof_press` 앞), `benefit_monitor/grocery_discounts.py`(`GOVERNMENT_SOURCES`), `tests/test_grocery_discounts.py`
- Generate: `sources.yaml`, `frontend/src/source-policy.json`
- Docs: `AGENTS.md`(비용 절), `docs/ai/policy-map.md`, `docs/ai/progress.md`

- [x] **Step 1: 실패하는 테스트** — `test_mafra_press.py`: 출처 URL(`repCode=A00008`)·도메인·`allow_empty`; 오늘 1페이지 `seen == 20`, 후보 0건; 검색 자료에서 "최대 50% 할인", "환급행사", "대규모 할인", "김장대책", "추석 성수품 공급" 제목이 후보, "예산"·"공모전" 제목은 아님; 순서 `mss_press` → `mafra_press` → `mof_press`; robots 재사용(fetch 호출이 robots·government·mss·mafra 목록 순); 빈 날 성공·깨진 페이지 실패. `test_grocery_discounts.py`: `mafra_press` 항목이 품목에 연결됨.
- [x] **Step 2: 실행해 실패 확인** — `python3 -m unittest tests.test_mafra_press tests.test_grocery_discounts -v`
- [x] **Step 3: 구현** — 출처 JSON(키워드: 할인·농할·반값·세일·특별판매·상품권·쿠폰·환급·페이백·김장·성수품, 제외 세일즈), 순서, `GOVERNMENT_SOURCES`에 `mafra_press`, `python3 scripts/generate_sources.py`, `python3 scripts/generate_source_policy.py`.
- [x] **Step 4: 전체 테스트** — `TMPDIR="$PWD/.tools/verification-tmp" python3 -m unittest discover -s tests -v`, `python3 -m benefit_monitor.source_registry check`, 실제 `probe mafra_press`, 프런트 `npm test`(source-policy 변경).
- [x] **Step 5: 문서·커밋·푸시**
