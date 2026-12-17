import test from 'node:test';
import assert from 'node:assert/strict';
import {parseSubscriptions,groupByDay,timeline,badge,formatPrice,formatArea,filterSubs,isMine,typeSplit,specialSummary,priceOne,tradeText,mapQuery,kakaoMapUrl,naverMapUrl} from '../src/subscriptions.ts';
import {parseSubscriptionPick} from '../src/picks.ts';

const NOW=Date.parse('2026-11-17T09:00:00+09:00');
const APT='https://www.applyhome.co.kr/ai/aia/selectAPTLttotPblancDetail.do?houseManageNo=2026000497&pblancNo=2026000497';
const item=(over:Record<string,unknown>={})=>({id:'2026000497',name:'중화역 라온프라이빗 센트로',area:'서울',district:'중랑구',kind:'apt',units:113,
 area_min:45.02,area_max:126.81,price_min:65800,price_max:202100,move_in:'2029-02',regulation:['투기과열지구'],
 steps:[{label:'특별공급',start:'2026-11-16',end:'2026-11-16'},{label:'1순위',start:'2026-11-17',end:'2026-11-18'},{label:'2순위',start:'2026-11-19',end:'2026-11-19'}],
 announce:'2026-11-25',contract_start:'2026-12-07',contract_end:'2026-12-09',url:APT,detail:'checked',checked_at:'2026-11-17T00:12:00+09:00',
 supply:'아파트 분양',notice_date:'2026-11-06',types:[{label:'45',area:45.02,pyeong:18,general:4,special:3,price:65800,trade:null},{label:'84',area:84.99,pyeong:33,general:15,special:20,price:127700,trade:{amount:296000,month:'2026-07',kind:'매매'}}],
 trade_status:'checked',special_kinds:[{name:'신혼부부',count:20},{name:'다자녀가구',count:13},{name:'생애최초',count:9},{name:'신생아',count:9},{name:'노부모부양',count:3}],
 notice_pdf:'https://static.applyhome.co.kr/ai/aia/getAtchmnfl.do?houseManageNo=2026000497&pblancNo=2026000497&atchmnflSeqNo=2015048&atchmnflSn=2',...over});
const raw=(items:unknown[],over:Record<string,unknown>={})=>({subscriptions:{schema_version:1,source:'subscriptions',fetched_at:'2026-11-17T00:12:00+09:00',window_days:14,notice:'청약홈',items,...over}});
const step=(label:string,start:string,end=start)=>({label,start,end});

test('valid bundle parses; stale, foreign link or bad shape is rejected',()=>{
 const r=parseSubscriptions(raw([item()]),NOW)!;
 assert.equal(r.items[0].priceMax,202100);
 assert.equal(r.items[0].url,APT);
 assert.equal(parseSubscriptions(raw([item()],{fetched_at:'2026-11-15T00:00:00+09:00'}),NOW),null);
 assert.equal(parseSubscriptions(raw([item({url:'https://evil.example/x'})]),NOW),null);
 assert.equal(parseSubscriptions(raw([item({url:'javascript:alert(1)'})]),NOW),null);
 assert.equal(parseSubscriptions(raw([item({kind:'land'})]),NOW),null);
 assert.equal(parseSubscriptions(raw([item({extra:1})]),NOW),null);
 assert.equal(parseSubscriptions(raw([item({steps:[]})]),NOW),null);
 assert.equal(parseSubscriptions({},NOW),null);
});

test('complexes whose receipts all passed are hidden',()=>{
 const past=item({id:'2026000001',steps:[step('무순위 접수','2026-11-10')]});
 assert.deepEqual(parseSubscriptions(raw([item(),past]),NOW)!.items.map(i=>i.id),['2026000497']);
});

test('timeline marks done, today and upcoming, then announcement and contract',()=>{
 const r=parseSubscriptions(raw([item()]),NOW)!;
 assert.deepEqual(timeline(r.items[0],'2026-11-17').map(s=>[s.label,s.state,s.text]),[
  ['특별공급','done','11/16'],['1순위','now','11/17~18'],['2순위','next','11/19'],['당첨 발표','next','11/25'],['계약','next','12/7~9']]);
});

test('badge says what happens next in plain words',()=>{
 const r=(steps:unknown[])=>parseSubscriptions(raw([item({steps})]),NOW)!.items[0];
 assert.deepEqual(badge(r([step('1순위','2026-11-17','2026-11-18')]),'2026-11-17'),{text:'1순위 접수 중 · 11/18까지',tone:'urgent'});
 assert.deepEqual(badge(r([step('2순위','2026-11-17')]),'2026-11-17'),{text:'2순위 오늘 접수',tone:'urgent'});
 assert.deepEqual(badge(r([step('1순위','2026-11-16','2026-11-17')]),'2026-11-17'),{text:'1순위 오늘 마감',tone:'urgent'});
 assert.deepEqual(badge(r([step('특별공급','2026-11-18')]),'2026-11-17'),{text:'특별공급 내일 접수',tone:'soon'});
 assert.deepEqual(badge(r([step('무순위 접수','2026-11-20')]),'2026-11-17'),{text:'무순위 접수 D-3',tone:'plain'});
});

test('groups by the day of the next receipt: today, tomorrow, this week, next week, later',()=>{
 const make=(id:string,start:string)=>item({id,name:'단지'+id,steps:[step('1순위',start)]});
 const r=parseSubscriptions(raw([make('2026000005','2026-11-30'),make('2026000004','2026-11-24'),make('2026000003','2026-11-20'),
  make('2026000002','2026-11-18'),make('2026000001','2026-11-17')]),NOW)!;
 // 2026-11-17은 화요일: 이번 주는 11/23(일)까지.
 assert.deepEqual(groupByDay(r.items,'2026-11-17','').map(g=>[g.label,g.items.map(i=>i.id)]),[
  ['오늘 · 11/17(화)',['2026000001']],['내일 · 11/18(수)',['2026000002']],['이번 주',['2026000003']],['다음 주',['2026000004']],['그 후',['2026000005']]]);
});

test('my district goes first within a group and is flagged',()=>{
 const r=parseSubscriptions(raw([item({id:'2026000002',name:'가',district:'관악구'}),item({id:'2026000001',name:'나'})]),NOW)!;
 const [today]=groupByDay(r.items,'2026-11-17','중랑구');
 assert.deepEqual(today.items.map(i=>i.name),['나','가']);
 assert.equal(isMine(today.items[0],'중랑구'),true);
 assert.equal(isMine(r.items[0],''),false);
 // 경기도 '광주시'는 서울 구 이름과 겹치지 않는다. 서울 단지만 내 지역으로 본다.
 assert.equal(isMine({...today.items[0],area:'경기'},'중랑구'),false);
});

test('price, area and filters',()=>{
 assert.equal(formatPrice(65800,202100),'6억 5,800만원~20억 2,100만원');
 assert.equal(formatPrice(9500,100000),'9,500만원~10억원');
 assert.equal(formatPrice(54800,54800),'5억 4,800만원');
 assert.equal(formatPrice(null,null),null);
 assert.equal(formatArea(45.02,126.81),'전용 45~127㎡');
 assert.equal(formatArea(84.9,84.9),'전용 85㎡');
 const r=parseSubscriptions(raw([item(),item({id:'2026000002',name:'분당 무순위',area:'경기',district:'성남시 분당구',kind:'remain'}),
  item({id:'2026000003',name:'오피스텔',kind:'officetel'})]),NOW)!;
 assert.deepEqual(filterSubs(r.items,{area:'경기',kind:'',q:''}).map(i=>i.id),['2026000002']);
 assert.deepEqual(filterSubs(r.items,{area:'',kind:'etc',q:''}).map(i=>i.id),['2026000003']);
 assert.deepEqual(filterSubs(r.items,{area:'',kind:'',q:'분당'}).map(i=>i.id),['2026000002']);
});

test('per-type rows, special supply summary and notice PDF link',()=>{
 const r=parseSubscriptions(raw([item()]),NOW)!.items[0];
 assert.equal(r.noticePdf?.startsWith('https://static.applyhome.co.kr/ai/aia/getAtchmnfl.do?'),true);
 assert.equal(typeSplit(r.types[0]),'일반 4 · 특공 3');
 assert.equal(typeSplit({label:'84D',area:84.96,pyeong:34,general:0,special:1,price:185607,trade:null}),'특공 1');
 assert.equal(typeSplit({label:'74A',area:74,pyeong:null,general:null,special:null,price:null,trade:null}),'');
 assert.equal(specialSummary(r.specialKinds),'특공 54세대: 신혼부부 20 · 다자녀가구 13 · 생애최초 9 · 신생아 9 외 1종');
 assert.equal(priceOne(null),'미확인');
 assert.equal(priceOne(110548),'11억 548만원');
 assert.equal(parseSubscriptions(raw([item({notice_pdf:'https://evil.example/x.pdf'})]),NOW),null);
 assert.equal(parseSubscriptions(raw([item({types:[{label:'<b>',area:1,pyeong:null,general:null,special:null,price:null,trade:null}]})]),NOW),null);
});

test('trade cell text and bad trade rejected',()=>{
 const r=parseSubscriptions(raw([item()]),NOW)!.items[0];
 assert.equal(r.tradeStatus,'checked');
 assert.deepEqual(tradeText(r.types[1].trade),{price:'29억 6,000만원',note:'매매 26.07'});
 assert.equal(tradeText(null),null);
 const bad=(trade:unknown)=>raw([item({types:[{label:'45',area:45.02,pyeong:18,general:4,special:3,price:65800,trade}]})]);
 assert.equal(parseSubscriptions(bad({amount:1,month:'2026-07',kind:'시세'}),NOW),null);
 assert.equal(parseSubscriptions(bad({amount:1,month:'2026-07',kind:'매매',buyer:'개인'}),NOW),null);
 assert.equal(parseSubscriptions(raw([item({trade_status:'maybe'})]),NOW),null);
});

test('map search: district (last word) plus the name before any parenthesis, for Kakao and Naver',()=>{
 const r=parseSubscriptions(raw([item(),item({id:'2026940260',name:'더샵 분당센트로(7차)',area:'경기',district:'성남시 분당구'}),
  item({id:'2026000457',name:'부천대장 하우스토리 디센트(부천대장지구 A2BL) 공공분양주택',area:'경기',district:null}),
  item({id:'2026940263',name:'이천역 예미지 센트럴파크(4차)',area:'경기',district:'이천시 중리지구'})]),NOW)!;
 assert.deepEqual(r.items.map(mapQuery),['중랑구 중화역 라온프라이빗 센트로','분당구 더샵 분당센트로','경기 부천대장 하우스토리 디센트','이천시 이천역 예미지 센트럴파크']);
 assert.equal(kakaoMapUrl(r.items[1]),'https://map.kakao.com/link/search/'+encodeURIComponent('분당구 더샵 분당센트로'));
 assert.equal(naverMapUrl(r.items[1]),'https://map.naver.com/p/search/'+encodeURIComponent('분당구 더샵 분당센트로'));
});

test('subscription pick: known complexes only; a dropped line also drops the summary; rule has no text',()=>{
 const bundle=parseSubscriptions(raw([item(),item({id:'2026940256',name:'디에이치 신반포에스테라',district:'서초구'})]),NOW)!;
 const pick=(over:Record<string,unknown>={})=>({subscription_pick:{schema_version:1,generated_at:'2026-11-17T08:00:00+09:00',day:'2026-11-17',source:'ai',
  summary:'서울 중랑구와 서초구에서 접수가 열려요.',picks:[{id:'2026000497',line:'중랑구 1순위·2순위'},{id:'2026940256',line:'서초구 임의공급'}],...over}});
 const ok=parseSubscriptionPick(pick(),bundle)!;
 assert.equal(ok.source,'ai');
 assert.equal(ok.summary,'서울 중랑구와 서초구에서 접수가 열려요.');
 assert.deepEqual(ok.picks.map(p=>[p.item.id,p.line]),[['2026000497','중랑구 1순위·2순위'],['2026940256','서초구 임의공급']]);
 const dropped=parseSubscriptionPick(pick({picks:[{id:'2026000497',line:'중랑구'},{id:'2026999999',line:'없는 단지'}]}),bundle)!;
 assert.deepEqual([dropped.summary,dropped.picks.length],[null,1]);
 const rule=parseSubscriptionPick(pick({source:'rule',summary:null,picks:[{id:'2026000497',line:null}]}),bundle)!;
 assert.deepEqual([rule.source,rule.summary,rule.picks[0].line],['rule',null,null]);
 assert.equal(parseSubscriptionPick(pick({picks:[{id:'2026999999',line:'x'}]}),bundle),null);
 assert.equal(parseSubscriptionPick(pick({summary:'<b>x</b>'}),bundle),null);
 assert.equal(parseSubscriptionPick({},bundle),null);
});

import {calendar,upcoming,snapshot,changed,readWatches,writeWatches,spotlight} from '../src/subscriptionTools.ts';
test('관심 청약은 재확인·거래 변화와 실제 일정·공급 변경을 구별한다',()=>{
 const i=parseSubscriptions(raw([item()]),NOW)!.items[0],saved=snapshot(i);
 assert.equal(changed({...i,checkedAt:null,types:i.types.map(t=>({...t,trade:null}))},saved),'');
 assert.equal(changed({...i,announce:'2026-12-01'},saved),'일정');
 assert.equal(changed({...i,units:2},saved),'공급 정보');
 assert.equal(changed({...i,units:null,detail:'failed'},saved),'');
 assert.equal(writeWatches(null,{}),false);
 const store={getItem:()=>JSON.stringify({[i.id]:saved,invalid:saved,123456:{dates:1}}),setItem(){throw Error();}} as unknown as Storage;
 assert.deepEqual(readWatches(store),{[i.id]:saved});
 assert.equal(writeWatches(store,{[i.id]:saved}),false);
});
test('캘린더는 지난 접수와 잘못된 날짜를 제외하고 종일 종료 다음 날과 한글 줄 길이를 지킨다',()=>{
 const i=parseSubscriptions(raw([item()]),NOW)!.items[0];
 const events=upcoming({...i,steps:[...i.steps,step('오류','2027-02-30')]},'2026-11-17');
 assert.deepEqual(events.map(s=>s.label),['1순위','2순위','당첨 발표','계약']);
 const text=calendar({...i,name:'서울'.repeat(35)+'\nBEGIN:VEVENT,;'},events[0],'https://ktslab.xyz/benefit-monitor/#subscriptions/'+i.id,NOW);
 assert.match(text,/DTEND;VALUE=DATE:20261119/);
 assert.equal(text.split('\r\n').filter(s=>s==='BEGIN:VEVENT').length,1);
 assert.ok(text.split('\r\n').every(s=>Buffer.byteLength(s)<=75));
 assert.match(text.replaceAll('\r\n ',''),/\\nBEGIN:VEVENT\\,\\;/);
});
test('주목할 청약은 7일 안의 내 지역을 우선하고 기간 밖 공고를 제외한다',()=>{
 const i=parseSubscriptions(raw([item()]),NOW)!.items[0];
 const local={...i,id:'2026000000',district:'관악구',steps:[step('특별공급','2026-11-23')]};
 assert.equal(spotlight([i,local],'2026-11-17','관악구').item.id,local.id);
 assert.equal(spotlight([i,local],'2026-11-17','').item.id,i.id);
 assert.equal(spotlight([local],'2026-11-16',''),undefined);
});

import {nearbyReason,priceEvidence} from '../src/subscriptionTools.ts';
test('거래 부재·조회 실패·권리 거래와 참고 매매를 서로 구분한다',()=>{
 const i=parseSubscriptions(raw([item()]),NOW)!.items[0];
 assert.match(priceEvidence(i),/매매 한 건/);
 assert.match(priceEvidence({...i,tradeStatus:'unavailable'}),/조회 미확인/);
 assert.match(priceEvidence({...i,types:[]}),/함께 확인된 주택형이 없/);
 assert.match(priceEvidence({...i,types:[],priceMin:null,priceMax:null}),/분양가 미확인/);
 assert.match(priceEvidence({...i,types:[{...i.types[0],trade:{amount:25000,kind:'입주권',month:'2026-10'}}]}),/분양권·입주권/);
});

import {dateChanges} from '../src/subscriptionTools.ts';
test('관심 단지는 이전·새 날짜를 보여주며 공고 원문과 이름은 저장하지 않는다',()=>{
 const i=parseSubscriptions(raw([item()]),NOW)!.items[0],s=snapshot(i);
 assert.deepEqual(dateChanges({...i,announce:'2026-11-27'},s),['당첨 발표 2026-11-25 → 2026-11-27']);
 assert.deepEqual(dateChanges({...i,steps:[...i.steps].reverse()},s),[]);
 assert.ok(!JSON.stringify(s).includes(i.name)&&!JSON.stringify(s).includes('http'));
});

test('이전 청약 자료와 PDF 및 같은 동 비교 자료가 섞여도 검증한다',()=>{
 const nearby={median:71200,count:3,complexes:2,names:['가','나'],start:'2026-06-01',end:'2026-11-17'};
 const enriched=(changes={})=>item({dong:'중화동',pdf_prices:true,types:[{...item().types[0],nearby:{...nearby,...changes}}]});
 const rows=parseSubscriptions(raw([enriched(),item({id:'2026000498'})]),NOW)!.items;
 assert.equal(rows.length,2);
 assert.equal(rows[0].pdfPrices,true);
 assert.deepEqual(rows[0].types[0].nearby,nearby);
 for(const bad of [{count:2},{names:['가','가']},{median:-1},{start:'2026-05-01'},{end:'2026-11-18'},{extra:1}]){
  assert.equal(parseSubscriptions(raw([enriched(bad)]),NOW),null);
 }
});

test('주변 매매 비교를 보류할 때 확인 가능한 사유만 표시한다',()=>{
 const i={...parseSubscriptions(raw([item()]),NOW)!.items[0],dong:'중화동'};
 assert.match(nearbyReason({...i,kind:'rental'}),/아파트 분양·잔여/);
 assert.match(nearbyReason({...i,detail:'failed'}),/상세 미확인/);
 assert.match(nearbyReason({...i,types:[]}),/전용면적/);
 assert.match(nearbyReason(i,{...i.types[0],price:null}),/공급금액 미확인/);
 assert.match(nearbyReason({...i,dong:undefined}),/법정동 미확인/);
 assert.match(nearbyReason({...i,tradeStatus:'unavailable'}),/조회 미확인/);
 assert.match(nearbyReason(i),/최근 6개월.*미확인.*2개 단지·3건/);
});
