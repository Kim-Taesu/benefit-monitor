// 공개 JSON만 표준 입력으로 받는다. 개인 설정이 없는 첫 화면 기준.
import { readFileSync } from 'node:fs';
import { adapt, categories, groupBenefits } from '../src/benefits.ts';
import { cardContent } from '../src/cardContent.ts';
import { reviewPairs } from '../src/benefitGroups.ts';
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
    `카드 품질 · 기타 ${ratio(other)} · 표시 제목 60자 이상 ${ratio(row => [...cardContent(row).heading].length >= 60)} · 요약 60자 이상 ${ratio(row => [...row.summary].length >= 60)} · 결제 조건 있음 ${ratio(hasTerms)} · 혜택 수치 있음 ${ratio(hasValue)}`,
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
const pairs = reviewPairs(cards);
facts.push(`중복 대조 · 통합한 추가 원문 ${visible.length-cards.length}건 · 검토 후보 ${pairs.length}쌍 · 지역 차이 ${count(pairs, p=>p.differences.includes('지역'))}쌍 · 비용 차이 ${count(pairs, p=>p.differences.includes('비용'))}쌍`);
for (const {first,second,differences} of pairs.slice(0,10)) {
  facts.push(`병합 보류 · ${differences.join('·') || '세부 조건 대조 필요'} · ${first.url} ↔ ${second.url}`);
}
console.log(JSON.stringify(facts));
