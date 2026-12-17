import {test,expect} from '@playwright/test';
import {snapshot,NOW} from '../fixtures';

const item=(n:number,over:Record<string,unknown>={})=>({id:`n-${n}`,title:`[테스트] 공지 ${n}`,url:`https://www.gangseo.seoul.kr/health/ht060701/${n}`,date:'2026-11-03',dept:'보건관리과',hint:false,...over});
const board=(over:Record<string,unknown>={})=>({district:'강서구',name:'강서구보건소',list_url:'https://www.gangseo.seoul.kr/health/ht060701',home_url:'https://www.gangseo.seoul.kr/health',status:'checked',reason:null,checked_at:'2026-11-04T00:07:00+09:00',items:[],...over});

for(const width of [390,1440])test(`health notice tab shows hint notices first and blocked centres ${width}`,async({page})=>{
 await page.setViewportSize({width,height:900});
 await page.clock.install({time:new Date(NOW)});
 const raw=snapshot(undefined,{health_notices:{schema_version:1,source:'health_notices',fetched_at:'2026-11-04T00:07:00+09:00',notice:'[테스트] 보건소 공지',programs:[{district:'강서구',center:'강서구보건소',name:'대사증후군 관리',url:'https://www.gangseo.seoul.kr/health/ht020103',status:'checked',checked_at:'2026-11-04T00:07:00+09:00'}],boards:[
  board({items:[item(1,{date:'2026-11-04'}),item(2,{title:'[테스트] 독감 무료 접종 안내',hint:true})]}),
  board({district:'은평구',name:'은평구보건소',list_url:'https://www.ep.go.kr/health/index.do',home_url:'https://www.ep.go.kr/health/index.do',status:'unavailable',reason:'robots가 사이트 전체 수집을 막음',checked_at:null}),
 ]}});
 (raw as Record<string,unknown>).health_notes=[{url:'https://www.gangseo.seoul.kr/health/ht020103',district:'강서구',sentence:'[테스트] 강서구 20~69세라면 대사증후군 검진을 무료로 받을 수 있어요. 전화로 예약하고 받아보세요.',generated_at:'2026-11-04T01:00:00+09:00'}];
 const origin=new URL(String(test.info().project.use.baseURL)).origin,requests:string[]=[];
 await page.route('**/*',route=>{
  const u=new URL(route.request().url());requests.push(u.origin);
  if(u.origin!==origin)return route.abort();
  if(u.pathname.endsWith('/briefing.json'))return route.fulfill({json:raw});
  return route.continue();
 });
 await page.goto('./');
 await page.getByRole('tab',{name:'보건소'}).click();
 await expect(page).toHaveURL(/#health$/);
 const section=page.locator('#health');
 await section.getByRole('button',{name:'최근 공지'}).click();
 await expect(section.locator('.health-notices-title')).toContainText('2건');
 await expect(section.locator('.health-row').first()).toContainText('독감 무료 접종 안내');
 await section.getByRole('button',{name:/검진·접종·프로그램만/}).click();
 await expect(section.locator('.health-row')).toHaveCount(1);
 await expect(section.locator('.health-programs').getByRole('link',{name:/대사증후군 관리/})).toBeHidden();
 await section.locator('#health-district').selectOption('강서구');
 await section.getByRole('button',{name:'상시 프로그램'}).click();
 await expect(section.locator('.health-row')).toHaveCount(0);
 await expect(section.locator('.health-programs').getByRole('link',{name:/대사증후군 관리/})).toHaveAttribute('href','https://www.gangseo.seoul.kr/health/ht020103');
 const aiToggle=section.locator('.health-programs details summary',{hasText:'AI 안내 보기'});
 await expect(section.locator('.health-programs .health-note')).toBeHidden();
 expect((await aiToggle.boundingBox())!.height).toBeGreaterThanOrEqual(44);
 await aiToggle.click();
 await expect(section.locator('.health-programs .health-note')).toBeVisible();
 await expect(section.locator('.health-programs .health-note')).toContainText('AI 작성');
 await expect(section.locator('.health-programs .health-note')).toContainText('무료로 받을 수 있어요');
 await section.locator('#health-district').selectOption('은평구');
 await expect(section.getByRole('link',{name:/은평구보건소 바로가기/}).first()).toHaveAttribute('href','https://www.ep.go.kr/health/index.do');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 expect(requests.every(x=>x===origin)).toBe(true);
});

const prog=(district:string,name:string,path:string)=>({district,center:`${district}보건소`,name,url:`https://www.example.go.kr/${path}`,status:'checked',checked_at:'2026-11-04T00:07:00+09:00'});
for(const width of [390,1440])test(`health weekly card filters by kind and district ${width}`,async({page})=>{
 await page.setViewportSize({width,height:900});
 await page.clock.install({time:new Date(NOW)});
 const raw=snapshot(undefined,{health_notices:{schema_version:1,source:'health_notices',fetched_at:'2026-11-04T00:07:00+09:00',notice:'[테스트] 보건소 공지',programs:[
  prog('강서구','대사증후군 관리','gs1'),prog('강서구','임신 준비 검사','gs2'),prog('광진구','대사증후군 검진','gj1'),prog('송파구','결핵검사','sp1'),prog('마포구','결핵검사','mp1')],boards:[
  board({items:[]}),
  board({district:'광진구',name:'광진구보건소',items:[item(7,{date:'2026-11-04',hint:true})]}),
  board({district:'송파구',name:'송파구보건소',items:[]}),
  board({district:'마포구',name:'마포구보건소',items:[]}),
  board({district:'은평구',name:'은평구보건소',items:[]}),
 ]}});
 (raw as Record<string,unknown>).health_notes=[{url:'https://www.example.go.kr/gs1',district:'강서구',sentence:'[테스트] 강서구 20~69세라면 대사증후군 검진을 무료로 받을 수 있어요. 전화로 예약하고 받아보세요.',generated_at:'2026-11-04T01:00:00+09:00'}];
 const origin=new URL(String(test.info().project.use.baseURL)).origin;
 await page.route('**/*',route=>{
  const u=new URL(route.request().url());
  if(u.origin!==origin)return route.abort();
  if(u.pathname.endsWith('/briefing.json'))return route.fulfill({json:raw});
  return route.continue();
 });
 await page.goto('./');
 await page.getByRole('tab',{name:'보건소'}).click();
 const card=page.locator('article[aria-labelledby="health-weekly-title"]');
 await expect(card).toContainText('이번 주 보건소 추천');
 await expect(card).toContainText('AI 작성');
 await expect(card).toContainText('[테스트] 강서구 20~69세라면 대사증후군 검진을 무료로 받을 수 있어요.');
 await expect(card).not.toContainText('전화로 예약하고');
 await expect(card).toContainText('새 공지 1건');
 await expect(card.locator('.health-weekly-district')).toHaveCount(3);
 await expect(card.locator('.grocery-badge.ai')).toHaveText(['🤖 AI 작성']);
 for(const d of await card.locator('.health-weekly-district').all())expect(await d.locator('.pick-line').count()).toBeLessThanOrEqual(1);
 await expect(card.getByText(/^외:/)).toHaveCount(1);
 await expect(card.getByRole('link',{name:/임신 준비 검사/})).toHaveAttribute('target','_blank');
 await card.getByRole('button',{name:'더 보기 (1곳 남음)'}).click();
 await expect(card.locator('.health-weekly-district')).toHaveCount(4);
 const chip=card.getByRole('button',{name:'대사증후군 검진·관리 2개 구'});
 await chip.click();
 await expect(chip).toHaveAttribute('aria-pressed','true');
 await expect(card.locator('.health-weekly-district')).toHaveCount(2);
 await expect(card).not.toContainText('송파구');
 await chip.click();
 await expect(chip).toHaveAttribute('aria-pressed','false');
 await expect(card.locator('.health-weekly-district')).toHaveCount(3);
 await page.locator('#health-district').selectOption('광진구');
 await expect(card.locator('.health-weekly-district')).toHaveCount(1);
 await expect(card).toContainText('광진구');
 await expect(card).not.toContainText('강서구');
 await page.locator('#health-district').selectOption('은평구');
 await expect(card).toHaveCount(0);
 await page.locator('#health-district').selectOption('');
 await expect(card).toHaveCount(1);
 await card.scrollIntoViewIfNeeded();
 if(width===390){
  await page.screenshot({path:`${process.env.BENEFIT_SCREENSHOT_DIR||'../.ax/plans/shots'}/health-weekly-390.png`});
 }
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
});

test('health weekly card hides AI badge when no summaries exist',async({page})=>{
 await page.clock.install({time:new Date(NOW)});
 const raw=snapshot(undefined,{health_notices:{schema_version:1,source:'health_notices',fetched_at:'2026-11-04T00:07:00+09:00',notice:'[테스트] 보건소 공지',programs:[prog('강서구','대사증후군 관리','gs1')],boards:[board({items:[]})]}});
 const origin=new URL(String(test.info().project.use.baseURL)).origin;
 await page.route('**/*',route=>{
  const u=new URL(route.request().url());
  if(u.origin!==origin)return route.abort();
  if(u.pathname.endsWith('/briefing.json'))return route.fulfill({json:raw});
  return route.continue();
 });
 await page.goto('./');
 await page.getByRole('tab',{name:'보건소'}).click();
 const card=page.locator('article[aria-labelledby="health-weekly-title"]');
 await expect(card).toContainText('이번 주 보건소 추천');
 await expect(card).toContainText('공식 페이지 링크입니다. 대상·기간·비용은 원문에서 확인하세요.');
 await expect(card).not.toContainText('AI 작성');
 await expect(card.locator('.card-meta .grocery-badge')).toHaveText('자동 선정');
 await expect(card).not.toContainText('AI가 공식 페이지를 요약했습니다');
});

// Stage 2 checks (2026-11-20): administrative notices are folded behind a toggle, never removed.
test('administrative notices are folded and can be shown again',async({page})=>{
 await page.setViewportSize({width:390,height:900});
 await page.clock.install({time:new Date(NOW)});
 const hiring=item(3,{title:'[테스트] 보건소 기간제 근로자 채용 공고'});
 const raw=snapshot(undefined,{health_notices:{schema_version:1,source:'health_notices',fetched_at:'2026-11-04T00:07:00+09:00',notice:'[테스트] 보건소 공지',programs:[],boards:[
  board({items:[item(1),hiring]}),
 ]}}) as Record<string,unknown>;
 raw.tab_checks={schema_version:1,notices:[{url:hiring.url,title:hiring.title,reason:'recruitment'}],festivals:[]};
 const origin=new URL(String(test.info().project.use.baseURL)).origin;
 await page.route('**/*',route=>{
  const u=new URL(route.request().url());
  if(u.origin!==origin)return route.abort();
  if(u.pathname.endsWith('/briefing.json'))return route.fulfill({json:raw});
  return route.continue();
 });
 await page.goto('./#health');
 const section=page.locator('#health');
 await expect(page.getByRole('tab',{name:/보건소/})).toHaveText('보건소');
 await expect(section.locator('.health-notices-title')).toContainText('1건');
 await expect(section.locator('.health-row')).toHaveCount(1);
 const note=section.locator('.health-admin-note');
 await expect(note).toContainText('행정 공지 1건');
 await note.getByRole('button',{name:'행정 공지도 보기'}).click();
 await expect(section.locator('.health-row')).toHaveCount(2);
 await expect(section.locator('.health-badge.admin')).toHaveText('행정 공지 · 채용');
 await note.getByRole('button',{name:'다시 접기'}).click();
 await expect(section.locator('.health-row')).toHaveCount(1);
});

test('상시 사업은 목적과 검색어로 좁히고 확인 지연·실패를 이용 가능으로 표시하지 않는다',async({page})=>{
 await page.setViewportSize({width:360,height:800});
 await page.clock.install({time:new Date(NOW)});
 const programs=[
  prog('강서구','대사증후군 관리','gs1'),
  {...prog('강서구','B형간염검사','gs2'),checked_at:'2026-10-03T00:00:00+09:00'},
  {...prog('강서구','C형간염검사','gs3'),status:'failed'},
  {...prog('강서구','운동 상담','gs4'),status:'pending',checked_at:null},
 ];
 const raw=snapshot(undefined,{health_notices:{schema_version:1,source:'health_notices',fetched_at:'2026-11-04T00:07:00+09:00',
  notice:'사람 검증 전',programs,boards:[board({items:[item(1)]})]}});
 await page.route('**/briefing.json',route=>route.fulfill({json:raw}));
 await page.goto('./#health');
 await page.getByRole('button',{name:'상시 프로그램'}).click();
 const list=page.locator('.health-programs'),purpose=page.getByLabel('목적',{exact:true});
 await expect(list).toContainText('상시 사업 안내 4건');
 await expect(list).toContainText('대상 · 비용 · 예약 방법');
 await expect(list).toContainText('페이지 확인 대기');
 await expect(list).toContainText('강서구보건소 · 페이지 확인 2026-11-04');
 await purpose.selectOption('hepatitis');
 await expect(list.locator('li')).toHaveCount(2);
 await expect(list).toContainText('페이지 확인 지연');
 await expect(list).toContainText('페이지 확인 실패');
 await page.locator('#program-query').fill('b형');
 await expect(list.locator('li')).toHaveCount(1);
 await expect(list.locator('a')).toHaveAttribute('href',programs[1].url);
 await page.getByRole('button',{name:'최근 공지'}).click();
 await expect(page.locator('#health-q')).toHaveValue('');
 await page.getByRole('button',{name:'상시 프로그램'}).click();
 await expect(purpose).toHaveValue('hepatitis');
 await expect(page.locator('#program-query')).toHaveValue('b형');
 await page.locator('#program-query').fill('금연');
 await expect(list).toContainText('안내 페이지가 없어요');
 await page.getByRole('button',{name:'목적과 검색어 초기화'}).click();
 await expect(list.locator('li')).toHaveCount(4);
 await page.getByRole('button',{name:'최근 공지'}).click();
 await expect(list).toHaveCount(0);
 await expect(page.locator('.health-notices-title')).toContainText('최근 공지 1건');
 await expect(page.locator('#health')).toContainText('공지 수는 신청 가능한 사업 수와 다릅니다');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});
