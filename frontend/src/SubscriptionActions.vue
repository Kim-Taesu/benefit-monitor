<script setup lang="ts">
import {computed,ref} from 'vue';
import type {Subscription} from './subscriptions';
import {dateChanges,calendar,upcoming,changed,type Watches} from './subscriptionTools';
import {publicLink} from './publicLink';
import ShareLink from './ShareLink.vue';
const props=defineProps<{item:Subscription;today:string;saved?:Watches[string]}>();
defineEmits<{save:[];remove:[]}>();
const link=computed(()=>publicLink('subscriptions',props.item.id));
const events=computed(()=>upcoming(props.item,props.today));
const change=computed(()=>changed(props.item,props.saved));
const selected=ref('');
function download(){
 const step=events.value.find(s=>s.label+'-'+s.start===selected.value);
 if(!step)return;
 const url=URL.createObjectURL(new Blob([calendar(props.item,step,link.value,Date.now())],{type:'text/calendar;charset=utf-8'}));
 const a=document.createElement('a');
 a.href=url;a.download=props.item.id+'-'+step.start+'.ics';a.click();
 setTimeout(()=>URL.revokeObjectURL(url),30000);
}
</script>
<template>
 <div class="watch-tools">
  <p v-if="change" class="watch-change">{{ change }} 변경 감지 · 공고 원문을 다시 확인하세요.
   <span v-for="(line,n) in dateChanges(item,saved)" :key="n" class="date-diff">{{ line }}</span>
   <button type="button" @click="$emit('save')">변경 확인</button>
  </p>
  <button type="button" :aria-pressed="!!saved" @click="saved?$emit('remove'):$emit('save')">{{ saved?'★ 관심 해제':'☆ 관심 등록' }}</button>
  <ShareLink :url="link" :title="item.name"/>
  <details v-if="events.length">
   <summary>일정 저장</summary>
   <p class="fine-print">기기 캘린더용 종일 일정입니다. 공고 변경은 자동 반영되지 않아요. 접수 시간은 공고를 확인하세요.</p>
   <select v-model="selected" aria-label="저장할 일정">
    <option value="">일정 선택</option>
    <option v-for="s in events" :key="s.label+s.start" :value="s.label+'-'+s.start">{{ s.label }} · {{ s.start }}{{ s.end===s.start?'':' ~ '+s.end }}</option>
   </select>
   <button type="button" :disabled="!events.some(s=>s.label+'-'+s.start===selected)" @click="download">.ics 다운로드</button>
  </details>
 </div>
</template>
<style scoped>
.watch-tools{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin-top:12px}
.watch-tools details,.date-diff{display:block;font-size:.88rem}.watch-change{width:100%;min-width:0}
.watch-tools summary{padding:10px 0;color:var(--accent);font-weight:700}
.watch-tools select{max-width:100%;margin:6px 0}
.date-diff{display:block;font-size:.88rem}.watch-change{color:#b42318;font-weight:600}
.watch-tools [aria-pressed=true]{background:#e8f6f3;color:var(--accent)}
</style>
