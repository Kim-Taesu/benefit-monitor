import {onMounted, onUnmounted, reactive, ref, watch} from 'vue';
import {filterUrl, readFilters} from './benefits';
import {initialInterests, loadInterests, saveInterests} from './preferences';
import {DISTRICTS} from './topics';

function pageFilters(search: string) {
  const value = readFilters(search);
  return {...value, category:'', region:DISTRICTS.includes(value.region) ? value.region : ''};
}

export function useBenefitFilters(store: Storage | null) {
  const filters = reactive(pageFilters(location.search));
  const initial = initialInterests(location.search, loadInterests(store));
  if (initial && DISTRICTS.includes(initial.region)) filters.region = initial.region;
  const chip = ref(filters.status === 'urgent' ? 'urgent' : 'all');
  const draft = ref(filters.q);
  let debounce: ReturnType<typeof setTimeout> | undefined;
  let navigating = false;

  function reset() {
    clearTimeout(debounce);
    chip.value = 'all';
    draft.value = '';
    Object.assign(filters, {...pageFilters(''), region:filters.region});
  }
  function pop() {
    const next = pageFilters(location.search);
    if (Object.entries(next).every(([key,value]) => filters[key as keyof typeof filters] === value)) return;
    navigating = true;
    clearTimeout(debounce);
    Object.assign(filters,next);
    draft.value = filters.q;
    queueMicrotask(() => navigating = false);
  }
  watch(draft, value => {
    clearTimeout(debounce);
    if (value !== filters.q) debounce = setTimeout(() => filters.q = value, 200);
  });
  watch(filters, () => {
    if (navigating) return;
    const url = filterUrl(new URL(location.href), filters);
    if (url.href !== location.href) history.pushState(null,'',url);
  });
  watch(chip, value => filters.status = value === 'urgent' ? 'urgent' : '');
  watch(() => filters.status, value => {
    if (value === 'urgent') chip.value = 'urgent';
    else if (chip.value === 'urgent') chip.value = 'all';
  });
  watch(() => filters.region, region => {
    if (!navigating) saveInterests(store, {region, category:''});
  });
  onMounted(() => {
    history.replaceState(null,'',filterUrl(new URL(location.href),filters));
    window.addEventListener('popstate',pop);
  });
  onUnmounted(() => {
    clearTimeout(debounce);
    window.removeEventListener('popstate',pop);
  });
  return {filters, chip, draft, reset};
}
