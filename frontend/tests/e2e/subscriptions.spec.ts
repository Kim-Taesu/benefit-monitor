import {test,expect} from '@playwright/test';
import {snapshot,NOW} from '../fixtures';

const APT='https://www.applyhome.co.kr/ai/aia/selectAPTLttotPblancDetail.do?houseManageNo=2026000497&pblancNo=2026000497';
const CAL='https://www.applyhome.co.kr/ai/aib/selectSubscrptCalenderView.do';
const sub=(over:Record<string,unknown>={})=>({id:'2026000497',name:'[테스트] 중화역 센트로',area:'서울',district:'중랑구',kind:'apt',units:113,
 area_min:45.02,area_max:126.81,price_min:65800,price_max:202100,move_in:'2029-02',regulation:['투기과열지구'],
 steps:[{label:'특별공급',start:'2026-11-03',end:'2026-11-03'},{label:'1순위',start:'2026-11-04',end:'2026-11-05'},{label:'2순위',start:'2026-11-06',end:'2026-11-06'}],
 announce:'2026-11-12',contract_start:'2026-11-24',contract_end:'2026-11-26',url:APT,detail:'checked',checked_at:'2026-11-04T00:12:00+09:00',
 supply:'아파트 분양',notice_date:'2026-10-27',types:[],special_kinds:[],notice_pdf:null,trade_status:'unavailable',...over});
const bundle=(items:unknown[])=>({schema_version:1,source:'subscriptions',fetched_at:'2026-11-04T00:12:00+09:00',window_days:14,notice:'[테스트] 청약홈',items});
const ITEMS=[sub(),
 sub({id:'2026910275',name:'[테스트] 분당 무순위',area:'경기',district:'성남시 분당구',kind:'remain',units:null,area_min:null,area_max:null,price_min:null,price_max:null,
  move_in:null,regulation:[],steps:[{label:'무순위 접수',start:'2026-11-05',end:'2026-11-05'}],announce:null,contract_start:null,contract_end:null,url:CAL,detail:'failed',checked_at:null}),
 sub({id:'2026950090',name:'[테스트] 오피스텔',kind:'officetel',district:'관악구',steps:[{label:'청약 접수',start:'2026-11-10',end:'2026-11-11'}],url:CAL})];

async function open(page:import('@playwright/test').Page,raw:unknown){
 await page.clock.install({time:new Date(NOW)});
 const origin=new URL(String(test.info().project.use.baseURL)).origin,requests:string[]=[];
 await page.route('**/*',route=>{
  const u=new URL(route.request().url());requests.push(u.origin);
  if(u.origin!==origin)return route.abort();
  if(u.pathname.endsWith('/briefing.json'))return route.fulfill({json:raw});
  return route.continue();
 });
 await page.goto('./');
 return requests;
}

for(const width of [360,1280])test(`청약 tab shows Seoul·Gyeonggi schedule cards grouped by day ${width}`,async({page})=>{
 await page.setViewportSize({width,height:900});
 const requests=await open(page,snapshot(undefined,{subscriptions:bundle(ITEMS)}));
 const tab=page.getByRole('tab',{name:/청약/});
 await expect(tab).toContainText('3');
 await expect(page.getByRole('button',{name:/청약 일정/})).toHaveCount(0);  // 혜택 탭 칩은 없앴다
 await tab.click();
 await expect(page).toHaveURL(/#subscriptions$/);
 await expect(tab).toHaveAttribute('aria-selected','true');
 const section=page.locator('section.subs');
 await expect(section.locator('h2')).toContainText('3곳');
 await expect(section.locator('.subs-day')).toHaveText([/오늘 · 11\/4\(수\)/,/내일 · 11\/5\(목\)/,/다음 주/]);
 const first=section.locator('.subs-card').first();
 await expect(first).toContainText('1순위 접수 중 · 11/5까지');
 await expect(first).toContainText('서울 중랑구');
 await expect(first).toContainText('113세대 · 전용 45~127㎡ · 6억 5,800만원~20억 2,100만원*');
 await expect(first.locator('.subs-steps li.now')).toHaveText(/1순위 11\/4~5/);
 await expect(first.locator('.subs-steps li.done')).toHaveText(/특별공급 11\/3/);
 await expect(first.locator('.subs-steps li')).toHaveCount(5);
 await expect(first.getByRole('link',{name:/청약홈 공고 보기/})).toHaveAttribute('href',APT);
 const remain=section.locator('.subs-card').nth(1);
 await expect(remain).toContainText('무순위 내일 접수');
 await expect(remain).toContainText('세대수·면적·금액은 공고에서 확인하세요');
 await expect(remain.getByRole('link',{name:/청약홈 달력에서 보기/})).toHaveAttribute('href',CAL);
 // 지역·종류 칩
 await section.getByRole('button',{name:/^경기/}).click();
 await expect(section.locator('.subs-card')).toHaveCount(1);
 await section.getByRole('button',{name:/^경기/}).click();
 await section.getByRole('button',{name:/오피스텔·임대/}).click();
 await expect(section.locator('.subs-card')).toHaveCount(1);
 await expect(section.locator('.subs-card')).toContainText('[테스트] 오피스텔');
 await section.getByRole('button',{name:/오피스텔·임대/}).click();
 // 용어 풀이는 접혀 있다가 열린다
 await expect(section.locator('.subs-glossary dl')).toBeHidden();
 await section.getByText('특별공급·1순위·무순위가 뭐예요?').click();
 await expect(section.locator('.subs-glossary dl')).toBeVisible();
 if(width===360)await section.locator('.subs-card').first().scrollIntoViewIfNeeded();
 await page.screenshot({path:`${process.env.BENEFIT_SCREENSHOT_DIR||'../.ax/plans/shots'}/subscriptions-${width}.png`,fullPage:width===1280});
 // 혜택 탭으로 돌아가면 혜택 목록
 await page.getByRole('tab',{name:/혜택/}).click();
 await expect(section).toBeHidden();
 await expect(page.locator('.card-grid')).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 expect(requests.every(x=>x===origin(page))).toBe(true);
});
const origin=(page:import('@playwright/test').Page)=>new URL(page.url()).origin;

for(const width of [360,1280])test(`청약 검색이 추천보다 먼저 나타나고 요약은 접힌 상태로 시작 ${width}`,async({page})=>{
 await page.setViewportSize({width,height:900});
 const pick={schema_version:1,generated_at:'2026-11-04T08:00:00+09:00',day:'2026-11-04',source:'ai',summary:'[테스트] 서울 중랑구와 경기 분당에서 접수가 열려요.',
  picks:[{id:'2026000497',line:'중랑구 1순위·2순위'},{id:'2026910275',line:'분당구 무순위'}]};
 const requests=await open(page,snapshot(undefined,{subscriptions:bundle(ITEMS),subscription_pick:pick}));
 await page.getByRole('tab',{name:/청약/}).click();
 const card=page.locator('.subs-pick');
 await expect(card).toBeHidden();
 expect((await page.locator('#subs-q').boundingBox())!.y).toBeGreaterThan((await page.locator('#site-tabs').boundingBox())!.y);
 await page.locator('.weekly-summary>summary').click();
 await expect(card.locator('.grocery-badge')).toHaveText('🤖 AI 작성');
 await expect(card.locator('.pick-summary')).toHaveText('[테스트] 서울 중랑구와 경기 분당에서 접수가 열려요.');
 await expect(card.locator('.pick-list>li')).toHaveCount(2);
 await expect(card.locator('.pick-list>li').first()).toContainText('[테스트] 중화역 센트로');
 await expect(card.locator('.pick-list>li').first()).toContainText('서울 중랑구 · 1순위 접수 중 · 11/5까지');
 const [c,h]=await Promise.all([card.boundingBox(),page.locator('#subs-q').boundingBox()]);
 expect(c!.y).toBeGreaterThan(h!.y);
 const first=page.locator('.subs-card').first();
 const kakao=first.getByRole('link',{name:/카카오맵/});
 await expect(kakao).toHaveAttribute('href','https://map.kakao.com/link/search/'+encodeURIComponent('중랑구 [테스트] 중화역 센트로'));
 await expect(kakao).toHaveAttribute('target','_blank');
 await expect(first.getByRole('link',{name:/네이버지도/})).toHaveAttribute('href','https://map.naver.com/p/search/'+encodeURIComponent('중랑구 [테스트] 중화역 센트로'));
 const remain=page.locator('.subs-card').nth(1);
 await expect(remain.getByRole('link',{name:/카카오맵/})).toHaveAttribute('href',/^https:\/\/map\.kakao\.com\/link\/search\/%EB%B6%84%EB%8B%B9%EA%B5%AC%20/);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
 if(width===360)await page.screenshot({path:`${process.env.BENEFIT_SCREENSHOT_DIR||'../.ax/plans/shots'}/subscriptions-pick-${width}.png`});
 expect(requests.every(x=>x===origin(page))).toBe(true);  // links only: no map request from the page
});

test('청약 rule pick keeps the card without any model text',async({page})=>{
 const pick={schema_version:1,generated_at:'2026-11-04T08:00:00+09:00',day:'2026-11-04',source:'rule',summary:null,picks:[{id:'2026000497',line:null}]};
 await open(page,snapshot(undefined,{subscriptions:bundle(ITEMS),subscription_pick:pick}));
 await page.getByRole('tab',{name:/청약/}).click();
 const card=page.locator('.subs-pick');
 await expect(card).toBeHidden();
 expect((await page.locator('#subs-q').boundingBox())!.y).toBeGreaterThan((await page.locator('#site-tabs').boundingBox())!.y);
 await page.locator('.weekly-summary>summary').click();
 await expect(card.locator('.grocery-badge')).toHaveText('자동 선정');
 await expect(card.locator('.pick-summary')).toHaveCount(0);await expect(card.locator('.pick-line')).toHaveCount(0);
});

test('내 지역 complex goes first and is flagged; search narrows complexes',async({page})=>{
 const requests=await open(page,snapshot(undefined,{subscriptions:bundle([sub({id:'2026000001',name:'[테스트] 가 관악',district:'관악구'}),sub()])}));
 await page.locator('#region').selectOption('중랑구');  // 혜택 탭의 내 지역이 청약 탭에도 이어진다
 await page.getByRole('tab',{name:/청약/}).click();
 await expect(page.locator('#subs-region')).toHaveValue('중랑구');
 const cards=page.locator('.subs-card');
 await expect(cards.first()).toContainText('중화역');
 await expect(cards.first()).toContainText('📍 내 지역');
 await expect(cards.nth(1)).not.toContainText('📍 내 지역');
 await page.locator('#subs-q').fill('관악');
 await expect(cards).toHaveCount(1);
 expect(requests.length).toBeGreaterThan(0);
});

test('stale bundle shows a calendar link instead of cards',async({page})=>{
 await open(page,snapshot(undefined,{subscriptions:{...bundle(ITEMS),fetched_at:'2026-11-02T00:12:00+09:00'}}));
 await page.getByRole('tab',{name:/청약/}).click();
 await expect(page.locator('#panel-subscriptions')).toContainText('청약 일정을 가져오지 못했어요');
 await expect(page.locator('#panel-subscriptions').getByRole('link',{name:/청약홈 달력 보기/})).toHaveAttribute('href',CAL);
 await expect(page.locator('section.subs')).toHaveCount(0);
});

test('empty window shows the calendar link',async({page})=>{
 await open(page,snapshot(undefined,{subscriptions:bundle([])}));
 await page.getByRole('tab',{name:/청약/}).click();
 await expect(page.locator('section.subs .empty-state')).toContainText('앞으로 14일 안에 서울·경기 접수 일정이 없어요');
 await expect(page.locator('section.subs .empty-state').getByRole('link',{name:/청약홈 달력 보기/})).toHaveAttribute('href',CAL);
});

test('cards are removed when the bundle goes stale while the page is open',async({page})=>{
 await open(page,snapshot(undefined,{subscriptions:bundle(ITEMS)}));
 await page.getByRole('tab',{name:/청약/}).click();
 await expect(page.locator('section.subs')).toHaveCount(1);
 // 수집 00:12 + 30시간 = 다음 날 06:12. NOW(12:00)에서 19시간 뒤면 지난다.
 await page.clock.fastForward('19:00:00');
 await expect(page.locator('section.subs')).toHaveCount(0);
 await expect(page.locator('#panel-subscriptions')).toContainText('청약 일정을 가져오지 못했어요');
});

const PDF='https://static.applyhome.co.kr/ai/aia/getAtchmnfl.do?houseManageNo=2026930045&pblancNo=2026930045&atchmnflSeqNo=2023023&atchmnflSn=9';
for(const width of [360,1280])test(`card shows per-type table, supply type and notice PDF ${width}`,async({page})=>{
 await page.setViewportSize({width,height:900});
 const jamsil=sub({id:'2026930045',name:'[테스트] 잠실 재공급',district:'송파구',kind:'remain',supply:'계약취소 재공급',units:3,trade_status:'checked',
  steps:[{label:'특별공급',start:'2026-11-05',end:'2026-11-05'},{label:'일반공급',start:'2026-11-06',end:'2026-11-06'}],notice_date:'2026-11-04',notice_pdf:PDF,url:CAL,
  types:[{label:'43',area:43.73,pyeong:20,general:1,special:0,price:110548,trade:{amount:238000,month:'2026-06',kind:'입주권'}},{label:'59A',area:59.47,pyeong:26,general:1,special:0,price:157939,trade:{amount:327000,month:'2026-04',kind:'입주권'}},
   {label:'84D',area:84.96,pyeong:34,general:0,special:1,price:185607,trade:{amount:430000,month:'2026-07',kind:'입주권'}},{label:'99',area:99.1,pyeong:40,general:1,special:0,price:null,trade:null}],
  special_kinds:[{name:'신혼부부',count:1}]});
 await open(page,snapshot(undefined,{subscriptions:bundle([jamsil])}));
 await page.getByRole('tab',{name:/청약/}).click();
 const card=page.locator('.subs-card').first();
 await expect(card).toContainText('계약취소 재공급');
 await expect(card).toContainText('총 3세대 · 공고 11/4');
 const rows=card.locator('.subs-types tbody tr');
 await expect(rows).toHaveCount(3);
 await expect(rows.nth(0)).toContainText(/43.*43\.73㎡.*20평.*일반 1.*11억 548만원/);
 await expect(rows.nth(0).locator('td.trade')).toHaveText(/23억 8,000만원\s*입주권 1건 2026-06/);
 await expect(rows.nth(2).locator('td.trade')).toHaveText(/43억원/);
 await expect(rows.nth(2)).toContainText(/84D.*84\.96㎡.*34평.*특공 1.*18억 5,607만원/);
 await card.getByRole('button',{name:'주택형 1개 더 보기'}).click();
 await expect(rows).toHaveCount(4);
 await expect(rows.nth(3)).toContainText('미확인');
 await expect(card).toContainText('특공 1세대: 신혼부부 1');
 await expect(card.locator('.subs-steps')).toContainText('일반공급 11/6');
 await expect(card.getByRole('link',{name:/모집공고문 PDF/})).toHaveAttribute('href',PDF);
 await card.scrollIntoViewIfNeeded();
 await page.screenshot({path:`${process.env.BENEFIT_SCREENSHOT_DIR||'../.ax/plans/shots'}/subscriptions-card-${width}.png`});
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
});

test('관심 단지, 공유 주소, 종일 일정과 변경 확인',async({page})=>{
 const raw=snapshot(undefined,{subscriptions:bundle(ITEMS)});
 await open(page,raw);
 await page.goto('./#subscriptions/2026000497');
 const card=page.locator('#sub-2026000497');
 await expect(card).toBeFocused();
 await card.getByRole('button',{name:/관심 등록/}).click();
 await page.reload();
 await expect(card.getByRole('button',{name:/관심 해제/})).toBeVisible();
 await card.getByText('일정 저장',{exact:true}).click();
 await card.getByLabel('저장할 일정').selectOption({index:1});
 const pending=page.waitForEvent('download');
 await card.getByRole('button',{name:'.ics 다운로드'}).click();
 expect((await pending).suggestedFilename()).toEqual('2026000497-2026-11-04.ics');
 await page.route('**/briefing.json',route=>route.fulfill({json:snapshot(undefined,{subscriptions:bundle([sub({announce:'2026-11-13'})])})}));
 await page.reload();
 await expect(card).toContainText('일정 변경 감지');
 await card.getByRole('button',{name:'변경 확인'}).click();
 await expect(card).not.toContainText('일정 변경 감지');
 await page.getByRole('button',{name:'저장한 것 모두 지우기'}).click();
 await expect(card.getByRole('button',{name:/관심 등록/})).toBeVisible();
});

test('공고 PDF와 주변 매매의 근거와 비용 한계를 함께 표시한다',async({page})=>{
 await page.setViewportSize({width:360,height:900});
 const enriched=sub({dong:'중화동',trade_status:'checked',pdf_prices:true,
  notice_pdf:'https://static.applyhome.co.kr/ai/aia/getAtchmnfl.do?houseManageNo=2026000497&pblancNo=2026000497&atchmnflSeqNo=12&atchmnflSn=1',
  types:[{label:'84A',area:84.5,general:1,special:0,price:82000,pyeong:33,trade:null,
   nearby:{median:85000,count:4,complexes:2,names:['첫단지','둘째단지'],start:'2026-06-01',end:'2026-11-04'}}]});
 await open(page,snapshot(undefined,{subscriptions:bundle([enriched,ITEMS[1]])}));
 await page.getByRole('tab',{name:/청약/}).click();
 await expect(page.getByText(/모집공고 PDF의 주택형별/)).toBeVisible();
 await expect(page.locator('.price-pair')).toContainText('8억 2,000만원');
 await expect(page.locator('.price-pair')).toContainText('전용 84.5㎡');
 await expect(page.locator('.spotlight')).toContainText('2026-06-01 ~ 2026-11-04 · 2개 단지');
 await expect(page.locator('.spotlight')).toContainText('매매 중앙값 · 4건');
 await expect(page.locator('.nearby-sales')).toContainText('중앙값보다 3,000만원 낮음');
 await expect(page.locator('.nearby-sales')).toContainText('2개 단지 4건');
 await expect(page.locator('.nearby-sales')).toContainText('첫단지 · 둘째단지');
 await expect(page.locator(".subs-card").getByText(/예상 수익으로 볼 수 없어요/)).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});

for(const width of [360,390,1440])test(`검색 위치 유지와 주간 일정 탐색 ${width}`,async({page})=>{
 await page.setViewportSize({width,height:850});
 await open(page,snapshot(undefined,{subscriptions:bundle(ITEMS)}));
 await page.getByRole('tab',{name:/청약/}).click();
 const search=page.locator('#subs-q'),lead=page.locator('.spotlight'),week=page.locator('.week-board');
 const top=(await search.boundingBox())!.y;
 expect(top).toBeLessThan(300);
 await search.fill('분당');
 await expect(lead).toBeHidden();
 expect((await search.boundingBox())!.y).toBe(top);
 await search.clear();
 await expect(lead).toBeVisible();
 expect((await search.boundingBox())!.y).toBe(top);
 const a=(await lead.boundingBox())!,b=(await week.boundingBox())!;
 if(width>=880){expect(a.y).toBe(b.y);expect(b.x).toBeGreaterThan(a.x+a.width);}
 else expect(b.y).toBeGreaterThan(a.y+a.height);
 await expect(week.locator('.week-days button')).toHaveCount(7);
 await week.getByRole('button',{name:/11\/5 .*접수 2곳/}).click();
 await expect(week.locator('.week-list button')).toHaveCount(2);
 await week.locator('.week-list').getByRole('button',{name:/분당/}).click();
 const card=page.locator('#sub-2026910275');
 await expect(card).toBeFocused();
 for(const link of await card.locator('.map-links a').all())expect((await link.boundingBox())!.height).toBeGreaterThanOrEqual(44);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
});

test('추천에서 바로 저장하고 통합 저장함에서 변경된 청약과 혜택 확인',async({page})=>{
 await page.setViewportSize({width:360,height:820});
 await open(page,snapshot(undefined,{subscriptions:bundle(ITEMS)}));
 await page.locator('.favorite-toggle').first().click();
 await page.getByRole('tab',{name:/청약/}).click();
 const lead=page.locator('.spotlight');
 await lead.getByRole('button',{name:/관심 등록/}).click();
 await expect(page.locator('.saved-button')).toContainText('저장함 2');
 await lead.getByText('일정 저장',{exact:true}).click();
 await lead.getByLabel('저장할 일정').selectOption({index:1});
 const file=page.waitForEvent('download');
 await lead.getByRole('button',{name:'.ics 다운로드'}).click();
 expect((await file).suggestedFilename()).toBe('2026000497-2026-11-04.ics');
 await page.route('**/briefing.json',route=>route.fulfill({json:snapshot(undefined,{subscriptions:bundle([sub({announce:'2026-11-13'})])})}));
 await page.reload();
 await page.locator('.saved-button').click();
 await expect(page.locator('#results')).toBeFocused();
 await expect(page.locator('.saved-subs')).toContainText('일정 변경');
 await expect(page.locator('#results .bcard')).toHaveCount(1);
 await expect(page.locator('#results .bcard')).toBeInViewport();
 const scope=page.getByRole('group',{name:'저장함 분류'});
 await scope.getByRole('button',{name:'혜택 1'}).click();
 await expect(page.locator('.saved-subs')).toHaveCount(0);
 await scope.getByRole('button',{name:'청약 1'}).click();
 await expect(page.locator('#results .bcard')).toHaveCount(0);
 await page.locator('.saved-subs a').click();
 await expect(page.locator('#sub-2026000497')).toBeFocused();
 await page.locator('#sub-2026000497').getByRole('button',{name:/관심 해제/}).click();
 await expect(page.locator('.saved-button')).toContainText('저장함 1');
});

test('모바일 첫 화면에 혜택과 기한을 먼저 표시하고 청약 상세 링크를 유지한다',async({page})=>{
 await page.setViewportSize({width:360,height:800});
 await open(page,snapshot(undefined,{subscriptions:bundle(ITEMS)}));
 const card=page.locator('#results .bcard').first();
 const link=page.locator('.home-sub');
 await expect(link).toBeVisible();
 const box=await card.boundingBox();
 expect((await page.locator('#search').boundingBox())!.y).toBeLessThan(231);
 expect(box!.y).toBeLessThan(467);
 expect((await link.boundingBox())!.y).toBeGreaterThanOrEqual(box!.y+box!.height);
 await expect(card.locator('.timing')).toBeInViewport({ratio:1});
 await expect(card.locator('.card-open')).toBeInViewport({ratio:1});
 await link.click();
 await expect(page).toHaveURL(/#subscriptions\/\d+$/);
 await expect(page.getByRole('tab',{name:/청약/})).toHaveAttribute('aria-selected','true');
});

test('관심 청약 변경 요약은 변경된 공고만 열고 확인한 뒤 사라진다',async({page})=>{
 await page.setViewportSize({width:360,height:800});
 const second=sub({id:'2026000001',name:'[테스트] 변경 없는 단지'});
 await open(page,snapshot(undefined,{subscriptions:bundle([sub(),second])}));
 await page.getByRole('tab',{name:/청약/}).click();
 for(const id of ['2026000497','2026000001']){
   await page.locator('#sub-'+id).getByRole('button',{name:/관심 등록/}).click();
 }
 await page.route('**/briefing.json',route=>route.fulfill({json:snapshot(undefined,{
   subscriptions:bundle([sub({announce:'2026-11-13'}),second])})}));
 await page.goto('./');
 await page.reload();
 const brief=page.getByRole('region',{name:'내 소식'});
 await brief.getByRole('button',{name:/관심 청약 변경 1건/}).click();
 await expect(page.locator('#results h2')).toContainText('1건');
 await expect(page.locator('.saved-subs a')).toHaveCount(1);
 await expect(page.locator('.saved-subs')).toContainText('일정 변경');
 await expect(page.locator('#results article')).toHaveCount(0);
 await page.locator('.saved-subs a').click();
 await page.locator('#sub-2026000497').getByRole('button',{name:'변경 확인'}).click();
 await page.getByRole('tab',{name:/혜택/}).click();
 await expect(brief).toHaveCount(0);
});

test('오늘 접수는 기간 중인 단지만 세고 검색과 공급 유형 선택을 유지한다',async({page})=>{
 await page.setViewportSize({width:360,height:820});
 const ongoing=sub({id:'2026910276',kind:'remain',supply:'임의공급',url:CAL,
  steps:[{label:'임의공급 접수',start:'2026-11-03',end:'2026-11-06'}]});
 await open(page,snapshot(undefined,{subscriptions:bundle([ITEMS[0],{...ITEMS[1],supply:'무순위'},ITEMS[2],ongoing])}));
 await page.getByRole('tab',{name:/청약/}).click();
 const today=page.locator('.today-filter'),cards=page.locator('.subs-card');
 await expect(today).toContainText('2곳');
 await today.click();
 await expect(cards).toHaveCount(2);
 await expect(page.locator('.subs')).toContainText('실제 접수 시간과 신청 자격');
 await page.getByRole('button',{name:/무순위·잔여/}).click();
 await expect(cards.locator('.supply-badge')).toHaveText('임의공급');
 await page.getByRole('group',{name:'잔여 공급 유형'}).getByText('무순위').click();
 await expect(today).toContainText('0곳');
 await expect(cards).toHaveCount(0);
 await page.getByRole('button',{name:'다른 날짜도 보기'}).click();
 await expect(cards).toHaveCount(1);
 await expect(cards).toContainText('공고 상세 미확인');
 await page.locator('#subs-q').fill('분당');
 await expect(today).toContainText('0곳');
 await expect(today).toHaveAttribute('aria-pressed','false');
});
