<script setup lang="ts">
import {ref,onMounted,onUnmounted} from 'vue';
type InstallPrompt=Event & {prompt:()=>Promise<unknown>};
const prompt=ref<InstallPrompt|null>(null);
function ready(e:Event){
 if(!('prompt' in e)||typeof e.prompt!=='function')return;
 e.preventDefault();
 prompt.value=e as InstallPrompt;
}
function clear(){prompt.value=null;}
async function install(){
 const request=prompt.value;
 clear();
 await request?.prompt();
}
onMounted(()=>{
 window.addEventListener('beforeinstallprompt',ready);
 window.addEventListener('appinstalled',clear);
});
onUnmounted(()=>{
 window.removeEventListener('beforeinstallprompt',ready);
 window.removeEventListener('appinstalled',clear);
});
</script>
<template>
 <button v-if="prompt" type="button" class="chip" @click="install">홈 화면에 설치</button>
</template>
