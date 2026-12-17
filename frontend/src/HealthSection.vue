<script setup lang="ts">
import { computed, ref } from 'vue';
import { type HealthKind, healthKind, parseHealth, filterHealth, boardStatus } from './health';
import { formatDate } from './benefits';
import { kstDate } from './festivals';
import HealthPrograms from './HealthPrograms.vue';
import HealthWeekly from './HealthWeekly.vue';
import { parseTabChecks, noticeReasons } from './checks';
const props=defineProps<{raw:unknown;now:number}>();
// 내 지역은 혜택 탭과 같이 쓴다(App이 기억한다).
const district=defineModel<string>('district',{default:''});
const PAGE=20;
const bundle=computed(()=>parseHealth(props.raw,props.now));
const selected=ref<'weekly'|'programs'|'notices'>();
const view=computed(()=>selected.value??(bundle.value?.programs.some(p=>p.status==='checked'&&!p.stale)?'weekly':'notices'));
const hintOnly=ref(false),query=ref(''),shown=ref(PAGE),showAdmin=ref(false);
// 행정 공지(채용·입찰·결과 발표 등)는 기본으로 접는다(2026-11-20). AI가 제목으로 분류하고, 제목에 그 낱말이 있을 때만 접힌다.
const admin=computed(()=>parseTabChecks(props.raw).notices);
const matched=computed(()=>filterHealth(bundle.value?.items??[],district.value,false,query.value));
const matchingNotices=computed(()=>matched.value.filter(i=>!hintOnly.value||i.hint));
const folded=computed(()=>matchingNotices.value.filter(i=>admin.value.has(i.url)).length);
const filtered=computed(()=>showAdmin.value?matchingNotices.value:matchingNotices.value.filter(i=>!admin.value.has(i.url)));
const visible=computed(()=>filtered.value.slice(0,shown.value));
const hints=computed(()=>matched.value.filter(i=>i.hint&&(showAdmin.value||!admin.value.has(i.url))).length);
const selectedBoard=computed(()=>bundle.value?.boards.find(b=>b.district===district.value)??null);
const others=computed(()=>(bundle.value?.boards??[]).filter(b=>b.status!=='checked'));
const programs=computed(()=>(bundle.value?.programs??[]).filter(p=>!district.value||p.district===district.value));
const purpose=ref(''),programQuery=ref('');
const purposes:Record<HealthKind|'other',string>={
 metabolic:'대사증후군',pregnancy:'임신 준비',youth:'청년 검진',mind:'마음건강',
 mobile:'모바일 건강',smoking:'금연',tb:'결핵',hepatitis:'간염',basic:'기초 검사',other:'기타',
};
const programResults=computed(()=>{
 const q=programQuery.value.trim().toLowerCase();
 return programs.value.filter(p=>
  (!purpose.value||(healthKind(p.name)??'other')===purpose.value)&&
  (!q||[p.name,p.center].some(v=>v.toLowerCase().includes(q))));
});
const hasWeekly=computed(()=>programs.value.some(p=>p.status==='checked'&&!p.stale));
const md=(d:string)=>`${Number(d.slice(5,7))}/${Number(d.slice(8,10))}`;
</script>
<template>
  <section v-if="bundle" id="health" class="festivals health panel" aria-labelledby="health-title">
    <h2 id="health-title" class="sr-only">보건소 안내</h2>
    <div class="health-views" role="group" aria-label="보건소 보기">
      <button type="button" :aria-pressed="view==='weekly'" @click="selected='weekly'">이번 주 추천</button>
      <button type="button" :aria-pressed="view==='programs'" @click="selected='programs'">상시 프로그램</button>
      <button type="button" :aria-pressed="view==='notices'" @click="selected='notices'">최근 공지</button>
    </div>
    <div class="tools festival-filters">
      <div class="field"><label for="health-district">내 지역</label><select id="health-district" v-model="district" @change="shown=PAGE"><option value="">전체</option><option v-for="b in bundle.boards" :key="b.district" :value="b.district">{{ b.district }}{{ b.status==='checked'?'':' (공지 수집 안 됨)' }}</option></select></div>
      <template v-if="view==='programs'">
        <div class="field"><label for="program-purpose">목적</label>
          <select id="program-purpose" v-model="purpose">
            <option value="">전체</option>
            <option v-for="(label,key) in purposes" :key="key" :value="key">{{ label }}</option>
          </select>
        </div>
        <div class="field grow health-search"><label for="program-query">검색</label>
          <input id="program-query" v-model="programQuery" type="search" maxlength="100" placeholder="사업명, 보건소" autocomplete="off">
        </div>
      </template>
      <div v-if="view==='notices'" class="field grow health-search"><label for="health-q">검색</label><input id="health-q" v-model="query" type="search" maxlength="100" placeholder="예: 검진, 독감, 치매" autocomplete="off" @input="shown=PAGE"></div>
    </div>
    <div v-if="selectedBoard&&selectedBoard.status!=='checked'" class="notice warning health-board-note" role="status"><span aria-hidden="true">⚠️</span><div><strong>{{ selectedBoard.name }} 공지 게시판 · {{ boardStatus[selectedBoard.status] }}</strong><p>{{ selectedBoard.reason }}<template v-if="view==='notices'&&selectedBoard.count"> · 마지막으로 받은 공지 {{ selectedBoard.count }}건을 보여줍니다.</template></p><a class="official-link" :href="selectedBoard.homeUrl" target="_blank" rel="noopener noreferrer">{{ selectedBoard.name }} 바로가기 <span aria-hidden="true">↗</span><span class="sr-only"> (새 창)</span></a></div></div>
    <template v-if="view==='weekly'">
      <HealthWeekly v-if="hasWeekly" :bundle="bundle" :district="district" :today="kstDate(props.now)" />
      <p v-else class="empty-state" role="status">최근 10일 안에 페이지를 확인한 추천 사업이 없어요. 상시 프로그램이나 최근 공지를 확인하세요.</p>
    </template>
    <HealthPrograms v-else-if="view==='programs'" :programs="programResults" :district="district"
      :can-reset="!!(programQuery||purpose)" @reset="programQuery='';purpose=''" />
    <template v-else>
      <h3 class="health-notices-title" aria-live="polite">최근 공지 {{ filtered.length }}건</h3>
      <p class="festival-notice">{{ bundle.notice }} 수집 <time :datetime="bundle.fetchedAt">{{ formatDate(bundle.fetchedAt) }}</time></p>
      <div class="chips" role="group" aria-label="공지 종류"><button type="button" class="chip" :aria-pressed="hintOnly" @click="hintOnly=!hintOnly;shown=PAGE">검진·접종·프로그램만 <small>{{ hints }}</small></button></div>
      <p v-if="folded" class="fine-print health-admin-note">채용·입찰·결과 발표 같은 행정 공지 {{ folded }}건을 {{ showAdmin?'함께 표시했어요':'접어 두었어요' }}. AI가 제목으로 분류했고, 제목에 그런 낱말이 있을 때만 접힙니다. <button type="button" class="link-button" :aria-pressed="showAdmin" @click="showAdmin=!showAdmin;shown=PAGE">{{ showAdmin?'다시 접기':'행정 공지도 보기' }}</button></p>
      <p class="fine-print">"검진·접종·프로그램" 표시는 제목 단어만 본 것입니다. 공지 수는 신청 가능한 사업 수와 다릅니다. 대상·비용·예약·기간은 원문에서 확인하세요.</p>
      <ul v-if="visible.length" class="health-list">
        <li v-for="item in visible" :key="item.district+item.id" class="health-row" :class="{hint:item.hint}">
          <div class="health-meta"><span class="category">{{ item.district }}</span><time :datetime="item.date">{{ md(item.date) }}</time><span v-if="item.hint" class="health-badge">검진·접종·프로그램</span><span v-if="admin.get(item.url)" class="health-badge admin">행정 공지 · {{ noticeReasons[admin.get(item.url)!] }}</span></div>
          <a :href="item.url" target="_blank" rel="noopener noreferrer" class="health-title">{{ item.title }}<span class="sr-only"> (새 창, {{ item.center }} 원문)</span></a>
          <small>{{ item.center }}<template v-if="item.dept"> · {{ item.dept }}</template></small>
        </li>
      </ul>
      <div v-else-if="!(selectedBoard&&selectedBoard.status!=='checked')" class="empty-state"><h3>조건에 맞는 공지가 없어요</h3><p>지역이나 검색어를 바꿔 보세요. 최근 60일 공지만 보여줍니다.</p></div>
      <button v-if="filtered.length>visible.length" type="button" class="festival-more" @click="shown+=PAGE">공지 더 보기 ({{ filtered.length-visible.length }}건 남음)</button>
    </template>
    <details class="card-details health-coverage">
      <summary><span><span aria-hidden="true">⚠️ </span>공지 수집이 안 되는 보건소 {{ others.length }}곳</span> <span aria-hidden="true">+</span></summary>
      <div class="details-body">
        <p class="fine-print">사이트가 자동 수집을 막았거나(robots) 보안 연결·접속 확인 화면 때문에 가져오지 않습니다. 우회하지 않고 바로가기만 둡니다.</p>
        <ul><li v-for="b in others" :key="b.district"><a :href="b.homeUrl" target="_blank" rel="noopener noreferrer">{{ b.name }} <span aria-hidden="true">↗</span></a> — {{ boardStatus[b.status] }}<template v-if="b.reason"> ({{ b.reason }})</template></li></ul>
      </div>
    </details>
  </section>
  <p v-else class="empty-state">이번 실행에서 보건소 자료를 가져오지 못했어요.</p>
</template>
