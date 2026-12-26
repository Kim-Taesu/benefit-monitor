<script setup lang="ts">
import {computed,ref} from 'vue';
import {won,type PriceRow} from './groceries';
import {cartTotals} from './planning';
const props=defineProps<{rows:PriceRow[]}>();
const key=(r:PriceRow)=>r.kind+':'+r.id+':'+r.unit;
const quantities=ref<Record<string,number>>({});
const selected=ref('');
const lines=computed(()=>props.rows.filter(r=>key(r) in quantities.value).map(row=>({row,count:quantities.value[key(row)]})));
const totals=computed(()=>cartTotals(lines.value));
function add(){
 if(!selected.value||Object.hasOwn(quantities.value,selected.value))return;
 quantities.value[selected.value]=1;
 selected.value='';
}
</script>
<template>
 <details class="planner">
  <summary>내 장바구니 <span>{{ lines.length&&totals?won(totals.total):'예상 금액 계산' }}</span></summary>
  <p>전국 조사 가격 기준이며 실제 판매가와 다를 수 있어요. 이 화면에서만 계산합니다.</p>
  <div class="cart-choice">
   <select v-model="selected" aria-label="장바구니 품목">
    <option value="">품목과 규격 선택</option>
    <option v-for="r in rows" :key="key(r)" :value="key(r)" :disabled="key(r) in quantities">{{ r.name }} {{ r.detail }} · {{ r.unit.replace(/^원\//,'') }} · {{ won(r.current) }}</option>
   </select>
   <button type="button" @click="add" :disabled="!selected">담기</button>
  </div>
  <div v-for="{row} in lines" :key="key(row)" class="cart-choice">
   <label>{{ row.name }} {{ row.detail }}<small>{{ row.priceDate }} · {{ won(row.current) }} / {{ row.unit.replace(/^원\//,'') }}</small>
    <input v-model.number="quantities[key(row)]" type="number" min="1" max="99" step="1" :aria-label="row.name+' 수량'">
   </label>
   <button @click="delete quantities[key(row)]">빼기</button>
  </div>
  <div v-if="lines.length" role="status">
   <p v-if="!totals">수량은 1~99 사이 정수로 입력하세요.</p>
   <template v-else>
    <strong>총 예상 금액 {{ won(totals.total) }}</strong>
    <p v-if="totals.change===null">{{ totals.missing }}개 품목은 지난주와 비교할 수 없어 총액 차이를 표시하지 않아요.</p>
    <p v-else>지난주 같은 구성보다 {{ totals.change>0?'+':'' }}{{ won(totals.change) }}</p>
   </template>
  </div>
 </details>
</template>
