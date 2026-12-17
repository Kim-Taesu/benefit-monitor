import {test,expect} from '@playwright/test';
import {item,snapshot,NOW} from '../fixtures';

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
