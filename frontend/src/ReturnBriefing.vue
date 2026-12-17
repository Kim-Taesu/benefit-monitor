<script setup lang="ts">
defineProps<{
  since: string;
  area: string;
  fresh: number;
  closing: number;
  changed: number;
  related: number;
}>();
const emit = defineEmits<{open: [scope: 'new'|'related'|'closing'|'changed']}>();
</script>

<template>
  <section v-if="fresh || closing || changed" class="since" aria-label="내 소식">
    <div class="brief-heading">
      <strong>{{ fresh && since ? since+' 방문 이후' : '저장한 소식' }}</strong>
      <span v-if="fresh">{{ area }} · 공통 포함</span>
    </div>
    <div class="brief-links">
      <button v-if="fresh" type="button" aria-controls="results" @click="emit('open','new')">
        새 혜택 <b>{{ fresh }}건</b>
      </button>
      <button v-if="closing" type="button" aria-controls="results" @click="emit('open','closing')">
        저장 혜택 마감 <b>{{ closing }}건</b>
      </button>
      <button v-if="changed" type="button" aria-controls="results" @click="emit('open','changed')">
        관심 청약 변경 <b>{{ changed }}건</b>
      </button>
    </div>
    <p v-if="closing || changed" class="brief-note">저장함 전체 기준<span v-if="closing"> · 마감은 오늘부터 7일 이내</span></p>
    <button v-if="related" type="button" class="brief-related" aria-controls="results" @click="emit('open','related')">
      저장한 분야의 새 혜택 {{ related }}건 →
    </button>
  </section>
  <p v-else-if="since" class="no-news">{{ since }} 방문 이후 {{ area }} 공개 목록에 새 혜택이 없어요.</p>
</template>

<style scoped>
.since{display:grid;gap:6px;padding:12px 14px;background:#edf7f4;border:1px solid #c9e3dc;border-radius:12px;color:var(--ink);font-size:13px}
.brief-heading,.brief-links,.brief-links button{display:flex;align-items:center}
.brief-heading{justify-content:space-between;gap:8px;flex-wrap:wrap}
.brief-heading span,.brief-note,.no-news{color:var(--muted);font-size:12px}
.brief-links{gap:8px}
.brief-links button{flex:1;justify-content:space-between;gap:6px;padding:6px 12px;font-size:13px;min-height:46px}
.brief-links b{font-size:18px;color:var(--accent-ink);font-variant-numeric:tabular-nums}
.brief-related{justify-self:start;font-size:13px;color:var(--accent-ink);background:none;border:0;padding:0;min-height:44px}
@media(max-width:600px){
  .brief-links{gap:5px}
  .brief-links button{font-size:12px;flex-wrap:wrap;justify-content:center;padding:6px 3px;gap:0 6px}
  .brief-links button:not(:only-child){flex-direction:column}
}
</style>
