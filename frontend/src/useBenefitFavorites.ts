import {computed, nextTick, ref, type ComputedRef, type Ref} from 'vue';
import type {Benefit} from './benefits';
import {benefitKey, loadFavorites, saveFavorites, clearFavorites} from './favorites';

export function useBenefitFavorites(
  store: Storage | null,
  groups: ComputedRef<Benefit[][]>,
  chip: Ref<string>,
) {
  const favorites = ref(loadFavorites(store));
  const favoriteNotice = ref('');
  const related = computed(() => new Map(groups.value.flatMap(group =>
    group.map(item => [benefitKey(item), group] as const))));
  const savedKeys = computed(() => new Set(favorites.value));
  function favoriteOf(item: Benefit) {
    return related.value.get(benefitKey(item))?.find(i => savedKeys.value.has(benefitKey(i)));
  }
  const savedItems = computed(() => groups.value.map(group => group[0]).filter(favoriteOf));
  const unavailableFavorites = computed(() => favorites.value.filter(key => !related.value.has(key)).length);

  async function toggleFavorite(item: Benefit) {
    const id = benefitKey(item);
    const removing = !!favoriteOf(item);
    const next = removing
      ? favorites.value.filter(value => !related.value.get(id)?.some(i => benefitKey(i) === value))
      : [...favorites.value, id];
    if (!saveFavorites(store, next)) {
      favoriteNotice.value = '저장하지 못했습니다. 최대 200개 한도와 브라우저 저장소 설정을 확인하세요.';
      return;
    }
    favorites.value = next;
    favoriteNotice.value = removing ? '즐겨찾기에서 해제했습니다.' : '이 브라우저의 즐겨찾기에 저장했습니다.';
    if (removing && chip.value === 'saved') {
      await nextTick();
      document.getElementById('results')?.focus();
    }
  }
  function clearSaved() {
    if (clearFavorites(store)) {
      favorites.value = [];
      favoriteNotice.value = '이 브라우저의 즐겨찾기를 모두 해제했습니다.';
    } else {
      favoriteNotice.value = '즐겨찾기를 삭제하지 못했습니다. 브라우저 저장소 설정을 확인하세요.';
    }
  }
  return {favorites, favoriteNotice, related, favoriteOf, savedItems, unavailableFavorites, toggleFavorite, clearSaved};
}
