import type {Benefit} from './benefits.ts';

// 금액은 제목에서 새로 추출하지 않는다. 승인된 요약은 항상 온전히 한 번 표시한다.
export function cardContent(item: Pick<Benefit,'source'|'title'|'summary'>) {
  const summary = item.summary.trim();
  const compact = {heading: summary, description: ''};
  if ([...summary].length <= 24) return compact;

  let title = item.title.trim();
  if (item.source === 'eshare') {
    title = title.replace(/^\[공유누리\]\s*/, '').replace(/\s+·\s+서울특별시\s+.+$/, '');
  }
  if (item.source === 'culture') title = title.replaceAll('_',' ');
  if (item.source === 'seoul') {
    // 기사에서 따옴표로 구분한 행사명만 사용한다. 설명에는 원래 조건이 남는다.
    const name = title.match(/['‘「]([^'’」]{4,24})['’」]/)?.[1];
    if (name && (summary.includes(name) || title.slice(0,-1).endsWith(name))) title = name;
  }
  // 상품권의 명칭만 제목으로 두고 할인율과 한도는 조건이 담긴 문장에서 읽는다.
  const voucher = title.match(/^(.{2,30}상품권)\s/)?.[1];
  if (voucher) {
    const issuer = voucher.slice(0,-3).replace(/\s/g,'');
    const body = summary.replace(/\s/g,'');
    if (issuer && body.includes(issuer) && body.includes('상품권')) title = voucher;
  }
  if (!title || [...title].length >= [...summary].length ||
      /\d\s*(?:%|[만천억]?\s*원|포인트|P\b)/i.test(title)) return compact;
  return {heading: title, description: summary};
}
