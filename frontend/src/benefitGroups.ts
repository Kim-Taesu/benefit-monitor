import type {Benefit} from './benefits.ts';

const headline = (text:string) => text.trim().replace(/[‘’]/g, "'").replace(/[“”]/g, '"').replace(/\s+/g, ' ');

// 이름만으로 합치지 않는다. 순수 안내 문구 외의 제목 정보(회차·대상 등)는 유지한다.
function noticeTitle(item: Benefit) {
  const title = headline(item.title);
  const named = title.match(/^['"「『《]([^'"「」『』《》]{4,60})['"」』》](?:\s*(?:행사|참여)?\s*안내)?$/);
  if (named && item.valid_from && item.valid_until && item.summary.includes(named[1])) return named[1];
  return title;
}

/** 모든 조건이 일치하는 공개 항목만 한 카드로 묶는다. 원문·승인 자료는 각 항목에 남긴다. */
export function groupBenefits(items:Benefit[]){
 const groups=new Map<string,Benefit[]>();
 for(const item of items){
  const key=JSON.stringify([item.source,noticeTitle(item),item.summary.trim(),item.conditions.trim(),
   item.valid_from,item.valid_until,item.validity_kind,item.deadline_at,item.fee_status,
   item.regions,item.districts,item.category,item.labels,item.payment_terms,item.benefitValue,item.review.kind]);
  const group=groups.get(key);
  if(group)group.push(item);
  else groups.set(key,[item]);
 }
 // 응답 순서가 달라져도 같은 원문을 대표로 유지한다.
 return [...groups.values()].map(group=>group.sort((a,b)=>a.url<b.url?-1:a.url>b.url?1:0));
}

export interface ReviewPair {
  first: Benefit;
  second: Benefit;
  differences: string[];
}

// 기사 제목이 달라도 사업명·공개 기관·기간이 같은지 비교한다.
// 인용된 이름은 대조 단서로만 쓴다. 장소나 거주 자격을 추론하지 않는다.
function candidateKeys(item: Benefit): string[] {
  if (!item.valid_from || !item.valid_until) return [];
  const text = headline(item.title+' '+item.summary);
  const names = new Set([...text.matchAll(/['"「『《]([^'"「」『』《》]{3,60})['"」』》]/g)]
    .map(match => match[1].trim()).filter(name => name.replace(/\s/g,'').length >= 4));
  const title = headline(item.title);
  if (title.length >= 6 && item.summary.includes(title)) names.add(title);
  const rounds = [...new Set(text.match(/(?:제\s*)?\d+\s*(?:회차|차|기|회)(?![가-힣])/g))].sort();
  return [...names].map(name => JSON.stringify([item.source,item.labels.audience,
    item.valid_from,item.valid_until,item.deadline_at,rounds,name]));
}

// 같은 명칭의 지역별 강좌·지점은 별개의 안내다. 장소 단서는 분리할 때만 쓴다.
function differentLocations(a:Benefit,b:Benefit) {
  const locations = (item:Benefit) => new Set((item.title+' '+item.summary)
    .match(/[가-힣]{2,}(?:문화회관|보건소|도서관|주민센터|복지관|체육관)/g));
  const left = locations(a), right = locations(b);
  if (left.size && right.size && ![...left].some(name=>right.has(name))) return true;
  const restricted = (item:Benefit) => /(?:구민|거주자|주민)\s*(?:만|한정|대상)/.test(item.summary+' '+item.conditions);
  return a.districts.length>0 && b.districts.length>0 && !a.districts.some(d=>b.districts.includes(d))
    && (restricted(a) || restricted(b));
}

/** 이미 유효성 검사를 거친 대표 카드만 받는다. 조건 차이는 자동 병합하지 않는다. */
export function reviewPairs(cards: Benefit[]): ReviewPair[] {
  const buckets = new Map<string,Benefit[]>();
  const pairs: ReviewPair[] = [];
  for (const second of cards) {
    const seen = new Set<Benefit>();
    for (const key of candidateKeys(second)) {
      const previous = buckets.get(key) ?? [];
      for (const first of previous) {
        if (seen.has(first)) continue;
        seen.add(first);
        if (differentLocations(first,second)) continue;
        const differences = [];
        if (JSON.stringify([...first.regions].sort()) !== JSON.stringify([...second.regions].sort())) differences.push('지역');
        if (first.fee_status !== second.fee_status) differences.push('비용');
        pairs.push({first,second,differences});
      }
      previous.push(second);
      buckets.set(key,previous);
    }
  }
  return pairs;
}

export interface Comparison {
  other: Benefit;
  differences: string[];
}

export function comparisonsFor(cards: Benefit[]) {
  const byCard = new Map<Benefit,Comparison[]>();
  function add(card:Benefit, other:Benefit, differences:string[]) {
    const list = byCard.get(card) ?? [];
    list.push({other,differences});
    byCard.set(card,list);
  }
  for (const {first,second,differences} of reviewPairs(cards)) {
    if (!differences.length) continue;
    add(first,second,differences);
    add(second,first,differences);
  }
  return byCard;
}
