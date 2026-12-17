import {test,expect} from '@playwright/test';
import {item,snapshot,NOW} from '../fixtures';

import {visitKey} from '../../src/visit';

const older=()=>item({verified_at:'2026-11-03T06:00:00+09:00'});
const added=()=>item({url:'https://mediahub.seoul.go.kr/archives/9',summary:'[테스트] 새로 공개된 안내',districts:[],labels:{category:'생활지원',region:'서울'},verified_at:'2026-11-01T06:00:00+09:00'});
test('first visit explains the service; a later visit marks only newly published items',async({page})=>{
 await page.clock.install({time:new Date(NOW)});
 const state={rows:[older()],generated:'2026-11-04T07:00:00+09:00',report:'2026-11-04T06:55:00+09:00',through:'2026-11-05T00:00:00+09:00'};
 const requests:{method:string;body:string|null;origin:string}[]=[];
 await page.route('**/*',route=>{
  const request=route.request(),u=new URL(request.url());requests.push({method:request.method(),body:request.postData(),origin:u.origin});
  if(u.origin!==new URL(String(test.info().project.use.baseURL)).origin)return route.abort();
  return u.pathname.endsWith('/briefing.json')?route.fulfill({json:snapshot(state.rows,{generated_at:state.generated,source_report_at:state.report,valid_through:state.through})}):route.continue();
 });
 await page.goto('./');
 const intro=page.locator('.intro');
 await expect(intro).toContainText('매일 확인하는 서울 생활 혜택');
 await expect(page.locator('.since')).toHaveCount(0);await expect(page.locator('.badge.new')).toHaveCount(0);
 await page.reload();await expect(intro).toBeVisible();
 await intro.getByRole('button',{name:'닫기'}).click();await expect(intro).toHaveCount(0);
 await page.reload();await expect(page.locator('#results article')).toHaveCount(1);await expect(intro).toHaveCount(0);
 const stored=await page.evaluate(()=>localStorage.getItem('benefit-monitor:visit:v1'));
 expect(stored).not.toContain('http');expect(stored).not.toContain('seoul');

 // 같은 날 저녁: 예전에 확인된 항목이 새로 공개되고, 기존 항목은 다시 확인만 됐다.
 await page.clock.fastForward(7*3600000);
 state.rows=[{...older(),verified_at:'2026-11-04T18:00:00+09:00'},added()];
 state.generated='2026-11-04T18:30:00+09:00';state.report='2026-11-04T18:25:00+09:00';
 await page.reload();
 await expect(page.locator('#results article')).toHaveCount(2);await expect(intro).toHaveCount(0);
 await expect(page.locator('.since')).toContainText('11월 4일 방문 이후');
 await expect(page.locator('.badge.new')).toHaveCount(1);
 await expect(page.locator('#results article',{hasText:'새로 공개된 안내'}).locator('.badge.new')).toHaveText('새로 올라옴');
 await page.locator('.since').getByRole('button',{name:/새 혜택/}).click();
 await expect(page.locator('#results article')).toHaveCount(1);
 await expect(page.getByRole('button',{name:/새로 올라옴/})).toHaveAttribute('aria-pressed','true');
 await page.reload();await expect(page.locator('.badge.new')).toHaveCount(1);

 await page.getByRole('button',{name:'저장한 것 모두 지우기'}).click();
 expect(await page.evaluate(()=>localStorage.getItem('benefit-monitor:visit:v1'))).toBeNull();
 await expect(page.locator('.badge.new')).toHaveCount(0);
 expect(requests.every(r=>r.method==='GET'&&r.body===null&&r.origin===new URL(String(test.info().project.use.baseURL)).origin)).toBe(true);
});
test('invalid data never starts a visit record',async({page})=>{
 await page.clock.install({time:new Date(NOW)});
 await page.route('**/briefing.json',route=>route.fulfill({json:snapshot([older()],{status:'collection_failed'})}));
 await page.goto('./');await expect(page.getByText('이번 수집을 완료하지 못했습니다',{exact:true})).toBeVisible();
 await expect(page.locator('.intro')).toHaveCount(0);
 expect(await page.evaluate(()=>localStorage.getItem('benefit-monitor:visit:v1'))).toBeNull();
});

test('분류가 비어 있는 저장 혜택과 같은 분야의 새 카드만 모은다', async ({page}) => {
  await page.clock.install({time:new Date(NOW)});
  const rows = [item({labels:{}, title:'야간개장', summary:'정원 야간 관람'})];
  await page.route('**/briefing.json', route => route.fulfill({json:snapshot(rows)}));
  await page.goto('./');
  await expect(page.locator('.bcard .category')).toHaveText('🎨 문화·체험');
  await page.locator('.favorite-toggle').click();
  await page.clock.fastForward(7*3600000);
  rows.push(item({labels:{}, url:'https://mediahub.seoul.go.kr/archives/2', summary:'전시 관람'}),
            item({labels:{}, url:'https://mediahub.seoul.go.kr/archives/3', summary:'주거비 지원'}));
  await page.reload();
  await page.getByRole('button',{name:/저장한 분야의 새 혜택 1/}).click();
  await expect(page.locator('#results article')).toHaveCount(1);
  await expect(page.locator('#results article')).toContainText('전시 관람');
});

test('다른 원문이 대표가 되어도 저장·기존 공유 주소를 유지하고 새 혜택으로 세지 않는다',async({page})=>{
  await page.clock.install({time:new Date(NOW)});
  const old = item({url:'https://mediahub.seoul.go.kr/archives/9',title:'‘별빛 정원’ 행사 안내',summary:'별빛 정원 야간 관람'});
  const rows = [old];
  await page.route('**/briefing.json',route=>route.fulfill({json:snapshot(rows)}));
  await page.addInitScript(()=>Object.defineProperty(navigator,'share',{value:async({url}:{url:string})=>{document.body.dataset.shared=url;}}));
  await page.goto('./');
  await page.locator('.favorite-toggle').click();
  await page.locator('.card-open').click();
  await page.getByRole('button',{name:/^공유/}).click();
  const link=await page.locator('body').getAttribute('data-shared');
  await page.clock.fastForward(7*3600000);
  const newer=item({title:"'별빛 정원' 안내",summary:old.summary});
  rows.push(newer);
  await page.reload();
  await expect(page.locator('#results article')).toHaveCount(1);
  await expect(page.locator('.favorite-toggle')).toHaveAttribute('aria-pressed','true');
  await expect(page.locator('.badge.new')).toHaveCount(0);
  await page.goto(link!);
  const dialog=page.locator('dialog[open]');
  await expect(dialog.locator('.official-link')).toHaveAttribute('href',newer.url);
  await dialog.getByText('동일 조건의 공식 원문 2건').click();
  await expect(dialog.locator('details a')).toHaveCount(2);
  await expect(dialog.locator('details a').last()).toHaveAttribute('href',old.url);
  rows.shift();
  await page.reload();
  await expect(page.getByText(/공유받은 혜택의 유효성/)).toBeVisible();
  await expect(page.locator('dialog[open]')).toHaveCount(0);
});

test('지역과 비용이 충돌하면 원문을 따로 보존하고 특정 구의 혜택으로 단정하지 않는다',async({page})=>{
  await page.clock.install({time:new Date(NOW)});
  const first=item({title:'‘별빛 정원’ 개장',summary:'야간 개장',labels:{},districts:['중구']});
  const second=item({title:'정원 소식',summary:"'별빛 정원' 안내",labels:{},districts:['종로구'],fee_status:'free',url:first.url+'2'});
  await page.route('**/briefing.json',route=>route.fulfill({json:snapshot([first,second])}));
  await page.goto('./');
  await expect(page.locator('#results article')).toHaveCount(2);
  await expect(page.locator('.bcard-facts').first()).toContainText('지역 확인 필요 · 비용 확인 필요');
  await page.locator('#region').selectOption('중구');
  await expect(page.locator('#results article')).toHaveCount(0);
  await expect(page.locator('.region-hint')).toContainText('서울 전체');
  await page.locator('#region').selectOption('');
  for (const [current,other] of [[first,second],[second,first]]) {
    await page.getByRole('button',{name:current.summary, exact:true}).click();
    const comparison=page.locator('dialog[open] .payment-terms');
    await expect(comparison).toContainText('중구');
    await expect(comparison).toContainText('종로구');
    await expect(comparison.locator('a')).toHaveAttribute('href',other.url);
    await expect(page.locator('dialog[open] .official-link')).toHaveAttribute('href',current.url);
    await page.keyboard.press('Escape');
    await expect(page.locator('dialog[open]')).toHaveCount(0);
  }
});

test('지역별 새 혜택은 서울·전국 공통을 포함하고 저장 마감은 모든 지역에서 모은다',async({page})=>{
  await page.setViewportSize({width:360,height:800});
  await page.clock.install({time:new Date(NOW)});
  const rows=[older()];
  await page.route('**/briefing.json',route=>route.fulfill({json:snapshot(rows)}));
  await page.goto('./');
  await expect(page.locator('#region')).toHaveValue('');
  await page.locator('.favorite-toggle').click();
  await page.clock.fastForward(7*3600000);
  rows.push(added(), ...['강서구','은평구','전국'].map((region,n)=>item({
    url:'https://mediahub.seoul.go.kr/archives/'+(20+n), summary:region+' 신규 안내',
    districts:region==='전국'?[]:[region], labels:{region},
  })));
  await page.reload();
  const brief=page.getByRole('region',{name:'내 소식'});
  await expect(brief.getByRole('button',{name:/새 혜택 4건/})).toBeVisible();
  await page.locator('#region').selectOption('은평구');
  await expect(brief.getByRole('button',{name:/새 혜택 3건/})).toBeVisible();
  await brief.getByRole('button',{name:/새 혜택/}).click();
  const results=page.locator('#results');
  await expect(results.locator('article')).toHaveCount(3);
  for(const text of ['은평구 신규','전국 신규','새로 공개된 안내'])await expect(results).toContainText(text);
  await expect(results).not.toContainText('강서구 신규');
  await page.getByRole('button',{name:/^전체/}).first().click();
  await brief.getByRole('button',{name:/저장 혜택 마감 1건/}).click();
  await expect(results).toBeFocused();
  await expect(results.locator('article')).toHaveCount(1);
  await expect(results).toContainText('강서구');
  await expect(results.locator('#results-title')).toContainText('1건');
  await page.getByRole('button',{name:'저장한 것 모두 지우기'}).click();
  await expect(brief).toHaveCount(0);
});

test('이전 공개본과 수집 실패는 방문 기준을 덮어쓰지 않고 새 소식 없음과 구별한다',async({page})=>{
  await page.clock.install({time:new Date(NOW)});
  let data=snapshot([older()]);
  await page.route('**/briefing.json',route=>route.fulfill({json:data}));
  await page.goto('./');
  await expect(page.locator('.intro')).toBeVisible();
  const record=()=>page.evaluate(()=>localStorage.getItem('benefit-monitor:visit:v1'));
  const first=await record();
  await page.clock.fastForward(7*3600000);
  data=snapshot([older(),added()],{valid_through:new Date(NOW).toISOString()});
  await page.reload();
  await expect(page.locator('.refresh-line')).toContainText('새 데이터를 준비');
  await expect(page.locator('.since,.no-news,.badge.new')).toHaveCount(0);
  expect(await record()).toBe(first);
  data=snapshot([],{status:'collection_failed'});
  await page.reload();
  await expect(page.getByText('이번 수집을 완료하지 못했습니다',{exact:true})).toBeVisible();
  await expect(page.locator('.since,.no-news')).toHaveCount(0);
  expect(await record()).toBe(first);
  data=snapshot([older()]);
  await page.reload();
  await expect(page.locator('.no-news')).toContainText('새 혜택이 없어요');
  await expect(page.locator('.since')).toHaveCount(0);
});

test('저장한 혜택의 만료와 철회는 마감 브리핑 건수에 남지 않는다',async({page})=>{
  await page.clock.install({time:new Date(NOW)});
  const rows=[item({display_until:'2026-11-04T12:00:30+09:00'}),added()];
  await page.route('**/briefing.json',route=>route.fulfill({json:snapshot(rows)}));
  await page.goto('./');
  for(const button of await page.locator('#results .favorite-toggle').all())await button.click();
  const updates=page.getByRole('region',{name:'내 소식'});
  await expect(updates).toContainText('2건');
  await page.clock.fastForward(31000);
  await expect(updates).toContainText('1건');
  rows.pop();
  await page.reload();
  await expect(page.locator('#results .empty-state')).toBeVisible();
  await expect(updates).toHaveCount(0);
  await page.locator('.saved-button').click();
  await expect(page.locator('#results')).toContainText('유효성을 확인할 수 없는 저장 항목 2건');
});

test('공유 상세만 열면 방문 기준이 생기지 않고 목록으로 돌아오면 첫 방문으로 기록한다',async({page})=>{
  await page.clock.install({time:new Date(NOW)});
  await page.route('**/briefing.json',route=>route.fulfill({json:snapshot([older()])}));
  await page.goto('./#benefits/'+visitKey(older()));
  await expect(page.locator('dialog[open]')).toBeVisible();
  expect(await page.evaluate(()=>localStorage.getItem('benefit-monitor:visit:v1'))).toBeNull();
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'목록으로'}).click();
  await expect(page.locator('.intro')).toBeVisible();
  expect(await page.evaluate(()=>localStorage.getItem('benefit-monitor:visit:v1'))).toBeTruthy();
});
