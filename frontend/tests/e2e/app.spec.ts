import { test, expect } from '@playwright/test';
import { createRequire } from 'node:module';
import { mkdirSync } from 'node:fs';
import { item, snapshot, NOW } from '../fixtures';
const require=createRequire(import.meta.url);
const axePath=require.resolve('axe-core/axe.min.js');
const shots=process.env.BENEFIT_SCREENSHOT_DIR||'../docs/qa/screenshots';
const items=[
 item(),
 item({url:'https://mediahub.seoul.go.kr/archives/2',summary:'[테스트] 생활지원 신청 안내',labels:{category:'생활지원',region:'은평구',audience:'공고 대상자',action:'신청·예약 필요'},districts:['은평구'],fee_status:'unknown',conditions:'테스트 자료. 자격·소득 조건과 참여 비용은 공식 안내 확인 필요.'}),
 item({url:'https://mediahub.seoul.go.kr/archives/3',summary:'[테스트] 결제 시 할인 안내',labels:{category:'할인·적립',region:'전국',audience:'해당 결제수단 회원',action:'결제 시 적용'},districts:[],fee_status:'paid',payment_terms:{method:'테스트 결제수단',funding_source:'테스트 충전금',excluded_methods:'다른 재원 제외',minimum_spend:'테스트 최소지출',limit:'테스트 한도',evidence_url:'https://mediahub.seoul.go.kr/archives/3'}}),
 item({url:'https://mediahub.seoul.go.kr/archives/4',summary:'[테스트] 평생학습 강좌 안내',labels:{category:'교육·강좌',region:'서울',audience:'서울시민',action:'신청·예약 필요'},districts:[],deadline_at:null,valid_until:null,validity_kind:'ongoing',fee_status:'mixed'}),
 item({url:'https://mediahub.seoul.go.kr/archives/5',summary:'[테스트] 주민 참여 공모 안내',labels:{category:'공모·참여',region:'강서구',audience:'지역 주민',action:'응모'},valid_until:'2026-11-04',deadline_at:'2026-11-04T18:00:00+09:00',fee_status:'free'}),
 item({url:'https://mediahub.seoul.go.kr/archives/6',summary:'[테스트] 다음 주 문화 체험',labels:{category:'문화·체험',region:'서울',audience:'누구나',action:'바로 이용'},districts:[],valid_from:'2026-11-06',deadline_at:null,fee_status:'free'}),
];
async function setup(page,body:unknown=snapshot(items)){
 await page.clock.install({time:new Date(NOW)});
 await page.route('**/*',async route=>{
  const url=new URL(route.request().url());
  if(url.origin!==new URL(String(test.info().project.use.baseURL)).origin)return route.abort();
  if(url.pathname.endsWith('/briefing.json'))return route.fulfill({json:body});
  return route.continue();
 });
}
async function capture(page,name:string){mkdirSync(shots,{recursive:true});await page.screenshot({path:`${shots}/${name}.png`,fullPage:true});}
for(const width of [360,390,768,1440])test(`responsive ${width}px, semantics, axe and keyboard`,async({page})=>{
 const errors:string[]=[];page.on('pageerror',error=>errors.push(error.message));
 await page.setViewportSize({width,height:width<768?844:900});await setup(page);const started=Date.now();await page.goto('./');
 await expect(page.locator('article')).toHaveCount(6);expect(Date.now()-started).toBeLessThan(10000);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.addScriptTag({path:axePath});
 const accessibility=await page.evaluate(async()=>await (window as any).axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}}));
 expect(accessibility.violations).toEqual([]);
 const firstCard=await page.locator('article').first().boundingBox();if(width<768)expect(firstCard!.y).toBeLessThan(844);
 await capture(page,`home-${width}`);
 await page.keyboard.press('Tab');await expect(page.getByRole('link',{name:'혜택 목록으로 건너뛰기'})).toBeFocused();
 await page.keyboard.press('Enter');await expect(page.locator('#results')).toBeFocused();
 const details=page.locator('article').first().locator('.card-open');await details.focus();await page.keyboard.press('Enter');await expect(page.getByRole('dialog')).toBeVisible();
 await page.keyboard.press('Escape');await expect(page.getByRole('dialog')).toHaveCount(0);await expect(details).toBeFocused();
 expect(errors).toEqual([]);
});
test('search, combined filters, sort, URL reload, back and reset',async({page})=>{
 await setup(page);await page.goto('./');
 await page.getByLabel('검색',{exact:true}).fill('문화 회원');
 await page.getByLabel('내 지역',{exact:true}).selectOption('강서구');

 await page.getByLabel('정렬',{exact:true}).selectOption('verified');
 await expect(page.locator('article')).toHaveCount(5);await expect(page.locator('#results')).not.toContainText('생활지원 신청 안내');
 await expect(page).toHaveURL(/q=/);await page.reload();await expect(page.locator('article')).toHaveCount(5);
 await expect(page.getByLabel('정렬',{exact:true})).toHaveValue('verified');
 await page.getByLabel('정렬',{exact:true}).selectOption('title');await page.goBack();await expect(page.getByLabel('정렬',{exact:true})).toHaveValue('verified');
 await page.getByRole('button',{name:'필터 초기화',exact:true}).first().click();await expect(page.locator('article')).toHaveCount(5);
 await expect(page.getByLabel('내 지역',{exact:true})).toHaveValue('강서구');
 await page.getByLabel('내 지역',{exact:true}).selectOption('');await expect(page.locator('article')).toHaveCount(6);
 await page.getByRole('button',{name:/곧 끝남/}).click();await expect(page.locator('article')).toHaveCount(4);await expect(page).toHaveURL(/status=urgent/);
});
test('official links and complete detail conditions',async({page})=>{
 await setup(page);await page.goto('./');
 const card=page.locator('article').filter({hasText:'[테스트] 결제 시 할인 안내'});
 await card.locator('.card-open').click();await expect(card).toContainText('테스트 충전금');
 const terms=card.locator('.payment-terms');await expect(terms.locator('dt')).toHaveText(['결제 방식','결제 재원','제외 수단','최소 지출','혜택 한도']);
 await expect(card.locator('.detail-list')).not.toContainText('결제 재원');
 await page.getByRole('dialog').getByRole('button',{name:'상세 조건 닫기'}).click();
 const plain=page.locator('article').filter({hasNot:page.locator('.payment-terms')}).first();await plain.locator('.card-open').click();
 await expect(plain.getByRole('dialog')).toContainText(/따로 정리되지 않은 항목: .*결제 조건/);await expect(plain).not.toContainText('결제 재원');
 await capture(page,'details-plain');await page.getByRole('dialog').getByRole('button',{name:'상세 조건 닫기'}).click();
 await card.locator('.card-open').click();
 for(const link of await card.locator('a').all()){
  await expect(link).toHaveAttribute('rel','noopener noreferrer');await expect(link).toHaveAttribute('href',/^https:\/\/mediahub.seoul.go.kr\//);
 }
 await capture(page,'details');
});
for(const [name,body,title]of [
 ['failed',snapshot(items,{status:'collection_failed'}),'이번 수집을 완료하지 못했습니다'],
 ['awaiting',snapshot(items,{status:'awaiting_verification'}),'검증된 공개 혜택을 준비하고 있어요'],
 ['expired-items',snapshot([item({display_until:'2026-11-04T12:00:00+09:00'})]),'현재 표시 가능한 검증 항목이 없어요'],
 ['unverified',snapshot([item({needs_recheck:true})]),'현재 표시 가능한 검증 항목이 없어요'],
 ['invalid',snapshot(items,{schema_version:99}),'공개 데이터 확인이 필요합니다'],
 ['null-json',null,'공개 데이터 확인이 필요합니다'],
] as const)test(`state ${name}`,async({page})=>{
 await setup(page,body);await page.setViewportSize({width:390,height:844});await page.goto('./');
 await expect(page.locator('article')).toHaveCount(0);
 await expect(page.getByText(title,{exact:true})).toBeVisible();
 await capture(page,`state-${name}`);
});
test('past the file cutoff the previous list stays with a notice; timing shows once refreshed (2026-11-20)',async({page})=>{
 await setup(page,snapshot(items,{valid_through:'2026-11-04T12:00:00+09:00'}));await page.setViewportSize({width:390,height:844});await page.goto('./');
 await expect(page.locator('article')).toHaveCount(6);
 await expect(page.locator('.refresh-line')).toContainText('새 데이터를 준비하는 중이라');await expect(page.locator('.refresh-line')).toContainText('기준 목록을 보여 드려요');
 await expect(page.getByText('최신 브리핑을 기다리고 있어요')).toHaveCount(0);
 await capture(page,'state-carried-over');
 await setup(page,snapshot(items,{pipeline_timing:{collect_started_at:'2026-11-04T03:21:00+09:00',collect_finished_at:'2026-11-04T03:47:00+09:00',collect_seconds:720,
  ai_started_at:'2026-11-04T03:48:00+09:00',ai_finished_at:'2026-11-04T04:01:00+09:00',published_at:'2026-11-04T04:02:10+09:00'}}));await page.reload();
 await expect(page.locator('.refresh-line')).toHaveCount(0);
 await page.locator('.timing-toggle').click();
 await expect(page.locator('.refresh-line')).toHaveText('⏱ 오늘 데이터 준비 03:21 시작 → 04:02 공개 · 크롤링 12분 · AI 생각 13분 · 게시 1분');
 await capture(page,'refresh-timing');
});
test('empty search, filter reset and partial collection warning',async({page})=>{
 await setup(page);await page.goto('./');await expect(page.getByText(/수집 실패 1곳/)).toBeVisible();
 await page.getByLabel('검색',{exact:true}).fill('존재하지않는검색어');
 await expect(page.locator('article')).toHaveCount(0);await expect(page.getByText('조건에 맞는 검증 항목이 없어요')).toBeVisible();await capture(page,'state-no-results');
 await page.getByRole('button',{name:'필터 초기화',exact:true}).last().click();await expect(page.locator('article')).toHaveCount(6);
});
test('network failure and retry',async({page})=>{
 await setup(page);await page.route('**/briefing.json',route=>route.abort());await page.goto('./');
 await expect(page.getByText('공개 데이터를 불러오지 못했습니다',{exact:true})).toBeVisible();await capture(page,'state-network-error');
 await page.unroute('**/briefing.json');await page.getByRole('button',{name:'다시 불러오기'}).click();await expect(page.locator('article')).toHaveCount(6);
});
test('open tab removes individual and file-expired cards without navigation',async({page})=>{
 await setup(page,snapshot([item({display_until:'2026-11-04T12:00:03+09:00'})]));await page.goto('./');await expect(page.locator('article')).toHaveCount(1);
 await page.clock.fastForward(4000);await expect(page.locator('article')).toHaveCount(0);
});
test('no JavaScript exposes dated text alternative',async({browser})=>{
 const context=await browser.newContext({javaScriptEnabled:false});const page=await context.newPage();await page.goto(String(test.info().project.use.baseURL));
 await expect(page.getByRole('link',{name:'텍스트 브리핑'})).toBeVisible();await context.close();
});
test('open tab keeps the previous list when valid_through passes, with the carried-over notice (2026-11-20)',async({page})=>{
 await setup(page,snapshot(items,{valid_through:'2026-11-04T12:00:03+09:00'}));await page.goto('./');await expect(page.locator('article')).toHaveCount(6);
 await expect(page.locator('.refresh-line')).toHaveCount(0);
 await page.clock.fastForward(4000);await expect(page.locator('article')).toHaveCount(6);
 await expect(page.locator('.refresh-line')).toContainText(/새 데이터를 준비하는 중이라 오늘 06:55 기준 목록을 보여 드려요/);
});
test('my district is remembered automatically, shared URLs win, and stored values can be deleted',async({page})=>{
 await setup(page);await page.goto('./');
 await page.getByLabel('내 지역',{exact:true}).selectOption('강서구');
 await expect(page.locator('.region-hint')).toContainText('강서구 혜택과 서울·전국 공통 혜택을 함께');
 await page.goto('./');await expect(page.getByLabel('내 지역',{exact:true})).toHaveValue('강서구');await expect(page.locator('article')).toHaveCount(5);
 await expect(page).toHaveURL(/region=/);
 await page.goto('./?q=생활지원');await expect(page.getByLabel('내 지역',{exact:true})).toHaveValue('');await expect(page.locator('article')).toHaveCount(1);
 await page.getByRole('button',{name:'저장한 것 모두 지우기'}).click();
 await expect(page.getByText('이 브라우저에 저장한 즐겨찾기·관심 청약·내 지역·방문 기록을 지웠습니다.',{exact:true})).toBeVisible();
 await page.goto('./');await expect(page.getByLabel('내 지역',{exact:true})).toHaveValue('');await expect(page.locator('article')).toHaveCount(6);
});
test('blocked localStorage preserves discovery and announces delete failure',async({page})=>{
 const errors:string[]=[];page.on('pageerror',error=>errors.push(error.message));
 await page.addInitScript(()=>Object.defineProperty(window,'localStorage',{configurable:true,get(){throw new DOMException('Blocked','SecurityError');}}));
 await setup(page);await page.goto('./');await expect(page.locator('article')).toHaveCount(6);
 await page.getByLabel('내 지역',{exact:true}).selectOption('강서구');await expect(page.locator('article')).toHaveCount(5);
 await page.getByRole('button',{name:'저장한 것 모두 지우기'}).click();
 await expect(page.getByText('일부를 지우지 못했습니다.',{exact:false})).toBeVisible();await expect(page.locator('article')).toHaveCount(5);
 expect(errors).toEqual([]);
});

test('corrupt stored preferences are ignored and can still be explicitly deleted',async({page})=>{
 await page.addInitScript(()=>{if(!sessionStorage.getItem('seeded')){sessionStorage.setItem('seeded','1');localStorage.setItem('benefit-monitor:interests:v1','broken');}});
 await setup(page);await page.goto('./');await expect(page.locator('article')).toHaveCount(6);
 await expect(page.getByLabel('내 지역',{exact:true})).toHaveValue('');
 await page.getByRole('button',{name:'저장한 것 모두 지우기'}).click();
 expect(await page.evaluate(()=>localStorage.getItem('benefit-monitor:interests:v1'))).toBeNull();
});
test('favorites persist, remain filterable and return focus after removal',async({page})=>{
 await setup(page);await page.goto('./');const card=page.locator('article').filter({has:page.getByRole('heading',{name:'[테스트] 문화 체험 안내',exact:true})});
 await card.getByRole('button',{name:'[테스트] 문화 체험 안내 즐겨찾기',exact:true}).click();
 await expect(card.getByRole('button',{name:'[테스트] 문화 체험 안내 즐겨찾기',exact:true})).toHaveAttribute('aria-pressed','true');
 await page.reload();await page.getByRole('button',{name:/저장함/}).click();await expect(page.locator('article')).toHaveCount(1);
 await page.getByRole('button',{name:'[테스트] 문화 체험 안내 즐겨찾기',exact:true}).click();await expect(page.locator('article')).toHaveCount(0);await expect(page.locator('#results')).toBeFocused();
 await page.getByRole('button',{name:'혜택 둘러보기'}).click();await expect(page.locator('article')).toHaveCount(6);
});
test('saved items disappear when their display cutoff expires',async({page})=>{
 await setup(page,snapshot([item({display_until:'2026-11-04T12:00:03+09:00'})]));await page.goto('./');
 await page.getByRole('button',{name:'[테스트] 문화 체험 안내 즐겨찾기',exact:true}).click();await page.getByRole('button',{name:/저장함/}).click();await expect(page.locator('article')).toHaveCount(1);
 await page.clock.fastForward(4000);await expect(page.locator('article')).toHaveCount(0);await expect(page.getByText(/현재 유효성을 확인할 수 없는 저장 항목 1건/)).toBeVisible();
});
test('blocked favorite storage never shows a false saved state',async({page})=>{
 await page.addInitScript(()=>Object.defineProperty(window,'localStorage',{configurable:true,get(){throw new DOMException('Blocked','SecurityError');}}));
 await setup(page);await page.goto('./');const button=page.getByRole('button',{name:'[테스트] 문화 체험 안내 즐겨찾기',exact:true});await button.click();
 await expect(button).toHaveAttribute('aria-pressed','false');await expect(page.getByText('저장하지 못했습니다. 최대 200개 한도와 브라우저 저장소 설정을 확인하세요.',{exact:true})).toBeVisible();
});
test('all favorites can be cleared even when the stored record is corrupt',async({page})=>{
 await page.addInitScript(()=>localStorage.setItem('benefit-monitor:favorites:v1','broken'));await setup(page);await page.goto('./');
 await page.getByRole('button',{name:'저장한 것 모두 지우기'}).click();
 expect(await page.evaluate(()=>localStorage.getItem('benefit-monitor:favorites:v1'))).toBeNull();await expect(page.locator('article')).toHaveCount(6);
});
const reviewedValue={kind:'discount_rate',value:10,qualifier:'up_to',conditions:'[테스트] 최소 결제와 지정 재원 조건을 확인하세요. <img src=x onerror=alert(1)>',evidence_url:'https://mediahub.seoul.go.kr/archives/1',evidence_quote:'최대 10% 할인'};
test('reviewed numerical benefit shows its qualifier, conditions and safely escaped conditions',async({page})=>{
 await page.setViewportSize({width:390,height:844});await setup(page,snapshot([item({benefit_value:reviewedValue})]));await page.goto('./');
 const card=page.locator('article');await expect(card.locator('.benefit-highlight')).toHaveCount(0);await expect(card).toContainText('유료');
 await card.locator('.card-open').click();await expect(card.locator('.value-evidence')).toContainText(reviewedValue.conditions);await expect(card.locator('.value-evidence')).toContainText('<img src=x onerror=alert(1)>');await expect(card.locator('img')).toHaveCount(0);
 await card.getByText('수치 검증 근거',{exact:true}).click();
 const link=card.getByRole('link',{name:'금액 근거 원문 (새 창)',exact:true});await expect(link).toHaveAttribute('href',reviewedValue.evidence_url);await expect(link).toHaveAttribute('rel','noopener noreferrer');
 await page.addScriptTag({path:axePath});const a11y=await page.evaluate(async()=>await (window as any).axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}}));expect(a11y.violations).toEqual([]);
 await capture(page,'benefit-value-details');
});
test('invalid or contradictory numerical benefits withhold their card',async({page})=>{
 await setup(page,snapshot([item({benefit_value:{...reviewedValue,value:1000}})]));await page.goto('./');
 await expect(page.getByText('현재 표시 가능한 검증 항목이 없어요',{exact:true})).toBeVisible();await expect(page.locator('article')).toHaveCount(0);await expect(page.locator('.benefit-highlight')).toHaveCount(0);
});
test('numerical highlight disappears with item validity rather than surviving as a saved snapshot',async({page})=>{
 await setup(page,snapshot([item({benefit_value:reviewedValue,display_until:'2026-11-04T12:00:03+09:00'})]));await page.goto('./');
 await page.getByRole('button',{name:'[테스트] 문화 체험 안내 즐겨찾기',exact:true}).click();await page.locator('.card-open').click();await expect(page.locator('.value-evidence strong')).toHaveText('최대 10% 할인');
 await page.clock.fastForward(4000);await expect(page.locator('article')).toHaveCount(0);await expect(page.getByRole('dialog')).toHaveCount(0);expect(await page.evaluate(()=>document.body.style.overflow)).not.toBe('hidden');
});

test('compact header and Seoul-only filters ignore legacy hidden categories',async({page})=>{
 await setup(page);await page.goto('./?region=서울%206개%20야간%20상권&category=문화·체험');
 await expect(page.locator('#region option')).toHaveCount(26);
 await expect(page.locator('#region option').first()).toHaveText('서울 전체');
 await expect(page.locator('#category')).toHaveCount(0);
 await expect(page.locator('article')).toHaveCount(6);
 await expect(page.locator('header .updated')).toHaveText('오늘 06:55 갱신');
 await expect(page.locator('header')).not.toContainText('마지막 사람 승인');
 await expect(page.getByRole('tab',{name:/혜택/})).toContainText('6');
 await expect(page).not.toHaveURL(/category=/);
});

test('card dialog hides conditions until opened and supports close and browser back',async({page})=>{
 await setup(page);await page.goto('./');const card=page.locator('article').first();
 await expect(card.locator('.full-conditions')).not.toBeVisible();await expect(card.locator('.card-conditions')).toHaveCount(0);
 await card.locator('.card-open').click();await expect(page.getByRole('dialog')).toBeVisible();await expect(card.locator('.full-conditions')).toBeVisible();
 await page.getByRole('button',{name:'상세 조건 닫기'}).click();await expect(page.getByRole('dialog')).toHaveCount(0);
 await expect.poll(()=>page.evaluate(()=>history.state?.benefitDialog)).toBeFalsy();
 await card.locator('.card-open').click();await page.goBack();await expect(page.getByRole('dialog')).toHaveCount(0);
 expect(await page.evaluate(()=>document.body.style.overflow)).not.toBe('hidden');
});

test('AI 자동 공개 항목은 배지와 대조 원문 목록을 보이고 사람 항목에는 배지가 없다',async({page})=>{
 const ai=item({url:'https://mediahub.seoul.go.kr/archives/20',summary:'[테스트] AI 정리 항목',review:{kind:'ai_auto',candidate_id:'c1',title_key:'k1',document_count:2,checked_at:'2026-11-04T05:00:00+09:00',documents:[{url:'https://mediahub.seoul.go.kr/archives/20',title:'서울 원문'},{url:'https://www.gangseo.seoul.kr/a',title:'강서구 원문'}]}});
 await setup(page,snapshot([item(),ai]));await page.goto('./');
 await expect(page.locator('article')).toHaveCount(2);
 await expect(page.locator('.ai-badge')).toHaveCount(1);
 const card=page.locator('article',{hasText:'[테스트] AI 정리 항목'});
 await expect(card.locator('.ai-badge')).toHaveText('AI 정리');
 await expect(page.locator('article').filter({hasNot:page.locator('.ai-badge')})).toHaveCount(1);
 await card.locator('.card-open').click();
 await expect(card.getByRole('dialog').locator('.ai-review h3')).toHaveText('AI 정리 · 공식 원문 2곳 대조');
 const links=card.getByRole('dialog').locator('.ai-review a');
 await expect(links).toHaveCount(2);
 await expect(links.first()).toHaveAttribute('href','https://mediahub.seoul.go.kr/archives/20');
});

test('공유 주소에 검색어·지역은 없고 새로 열면 해당 혜택 상세만 보인다',async({page})=>{
 await setup(page);
 await page.addInitScript(()=>Object.defineProperty(navigator,'share',{value:async({url}:{url:string})=>{document.body.dataset.shared=url;}}));
 await page.goto('./?region=강서구');
 await page.locator('.card-open').first().click();
 const title=await page.locator('dialog[open] h2').innerText();
 await page.getByRole('button',{name:/^공유/}).click();
 const url=await page.locator('body').getAttribute('data-shared');
 expect(url).toMatch(/\/benefit-monitor\/#benefits\/[a-f0-9]{16}$/);
 await page.goto(url!);
 await page.reload();
 await expect(page.locator('dialog[open] h2')).toHaveText(title);
 await page.goto('./#benefits/0000000000000000');
 await expect(page.getByText(/공유받은 혜택의 유효성/)).toBeVisible();
});

test('한도와 혜택을 구분하고 긴 조건을 목록·상세·공유에서 보존한다',async({page})=>{
 const title='지역상품권', summary='지역상품권 구매 시 최대 10% 할인, 누적 구매 한도 100만원, 예산 소진 시 조기 종료';
 const conditions='지정 앱에서만 사용 가능. 다른 할인과 중복할 수 없으며 기업 구매는 제외합니다.';
 const payment_terms={method:'앱 구매',funding_source:'충전금',excluded_methods:'기업 구매 제외',minimum_spend:'원문에 명시되지 않음',limit:'누적 구매 100만원',evidence_url:reviewedValue.evidence_url};
 await page.setViewportSize({width:360,height:800});
 await setup(page,snapshot([item({title,summary,payment_terms,benefit_value:{...reviewedValue,conditions}})]));
 await page.addInitScript(()=>Object.defineProperty(navigator,'share',{value:async({url,title})=>{
   document.body.dataset.shared=url;document.body.dataset.title=title;
 }}));
 await page.goto('./');
 const card=page.locator('#results article');
 await expect(card.locator('.card-open')).toHaveText(title);
 await expect(card.locator('.money-lead')).toHaveText('최대 10% 할인');
 await expect(card.locator('.card-value')).toContainText(conditions);
 await expect(card.locator('.bcard-lead')).toHaveText(summary);
 expect(await card.locator('.bcard-lead').evaluate(el=>el.scrollHeight<=el.clientHeight+1)).toBe(true);
 await card.locator('.card-open').click();
 const detail=page.getByRole('dialog');
 for(let n=0;n<2;n++){
   await expect(detail.locator('h2')).toHaveText(title);
   await expect(detail.locator('.sheet-description')).toHaveText(summary);
   await expect(detail.locator('.value-evidence strong')).toHaveText('최대 10% 할인');
   await expect(detail.locator('.payment-terms dd')).toHaveText(Object.values(payment_terms).slice(0,5));
   await expect(detail.locator('.detail-list')).toContainText('신청 마감');
   await expect(detail.locator('.detail-list')).toContainText('적용기간');
   if(!n){
     await detail.getByRole('button',{name:/^공유/}).click();
     await expect(page.locator('body')).toHaveAttribute('data-title',summary);
     await page.goto((await page.locator('body').getAttribute('data-shared'))!);
     await page.reload();
   }
 }
});

test('참가비와 미확인 비용을 구분하고 숫자만으로 금액을 강조하지 않는다',async({page})=>{
 const summary='서울시민이 참여 가능한 야간 관람 행사로 사전 예약이 필요합니다.';
 const note='비용: 1인 5,000원, 36개월 미만 무료';
 await setup(page,snapshot([item({title:'야간 관람',summary,conditions:'예약 필수. '+note}),
   item({title:'주민 검진',summary:'주민 대상 검진은 사전 예약이 필요하며 일부 항목의 비용은 확인되지 않았습니다.',url:items[1].url,fee_status:'unknown'})]));
 await page.goto('./');
 const results=page.locator('#results');
 await expect(results.locator('.money-lead')).toHaveCount(0);
 await expect(results.locator('article',{hasText:summary}).locator('.bcard-lead').last()).toHaveText(note);
 const checkup=results.locator('article',{hasText:'주민 검진'});
 await expect(checkup.locator('.bcard-facts')).toContainText('비용 미확인');
 await page.evaluate(()=>Object.defineProperty(navigator,'share',{value:async({url})=>{document.body.dataset.shared=url;}}));
 await checkup.locator('.card-open').click();
 const detail=page.getByRole('dialog');
 await expect(detail.locator('.detail-list')).toContainText('비용 미확인');
 await detail.getByRole('button',{name:/^공유/}).click();
 await page.goto((await page.locator('body').getAttribute('data-shared'))!);
 await page.reload();
 await expect(detail.locator('h2')).toHaveText('주민 검진');
 await expect(detail.locator('.detail-list')).toContainText('비용 미확인');
});

test('백그라운드에서 마감된 항목은 화면 복귀 시 바로 제외한다',async({page})=>{
 await setup(page,snapshot([item({deadline_at:'2026-11-04T12:00:30+09:00'})]));
 await page.goto('./');
 await expect(page.locator('#results article')).toHaveCount(1);
 await page.clock.setSystemTime(new Date(NOW+31000));
 await page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
 await expect(page.locator('#results article')).toHaveCount(0);
 await expect(page.getByText('현재 표시 가능한 검증 항목이 없어요',{exact:true})).toBeVisible();
});
