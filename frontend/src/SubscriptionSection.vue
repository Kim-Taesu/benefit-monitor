<script setup lang="ts">
import SubscriptionActions from './SubscriptionActions.vue';
import {nearbyReason,priceEvidence,spotlight,snapshot,writeWatches,changed,type Watches} from './subscriptionTools';
import { computed, ref, watch, nextTick } from 'vue';
import { CALENDAR_PAGE, KIND_LABELS, badge, filterSubs, exactPrice, formatArea, formatPrice, groupByDay, isMine, kakaoMapUrl, kstDate, naverMapUrl, placeLabel, priceOne, specialSummary, timeline, typeSplit } from './subscriptions';
import type { SubscriptionPick } from './picks';
import PickCard from './PickCard.vue';
import type { KindFilter, Subscription, SubscriptionBundle } from './subscriptions';
import { formatDate } from './benefits';
import { DISTRICTS } from './topics';
// 청약 탭(2026-11-17). 내 지역은 혜택 탭과 함께 쓰고(App이 기억한다), 검색어는 이 탭 것만.
const props=defineProps<{target?:string;store:Storage|null;bundle:SubscriptionBundle;now:number;pick?:SubscriptionPick|null}>();
const region=defineModel<string>('region',{default:''});
const area=ref<''|'서울'|'경기'>(''),kind=ref<KindFilter>(''),query=ref('');
const today=computed(()=>kstDate(props.now));
const watches=defineModel<Watches>('watches',{required:true});
const supply=ref(''),todayOnly=ref(false);
const watching=ref(false),message=ref('');
watch([query,area,kind,watching,()=>props.target],()=>{message.value='';});
const watched=computed(()=>props.bundle.items.filter(i=>watches.value[i.id]));
function updateWatch(i:Subscription,save:boolean){
 const next={...watches.value};
 if(save)next[i.id]=snapshot(i);else delete next[i.id];
 if(!writeWatches(props.store,next)){message.value='저장하지 못했어요. 저장소 설정과 200개 한도를 확인하세요.';return;}
 watches.value=next;
 message.value=save?'이 브라우저에 관심 청약을 저장했어요.':'관심 청약에서 해제했어요.';
 if(!Object.keys(next).length)watching.value=false;
}
function clearUnavailable(){
 const next=Object.fromEntries(watched.value.map(i=>[i.id,watches.value[i.id]]));
 if(writeWatches(props.store,next)){watches.value=next;message.value='확인할 수 없는 공고를 관심 목록에서 지웠어요.';}
 else message.value='관심 목록을 수정하지 못했어요.';
}
function jump(id:string){
 todayOnly.value=false;area.value='';kind.value='';supply.value='';query.value='';watching.value=false;
 nextTick(()=>document.getElementById('sub-'+id)?.focus());
}
watch(()=>Object.keys(watches.value).length,n=>{if(!n)watching.value=false;});
watch(()=>props.target,id=>{if(id)jump(id);},{immediate:true});
const byQuery=computed(()=>filterSubs(watching.value?watched.value:props.bundle.items,{area:'',kind:'',q:query.value}));
const acceptsToday=(i:Subscription)=>i.steps.some(s=>s.start<=today.value&&today.value<=s.end);
const byDate=computed(()=>todayOnly.value?byQuery.value.filter(acceptsToday):byQuery.value);
const areaCount=(a:'서울'|'경기')=>filterSubs(byDate.value,{area:a,kind:kind.value,q:''}).length;
const kindCount=(k:KindFilter)=>filterSubs(byDate.value,{area:area.value,kind:k,q:''}).length;
const byKind=computed(()=>filterSubs(byQuery.value,{area:area.value,kind:kind.value,q:''}));
const supplies=computed(()=>[...new Set(byKind.value.filter(i=>i.kind==='remain').map(i=>i.supply))]);
watch(supplies,values=>{if(kind.value!=='remain'||values.length<2||!values.includes(supply.value))supply.value='';});
const bySupply=computed(()=>byKind.value.filter(i=>!supply.value||i.supply===supply.value));
const todayItems=computed(()=>bySupply.value.filter(acceptsToday));
const filtered=computed(()=>todayOnly.value?todayItems.value:bySupply.value);
// 카드마다 배지·단계를 한 번만 계산한다.
const featured=computed(()=>spotlight(filtered.value,today.value,region.value));
const showHighlights=computed(()=>!todayOnly.value&&!watching.value&&!query.value&&!kind.value&&!area.value&&!props.target);
const week=computed(()=>Array.from({length:7},(_,offset)=>{
 const date=new Date(Date.parse(today.value)+offset*86400000);
 const day=date.toISOString().slice(0,10);
 const items=filtered.value.filter(i=>i.steps.some(step=>step.start<=day&&step.end>=day));
 return {day,items,weekday:'일월화수목금토'[date.getUTCDay()]};
}));
const selectedDate=ref('');
const schedule=computed(()=>week.value.find(d=>d.day===selectedDate.value&&d.items.length)||week.value.find(d=>d.items.length));
function stepLabels(i:Subscription,day:string){
 const labels=i.steps.filter(step=>step.start<=day&&step.end>=day).map(step=>step.label);
 return labels.includes(i.supply+' 접수')?labels.join(' · '):[i.supply,...labels].join(' · ');
}
const featuredPrice=computed(()=>featured.value?.item.types.find(t=>t.nearby)||
 featured.value?.item.types.find(t=>t.price&&t.trade?.kind==='매매')||
 featured.value?.item.types.find(t=>t.price));
const groups=computed(()=>groupByDay(filtered.value,today.value,region.value)
 .map(g=>({...g,cards:g.items.map(i=>({i,badge:badge(i,today.value),steps:timeline(i,today.value),mine:isMine(i,region.value)}))})));
const KINDS=Object.entries(KIND_LABELS) as [Exclude<KindFilter,''>,string][];
const MARK={done:'✓',now:'●',next:'○'},SPOKEN={done:'지남',now:'진행 중',next:'예정'};
const TYPE_ROWS=3,open=ref(new Set<string>());
function toggle(id:string){const next=new Set(open.value);if(next.has(id))next.delete(id);else next.add(id);open.value=next;}
const md=(d:string)=>`${Number(d.slice(5,7))}/${Number(d.slice(8,10))}`;
function facts(i:Subscription){
 // 주택형 표가 있으면 표가 면적·금액을 보여 주므로 요약 줄은 세대수·공고일만.
 if(i.types.length)return [i.units?`총 ${i.units.toLocaleString('ko-KR')}세대`:null,i.noticeDate?`공고 ${md(i.noticeDate)}`:null].filter(Boolean).join(' · ');
 const price=formatPrice(i.priceMin,i.priceMax);
 return [i.units?`${i.units.toLocaleString('ko-KR')}세대`:null,formatArea(i.areaMin,i.areaMax),price?price+'*':null].filter(Boolean).join(' · ');
}
const hasComparison=(i:Subscription)=>i.types.some(t=>t.nearby);
function difference(price:number,median:number){
 const amount=Math.abs(price-median).toLocaleString('ko-KR');
 return price===median?'중앙값과 같음':`중앙값보다 ${amount}만원 ${price<median?'낮음':'높음'}`;
}
const hasTrade=(i:Subscription)=>i.types.some(t=>t.trade);
function extra(i:Subscription){return [...i.regulation,i.moveIn?`입주 ${i.moveIn.replace('-','.')}`:null].filter(Boolean).join(' · ');}
</script>
<template>
  <section class="subs" aria-labelledby="subs-title">
    <p v-if="target&&!bundle.items.some(i=>i.id===target)" role="status">공유받은 공고를 현재 목록에서 확인할 수 없어요.</p>
    <div class="sec-title"><h2 id="subs-title">🏠 서울·경기 청약 일정 <span aria-live="polite" aria-atomic="true">{{ filtered.length }}곳</span></h2></div>
    <div class="tools festival-filters">
      <div class="field grow"><label for="subs-q">검색</label><input id="subs-q" v-model="query" type="search" maxlength="60" placeholder="단지명, 지역 (예: 분당)" autocomplete="off"></div>
      <div class="field"><label for="subs-region">우선 표시</label><select id="subs-region" v-model="region"><option value="">지역 무관</option><option v-for="d in DISTRICTS" :key="d">{{ d }}</option></select></div>
    </div>
    <div class="sub-filters">
    <button type="button" class="chip today-filter" :aria-pressed="todayOnly" @click="todayOnly=!todayOnly">오늘 접수 <small>{{ todayItems.length }}곳</small></button>
    <div class="chips" role="group" aria-label="지역 고르기">
      <button type="button" class="chip" :aria-pressed="area===''" @click="area=''">서울·경기<small>{{ areaCount('서울')+areaCount('경기') }}</small></button>
      <button v-for="a in (['서울','경기'] as const)" :key="a" type="button" class="chip" :aria-pressed="area===a" @click="area=area===a?'':a">{{ a }}<small>{{ areaCount(a) }}</small></button>
    </div>
    <div class="chips" role="group" aria-label="주택 종류 고르기">
      <button v-for="[k,label] in KINDS" :key="k" type="button" class="chip" :aria-pressed="kind===k" @click="kind=kind===k?'':k">{{ label }}<small>{{ kindCount(k) }}</small></button>
    </div>
    </div>
    <div v-if="kind==='remain'&&supplies.length>1" class="chips" role="group" aria-label="잔여 공급 유형">
      <button v-for="label in supplies" :key="label" type="button" class="chip" :aria-pressed="supply===label" @click="supply=supply===label?'':label">{{ label }}</button>
    </div>
    <div v-if="Object.keys(watches).length" class="watch-summary">
      <button type="button" class="chip" :aria-pressed="watching" @click="watching=!watching">관심 청약만 보기 {{ watched.length }}</button>
      <p v-if="watched.length<Object.keys(watches).length" class="fine-print">현재 확인할 수 없는 관심 공고 {{ Object.keys(watches).length-watched.length }}건 · 종료 여부 미확인 <button type="button" class="link-button" @click="clearUnavailable">미확인 공고만 관심 해제</button></p>
      <template v-for="i in watched" :key="i.id"><button v-if="changed(i,watches[i.id])" class="link-button" @click="jump(i.id)">{{ i.name }} · {{ changed(i,watches[i.id]) }} 변경 확인</button></template>
    </div>
    <p v-if="message" role="status" class="fine-print">{{ message }}</p>
    <div v-if="showHighlights&&(featured||pick)" class="sub-highlights">
    <article v-if="featured" class="spotlight">
      <h3>이번 주 주목할 청약</h3>
      <button type="button" class="link-button" @click="jump(featured.item.id)">{{ featured.item.name }} →</button>
      <p>{{ placeLabel(featured.item) }} · {{ featured.reason }}</p>
      <p class="spotlight-date">{{ featured.step.label===featured.item.supply+' 접수'?'접수':featured.step.label }} · {{ featured.step.start.slice(5).replace('-','/') }}<template v-if="featured.step.end!==featured.step.start"> ~ {{ featured.step.end.slice(5).replace('-','/') }}</template></p>
      <dl v-if="featuredPrice?.price" class="price-pair">
        <div><dt>{{ featuredPrice.label }} · 전용 {{ featuredPrice.area }}㎡ 공급 최고가</dt><dd>{{ exactPrice(featuredPrice.price) }}</dd></div>
        <div v-if="featuredPrice.nearby"><dt>{{ featured.item.dong }} 타 단지 매매 중앙값 · {{ featuredPrice.nearby.count }}건</dt><dd>{{ exactPrice(featuredPrice.nearby.median) }}</dd></div>
        <div v-else-if="featuredPrice.trade?.kind==='매매'"><dt>같은 단지 매매 1건 · {{ featuredPrice.trade.month }}</dt><dd>{{ exactPrice(featuredPrice.trade.amount) }}</dd></div>
      </dl>
      <p v-if="featuredPrice?.nearby" class="fine-print">{{ featuredPrice.nearby.start }} ~ {{ featuredPrice.nearby.end }} · {{ featuredPrice.nearby.complexes }}개 단지 · 전용면적 ㎡ 정수 기준</p>
      <p v-else class="comparison-note">주변 매매 비교 보류 · {{ nearbyReason(featured.item,featuredPrice) }}</p>
      <p v-if="featuredPrice?.nearby||featuredPrice?.trade?.kind==='매매'" class="fine-print">층·옵션·세금 차이가 있어 예상 수익으로 볼 수 없어요.</p>
      <p v-else-if="!featuredPrice?.price||featuredPrice.trade||featured.item.tradeStatus!=='checked'" class="fine-print">{{ priceEvidence(featured.item) }}</p>
      <p class="fine-print">7일 안에 접수하는 공고 중 관심 지역과 마감일을 우선했어요. 신청 자격과 당첨 가능성은 확인하지 않았어요.</p>
      <SubscriptionActions :key="featured.item.id" :item="featured.item" :today="today" :saved="watches[featured.item.id]" @save="updateWatch(featured.item,true)" @remove="updateWatch(featured.item,false)"/>
      <a class="spot-notice" :href="featured.item.noticePdf||featured.item.url" target="_blank" rel="noopener noreferrer">{{ featured.item.noticePdf?'모집공고문 PDF':featured.item.url===CALENDAR_PAGE?'청약홈 달력':'청약홈 공고' }} 확인 ↗</a>
    </article>
      <section v-if="schedule" class="week-board" aria-label="7일간 접수 일정">
        <h3>날짜별 청약 접수</h3>
        <p class="fine-print">공고의 접수 기간 기준입니다. 휴일과 실제 접수 시간은 공고를 확인하세요.</p>
        <div class="week-days">
          <button v-for="d in week" :key="d.day" :disabled="!d.items.length" :aria-pressed="schedule.day===d.day"
            :aria-label="md(d.day)+' '+d.weekday+'요일 접수 '+d.items.length+'곳'" @click="selectedDate=d.day">
            <small>{{ d.weekday }}</small><strong>{{ d.day.slice(-2) }}</strong><small>{{ d.items.length?d.items.length+'곳':'–' }}</small>
          </button>
        </div>
        <h4>{{ md(schedule.day) }} 접수 · {{ schedule.items.length }}곳</h4>
        <div class="week-list">
          <button v-for="i in schedule.items" :key="i.id" type="button" @click="jump(i.id)">{{ i.name }} <small>{{ stepLabels(i,schedule.day) }}</small></button>
        </div>
      </section>
    </div>
    <details v-if="showHighlights&&pick" class="weekly-summary">
      <summary>이번 주 청약 요약 · {{ pick.source==='ai'?'AI 작성':'자동 선정' }} · {{ pick.picks.length }}곳</summary>
    <PickCard v-if="pick" id="subs-pick" class="subs-pick" title="이번 주 청약 한눈에" :source="pick.source" :summary="pick.summary" :count="pick.picks.length" :first="3" unit="곳" v-slot="{limit}"
      :note="pick.source==='ai'?'개인 정보 없이 AI가 공개된 청약 일정 안에서 쓴 요약이에요. 날짜는 청약홈 데이터 그대로이고, 신청 자격·당첨 가능성은 판단하지 않아요.':'접수가 가까운 순으로 자동 선정했어요. 신청 자격·당첨 가능성은 판단하지 않아요.'">
      <ul class="pick-list">
        <li v-for="p in pick.picks.slice(0,limit)" :key="p.item.id">
          <button type="button" class="link-button" @click="jump(p.item.id)"><strong><span aria-hidden="true">🏠</span> {{ p.item.name }}</strong> →</button> <small>{{ placeLabel(p.item) }} · {{ badge(p.item,today).text }}</small>
          <span v-if="p.line" class="pick-line">→ {{ p.line }}</span>
        </li>
      </ul>
    </PickCard>
    </details>
    <p class="subs-lede">
      <template v-if="todayOnly">{{ md(today) }} 청약홈 일정 기준 · 실제 접수 시간과 신청 자격은 공고에서 확인하세요. 당첨 가능성은 판단하지 않아요.</template>
      <template v-else>앞으로 {{ bundle.windowDays }}일 안에 접수하는 단지예요. 청약홈 일정을 옮겼고, 신청 자격·당첨 가능성은 확인하지 않았어요.</template>
      <span class="subs-time">수집 <time :datetime="bundle.fetchedAt">{{ formatDate(bundle.fetchedAt) }}</time></span></p>
    <details class="subs-glossary">
      <summary>특별공급·1순위·무순위가 뭐예요?</summary>
      <dl>
        <dt>특별공급</dt><dd>신혼부부·다자녀·생애최초·노부모 부양처럼 정해진 대상만 신청하는 물량이에요.</dd>
        <dt>1순위 · 2순위</dt><dd>일반공급 접수 순서예요. 순위 조건(청약통장 가입 기간·납입 횟수 등)은 공고마다 달라요.</dd>
        <dt>무순위(사후접수) · 임의공급</dt><dd>청약 뒤 남거나 계약되지 않은 세대를 다시 모집해요. 청약통장이 필요 없는 경우가 많지만 거주지·무주택 조건은 공고마다 달라요.</dd>
        <dt>계약취소 재공급</dt><dd>계약이 취소된 세대를 다시 공급해요. 해당 지역 거주·무주택 같은 조건이 붙는 경우가 많아요.</dd>
        <dt>공고일(모집공고일)</dt><dd>거주지·무주택 여부 같은 자격은 보통 이 날짜를 기준으로 따져요.</dd>
        <dt>오피스텔·임대</dt><dd>아파트 청약과 접수 방식·자격이 달라요.</dd>
      </dl>
      <p class="fine-print">내가 신청할 수 있는지는 이 화면이 판단하지 않아요. 모집공고문에서 확인하세요.</p>
    </details>
    <template v-for="g in groups" :key="g.key">
      <h3 class="subs-day">{{ g.label }} <span>{{ g.items.length }}곳</span></h3>
      <ul class="subs-grid">
        <li v-for="{i,badge:b,steps,mine} in g.cards" :key="i.id" :id="'sub-'+i.id" tabindex="-1" class="benefit-card subs-card" :class="{mine}">
          <p class="bcard-top"><span class="badge timing" :class="{urgent:b.tone==='urgent',soon:b.tone==='soon'}">{{ b.text }}</span><span class="badge supply-badge">{{ i.supply }}</span><span class="category">{{ placeLabel(i) }}</span><span v-if="mine" class="badge mine-badge">📍 내 지역</span></p>
          <h4 class="subs-name">{{ i.name }}</h4>
          <nav class="map-links" :aria-label="i.name+' 지도 검색'">
            <a :href="kakaoMapUrl(i)" target="_blank" rel="noopener noreferrer">카카오맵 ↗</a>
            <a :href="naverMapUrl(i)" target="_blank" rel="noopener noreferrer">네이버지도 ↗</a>
          </nav>
          <p v-if="facts(i)" class="subs-facts">{{ facts(i) }}</p>
          <p v-else class="subs-facts muted">세대수·면적·금액은 공고에서 확인하세요</p>
          <table v-if="i.types.length" class="subs-types">
            <caption class="sr-only">{{ i.name }} 주택형별 면적과 분양가</caption>
            <thead><tr><th scope="col">주택형 · 전용면적</th><th scope="col">공급 최고가</th><th v-if="hasTrade(i)" scope="col">동일 단지 거래†</th></tr></thead>
            <tbody><tr v-for="t in (open.has(i.id)?i.types:i.types.slice(0,TYPE_ROWS))" :key="t.label">
              <th scope="row">{{ t.label }}<small>{{ t.area }}㎡<template v-if="t.pyeong!==null"> · {{ t.pyeong }}평</template></small><small v-if="typeSplit(t)">{{ typeSplit(t) }}</small></th>
              <td class="price">{{ priceOne(t.price) }}</td>
              <td v-if="hasTrade(i)" class="price trade"><template v-if="t.trade">{{ exactPrice(t.trade.amount) }}<small>{{ t.trade.kind }} 1건 <time :datetime="t.trade.month">{{ t.trade.month }}</time></small></template><template v-else>—</template></td>
            </tr></tbody>
          </table>
          <button v-if="i.types.length>TYPE_ROWS" type="button" class="link-button subs-more" :aria-expanded="open.has(i.id)" @click="toggle(i.id)">{{ open.has(i.id)?'접기':`주택형 ${i.types.length-TYPE_ROWS}개 더 보기` }}</button>
          <p v-if="i.types.length&&i.tradeStatus==='checked'&&!hasTrade(i)" class="subs-extra">조회한 자료에서 같은 단지의 해당 면적 거래를 찾지 못했어요.</p>
          <p v-if="i.specialKinds.length" class="subs-special">{{ specialSummary(i.specialKinds) }}</p>
          <ol class="subs-steps" aria-label="청약 단계">
            <li v-for="s in steps" :key="s.label" :class="s.state"><span aria-hidden="true">{{ MARK[s.state] }}</span>{{ s.label }} <b>{{ s.text }}</b><span class="sr-only"> ({{ SPOKEN[s.state] }})</span></li>
          </ol>
          <p v-if="extra(i)" class="subs-extra">{{ extra(i) }}</p>
          <p v-if="i.pdfPrices" class="fine-print">공급금액 출처 · 청약홈 모집공고 PDF의 주택형별 최고가</p>
          <p v-if="!hasComparison(i)" class="comparison-note">주변 매매 비교 보류 · {{ nearbyReason(i) }}</p>
          <details v-if="i.types.length" class="price-guide" :open="hasComparison(i)">
            <summary>{{ hasComparison(i)?i.dong+' 다른 단지 매매와 분양가 비교':'주택형별 금액과 비교 근거' }}</summary>
            <p v-if="hasComparison(i)" class="fine-print">국토교통부 아파트 매매 기준 · 전용면적의 정수 부분이 같고 준공연도가 올해 기준 10년 이내인 같은 법정동의 다른 단지입니다. 해제 거래와 분양권·입주권은 제외했어요. 최근 6개월(이번 달 포함)에 2개 단지, 3건 이상일 때만 표시해요.</p>
            <p class="fine-print">공급금액은 주택형별 최고가입니다. 같은 단지에서 전용면적의 정수 부분이 일치하는 최근 12개월 거래 중 해제를 제외한 최신 한 건을 표시해요.</p>
            <ul>
              <li v-for="t in i.types" :key="t.label">
                <strong>{{ t.label }} · 전용 {{ t.area }}㎡</strong>
                <p>공급금액 {{ t.price===null?'미확인':exactPrice(t.price) }}</p>
                <div v-if="t.nearby&&t.price" class="nearby-sales">
                  <p>매매 중앙값 {{ exactPrice(t.nearby.median) }} · 공급 최고가가 {{ difference(t.price,t.nearby.median) }}</p>
                  <small>{{ t.nearby.start }} ~ {{ t.nearby.end }} · {{ t.nearby.complexes }}개 단지 {{ t.nearby.count }}건 · 확장비와 세금 등 추가 비용 미반영</small>
                  <p><small>비교 단지 · {{ t.nearby.names.join(' · ') }}</small></p>
                </div>
                <p v-else-if="hasComparison(i)||!t.price" class="comparison-note">주변 매매 비교 보류 · {{ nearbyReason(i,t) }}</p>
                <p v-if="t.trade">{{ t.trade.kind }} {{ exactPrice(t.trade.amount) }} · {{ t.trade.month }}</p>
              </li>
            </ul>
            <p class="fine-print">모집공고에서 층·호별 금액, 확장비, 계약금 납부일과 거주·전매 조건을 확인하세요.</p>
          </details>
          <p class="fine-print">{{ priceEvidence(i) }}</p>
          <SubscriptionActions :item="i" :today="today" :saved="watches[i.id]" @save="updateWatch(i,true)" @remove="updateWatch(i,false)"/>
          <div class="subs-links">
            <a v-if="i.noticePdf" class="official-link" :href="i.noticePdf" target="_blank" rel="noopener noreferrer">모집공고문 PDF <small>자격·전매·실거주</small> <span aria-hidden="true">↓</span><span class="sr-only"> (파일 내려받기, {{ i.name }})</span></a>
            <a class="official-link" :href="i.url" target="_blank" rel="noopener noreferrer">{{ i.url===CALENDAR_PAGE?'청약홈 달력에서 보기':'청약홈 공고 보기' }} <span aria-hidden="true">↗</span><span class="sr-only"> (새 창, {{ i.name }})</span></a>
          </div>
        </li>
      </ul>
    </template>
    <div v-if="!groups.length" class="empty-state"><h3>{{ bundle.items.length?'조건에 맞는 단지가 없어요':`앞으로 ${bundle.windowDays}일 안에 서울·경기 접수 일정이 없어요` }}</h3><p v-if="todayOnly&&bundle.items.length">이 조건에 맞는 오늘 접수 일정이 없어요. <button class="link-button" @click="todayOnly=false">다른 날짜도 보기</button></p><p v-else>{{ bundle.items.length?'지역이나 종류, 검색어를 바꿔 보세요.':'0곳은 청약이 없다는 뜻일 수도, 수집 범위 밖이라는 뜻일 수도 있어요.' }}</p><a class="official-link" :href="CALENDAR_PAGE" target="_blank" rel="noopener noreferrer">청약홈 달력 보기 <span aria-hidden="true">↗</span></a></div>
    <p class="fine-print">* 분양가는 주택형별 최고가 기준이고, 평형은 공급면적÷3.3058(소수점 버림)이에요. 층·호별 금액, 거주지·무주택·청약통장 조건, 전매제한·실거주의무, 계약금 일정은 모집공고문에서 확인하세요. † 실거래는 국토교통부 실거래가(공공데이터포털)에서 같은 단지·같은 전용면적(㎡ 정수)의 최근 12개월 거래 중 가장 최근 1건이에요(해제 거래 제외, 계약월 기준, 법적 효력 없는 참고용). 같은 동의 매매 중앙값은 별도 비교 자료이며 거리·학군 차이를 반영하지 않아요. 무순위·오피스텔 공고는 청약홈에서 바로 열리지 않아 달력으로 연결해요.</p>
  </section>
</template>
