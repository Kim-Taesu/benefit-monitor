import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adapt } from '../src/benefits.ts';
import { grade, GRADES } from '../src/grade.ts';
import { item, snapshot, NOW } from './fixtures.ts';

const one = (over: Record<string, unknown> = {}, snap: Record<string, unknown> = {}) => {
  const data = adapt(snapshot([item({ valid_until: '2026-11-20', deadline_at: null, display_until: '2026-11-20T00:00:00+09:00', ...over })], snap), NOW);
  assert.equal(data.items.length, 1);
  return grade(data.items[0], data.sourceFailures, NOW);
};

test('A: fixed end, checked within 7 days, healthy source', () => {
  assert.equal(one().grade, 'A');
});
test('B: ongoing items have no official end date', () => {
  const r = one({ validity_kind: 'ongoing', valid_until: null });
  assert.equal(r.grade, 'B'); assert.match(r.reason, /끝나는 날/);
});
test('B: checked 8 or more days ago', () => {
  const r = one({ verified_at: '2026-10-27T06:00:00+09:00' });
  assert.equal(r.grade, 'B'); assert.match(r.reason, /8일/);
});
test('C: source failed 3+ times in a row overrides A', () => {
  const health = { source_health: { seoul: { consecutive_failures: 3 } } };
  const r = one({}, health);
  assert.equal(r.grade, 'C'); assert.match(r.reason, /3회/);
  assert.equal(one({}, { source_health: { seoul: { consecutive_failures: 2 } } }).grade, 'A');
});
test('malformed source health is ignored', () => {
  assert.equal(one({}, { source_health: { seoul: { consecutive_failures: 'x' } } }).grade, 'A');
  assert.equal(one({}, { source_health: [] }).grade, 'A');
});
test('every grade has a help text', () => {
  assert.deepEqual(GRADES.map(g => g.grade), ['A', 'B', 'C']);
  for (const g of GRADES) assert.ok(g.title && g.body);
});

test('수집 실패 시 이전 성공 시각과 유효한 혜택만 유지한다', () => {
  const last='2026-11-03T06:00:00+09:00';
  const data=adapt(snapshot([item(), item({url:'https://mediahub.seoul.go.kr/archives/2',display_until:'2026-11-04T11:00:00+09:00'})],{
    coverage:{sources:[{name:'서울시',source:'seoul',status:'failed',verified_count:20}]},
    source_health:{seoul:{last_success_at:last,consecutive_failures:1}}
  }), NOW);
  assert.equal(data.sources[0].lastSuccess,last);
  assert.equal(data.sources[0].visibleCount,1);
  assert.equal(data.items[0].verified_at,item().verified_at);
  assert.equal(data.items[0].display_until,item().display_until);
  const future=adapt(snapshot([],{source_health:{kt:{last_success_at:'2027-01-01T00:00:00Z'}}}), NOW);
  assert.equal(future.sources[1].lastSuccess,undefined);
});
