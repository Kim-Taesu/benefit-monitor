import type {Subscription,SubStep,SubType} from './subscriptions.ts';
import {fingerprint} from './visit.ts';

export const WATCH_KEY='benefit-monitor:subscriptions:v1';
type Schedule=Record<string,string>;
export type Watches=Record<string,{dates:Schedule;terms:string}>;
function schedule(i:Subscription):Schedule{
 const dates:Schedule={};
 for(const step of i.steps){
  dates[fingerprint(step.label)+'-start']=step.start;
  dates[fingerprint(step.label)+'-end']=step.end;
 }
 if(i.announce)dates.announce=i.announce;
 if(i.contractStart)dates.contractStart=i.contractStart;
 if(i.contractEnd)dates.contractEnd=i.contractEnd;
 return dates;
}
export function dateChanges(i:Subscription,saved?:Watches[string]){
 if(!saved||i.detail!=='checked')return [];
 const next=schedule(i);
 const labels:Schedule={announce:'당첨 발표',contractStart:'계약 시작',contractEnd:'계약 종료'};
 for(const step of i.steps){
  labels[fingerprint(step.label)+'-start']=step.label+' 시작';
  labels[fingerprint(step.label)+'-end']=step.label+' 종료';
 }
 return [...new Set([...Object.keys(saved.dates),...Object.keys(next)])]
  .filter(key=>saved.dates[key]!==next[key])
  .map(key=>[labels[key]||'이전 접수 단계',saved.dates[key]||'미확인','→',next[key]||'현재 미확인'].join(' '));
}
export function snapshot(i:Subscription){
 return {
  dates:schedule(i),
  terms:fingerprint(JSON.stringify([i.supply,i.units,i.priceMin,i.priceMax,i.regulation,i.moveIn,
   i.types.map(({label,area,price,general,special})=>[label,area,price,general,special]),i.specialKinds,i.noticePdf]))
 };
}
export function changed(i:Subscription,saved?:Watches[string]){
 if(!saved||i.detail!=='checked')return '';
 const current=snapshot(i);
 return [dateChanges(i,saved).length?'일정':'',current.terms!==saved.terms?'공급 정보':''].filter(Boolean).join('·');
}
export function readWatches(store:Storage|null):Watches{
 try{
  const raw=store?.getItem(WATCH_KEY);
  if(!raw||raw.length>300000)return {};
  const entries=Object.entries(JSON.parse(raw) as Watches);
  return Object.fromEntries(entries.filter(([id,v])=>/^\d{6,12}$/.test(id)&&v&&
   typeof v.terms==='string'&&/^[a-f0-9]{16}$/.test(v.terms)&&v.dates&&typeof v.dates==='object'&&
   !Array.isArray(v.dates)&&Object.keys(v.dates).length<=27&&Object.entries(v.dates).every(([key,value])=>
    /^(announce|contractStart|contractEnd|[a-f0-9]{16}-(start|end))$/.test(key)&&typeof value==='string'&&validDate(value))).slice(0,200)
   .map(([id,{dates,terms}])=>[id,{dates,terms}]));
 }catch{return {};}
}
export function writeWatches(store:Storage|null,data:Watches){
 if(!store||Object.keys(data).length>200)return false;
 try{
  if(Object.keys(data).length)store.setItem(WATCH_KEY,JSON.stringify(data));
  else store.removeItem(WATCH_KEY);
  return true;
 }catch{return false;}
}

function validDate(s:string){
 return /^\d{4}-\d\d-\d\d$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().startsWith(s);
}
export function upcoming(item:Subscription,today:string){
 const events=[...item.steps];
 if(item.announce)events.push({label:'당첨 발표',start:item.announce,end:item.announce});
 if(item.contractStart)events.push({label:'계약',start:item.contractStart,end:item.contractEnd||item.contractStart});
 return events.filter(s=>validDate(s.start)&&validDate(s.end)&&s.end>=s.start&&s.end>=today);
}

// RFC 5545 종일 일정의 종료일은 마지막 날의 다음 날이다.
function escapeText(s:string){
 return s.replace(/\\/g,'\\\\').replace(/\r\n?|\n/g,'\\n').replace(/[;,]/g,'\\$&');
}
function fold(line:string){
 const encoder=new TextEncoder();
 let out='',size=0;
 for(const ch of line){
  const bytes=encoder.encode(ch).length;
  if(size+bytes>75){out+='\r\n ';size=1;}
  out+=ch;size+=bytes;
 }
 return out;
}
export function calendar(item:Subscription,step:SubStep,link:string,now:number){
 const end=new Date(Date.parse(step.end)+86400000).toISOString().slice(0,10);
 return ['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Benefit Monitor//Subscriptions//KO','BEGIN:VEVENT',
  'UID:'+item.id+'-'+fingerprint(step.label+step.start)+'@ktslab.xyz',
  'DTSTAMP:'+new Date(now).toISOString().replace(/[-:]/g,'').slice(0,15)+'Z',
  'DTSTART;VALUE=DATE:'+step.start.replaceAll('-',''),'DTEND;VALUE=DATE:'+end.replaceAll('-',''),
  'SUMMARY:'+escapeText(item.name+' · '+step.label),'URL:'+link,
  'DESCRIPTION:'+escapeText('공고 변경은 자동 반영되지 않습니다. 접수 시간과 조건은 원문에서 확인하세요. '+item.url),
  'END:VEVENT','END:VCALENDAR',''].map(fold).join('\r\n');
}

/** 가격과 당첨 가능성은 선정 기준에 포함하지 않는다. */
export function spotlight(items:Subscription[],today:string,region:string){
 const until=new Date(Date.parse(today)+6*86400000).toISOString().slice(0,10);
 return items.flatMap(item=>{
  const step=item.steps.find(s=>s.start<=until&&s.end>=today);
  if(!step)return [];
  const local=!!region&&item.area==='서울'&&item.district===region;
  const reason=[local?'내 지역':'',item.supply,item.units===1?'1세대 공급':'',
   step.end===today?'오늘 접수 종료':step.start===today?'오늘 접수 시작':''].filter(Boolean).join(' · ');
  return [{item,step,reason,local}];
 }).sort((a,b)=>Number(b.local)-Number(a.local)||a.step.end.localeCompare(b.step.end)||
  Number(b.item.units===1)-Number(a.item.units===1)||a.item.id.localeCompare(b.item.id))[0];
}

/** 비교 근거의 한계를 금액 표 가까이에 둔다. 권리 거래를 매매로 간주하지 않는다. */
export function priceEvidence(i:Subscription){
 if(i.detail!=='checked'||(!i.priceMin&&!i.types.some(t=>t.price)))return '분양가 미확인 · 공급금액과 추가 비용은 모집공고에서 확인하세요.';
 if(i.tradeStatus!=='checked')return '실거래 조회 미확인 · 거래가 없다는 뜻은 아니에요.';
 if(i.types.some(t=>t.nearby))return '같은 법정동 다른 단지의 매매와 비교했어요. 층·입지·옵션·세금 차이를 반영하지 않아 예상 수익으로 볼 수 없어요.';
 if(i.types.some(t=>t.price&&t.trade?.kind==='매매'))return '같은 단지의 면적별 최신 매매 한 건과 주택형별 최고 공급금액입니다. 층·호와 옵션이 달라 시세 판단은 보류해요.';
 if(i.types.some(t=>t.trade&&t.trade.kind!=='매매'))return '분양권·입주권은 아파트 매매와 거래 조건이 달라 가격 비교를 보류해요.';
 return '분양가와 매매가가 함께 확인된 주택형이 없어 가격 비교를 보류해요.';
}

// 공개본에는 주변 매매의 월별 수집 결과와 탈락한 표본 수가 없다.
export function nearbyReason(i:Subscription,t?:SubType){
 if(t?.nearby)return '';
 if(i.kind!=='apt'&&i.kind!=='remain')return '아파트 분양·잔여 공급만 비교해요.';
 if(i.detail!=='checked')return '공고 상세 미확인';
 if(!i.types.length)return '주택형별 전용면적·공급금액 자료 없음';
 if(t ? !t.price : !i.types.some(row=>row.price))return '주택형 공급금액 미확인';
 if(!i.dong)return '비교할 법정동 미확인';
 if(i.tradeStatus!=='checked')return '실거래 조회 미확인';
 return '최근 6개월 비교 자료 미확인 · 같은 법정동과 전용면적(㎡ 정수) 기준으로 최소 2개 단지·3건 필요';
}
