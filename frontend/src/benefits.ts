import policy from './source-policy.json' with { type: 'json' };

export const categories=['할인·적립','생활지원','문화·체험','교육·강좌','공모·참여','기타'];
export function isExhibition({source,url,title,summary}:Pick<Benefit,'source'|'url'|'title'|'summary'>):boolean {
  // 공식 전시 상세에는 전시명만 있는 경우가 있다. 같은 기관의 일반 공지는 제외한다.
  if (source==='mmca' && url.startsWith('https://www.mmca.go.kr/exhibitions/exhibitionsDetail.do?')) return true;
  if (source==='museum' && url.startsWith('https://www.museum.go.kr/MUSEUM/contents/M0202010000.do?schM=view&')) return true;
  const text = title+' '+summary;
  if (/(?<![안대])전시(?!장비|차량|품목)|사진전|미술전|회고전|상설전/.test(text)) return true;
  // 판매 기획전과 스포츠 개인전은 관람 전시와 구별한다.
  return /개인전|특별전|기획전/.test(text) &&
    (/미술관|박물관|갤러리|관람|도슨트|작가/.test(text) ||
     !/할인|특가|판매|쇼핑|상품|경기대회|선수권|단체전/.test(text));
}

// Emoji before the category name on cards (2026-11-18). An unknown name gets the 기타 mark.
export const CATEGORY_EMOJI:Record<string,string>={'할인·적립':'💸','생활지원':'🤝','문화·체험':'🎨','교육·강좌':'📚','공모·참여':'🙋','기타':'📌'};
export function categoryEmoji(category:string):string{return CATEGORY_EMOJI[category]??CATEGORY_EMOJI['기타'];}
export function categoryLabel(category:string):string{return `${categoryEmoji(category)} ${category}`;}
export const fees: Record<string,string>={free:'무료',paid:'유료',mixed:'일부 유료',unknown:'비용 미확인'};
export const coverageLabels: Record<string,string>={checked:'목록 수집 성공 · 본문 검증 별도',cached:'6시간 내 목록 캐시 · 본문 검증 별도',failed:'이번 수집 실패',not_connected:'자동 수집 미연결',not_checked:'이번 실행 미확인'};
export interface Filters { q:string; region:string; category:string; sort:string; status:string }
export const valueLabels={discount_rate:'% 할인',discount_amount:'원 할인',grant_amount:'원 지원',refund_amount:'원 환급',reward_points:'포인트 적립'};
export interface BenefitValue {kind:keyof typeof valueLabels;value:number;qualifier:'exact'|'up_to';conditions:string;evidence_url:string;evidence_quote:string}
export interface ReviewDocument {url:string;title:string}
export type Review={kind:'human'}|{kind:'ai_auto';documentCount:number;documents:ReviewDocument[];checkedAt:string};
export interface Benefit {
 source:string; sourceName:string; url:string; title:string; summary:string; conditions:string;
 relatedText?:string; entryNote?:string; districts:string[]; regions:string[]; category:string; labels:Record<string,string>;
 verified_at:string; display_until:string; valid_from:string|null; valid_until:string|null;
 deadline_at:string|null; validity_kind:string; fee_status:string; payment_terms:Record<string,string>; benefitValue:BenefitValue|null; review:Review;
}
export interface Coverage { name:string; source?:string; status:string; scope?:string; verified_count?:number; lastSuccess?:string; visibleCount?:number }
export interface Briefing {
 state:string; items:Benefit[]; generatedAt:string; sourceReportAt:string|null; validThrough:string|null;
 sources:Coverage[]; districts:Coverage[]; scope:string; runLabel:string; pending:number; withheldCount:number;
 aiQuality:AIQuality; sourceFailures:Record<string,number>;
 /** 파일 표시기한이 지났지만 다음 갱신 전이라 이전 목록을 계속 보여 주는 중(2026-11-20 승인). 항목별 기한은 그대로 적용한다. */
 carriedOver:boolean; timing:PipelineTiming|null;
}
export interface AIFinding { title:string; url:string; claims:{claim:string;quotes:string[]}[] }
export interface AIQuality { checked:number|null; held:number; dismissed:number; prioritized:number; findings:AIFinding[] }
const count=(v:unknown):number => typeof v==='number'&&Number.isInteger(v)&&v>=0?v:0;
/** AI 원문 대조 요약: 건수와, 우리 주장·공식 원문 인용만(모델 문장 없음). 공식 출처가 아닌 링크는 지운다. */
export function aiQuality(v:unknown):AIQuality {
 const q=object(v);
 const findings=(Array.isArray(q.findings)?q.findings:[]).slice(0,20).map(f=>{const r=object(f);
  return {title:text(r.title),url:safeOfficial(r.url,text(r.source))?text(r.url):'',
   claims:(Array.isArray(r.claims)?r.claims:[]).slice(0,12).map(c=>({claim:text(object(c).claim),quotes:strings(object(c).official_quotes)}))};});
 return {checked:typeof q.last_run_checked==='number'?count(q.last_run_checked):null,held:count(q.held),dismissed:count(q.dismissed),
  prioritized:count(q.prioritized),findings};
}
const sources=policy.sources as Record<string,{name:string;domains:string[]}>;
const object=(v:unknown):Record<string,unknown> => v!==null && typeof v==='object' && !Array.isArray(v)?v as Record<string,unknown>:{};
const text=(v:unknown):string => typeof v==='string'?v:'';
const strings=(v:unknown):string[] => Array.isArray(v)?v.filter((x):x is string=>typeof x==='string'):[];
const DAY=86400000;
export function timestamp(v:unknown):number {
 if(typeof v!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$/.test(v)) return NaN;
 if(!Number.isFinite(dateValue(v.slice(0,10)))||Number(v.slice(11,13))>23)return NaN;
 return Date.parse(v);
}
function dateValue(v:unknown):number {
 if(typeof v!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(v)) return NaN;
 const n=Date.parse(v+'T00:00:00+09:00');
 return Number.isFinite(n)&&new Date(n+9*3600000).toISOString().slice(0,10)===v?n:NaN;
}
export const kstDay=(n:number)=>Math.floor((n+9*3600000)/DAY);
export function formatDate(v:string|null|undefined):string {
 if(!v)return '공식 안내 확인 필요';
 const n=v.includes('T')?timestamp(v):dateValue(v);
 if(!Number.isFinite(n))return '공식 안내 확인 필요';
 const local=new Date(n+9*3600000).toISOString();
 return local.slice(0,10).replaceAll('-','.')+(v.includes('T')?' '+local.slice(11,16)+' (KST)':'');
}
export function safeOfficial(url:unknown,source:string):boolean {
 try {const u=new URL(text(url));return u.protocol==='https:'&&!u.username&&!u.password&&!u.port&&!!sources[source]?.domains.includes(u.hostname);}
 catch{return false;}
}
const allowedHosts=new Set(Object.values(sources).flatMap(s=>s.domains));
function httpsAllowed(url:unknown):boolean {
 try {const u=new URL(text(url));return u.protocol==='https:'&&!u.username&&!u.password&&!u.port&&allowedHosts.has(u.hostname);}
 catch{return false;}
}
function parseReview(value:unknown,now:number):Review {
 if(value===undefined||value===null)return {kind:'human'};
 const r=object(value);
 if(r.kind==='human')return {kind:'human'};
 if(r.kind!=='ai_auto'||!Array.isArray(r.documents))throw new Error('Invalid review');
 const documents=r.documents.map(object).map(d=>({url:text(d.url),title:text(d.title)}));
 const checked=timestamp(r.checked_at);
 if(!documents.length||typeof r.document_count!=='number'||!Number.isInteger(r.document_count)||r.document_count<1||r.document_count>documents.length||!documents.every(d=>httpsAllowed(d.url))||!Number.isFinite(checked)||checked>now)throw new Error('Invalid ai_auto review');
 return {kind:'ai_auto',documentCount:r.document_count,documents,checkedAt:text(r.checked_at)};
}
function parseBenefitValue(value:unknown,source:string,target:string):BenefitValue|null {
 if(value===undefined)return null;
 if(!value||typeof value!=='object'||Array.isArray(value))throw new Error('Invalid benefit_value');
 const v=object(value),keys=['kind','value','qualifier','conditions','evidence_url','evidence_quote'];
 if(Object.keys(v).length===0)return null;
 if(Object.keys(v).length!==keys.length||!keys.every(k=>Object.hasOwn(v,k))||typeof v.kind!=='string'||!Object.hasOwn(valueLabels,v.kind)||!['exact','up_to'].includes(text(v.qualifier)))throw new Error('Invalid value contract');
 const rate=v.kind==='discount_rate',amount=v.value;
 if(typeof amount!=='number'||!Number.isFinite(amount)||amount<=0||amount>(rate?100:999999999999)||(rate?Number(amount.toFixed(2))!==amount:!Number.isSafeInteger(amount)))throw new Error('Invalid benefit number');
 for(const [key,limit]of [['conditions',1000],['evidence_quote',500],['evidence_url',4096]] as const)if(typeof v[key]!=='string'||!v[key].trim()||v[key].length>limit)throw new Error('Missing value evidence');
 if(!safeOfficial(v.evidence_url,source)||v.evidence_url!==target||[...new URL(text(v.evidence_url)).searchParams.keys()].some(key=>/token|secret|password|auth|session|api.?key/i.test(key)))throw new Error('Unobserved value evidence');
 const numbers=[0,1,2].filter(d=>Number(amount.toFixed(d))===amount).flatMap(d=>[amount.toFixed(d),new Intl.NumberFormat('en-US',{minimumFractionDigits:d,maximumFractionDigits:d}).format(amount)]);
 const escape=(s:string)=>s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
 const phrase=valueLabels[v.kind as BenefitValue['kind']].replace(/\s/g,'');
 const literal=numbers.map(n=>escape(n+phrase)).join('|'),quote=text(v.evidence_quote).replace(/\s/g,'');
 if(!new RegExp('^'+(v.qualifier==='up_to'?'최대':'')+'(?:'+literal+')$').test(quote))throw new Error('Quote must be a complete benefit phrase');
 return {kind:v.kind as BenefitValue['kind'],value:amount,qualifier:v.qualifier as BenefitValue['qualifier'],conditions:text(v.conditions),evidence_url:text(v.evidence_url),evidence_quote:text(v.evidence_quote)};
}
export function benefitValueLabel(value:BenefitValue):string {
 return (value.qualifier==='up_to'?'최대 ':'')+new Intl.NumberFormat('ko-KR',{maximumFractionDigits:2}).format(value.value)+valueLabels[value.kind];
}
export function timing(item:Record<string,unknown>|Benefit,now:number) {
 const application=timestamp(item.deadline_at);
 const end=dateValue(item.valid_until);
 const start=dateValue(item.valid_from);
 // Application close is separate from event start; a future start does not hide an open application.
 const cutoff=Math.min(Number.isFinite(application)?application:Infinity,Number.isFinite(end)?end+DAY:Infinity);
 const days=Number.isFinite(application)?kstDay(application)-kstDay(now):Number.isFinite(end)?kstDay(end)-kstDay(now):null;
 const upcoming=Number.isFinite(start)&&start>now;
 const label=Number.isFinite(application)?(days===0?'오늘 신청 마감':`신청 마감 D-${days}`):upcoming?`시작 전 D-${kstDay(start)-kstDay(now)}`:Number.isFinite(end)?(days===0?'오늘 종료':`종료 D-${days}`):item.validity_kind==='ongoing'?'상시 안내':'기간 미확인';
 return {label,days,cutoff,urgent:days!==null&&days>=0&&days<=7&&(!upcoming||Number.isFinite(application)),upcoming};
}
function coverageRows(value:unknown):Coverage[] {
 if(!Array.isArray(value))return [];
 return value.map(object).filter(v=>text(v.name)&&text(v.status)).map(v=>({name:text(v.name),source:text(v.source),status:text(v.status),scope:text(v.scope),verified_count:typeof v.verified_count==='number'?v.verified_count:0}));
}
/** 출처별 연속 수집 실패 횟수(공개 source_health). 형식이 맞지 않으면 0으로 본다. */
function sourceFailures(value:unknown):Record<string,number> {
 return Object.fromEntries(Object.entries(object(value)).map(([k,v])=>[k,count(object(v).consecutive_failures)]));
}
/** 그날 준비에 걸린 시간(2026-11-20). GitHub 단계 기록에서 온 값이며 순서가 어긋나거나 미래 시각이면 버린다. */
export interface PipelineTiming { startedAt:string; publishedAt:string|null; crawlSeconds:number; aiSeconds:number; publishSeconds:number|null }
export function parseTiming(value:unknown,now:number):PipelineTiming|null {
 const t=object(value);const keys=['collect_started_at','collect_finished_at','ai_started_at','ai_finished_at'];
 const at=keys.map(k=>timestamp(t[k]));const published=t.published_at==null?null:timestamp(t.published_at);
 const order=[...at,...(published===null?[]:[published])];
 if(!order.every(Number.isFinite)||order.some((v,i)=>i>0&&v<order[i-1]!)||order[order.length-1]!>now)return null;
 const crawl=t.collect_seconds;
 if(typeof crawl!=='number'||!Number.isInteger(crawl)||crawl<0||crawl>(at[1]!-at[0]!)/1000+1)return null;
 return {startedAt:text(t.collect_started_at),publishedAt:published===null?null:text(t.published_at),crawlSeconds:crawl,
  aiSeconds:Math.round((at[3]!-at[2]!)/1000),publishSeconds:published===null?null:Math.round((published-at[3]!)/1000)};
}
/** 90초 → '2분', 40초 → '1분 미만'. */
export function minutesLabel(seconds:number):string{return seconds<60?'1분 미만':`${Math.round(seconds/60)}분`;}
export function adapt(value:unknown,now=Date.now()):Briefing {
 const d=object(value); const generated=timestamp(d.generated_at),report=timestamp(d.source_report_at),until=timestamp(d.valid_through);
 if(d.schema_version!==1||!['partial','awaiting_verification','collection_failed'].includes(text(d.status))||!Array.isArray(d.items)||!Number.isFinite(generated)||generated>now)throw new Error('공개 데이터 형식을 확인할 수 없습니다.');
 if(d.status!=='collection_failed'&&(!Number.isFinite(until)||!Number.isFinite(report)||report>generated))throw new Error('공개 데이터 기준 시각을 확인할 수 없습니다.');
 // 표시기한이 지나도 다음 갱신 전까지 이전 목록을 보인다(사용자 2026-11-20 승인). 끝난 항목은 아래 항목별 기한으로 빠진다.
 const state=d.status==='collection_failed'?'collection_failed':text(d.status);
 const cov=object(d.coverage);const context=object(d.run_context);
 const result:Briefing={state,items:[],generatedAt:text(d.generated_at),sourceReportAt:text(d.source_report_at)||null,validThrough:text(d.valid_through)||null,sources:coverageRows(cov.sources),districts:coverageRows(cov.districts),scope:text(cov.scope),runLabel:({scheduled_refresh:'정기 실행에서 생성',manual_refresh:'수동 갱신 · 정기 실행 성공과 별도',pre_schedule_snapshot:'정기 수집 예정시각 이전 결과',unavailable:'수집 실행 결과 확인 불가'} as Record<string,string>)[text(context.status)]||'실행 유형 미확인',pending:Math.max(0,Number(object(d.withheld).pending)||0),withheldCount:0,aiQuality:aiQuality(d.ai_quality),sourceFailures:sourceFailures(d.source_health),carriedOver:state!=='collection_failed'&&until<=now,timing:state==='partial'?parseTiming(d.pipeline_timing,now):null};
 const health=object(d.source_health);
 for(const row of result.sources){
  if(row.status!=='failed'||!row.source)continue;
  const last=text(object(health[row.source]).last_success_at);
  if(timestamp(last)<=generated)row.lastSuccess=last;
 }
 if(state!=='partial')return result;
 const seen=new Set<string>();
 for(const raw of d.items) {
  const row=object(raw);
  // 청약 외 혜택의 마감은 분 단위 ISO 값도 온다. 시간대가 명시된 값만 초를 보완한다.
  const i:Record<string,unknown>=typeof row.deadline_at==='string'
   ?{...row,deadline_at:row.deadline_at.replace(/^(\d{4}-\d\d-\d\dT\d\d:\d\d)(Z|[+-]\d\d:\d\d)$/, '$1:00$2')}
   :row;
  const source=text(i.source);const verified=timestamp(i.verified_at),display=timestamp(i.display_until);
  let benefitValue:BenefitValue|null;
  try{benefitValue=parseBenefitValue(i.benefit_value,source,text(object(i.payment_terms).evidence_url)||text(i.url));}
  catch{result.withheldCount++;continue;}
  let review:Review;
  try{review=parseReview(i.review,now);}
  catch{result.withheldCount++;continue;}
  const info=timing(i,now);
  const badDate=['valid_from','valid_until'].some(k=>i[k]!=null&&!Number.isFinite(dateValue(i[k]))) || i.deadline_at!=null&&!Number.isFinite(timestamp(i.deadline_at));
  const valid= i.needs_recheck===false && !i.excluded_reason && text(i.title).trim() && text(i.summary).trim() && typeof i.conditions==='string' && Array.isArray(i.districts) && i.districts.every(v=>typeof v==='string') && safeOfficial(i.url,source) && Number.isFinite(verified)&&verified<=now&&now<verified+policy.maxAgeDays*DAY&&Number.isFinite(display)&&display>now&&info.cutoff>now&&!badDate && Object.hasOwn(fees,text(i.fee_status)) && ['fixed','ongoing'].includes(text(i.validity_kind)) && (i.validity_kind==='ongoing' || i.valid_until!=null || i.deadline_at!=null);
  const id=source+'\n'+text(i.url);
  if(!valid||seen.has(id)){result.withheldCount++;continue;}
  seen.add(id);
  const labels=Object.fromEntries(Object.entries(object(i.labels)).filter(([,v])=>typeof v==='string')) as Record<string,string>;
  const districts=strings(i.districts);
  const regions=[...new Set([...districts,...(labels.region?[labels.region]:[])])];
  if(!regions.length&&['seoul','gangseo','eunpyeong','seongnam'].includes(source))regions.push({seoul:'서울',gangseo:'강서구',eunpyeong:'은평구',seongnam:'성남시'}[source]!);
  const payment=object(i.payment_terms);const paymentTerms:Record<string,string>={};
  for(const k of ['method','funding_source','excluded_methods','minimum_spend','limit'])if(typeof payment[k]==='string')paymentTerms[k]=payment[k];
  if(safeOfficial(payment.evidence_url,source))paymentTerms.evidence_url=text(payment.evidence_url);
  result.items.push({benefitValue,review,source,sourceName:sources[source].name,url:text(i.url),title:text(i.title),summary:text(i.summary),conditions:text(i.conditions),districts,regions,category:displayCategory({source,url:text(i.url),title:text(i.title),summary:text(i.summary)},labels.category),labels,verified_at:text(i.verified_at),display_until:text(i.display_until),valid_from:text(i.valid_from)||null,valid_until:text(i.valid_until)||null,deadline_at:text(i.deadline_at)||null,validity_kind:text(i.validity_kind),fee_status:text(i.fee_status),payment_terms:paymentTerms});
 }
 // Count only entries still passing the current display, approval and expiry checks.
 for(const row of result.sources){
  if(row.status==='failed')row.visibleCount=result.items.filter(i=>i.source===row.source).length;
 }
 return result;
}
export function matchesRegion(i:Benefit,region:string):boolean {
 if(!region)return true;
 if(region==='서울')return i.source==='seoul'||i.regions.some(r=>r==='서울'||r==='서울시'||r==='서울 전체'||policy.districts.includes(r));
 return i.regions.includes(region);
}
export function select(items:Benefit[],f:Filters,now=Date.now()):Benefit[] {
 const terms=f.q.toLocaleLowerCase('ko').trim().split(/\s+/).filter(Boolean);
 const cost=terms.filter(t=>t==='무료'||t==='유료');
 const words=terms.filter(t=>t!=='무료'&&t!=='유료');
 return items.filter(i=>cost.every(t=>fees[i.fee_status]===t)&&matchesRegion(i,f.region)&&(!f.category||i.category===f.category)&&(!f.status||(f.status==='urgent'?timing(i,now).urgent:now-timestamp(i.verified_at)<=DAY))&&words.every(t=>[i.title,i.category,i.summary,i.conditions,i.relatedText,i.sourceName,...i.regions,...Object.values(i.labels)].join(' ').toLocaleLowerCase('ko').includes(t))).sort((a,b)=>{
  const title=cardHeadline(a).localeCompare(cardHeadline(b),'ko');
  if(f.sort==='title')return title;
  if(f.sort==='verified')return timestamp(b.verified_at)-timestamp(a.verified_at)||title;
  const x=timing(a,now).cutoff,y=timing(b,now).cutoff;
  return (x===y?0:x<y?-1:1)||timestamp(b.verified_at)-timestamp(a.verified_at)||title;
 });
}
export function readFilters(search:string):Filters {
 const p=new URLSearchParams(search);
 return {q:(p.get('q')||'').slice(0,200),region:p.get('region')||'',category:p.get('category')||'',sort:['deadline','verified','title'].includes(p.get('sort')||'')?p.get('sort')!:'deadline',status:['urgent','new'].includes(p.get('status')||'')?p.get('status')!:''};
}
export function filterUrl(current:URL,filters:Filters):URL {
 const url=new URL(current);
 for(const [key,value]of Object.entries(filters))if(value && !(key==='sort'&&value==='deadline'))url.searchParams.set(key,value);else url.searchParams.delete(key);
 return url;
}
export function regionOptions(items:Benefit[]):string[] {
 return [...new Set(items.flatMap(i=>i.regions).concat(items.some(i=>matchesRegion(i,'서울'))?['서울']:[]))].sort((a,b)=>a.localeCompare(b,'ko'));
}
export const monthDay=(ms:number)=>{const d=new Date(ms+9*3600000);return `${d.getUTCMonth()+1}.${d.getUTCDate()}`;};
// 같은 우선순위에서는 추천 원래 순서를 유지한다.
export function attentionRank(item:Benefit,now:number,fresh:boolean){
 const t=timing(item,now);
 if(t.days===0)return 0;
 if(kstDay(dateValue(item.valid_from))===kstDay(now))return 1;
 if(t.urgent&&t.days===1)return 2;
 return fresh?3:4;
}
/** 카드 배지용 짧은 기간 표현. 판정은 timing과 같고 문구만 짧다. */
export function timingBadge(item:Benefit,now:number):{label:string;urgent:boolean} {
 const t=timing(item,now),application=timestamp(item.deadline_at),end=dateValue(item.valid_until);
 const soon=t.days!==null&&t.days<=7;
 if(Number.isFinite(application))return {label:t.days===0?'오늘 신청 마감':soon?`신청 마감 ${t.days}일 남음`:`${monthDay(application)} 신청 마감`,urgent:t.urgent};
 if(t.upcoming)return {label:`${kstDay(dateValue(item.valid_from))-kstDay(now)}일 뒤 시작`,urgent:false};
 if(Number.isFinite(end)&&t.days!==0&&kstDay(dateValue(item.valid_from))===kstDay(now))return {label:'오늘 시작 · '+monthDay(end)+'까지',urgent:t.urgent};
 if(Number.isFinite(end))return {label:t.days===0?'오늘 끝남':soon?`${t.days}일 남음`:`${monthDay(end)}까지`,urgent:t.urgent};
 return {label:item.validity_kind==='ongoing'?'상시':'기간 미확인',urgent:false};
}
/** 확인한 지 며칠 됐는지. 신뢰도 등급(grade.ts)과 같은 24시간 단위로 센다. */
export function verifiedAge(item:Benefit,now:number):string {
 const days=Math.floor((now-timestamp(item.verified_at))/DAY);
 return days<=0?'오늘 확인':`${days}일 전 확인`;
}
/** 헤더의 갱신 시각: 오늘이면 시각만, 아니면 날짜까지. */
export function updatedLabel(v:string|null|undefined,now:number):string {
 const n=timestamp(v);if(!Number.isFinite(n))return '';
 const local=new Date(n+9*3600000).toISOString(),clock=local.slice(11,16);
 return kstDay(n)===kstDay(now)?`오늘 ${clock} 갱신`:`${monthDay(n)} ${clock} 갱신`;
}

// 이름만 같은 순회 행사와 회차별 신청을 구분한다. 조건과 지역 등은 아래 그룹 키에서 다시 비교한다.
function namedEvent(i:Benefit){
 if(i.category!=='문화·체험'||!i.valid_from||!i.valid_until||i.deadline_at||i.districts.length!==1)return null;
 const text=i.title+' '+i.summary;
 if(/\d+\s*(?:회|차|부|기|시|월|일|원|명|세|층|관)|\d+:\d+|오전|오후|회차|모집|선착순|예약|신청|예매|유료|무료|어린이|청소년|성인/.test(text))return null;
 const names=new Set([...text.matchAll(/['‘“「〈《"]([^'’”」〉》"]{4,50})['’”」〉》"]/gu)].map(m=>m[1].trim()));
 const places=new Set([...i.summary.matchAll(/([가-힣A-Za-z0-9]{2,}(?:공원|광장|문화회관|박물관|미술관|도서관|공연장|극장|전시장))(?:에서|에|의|\s|$)/gu)].map(m=>m[1]));
 if(names.size!==1||places.size!==1)return null;
 const [name]=names,[place]=places;
 return name.length>=4&&!name.includes(place)?['event',name,place]:null;
}

/** 같은 행사 또는 조건이 일치하는 공개 항목을 한 카드로 묶는다. 원문·승인 자료는 각 항목에 남긴다. */
export function groupBenefits(items:Benefit[],preferred=new Set<string>()){
 const groups=new Map<string,Benefit[]>();
 for(const original of items){
  const market=marketIdentity(original);
  const item=market?displayMarket(original):original;
  // 여러 공지의 행사명이 같아도 회차·기간·참가 조건이 다르면 합치지 않는다.
  const eventTitle=item.category==='문화·체험'&&item.valid_from&&item.valid_until&&item.districts.length===1
   ?item.title.trim().replace(/^\[(공지|안내|행사)\]\s*/,'').replace(/\s+/g,' '):item.title.trim();
  const key=market??JSON.stringify([item.source,namedEvent(item)??[eventTitle,item.summary.trim()],item.conditions.trim(),
   item.valid_from,item.valid_until,item.validity_kind,item.deadline_at,item.fee_status,
   item.regions,item.districts,item.category,item.labels,item.payment_terms,item.benefitValue,item.review.kind]);
  const group=groups.get(key);
  if(group)group.push(item);
  else groups.set(key,[item]);
 }
 for(const group of groups.values()){
  const index=group.findIndex(i=>preferred.has(i.source+'\n'+i.url));
  if(index>0)group.unshift(...group.splice(index,1));
  const [first,...others]=group;
  const aliases=others.filter(i=>i.title!==first.title||i.summary!==first.summary);
  if(aliases.length)group[0]={...first,relatedText:aliases.map(i=>i.title+' '+i.summary).join(' ')};
 }
 return [...groups.values()];
}

// 공개 조건을 변경하지 않고 목록의 탐색 분류만 보완한다.
function displayCategory(row:Pick<Benefit,'title'|'summary'|'source'|'url'>,label?:string){
 if(label&&categories.includes(label))return label;
 const subject=row.title+' '+row.summary;
 if(/입주자|임대주택|장기전세|주거 지원|건강검진|예방접종/.test(subject))return '생활지원';
 if(isExhibition(row))return '문화·체험';
 if(/강좌|강습|교육|수업|독서논술|강의|수강생/.test(subject)||row.source==='eshare'&&/체육 프로그램/.test(subject))return '교육·강좌';
 if(/공모전|공모사업|참가자 모집/.test(subject))return '공모·참여';
 if(/할인|캐시백|적립|상품권 증정/.test(subject))return '할인·적립';
 if(/체험|스케이트장|전망대|야간개장|축제|공연|마켓|도슨트|역사탐험/.test(subject))return '문화·체험';
 return '기타';
}

// 시설 주소는 세종문화회관 공식 오시는 길(menuNo=200352) 기준.
// 한 장소의 입장 무료 마켓만 연결한다. 예매·신청 조건이 있는 별도 행사는 제외한다.
function marketIdentity(i:Benefit){
 if(i.source!=='seoul'||!i.valid_from||!i.valid_until||i.deadline_at||i.benefitValue||
    !['mixed','free'].includes(i.fee_status)||!i.summary.includes('세종문화회관 뒤뜰 예술의 정원')||
    !i.summary.includes('겨울마켓')||/사전예약제|예약 필수|신청 필수|선착순/.test(i.conditions)||
    !/입장 무료|입장료 없이/.test(i.conditions)||
    !/상품.{0,6}(?:구매|유료)/.test(i.conditions))return null;
 const name=(i.title+' '+i.summary).match(/['‘“]([^'’”]{4,40})['’”]/)?.[1];
 return name?JSON.stringify(['market',name,i.valid_from,i.valid_until,i.labels,i.payment_terms,i.review.kind]):null;
}
function displayMarket(i:Benefit):Benefit {
 return {...i,districts:['종로구'],regions:['종로구'],fee_status:'mixed',entryNote:'입장 무료 · 상품 구매 별도'};
}

export function registrationNote(item:Benefit){
 if(/접수 종료|신청 마감됨|모집 마감됨|모집 종료|신청 종료/.test(item.title+' '+item.conditions))return '접수 종료 안내 확인';
 if(item.deadline_at)return '';
 if(/예약 없이|예약 불필요|예약하지 않아도/.test(item.conditions))return '';
 if(/사전예약|사전 예약|예약제|신청 필수|선착순|모집|수강 신청/.test(item.title+' '+item.conditions))
  return '접수 기간·잔여석 확인 필요';
 return '';
}

/** 짧은 원제나 요약을 우선한다. 잘린 제목의 전문은 상세에 유지한다. */
export function cardHeadline(i:Benefit){
 if(i.entryNote&&i.summary.includes('세종문화회관'))return '세종문화회관 겨울마켓';
 if(i.summary.length<=25)return i.summary;
 const title=i.title.replace(/^\[공유누리\]\s*/, '').split(' · 서울특별시')[0].trim()||i.summary;
 if(title.length<=25)return title;
 const tail=title.split(/…|!\s+/).at(-1)?.trim();
 if(tail&&tail.length>=7&&tail.length<=25&&!/\d/.test(title.slice(0,-tail.length)))return tail;
 const words=Array.from(title);
 const prefix=words.slice(0,24).join('').replace(/\s+\S{1,7}$/,'');
 return prefix+'…';
}
