<script setup lang="ts">
import type {Pin} from './localPins';
defineProps<{pin:Pin;pins:string[]}>();
defineEmits<{toggle:[key:string]}>();
</script>
<template>
 <button class="pin-button" type="button" :aria-label="pin.title+' 저장'" :aria-pressed="pins.includes(pin.key)" @click="$emit('toggle',pin.key)">
  {{ pins.includes(pin.key)?'★ 저장됨':'☆ 저장' }}
 </button>
</template>
