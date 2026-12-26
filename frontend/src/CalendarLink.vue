<script setup lang="ts">
import {computed} from 'vue';
import {reminders} from './calendar';
const props=defineProps<{rows:{title:string;link:string;when:number}[];now:number}>();
const file=computed(()=>reminders(props.rows,props.now));
function download(){
 const url=URL.createObjectURL(new Blob([file.value],{type:'text/calendar;charset=utf-8'}));
 const a=document.createElement('a');
 a.href=url;a.download='benefit-monitor.ics';a.click();
 setTimeout(()=>URL.revokeObjectURL(url),30000);
}
</script>
<template>
 <div v-if="file" class="calendar-tool">
  <button class="link-button" @click="download">신청 마감 일정 저장 (.ics)</button>
  <p>하루 이상 남은 마감에 하루 전 알림을 넣어요. 캘린더 설정에 따라 알림이 다를 수 있고 변경 사항은 자동 반영되지 않아요.</p>
 </div>
</template>
