import {test} from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {item, snapshot} from './fixtures.ts';

test('카드 보고서는 중복과 만료를 빼고 원본 누락과 화면 보완을 구분한다', () => {
  const card = item({labels:{},summary:'야간개장'});
  const data = snapshot([card, {...card, url:card.url+'2'},
    item({url:card.url+'3',labels:{category:'외부값'}}),
    item({url:card.url+'4',display_until:'2026-11-04T06:59:00+09:00'})]);
  const path = fileURLToPath(new URL('../scripts/card-quality.mjs',import.meta.url));
  const facts = JSON.parse(execFileSync(process.execPath,[path],{input:JSON.stringify(data),encoding:'utf8'}));
  assert.match(facts[0], /공개 4건 → 서울 후보 3건 → 카드 2건/);
  assert.match(facts[1], /기타 1\/2/);
  assert.match(facts[2], /원본 누락 1\/2 · 미등록 1\/2 · 화면 보완 1\/2/);
  assert.match(facts[3], /seoul · 카드 2건/);
  assert.match(facts[3], /결제 조건 없음 2건 · 혜택 수치 없음 2건/);
});
