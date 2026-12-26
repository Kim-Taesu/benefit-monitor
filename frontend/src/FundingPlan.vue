<script setup lang="ts">
import {computed,ref} from 'vue';
import {ownFunds} from './planning';
import type {Subscription} from './subscriptions';
const props=defineProps<{item:Subscription}>();
const options=computed(()=>props.item.types.filter(t=>t.price!==null));
const selected=ref(0),loan=ref(0),cost=ref(0);
const funds=computed(()=>ownFunds(options.value[selected.value]?.price??NaN,loan.value,cost.value));
</script>
<template>
 <details v-if="options.length" class="planner">
  <summary>필요 자기자금 계산</summary>
  <p>주택형별 공급 최고가 기준입니다. 대출 가능 여부와 세금, 옵션 비용은 직접 확인하세요. 입력값은 저장하지 않습니다.</p>
  <label>주택형과 공급 최고가
   <select v-model="selected"><option v-for="(t,n) in options" :key="n" :value="n">{{ t.label }}형 · {{ t.price?.toLocaleString('ko-KR') }}만원</option></select>
  </label>
  <label>예상 대출액(만원)<input v-model.number="loan" type="number" min="0" step="1"></label>
  <label>세금·옵션 등 추가 비용(만원)<input v-model.number="cost" type="number" min="0" step="1"></label>
  <p role="status">{{ funds===null?'0 이상의 정수를 입력하고 대출액이 공급가를 넘지 않는지 확인하세요.':'예상 자기자금 '+funds.toLocaleString('ko-KR')+'만원' }}</p>
 </details>
</template>
