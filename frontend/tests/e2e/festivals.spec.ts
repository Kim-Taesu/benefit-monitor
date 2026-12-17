import {test,expect} from '@playwright/test';
import {mkdirSync} from 'node:fs';
import {snapshot,NOW} from '../fixtures';
import {FESTIVAL_DETAIL} from '../../src/festivals';

function festival(n:number,over:Record<string,unknown>={}){
 const id=`00000000-0000-4000-8000-00000000000${n}`;
 return {id,name:`[테스트] 축제 ${n}`,start:'2026-11-03',end:'2026-11-05',region:'경상북도 구미시',place:'역 앞 광장',organizer:'[테스트] 시청',
  fee_status:'free',fee_text:'무료',discount:'',summary:'[테스트] 축제 소개',programs:'[테스트] 공연',homepage:'',
  culture_tourism:false,url:FESTIVAL_DETAIL+id,modified:null,...over};
}

for(const width of [390,1440])test(`festival section filters and stays separate ${width}`,async({page})=>{
 await page.setViewportSize({width,height:900});
 await page.clock.install({time:new Date(NOW)});
 const raw=snapshot(undefined,{festivals:{schema_version:1,source:'kfes',fetched_at:'2026-11-04T06:00:00+09:00',notice:'[테스트] 관광공사 게시 정보',items:[
  festival(1,{culture_tourism:true}),
  festival(2,{start:'2026-11-20',end:'2026-11-21',region:'부산광역시 수영구',fee_status:'paid',fee_text:'유료 (20% 할인)',discount:'[테스트] 지역화폐 10% 할인'}),
  festival(3,{start:'2026-10-01',end:'2026-11-01'}),
 ]}});
 const origin=new URL(String(test.info().project.use.baseURL)).origin,requests:string[]=[];
 await page.route('**/*',route=>{
  const u=new URL(route.request().url());requests.push(u.origin);
  if(u.origin!==origin)return route.abort();
  if(u.pathname.endsWith('/briefing.json'))return route.fulfill({json:raw});
  return route.continue();
 });
 await page.goto('./');
 const section=page.locator('#festivals');
 await page.getByRole('tab',{name:'축제'}).click();
 await expect(section.locator('h2')).toContainText('2건');
 await expect(section.locator('article').first()).toContainText('문화관광축제');
 await expect(section.locator('article').nth(1)).toContainText('할인: [테스트] 지역화폐 10% 할인');
 await expect(page.locator('#results article')).toHaveCount(1);
 await section.getByRole('button',{name:'개최예정'}).click();
 await expect(section.locator('article')).toHaveCount(1);
 await expect(section.locator('article')).toContainText('16일 후 시작');
 await section.getByRole('button',{name:'개최예정'}).click();
 await section.locator('#festival-region').selectOption('경상북도');
 await expect(section.locator('article')).toHaveCount(1);
 await expect(section.getByRole('link',{name:/대한민국 구석구석 안내/})).toHaveAttribute('href',FESTIVAL_DETAIL+'00000000-0000-4000-8000-000000000001');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 mkdirSync('../.tools/goal-screenshots',{recursive:true});
 await section.screenshot({path:`../.tools/goal-screenshots/festivals-${width}.png`});
 expect(requests.every(x=>x===origin)).toBe(true);
});

test('missing festival bundle hides the section',async({page})=>{
 await page.clock.install({time:new Date(NOW)});
 await page.route('**/briefing.json',route=>route.fulfill({json:snapshot()}));
 await page.goto('./');
 await expect(page.locator('#results article')).toHaveCount(1);
 await expect(page.locator('#festivals')).toHaveCount(0);
});

// Stage 2 checks (2026-11-20): a quoted fee note on the card, cancelled festivals leave the list.
test('festival checks show a quoted note and remove cancelled festivals',async({page})=>{
 await page.setViewportSize({width:390,height:900});
 await page.clock.install({time:new Date(NOW)});
 const paid=festival(1,{programs:'[테스트] 체험부스(체험비 5,000원)'}),gone=festival(2,{summary:'[테스트] 올해 축제는 취소되었습니다.'});
 const raw=snapshot(undefined,{festivals:{schema_version:1,source:'kfes',fetched_at:'2026-11-04T06:00:00+09:00',notice:'[테스트] 관광공사 게시 정보',items:[paid,gone]}}) as Record<string,unknown>;
 raw.tab_checks={schema_version:1,notices:[],festivals:[{id:paid.id,note:'partly_paid',quote:'체험부스(체험비 5,000원)'},{id:gone.id,note:'cancelled',quote:'올해 축제는 취소되었습니다.'}]};
 const origin=new URL(String(test.info().project.use.baseURL)).origin;
 await page.route('**/*',route=>{
  const u=new URL(route.request().url());
  if(u.origin!==origin)return route.abort();
  if(u.pathname.endsWith('/briefing.json'))return route.fulfill({json:raw});
  return route.continue();
 });
 await page.goto('./#festivals');
 const section=page.locator('#festivals');
 await expect(section.locator('h2')).toContainText('1건');
 await expect(page.getByRole('tab',{name:/축제/})).toContainText('1');
 await expect(section.locator('.bcard-facts')).toContainText('일부 유료');
 await expect(section.locator('.festival-check')).toContainText('소개 글에 유료 프로그램이 있어요: “체험부스(체험비 5,000원)”');
 await expect(section.locator('.festival-cancelled')).toContainText('[테스트] 축제 2');
});

test('주말과 수도권을 함께 고르고 내 지역 우선순위와 전국 복귀를 확인한다',async({page})=>{
 await page.setViewportSize({width:360,height:800});
 await page.clock.install({time:new Date(NOW)});
 const sat={start:'2026-11-07',end:'2026-11-07'};
 const items=[
  festival(1,{...sat,region:'부산광역시 중구'}),
  festival(2,{...sat,region:'경기도 수원시'}),
  festival(3,{start:'2026-11-08',end:'2026-11-10',region:'서울특별시 중구',fee_status:'mixed',fee_text:'입장 무료, 체험 유료'}),
  festival(4,{end:'2026-11-04',region:'서울특별시 중구',fee_status:'unknown',fee_text:''}),
  festival(5,{end:'2026-11-03'}),
  festival(6,{end:''}),
 ];
 const raw=snapshot(undefined,{festivals:{schema_version:1,source:'kfes',fetched_at:'2026-11-04T06:00:00+09:00',notice:'관광공사',items}});
 await page.route('**/briefing.json',route=>route.fulfill({json:raw}));
 await page.goto('./');
 await page.locator('#region').selectOption('중구');
 await page.getByRole('tab',{name:/축제/}).click();
 const section=page.locator('#festivals'),cards=section.locator('article');
 await expect(cards.locator('h3')).toHaveText([/축제 3/,/축제 2/,/축제 1/,/축제 4/]);
 await expect(cards.first()).toContainText('일부 유료');
 await expect(cards.first()).toContainText('내 지역 · 중구');
 await expect(cards.last()).toContainText('오늘 종료');
 await expect(cards.last()).toContainText('요금 미확인');
 await expect(section.locator('.festival-excluded')).toContainText('종료 1건 · 일정 미확인 1건');
 await section.getByRole('button',{name:'이번 주말 3건'}).click();
 await expect(cards).toHaveCount(3);
 await section.getByRole('button',{name:'수도권',exact:true}).click();
 await expect(cards).toHaveCount(2);
 await expect(section.getByRole('button',{name:'이번 주말 2건'})).toHaveAttribute('aria-pressed','true');
 await section.locator('#festival-q').fill('부산');
 await expect(cards).toHaveCount(0);
 await section.getByRole('button',{name:'전국 전체로 돌아가기'}).click();
 await expect(cards).toHaveCount(4);
 await expect(section.locator('#festival-q')).toHaveValue('');
 await expect(section.locator('#festival-region')).toHaveValue('');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
 await page.clock.fastForward(13*3600000);
 await expect(cards).toHaveCount(3);
 await expect(section.locator('.festival-excluded')).toContainText('종료 2건');
});

test('오래된 축제 자료는 일정 미확인으로 표시한다',async({page})=>{
 await page.clock.install({time:new Date(NOW)});
 const festivals={schema_version:1,source:'kfes',fetched_at:'2026-11-01T06:00:00+09:00',notice:'관광공사',items:[festival(1)]};
 await page.route('**/briefing.json',route=>route.fulfill({json:snapshot(undefined,{festivals})}));
 await page.goto('./#festivals');
 await expect(page.locator('#panel-festivals')).toContainText('축제 일정 미확인');
 await expect(page.locator('.festival-card')).toHaveCount(0);
});
