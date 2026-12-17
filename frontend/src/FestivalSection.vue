<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { festivalPriority, overlapsWeekend, inMetro, inHomeDistrict, weekendWindow, parseFestivals, festivalStatus, festivalPeriod, festivalFees, provinces } from './festivals';
import { formatDate } from './benefits';
import { parseFestivalPick } from './picks';
import { parseTabChecks, festivalNotes } from './checks';
const props=defineProps<{raw:unknown;now:number;district:string}>();
const PAGE=12;
// 소개 글에서 AI가 찾아 코드가 대조한 요금·취소 구절(2026-11-20). 취소·연기 안내가 있는 축제는 목록에서 뺀다.
const checks=computed(()=>parseTabChecks(props.raw).festivals);
const parsed=computed(()=>parseFestivals(props.raw,props.now));
const cancelled=computed(()=>(parsed.value?.items??[]).filter(i=>checks.value.get(i.id)?.note==='cancelled'));
const bundle=computed(()=>parsed.value&&{...parsed.value,items:parsed.value.items.filter(i=>checks.value.get(i.id)?.note!=='cancelled')});
type Status=''|'ongoing'|'upcoming'|'pick'|'weekend';
const query=ref(''),province=ref(''),status=ref<Status>(''),shown=ref(PAGE);
const active=computed(()=>!!(query.value.trim()||province.value||status.value));
watch([query,province,status,()=>props.district],()=>{shown.value=PAGE;});
function reset(){query.value='';province.value='';status.value='';}
// 추천과 주말 일정은 별개다. 요금으로 거르거나 순서를 바꾸지 않는다.
const pick=computed(()=>bundle.value?parseFestivalPick(props.raw,bundle.value):null);
const pickOf=computed(()=>new Map((pick.value?.picks||[]).map(p=>[p.festival.id,p.line])));
const regions=computed(()=>provinces(bundle.value?.items??[]));
const weekend=computed(()=>weekendWindow(props.now));
const local=computed(()=>{
 const q=query.value.trim().toLowerCase();
 return (bundle.value?.items??[]).filter(item=>{
  if(province.value==='metro'&&!inMetro(item))return false;
  if(province.value&&province.value!=='metro'&&item.province!==province.value)return false;
  return !q||[item.name,item.region,item.place,item.organizer,item.summary,item.programs].some(v=>v.toLowerCase().includes(q));
 });
});
const weekendItems=computed(()=>local.value.filter(i=>overlapsWeekend(i,weekend.value)));
const picks=computed(()=>local.value.filter(i=>pickOf.value.has(i.id)));
const filtered=computed(()=>{
 let items=local.value;
 if(status.value==='weekend')items=weekendItems.value;
 else if(status.value==='pick')items=picks.value;
 else if(status.value)items=items.filter(i=>festivalStatus(i,props.now).ongoing===(status.value==='ongoing'));
 const rank=(i:typeof items[number])=>festivalPriority(i,weekend.value,props.district);
 return [...items].sort((a,b)=>rank(a)-rank(b));
});
const visible=computed(()=>filtered.value.slice(0,shown.value));
const area=computed(()=>province.value==='metro'?'수도권':province.value||'전국');
const md=(date:string)=>date.slice(5).replace('-','/');
function setStatus(value:Status){status.value=status.value===value?'':value;}
watch(pick,value=>{if(!value&&status.value==='pick')status.value='';});
</script>
<template>
  <section v-if="bundle" id="festivals" class="festivals panel" aria-labelledby="festivals-title">
    <div class="sec-title"><h2 id="festivals-title">{{ area }} 축제 <span aria-live="polite" aria-atomic="true">{{ filtered.length }}건</span></h2></div>
    <p class="festival-notice">{{ bundle.notice }} 수집 <time :datetime="bundle.fetchedAt">{{ formatDate(bundle.fetchedAt) }}</time></p>
    <div class="tools festival-filters">
      <div class="field grow"><label for="festival-q">검색</label><input id="festival-q" v-model="query" type="search" placeholder="축제, 지역, 장소" maxlength="100"></div>
      <div class="field"><label for="festival-region">지역</label>
        <select id="festival-region" v-model="province">
          <option value="">전국</option><option value="metro">수도권</option>
          <option v-if="province&&province!=='metro'&&!regions.includes(province)" :value="province">{{ province }}</option>
          <option v-for="name in regions" :key="name">{{ name }}</option>
        </select>
      </div>
    </div>
    <div class="festival-shortcuts" role="group" aria-label="축제 빠른 선택">
      <button type="button" :aria-pressed="status==='weekend'" @click="setStatus('weekend')">이번 주말 {{ weekendItems.length }}건</button>
      <button type="button" :aria-pressed="province==='metro'" @click="province=province==='metro'?'':'metro'">수도권</button>
      <button type="button" @click="reset">전국 전체</button>
    </div>
    <p class="fine-print festival-order">
      주말 {{ md(weekend.start) }}{{ weekend.end!==weekend.start?' ~ '+md(weekend.end):'' }}과 기간이 겹치는 축제를 먼저 보여요.
      <template v-if="!province||province==='metro'">지역은 {{ district?'서울 '+district+' → ':'' }}수도권(서울·경기·인천) 우선입니다.</template>
      일별 운영 시간은 공식 안내를 확인하세요.
    </p>
    <div class="chips" role="group" aria-label="축제 개최 상태">
      <button type="button" class="chip" :aria-pressed="status===''" @click="status=''">전체 일정</button>
      <button type="button" class="chip" :aria-pressed="status==='ongoing'" @click="setStatus('ongoing')">개최중</button>
      <button type="button" class="chip" :aria-pressed="status==='upcoming'" @click="setStatus('upcoming')">개최예정</button>
      <button v-if="pick" type="button" class="chip" :aria-pressed="status==='pick'" @click="setStatus('pick')">추천 축제 <small>{{ picks.length }}</small></button>
    </div>
    <p v-if="bundle.ended||bundle.undated" class="fine-print festival-excluded">
      목록 제외 <span v-if="bundle.ended">· 종료 {{ bundle.ended }}건 </span><span v-if="bundle.undated">· 일정 미확인 {{ bundle.undated }}건</span>
    </p>
    <p v-if="cancelled.length" class="fine-print festival-cancelled">소개 글에 취소·연기 안내가 있는 축제 {{ cancelled.length }}건({{ cancelled.map(i=>i.name).join(', ') }})은 목록에서 뺐어요.</p>
    <details v-if="pick?.summary&&!active" class="festival-pick">
      <summary>추천 축제 요약 <span class="badge ai">🤖 AI 작성</span></summary>
      <p class="pick-summary">{{ pick.summary }}</p>
      <p class="fine-print">AI가 공개 정보 안에서 쓴 문장이에요. 날짜·요금은 공개 전에 코드가 원본과 대조했어요.</p>
    </details>
    <p v-else-if="pick&&pick.source==='rule'&&!active" class="fine-print festival-pick-note">추천 표시는 수도권 먼저, 가까운 날짜 순으로 자동 선정했어요.</p>
    <div v-if="visible.length" class="card-grid">
      <article v-for="item in visible" :key="item.id" class="benefit-card festival-card bcard">
        <p class="bcard-top"><span class="category">{{ item.culture_tourism?'문화관광축제':'축제' }}</span><span class="badge timing" :class="{urgent:festivalStatus(item,now).ongoing}">{{ festivalStatus(item,now).label }}</span><span v-if="pickOf.has(item.id)" class="badge pick-badge" :class="pick!.source==='ai'&&pickOf.get(item.id)?'ai':''">{{ pick!.source==='ai'&&pickOf.get(item.id)?'AI 작성':'자동 선정' }}</span></p>
        <p v-if="overlapsWeekend(item,weekend)||inHomeDistrict(item,district)" class="festival-match">
          <span v-if="overlapsWeekend(item,weekend)">이번 주말</span>
          <span v-if="inHomeDistrict(item,district)">내 지역 · {{ district }}</span>
        </p>
        <h3 class="bcard-title">{{ item.name }}</h3>
        <p v-if="pickOf.get(item.id)" class="bcard-lead pick-line">{{ pickOf.get(item.id) }}</p>
        <p class="bcard-facts">{{ festivalPeriod(item) }}<span aria-hidden="true"> · </span>{{ item.region||'지역 미확인' }}<span aria-hidden="true"> · </span><span class="festival-cost">{{ checks.get(item.id)?.note==='partly_paid'?'일부 유료':festivalFees[item.fee_status] }}</span></p>
        <p v-if="item.fee_text&&(item.fee_text!==festivalFees[item.fee_status]||checks.get(item.id)?.note==='partly_paid')" class="festival-fee">공식 목록 요금 · {{ item.fee_text }}</p>
        <p v-if="item.discount" class="festival-fee">할인: {{ item.discount }}</p>
        <p v-if="checks.get(item.id)" class="festival-fee festival-check" :class="checks.get(item.id)!.note"><span class="badge ai">AI 확인</span> {{ festivalNotes[checks.get(item.id)!.note] }}: “{{ checks.get(item.id)!.quote }}”</p>
        <details v-if="item.summary||item.programs||item.place||item.organizer" class="card-details">
          <summary>축제 소개 <span aria-hidden="true">+</span></summary>
          <div class="details-body">
            <p v-if="item.organizer">주최: {{ item.organizer }}</p>
            <p v-if="item.place">장소: {{ item.place }}</p>
            <p v-if="item.summary" class="full-conditions">{{ item.summary }}</p>
            <p v-if="item.programs" class="full-conditions">프로그램: {{ item.programs }}</p>
            <p v-if="item.modified" class="fine-print">관광공사 정보 수정일 {{ item.modified.replaceAll('-','.') }}</p>
          </div>
        </details>
        <p class="festival-links"><a class="official-link" :href="item.url" target="_blank" rel="noopener noreferrer">대한민국 구석구석 안내 <span aria-hidden="true">↗</span><span class="sr-only"> (새 창)</span></a>
        <a v-if="item.homepage" class="festival-homepage" :href="item.homepage" target="_blank" rel="noopener noreferrer nofollow">축제 홈페이지 <span aria-hidden="true">↗</span><span class="sr-only"> (새 창, 외부 사이트)</span></a></p>
      </article>
    </div>
    <div v-else class="empty-state" role="status">
      <h3>{{ active?'조건에 맞는 축제가 없어요':'현재 공개 목록에 표시할 축제가 없어요' }}</h3>
      <button v-if="active" type="button" @click="reset">전국 전체로 돌아가기</button>
    </div>
    <button v-if="filtered.length>visible.length" type="button" class="festival-more" @click="shown+=PAGE">축제 더 보기 ({{ filtered.length-visible.length }}건 남음)</button>
  </section>
  <p v-else class="empty-state" role="status">축제 일정 미확인 · 최신 공개 자료를 확인할 수 없어요.</p>
</template>

<style scoped>
.festival-shortcuts,.festival-match{display:flex;gap:6px}
.festival-shortcuts button{flex:1;min-height:44px;font-size:14px;padding:6px}
.festival-shortcuts button:first-child{flex:1.45}
.festival-shortcuts button[aria-pressed=true]{background:var(--accent-ink);color:white}
.festival-order,.festival-excluded{margin:0}
.festival-pick{background:#f0f6fa;border-radius:10px;padding:0 14px;font-size:14px}
.festival-pick summary{cursor:pointer;min-height:44px;line-height:44px;font-weight:700}
.festival-pick .badge{line-height:1.5;margin-left:4px}
.festival-pick .fine-print{margin:4px 0 12px}
.festival-match span{font-size:12px;font-weight:700;padding:2px 7px;background:#e2f4ef;color:#005e53;border-radius:5px}
.festival-cost{font-weight:700;color:var(--ink)}
@media(max-width:600px){
 .festival-filters .field.grow{flex:1 1 0}
 .festival-filters select{max-width:100px}
 .festival-shortcuts button{font-size:13px}
}
</style>
