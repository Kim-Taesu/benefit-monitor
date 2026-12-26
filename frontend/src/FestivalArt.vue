<script setup lang="ts">
// 실제 행사 사진으로 오인되지 않는 계절별 장식 그림
import {computed} from 'vue';
const props=defineProps<{start:string}>();
const palette=computed(()=>[
 ['#153c5f','#2a6284','#b2dcf3'],['#26594c','#519778','#fce1de'],
 ['#055464','#169598','#c3f2e5'],['#703445','#b85442','#ffdf9c'],
][Math.floor((Number(props.start.slice(5,7))%12)/3)]);
</script>
<template>
 <svg class="festival-art" viewBox="0 0 320 64" aria-hidden="true" preserveAspectRatio="xMidYMid slice">
  <rect width="320" height="64" :fill="palette[0]"/>
  <circle cx="253" cy="34" r="21" :fill="palette[2]"/>
  <path d="M0 49Q50 25 117 49T240 46T320 43V64H0Z" :fill="palette[1]"/>
  <path d="M0 0Q70 54 152 0M152 0Q232 41 320 3" fill="none" stroke="white" stroke-opacity=".6"/>
  <g v-for="n in 7" :key="n" :transform="'translate('+(n*18)+' '+(27-(n-4)*(n-4)*1.53)+')'">
   <path d="M-6 0H6L0 12Z" :fill="n%2?'#ffc86c':palette[2]"/>
  </g>
  <g fill="#fff"><circle v-for="x in [169,193,220,274,302]" :key="x" :cx="x" :cy="(x*7)%23+1" r="2"/></g>
  <path d="M0 60Q54 41 125 58T249 57T320 52V64H0Z" :fill="palette[0]"/>
 </svg>
</template>
