import {computed, nextTick, onMounted, onUnmounted, ref, type Ref} from 'vue';

export const TABS = [
  {id:'benefits', label:'혜택'},
  {id:'subscriptions', label:'청약'},
  {id:'groceries', label:'장보기'},
  {id:'festivals', label:'축제'},
  {id:'health', label:'보건소'},
] as const;
export type Tab = typeof TABS[number]['id'];

function tabFromHash(hash: string): Tab {
  if (/^#subscriptions\/\d{6,12}$/.test(hash)) return 'subscriptions';
  return TABS.find(t => '#'+t.id === hash)?.id ?? 'benefits';
}

export function useTabNavigation(chip: Ref<string>) {
  const base = import.meta.env.BASE_URL;
  const detail = location.pathname.slice(base.length).match(/^benefits\/([a-f0-9]{16})\/?$/);
  const route = ref(location.hash || (detail ? '#benefits/'+detail[1] : ''));
  const tab = ref<Tab>(tabFromHash(route.value));
  const sharedBenefit = computed(() => route.value.match(/^#benefits\/([a-f0-9]{16})$/)?.[1]);
  const sharedSub = computed(() => route.value.match(/^#subscriptions\/(\d{6,12})$/)?.[1]);

  function readRoute() {
    if (chip.value === 'saved') chip.value = 'all';
    route.value = location.hash;
    tab.value = tabFromHash(route.value);
  }
  function setTab(next: Tab, scroll = false) {
    const url = new URL(location.href);
    if (detail) url.pathname = base;
    url.hash = next === 'benefits' ? '' : next;
    if (url.href !== location.href) history.replaceState(history.state, '', url);
    readRoute();
    if (scroll) nextTick(() => document.getElementById('site-tabs')?.scrollIntoView({block:'start'}));
  }
  function tabKey(event: KeyboardEvent, index: number) {
    const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const next = TABS[(index + step + TABS.length) % TABS.length].id;
    setTab(next);
    nextTick(() => document.getElementById('tab-'+next)?.focus());
  }
  onMounted(() => window.addEventListener('hashchange', readRoute));
  onUnmounted(() => window.removeEventListener('hashchange', readRoute));
  return {tab, sharedBenefit, sharedSub, setTab, tabKey};
}
