// 공개 JSON만 표준 입력으로 받는다. 개인 설정이 없는 첫 화면 기준.
import { readFileSync } from 'node:fs';
import { adapt, categories, groupBenefits } from '../src/benefits.ts';
import { isSeoulCandidate } from '../src/topics.ts';

const data = JSON.parse(readFileSync(0, 'utf8'));
const now = Date.parse(process.argv[2] ?? data.generated_at);
if (!Number.isFinite(now)) throw new Error('기준 시각 오류');
const visible = adapt(data, now).items.filter(isSeoulCandidate);
const cards = groupBenefits(visible).map(group => group[0]);
const count = (rows, matches) => rows.filter(matches).length;
const missing = row => !row.labels.category;
const unknown = row => !missing(row) && !categories.includes(row.labels.category);
const other = row => row.category === '기타';
const hasTerms = row => Object.entries(row.payment_terms).some(([key, value]) =>
  key !== 'evidence_url' && value.trim());
const hasValue = row => Boolean(row.benefitValue);
const sources = [...new Set(cards.map(row => row.source))].sort();
const facts = [
  `혜택 화면 · 공개 ${data.items.length}건 → 서울 후보 ${visible.length}건 → 카드 ${cards.length}건`,
];
if (cards.length) {
  const ratio = matches => `${count(cards, matches)}/${cards.length}`;
  facts.push(
    `카드 품질 · 기타 ${ratio(other)} · 제목 60자 이상 ${ratio(row => [...row.summary].length >= 60)} · 결제 조건 있음 ${ratio(hasTerms)} · 혜택 수치 있음 ${ratio(hasValue)}`,
    `분류 · 원본 누락 ${ratio(missing)} · 미등록 ${ratio(unknown)} · 화면 보완 ${ratio(row => missing(row) && !other(row))}`,
  );
  for (const source of sources) {
    const rows = cards.filter(row => row.source === source);
    facts.push([
      `${source} · 카드 ${rows.length}건`,
      `원본 분류 누락 ${count(rows, missing)}건 · 미등록 ${count(rows, unknown)}건`,
      `표시 기타 ${count(rows, other)}건`,
      `결제 조건 없음 ${rows.length - count(rows, hasTerms)}건`,
      `혜택 수치 없음 ${rows.length - count(rows, hasValue)}건`,
    ].join(' · '));
  }
}
console.log(JSON.stringify(facts));
