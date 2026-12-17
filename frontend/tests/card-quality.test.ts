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

test('검토 후보는 통합된 원문이나 만료된 원문을 중복 집계하지 않는다',()=>{
  const a=item({title:'‘별빛 정원’ 개장',labels:{},districts:['중구']});
  const b=item({title:'축제 안내',summary:'‘별빛 정원’ 야간 행사',labels:{},districts:['종로구'],fee_status:'free',url:a.url+'2'});
  const data=snapshot([a,{...a,url:a.url+'3'},b,{...b,url:a.url+'4',display_until:'2026-11-04T06:59:00+09:00'}]);
  const path=fileURLToPath(new URL('../scripts/card-quality.mjs',import.meta.url));
  const facts=JSON.parse(execFileSync(process.execPath,[path],{input:JSON.stringify(data),encoding:'utf8'}));
  assert.match(facts.at(-2),/통합한 추가 원문 1건 · 검토 후보 1쌍 · 지역 차이 1쌍 · 비용 차이 1쌍/);
  assert.equal(facts.at(-1),'병합 보류 · 지역·비용 · '+a.url+' ↔ '+b.url);
});
