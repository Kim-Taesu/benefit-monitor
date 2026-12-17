<script setup lang="ts">
import {computed,ref} from 'vue';
import PickCard from './PickCard.vue';
import {foodEmoji,monthDay,verdict,weeklyChanges,won,type GroceryBundle,type WeeklyPick} from './groceries';

const props=defineProps<{bundle:GroceryBundle;weekly:WeeklyPick|null}>();
const emit=defineEmits<{pick:[name:string]}>();
const showPick=ref(false);
const changes=computed(()=>weeklyChanges(props.bundle.rows));
const comparisonCount=computed(()=>changes.value.lower+changes.value.higher+changes.value.unchanged);
const pickTitle=computed(()=>props.weekly?.source==='ai'&&props.weekly.picks.some(p=>p.menu)?'요리 추천':'이번 주 추천 품목');
const picks=computed(()=>props.weekly?.picks.map(({row,menu})=>({
 row,menu,level:verdict(row.current,row.normal,row.yearAgo),
}))??[]);
const percent=(value:number)=>value<0.05?'0.1% 미만':value.toFixed(1)+'%';
</script>

<template>
  <section class="market-highlights" aria-label="이번 주 장보기">
    <div v-if="weekly" role="group" aria-label="장보기 요약 선택" class="market-views">
      <button type="button" :aria-pressed="!showPick" @click="showPick=false">지난주 가격 변동</button>
      <button type="button" :aria-pressed="showPick" @click="showPick=true">{{ pickTitle }}</button>
    </div>
    <PickCard v-if="showPick&&weekly" id="grocery-pick" class="grocery-pick" :title="pickTitle" :source="weekly.source" :summary="weekly.summary" :count="picks.length" v-slot="{limit}"
      :note="weekly.source==='ai'?'AI가 공식 조사값을 바탕으로 작성했어요. 가격은 전국 평균 소매가이며, 나열 순서는 가격 하락 순위가 아닙니다.':'평년 가격을 기준으로 자동 선정했어요. 평년 가격이 없으면 1년 전과 비교합니다.'">
      <ul class="pick-list pick-tiles">
        <li v-for="{row,menu,level} in picks.slice(0,limit)" :key="row.kind+row.id">
          <strong><span aria-hidden="true">{{ foodEmoji(row.name,row.category) }}</span> {{ row.name }}</strong> <span class="pick-price">{{ won(row.current) }}<small> / {{ row.unit.replace(/^원\//,'') }}</small></span> <time :datetime="row.priceDate">{{ monthDay(row.priceDate) }} 조사</time> <span v-if="level" class="grocery-badge" :class="level.level">{{ level.label }}</span> <span v-if="menu" class="pick-line">→ {{ menu }}</span>
        </li>
      </ul>
    </PickCard>
    <div v-else class="market-changes">
      <strong>지난주 대비 · 농수산물 전국 평균</strong>
      <template v-if="comparisonCount">
        <p class="market-totals"><b>하락 {{ changes.lower }}</b><span>보합 {{ changes.unchanged }}</span><span>상승 {{ changes.higher }}</span></p>
        <p class="fine-print">KAMIS {{ monthDay(bundle.produceDate) }} 조사 · 지난주와 규격이 같은 {{ comparisonCount }}건 기준</p>
        <details v-if="changes.drops.length" class="weekly-drops">
          <summary>{{ changes.drops[0].row.name }} {{ percent(changes.drops[0].drop) }} 하락 · {{ changes.drops.length }}건 보기</summary>
          <button v-for="{row,previous,drop} in changes.drops" :key="row.id" type="button" @click="emit('pick',row.name)">
            <span>{{ row.name }} {{ row.detail }} · {{ row.unit }}</span>
            <span>{{ won(previous) }} → {{ won(row.current) }} <b>{{ percent(drop) }} 하락</b></span>
          </button>
        </details>
        <p v-else class="fine-print">비교한 규격 중 지난주보다 가격이 내린 품목이 없어요.</p>
      </template>
      <p v-else class="fine-print">당일과 지난주 가격이 모두 확인된 규격이 없어 비교를 보류했어요.</p>
    </div>
  </section>
</template>

<style scoped>
.market-views,.market-totals{display:flex;gap:6px}
.market-views{margin-bottom:8px}
.market-views button,.market-totals>*{flex:1;text-align:center}
.market-views button{min-height:44px;font-size:14px}
.market-views button[aria-pressed=true]{background:var(--accent-ink);color:white}
.market-changes{padding:14px;background:#edf7f4;border-radius:12px;font-size:14px}
.market-totals{margin:8px 0;font-weight:650;font-variant-numeric:tabular-nums}
.market-totals>*{background:white;border-radius:7px;padding:6px 2px}
.market-changes b{color:#006458}
.market-changes .fine-print{margin:4px 0}
.weekly-drops summary{min-height:44px;padding-top:10px;cursor:pointer;font-weight:650}
.weekly-drops button{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 12px;width:100%;margin-top:4px;text-align:left;font-size:13px;min-height:44px}
time{font-size:12px;color:var(--muted)}
</style>
