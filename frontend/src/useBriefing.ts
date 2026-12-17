import { computed, onMounted, onUnmounted, ref, shallowRef, watchEffect } from 'vue';
import {festivalExpiry} from './festivals';
import { adapt, nextBriefingUpdate } from './benefits';

export function useBriefing() {
  const raw = shallowRef<unknown>();
  const now = ref(Date.now());
  const loading = ref(true);
  const error = ref('');
  let controller: AbortController | undefined;
  const data = computed(() => {
    if (raw.value === undefined) return null;
    try { return adapt(raw.value, now.value); }
    catch { return null; }
  });

  function refreshClock() { now.value = Date.now(); }
  watchEffect(cleanup => {
    let next = nextBriefingUpdate(data.value, now.value);
    const festivalEnd = festivalExpiry(raw.value);
    if (festivalEnd > now.value) next = Math.min(next, festivalEnd);
    const timer = setTimeout(refreshClock, Math.max(1, next - Date.now()));
    cleanup(() => clearTimeout(timer));
  });

  async function load() {
    controller?.abort();
    const request = new AbortController();
    controller = request;
    loading.value = true;
    error.value = '';
    raw.value = undefined;
    const timeout = setTimeout(() => request.abort(), 15000);
    const file = import.meta.env.MODE === 'cloudflare' ? 'screen.json' : 'briefing.json';
    try {
      const response = await fetch(import.meta.env.BASE_URL + file, {
        signal: request.signal, cache: 'no-store', credentials: 'omit',
      });
      if (!response.ok) throw new Error('HTTP');
      const body = await response.text();
      if (body.length > 2 * 1024 * 1024) throw new Error('Size');
      const parsed: unknown = JSON.parse(body);
      if (controller !== request) return;
      refreshClock();
      raw.value = parsed;
    } catch {
      if (controller === request) error.value = '공개 데이터를 불러오지 못했습니다';
    } finally {
      clearTimeout(timeout);
      if (controller === request) loading.value = false;
    }
  }
  onMounted(() => {
    void load();
    window.addEventListener('focus', refreshClock);
    window.addEventListener('pageshow', refreshClock);
    document.addEventListener('visibilitychange', refreshClock);
  });
  onUnmounted(() => {
    controller?.abort();
    window.removeEventListener('focus', refreshClock);
    window.removeEventListener('pageshow', refreshClock);
    document.removeEventListener('visibilitychange', refreshClock);
  });
  return {raw, now, data, loading, error, load};
}
