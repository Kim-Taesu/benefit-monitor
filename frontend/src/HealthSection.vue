<script setup lang="ts">
import PinButton from './PinButton.vue';
import {healthPin} from './localPins';
defineEmits<{pin:[key:string]}>();
import { computed, ref } from 'vue';
import { recruitmentStatus, parseHealth, filterHealth, boardStatus } from './health';
import { formatDate } from './benefits';
import { kstDate } from './festivals';
import HealthWeekly from './HealthWeekly.vue';
import { parseTabChecks, noticeReasons } from './checks';
const props=defineProps<{pins:string[];raw:unknown;now:number}>();
// 내 지역은 혜택 탭과 같이 쓴다(App이 기억한다).
const district=defineModel<string>('district',{default:''});
const PAGE=20;
const bundle=computed(()=>parseHealth(props.raw,props.now));
const hintOnly=ref(false),query=ref(''),shown=ref(PAGE),showAdmin=ref(false);
// 행정 공지(채용·입찰·결과 발표 등)는 기본으로 접는다(2026-11-20). AI가 제목으로 분류하고, 제목에 그 낱말이 있을 때만 접힌다.
const admin=computed(()=>parseTabChecks(props.raw).notices);
const matched=computed(()=>filterHealth(bundle.value?.items??[],district.value,hintOnly.value,query.value));
const folded=computed(()=>matched.value.filter(i=>admin.value.has(i.url)).length);
const filtered=computed(()=>showAdmin.value?matched.value:matched.value.filter(i=>!admin.value.has(i.url)));
const visible=computed(()=>filtered.value.slice(0,shown.value));
const hints=computed(()=>(bundle.value?.items??[]).filter(i=>i.hint&&(!district.value||i.district===district.value)).length);
const selectedBoard=computed(()=>bundle.value?.boards.find(b=>b.district===district.value)??null);
const others=computed(()=>(bundle.value?.boards??[]).filter(b=>b.status!=='checked'));
const programs=computed(()=>(bundle.value?.programs??[]).filter(p=>(!district.value||p.district===district.value)&&(!query.value.trim()||[p.name,p.center].some(v=>v.includes(query.value.trim())))));
const programGroups=computed(()=>{const m=new Map<string,typeof programs.value>();for(const p of programs.value){if(!m.has(p.district))m.set(p.district,[]);m.get(p.district)!.push(p);}return [...m.entries()];});
const md=(d:string)=>`${Number(d.slice(5,7))}/${Number(d.slice(8,10))}`;
</script>
<template>
  <section v-if="bundle" id="health" class="festivals health panel" aria-labelledby="health-title">
    <div class="sec-title"><h2 id="health-title">보건소 공지 <span aria-live="polite" aria-atomic="true">{{ filtered.length }}건</span></h2></div>
    <p class="festival-notice">{{ bundle.notice }} 수집 <time :datetime="bundle.fetchedAt">{{ formatDate(bundle.fetchedAt) }}</time></p>
    <div class="tools festival-filters">
      <div class="field"><label for="health-district">내 지역</label><select id="health-district" v-model="district" @change="shown=PAGE"><option value="">전체</option><option v-for="b in bundle.boards" :key="b.district" :value="b.district">{{ b.district }}{{ b.status==='checked'?'':' (자동 수집 안 됨)' }}</option></select></div>
      <div class="field grow health-search"><label for="health-q">검색</label><input id="health-q" v-model="query" type="search" maxlength="100" placeholder="예: 검진, 독감, 치매" autocomplete="off" @input="shown=PAGE"></div>
    </div>
    <HealthWeekly :bundle="bundle" :district="district" :today="kstDate(props.now)" />
    <details v-if="programGroups.length" :key="district||'all'" class="health-programs" :open="!!district||!!query.trim()">
      <summary><h3 id="health-programs-title">상시 운영 검진·건강관리 <span>{{ programs.length }}곳</span></h3><small v-if="!district">지역을 고르면 바로 펼쳐집니다</small></summary>
      <p class="fine-print">"AI 작성" 문장은 AI가 보건소 원문을 읽고 쓴 안내입니다. 숫자·무료 표현은 원문 구절과 대조했지만, 예약 전 원문이나 전화로 확인하세요. 남은 예산이나 자리 수는 알 수 없습니다.</p>
      <p class="fine-print">공지가 아니라 보건소 사업 안내 페이지라서 연중 운영하는 무료 검진(대사증후군 등)이 여기 있습니다. 페이지가 살아 있는지만 확인했고, 대상·비용·예약 방법은 원문에서 확인하세요.</p>
      <div v-for="[name,rows] in programGroups" :key="name" class="health-program-group">
        <strong>{{ name }}</strong>
        <ul><li v-for="p in rows" :key="p.url" :class="{noted:p.note}"><a :href="p.url" target="_blank" rel="noopener noreferrer">{{ p.name }}<span class="sr-only"> (새 창, {{ p.center }})</span></a><small v-if="p.stale" class="health-stale"> ⚠️ 확인 지연</small><small v-else-if="p.checkedAt"> · 확인 {{ md(p.checkedAt.slice(0,10)) }}</small><details v-if="p.note" class="health-ai-details"><summary>AI 안내 보기</summary><p class="health-note"><span class="health-ai">AI 작성</span>{{ p.note }}</p></details></li></ul>
      </div>
    </details>
    <h3 class="health-notices-title">최근 공지</h3>
    <div class="chips" role="group" aria-label="공지 종류"><button type="button" class="chip" :aria-pressed="hintOnly" @click="hintOnly=!hintOnly;shown=PAGE">검진·접종·프로그램만 <small>{{ hints }}</small></button></div>
    <p v-if="folded" class="fine-print health-admin-note">채용·입찰·결과 발표 같은 행정 공지 {{ folded }}건은 접어 두었어요. AI가 제목으로 분류했고, 제목에 그런 낱말이 있을 때만 접힙니다. <button type="button" class="link-button" :aria-pressed="showAdmin" @click="showAdmin=!showAdmin;shown=PAGE">{{ showAdmin?'다시 접기':'행정 공지도 보기' }}</button></p>
    <p class="fine-print">"검진·접종·프로그램" 표시는 제목 단어만 본 것입니다. 무료 여부·대상·기간은 원문에서 확인하세요. 확인된 건은 혜택 탭에 카드로 올라갑니다.</p>
    <div v-if="selectedBoard&&selectedBoard.status!=='checked'" class="notice warning health-board-note" role="status"><span aria-hidden="true">⚠️</span><div><strong>{{ selectedBoard.name }}: {{ boardStatus[selectedBoard.status] }}</strong><p>{{ selectedBoard.reason }}<template v-if="selectedBoard.count"> · 마지막으로 받은 공지 {{ selectedBoard.count }}건을 보여줍니다.</template></p><a class="official-link" :href="selectedBoard.homeUrl" target="_blank" rel="noopener noreferrer">{{ selectedBoard.name }} 바로가기 <span aria-hidden="true">↗</span><span class="sr-only"> (새 창)</span></a></div></div>
    <ul v-if="visible.length" class="health-list">
      <li v-for="item in visible" :key="item.district+item.id" class="health-row" :class="{hint:item.hint}">
        <div class="health-meta"><span class="category">{{ item.district }}</span><time :datetime="item.date">{{ md(item.date) }}</time><span v-if="item.hint" class="health-badge">검진·접종·프로그램</span><span v-if="admin.get(item.url)" class="health-badge admin">행정 공지 · {{ noticeReasons[admin.get(item.url)!] }}</span></div>
        <a :href="item.url" target="_blank" rel="noopener noreferrer" class="health-title">{{ item.title }}<span class="sr-only"> (새 창, {{ item.center }} 원문)</span></a>
        <PinButton v-if="!admin.has(item.url)" :pin="healthPin(item)" :pins="pins" @toggle="$emit('pin',$event)" />
        <small v-if="recruitmentStatus(item.title)" class="registration">{{ recruitmentStatus(item.title) }}</small><small>{{ item.center }}<template v-if="item.dept"> · {{ item.dept }}</template></small>
      </li>
    </ul>
    <div v-else-if="!(selectedBoard&&selectedBoard.status!=='checked')" class="empty-state"><h3>조건에 맞는 공지가 없어요</h3><p>지역이나 검색어를 바꿔 보세요. 최근 60일 공지만 보여줍니다.</p></div>
    <button v-if="filtered.length>visible.length" type="button" class="festival-more" @click="shown+=PAGE">공지 더 보기 ({{ filtered.length-visible.length }}건 남음)</button>
    <details class="card-details health-coverage">
      <summary><span><span aria-hidden="true">⚠️ </span>자동 수집이 안 되는 보건소 {{ others.length }}곳</span> <span aria-hidden="true">+</span></summary>
      <div class="details-body">
        <p class="fine-print">사이트가 자동 수집을 막았거나(robots) 보안 연결·접속 확인 화면 때문에 가져오지 않습니다. 우회하지 않고 바로가기만 둡니다.</p>
        <ul><li v-for="b in others" :key="b.district"><a :href="b.homeUrl" target="_blank" rel="noopener noreferrer">{{ b.name }} <span aria-hidden="true">↗</span></a> — {{ boardStatus[b.status] }}<template v-if="b.reason"> ({{ b.reason }})</template></li></ul>
      </div>
    </details>
  </section>
  <p v-else class="empty-state">이번 실행에서 보건소 공지를 가져오지 못했어요.</p>
</template>
