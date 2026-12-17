<script setup lang="ts">
import { computed } from 'vue';
import type { HealthProgram } from './health';

const props=defineProps<{programs:HealthProgram[];district:string;canReset:boolean}>();
const emit=defineEmits<{reset:[]}>();
const groups=computed(()=>{
 const result=new Map<string,HealthProgram[]>();
 for(const p of props.programs){
  const rows=result.get(p.district)??[];
  rows.push(p);
  result.set(p.district,rows);
 }
 return result;
});
function status(p:HealthProgram){
 if(p.status==='failed')return '페이지 확인 실패';
 if(p.status==='pending')return '페이지 확인 대기';
 if(p.stale||!p.checkedAt)return '페이지 확인 지연';
 return '페이지 확인 '+p.checkedAt.slice(0,10);
}
</script>

<template>
  <section class="health-programs" aria-labelledby="health-programs-title">
    <h3 id="health-programs-title" aria-live="polite">{{ district || '전체 지역' }} · 상시 사업 안내 {{ programs.length }}건</h3>
    <p class="fine-print">사업명으로 분류한 안내 페이지 수입니다. 현재 운영 여부와 남은 자리는 미확인입니다.</p>
    <p v-if="programs.length" class="program-conditions">대상 · 비용 · 예약 방법은 각 보건소 원문에서 확인하세요. AI 안내는 원문을 요약한 참고 정보입니다.</p>
    <div v-for="[name,rows] in groups" :key="name" class="health-program-group">
      <h4>{{ name }}</h4>
      <ul>
        <li v-for="p in rows" :key="p.url">
          <a :href="p.url" target="_blank" rel="noopener noreferrer">{{ p.name }} ↗<span class="sr-only"> (새 창, {{ p.center }} 원문)</span></a>
          <small :class="{'health-stale':p.stale||p.status!=='checked'}">{{ p.center }} · {{ status(p) }}</small>
          <details v-if="p.note" class="health-ai-details">
            <summary>AI 안내 보기</summary>
            <p class="health-note"><span class="health-ai">AI 작성</span>{{ p.note }}</p>
          </details>
        </li>
      </ul>
    </div>
    <div v-if="!programs.length" class="empty-state" role="status">
      <p>조건에 맞는 안내 페이지가 없어요. 지역이나 목적, 검색어를 바꿔 보세요.</p>
      <button v-if="canReset" type="button" class="link-button" @click="emit('reset')">목적과 검색어 초기화</button>
    </div>
  </section>
</template>

<style scoped>
h3{font-size:17px;margin-top:14px}
.program-conditions{margin:10px 0;padding:10px 14px;background:#edf7f4;color:#244d4b;font-size:13px;border-radius:10px}
h4{font-size:15px;margin:16px 0 6px}
ul{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:8px}
li{padding:6px 14px 12px;border:1px solid var(--line);border-radius:12px;background:white}
a{display:flex;align-items:center;min-height:44px;color:var(--accent-ink);font-weight:700;font-size:15px}
small{display:block;color:var(--muted);font-size:12px}
.health-stale{color:#805000}
</style>
