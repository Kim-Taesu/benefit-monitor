<script setup lang="ts">
import {ref} from 'vue';
const props=defineProps<{url:string;title:string}>();
const state=ref('');
async function share(){
 try{
  if(navigator.share){await navigator.share({title:props.title,url:props.url});state.value='';}
  else{await navigator.clipboard.writeText(props.url);state.value='링크를 복사했어요.';}
 }catch(e){if(!(e instanceof DOMException&&e.name==='AbortError'))state.value='주소를 직접 복사해 주세요.';}
}
</script>
<template>
 <button type="button" @click="share">공유<span class="sr-only"> · {{ title }}</span></button>
 <span v-if="state" role="status" class="fine-print">{{ state }}
  <input v-if="state.startsWith('주소')" aria-label="공유 주소" :value="url" readonly @focus="($event.target as HTMLInputElement).select()">
 </span>
</template>
