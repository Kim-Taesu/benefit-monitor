<script setup lang="ts">
import InstallApp from './InstallApp.vue';
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue';
import {festivalPin,healthPin,readPins,writePins} from './localPins';
import PinButton from './PinButton.vue';
import CalendarLink from './CalendarLink.vue';
import BenefitCard from './BenefitCard.vue';
import FestivalSection from './FestivalSection.vue';
import HealthSection from './HealthSection.vue';
import GrocerySection from './GrocerySection.vue';
import {spotlight,readWatches,writeWatches,changed} from './subscriptionTools';
import SubscriptionSection from './SubscriptionSection.vue';
import {parseSubscriptions,CALENDAR_PAGE,badge as subBadge,kstDate} from './subscriptions';
import {parseGroceries,parsePick,parseBaselines,parseDiscounts,featuredRows} from './groceries';
import {parseFestivals} from './festivals';
import {parseHealth} from './health';
import {parseTabChecks} from './checks';
import {DISTRICTS,isSeoulCandidate,matchesHome,topicsFor,TOPIC_ICONS,TOPIC_ICON_FALLBACK,MAJOR_TOPIC_COUNT} from './topics';
import {parseBenefitPick,parseSubscriptionPick} from './picks';
import {loadVisit,saveVisit,clearVisit,nextVisit,visitKey} from './visit';
import type {Visit} from './visit';
// 탭(2026-11-10): 혜택·장보기·축제, 2026-11-11 보건소 추가. 주소의 #groceries·#festivals·#health로 바로 열고, 바꿀 때 검색 조건은 그대로 둔다.
type Tab='benefits'|'subscriptions'|'groceries'|'festivals'|'health';
const TABS:{id:Tab;label:string}[]=[{id:'benefits',label:'혜택'},{id:'subscriptions',label:'청약'},{id:'groceries',label:'장보기'},{id:'festivals',label:'축제'},{id:'health',label:'보건소'}];
const tabFromHash=(hash:string):Tab=>/^#subscriptions(?:\/\d{6,12})?$/.test(hash)?'subscriptions':hash==='#groceries'?'groceries':hash==='#festivals'?'festivals':hash==='#health'?'health':'benefits';
const initialDetail=location.pathname.slice(import.meta.env.BASE_URL.length).match(/^benefits\/([a-f0-9]{16})\/?$/);
const route=ref(location.hash||(initialDetail?'#benefits/'+initialDetail[1]:''));
const sharedBenefit=computed(()=>route.value.match(/^#benefits\/([a-f0-9]{16})$/)?.[1]);
const sharedSub=computed(()=>route.value.match(/^#subscriptions\/(\d{6,12})$/)?.[1]);
function readRoute(){
 if(chip.value==='saved')chip.value='all';
 route.value=location.hash;
 tab.value=tabFromHash(route.value);
}
onMounted(()=>window.addEventListener('hashchange',readRoute));
onUnmounted(()=>window.removeEventListener('hashchange',readRoute));
const tab=ref<Tab>(tabFromHash(location.hash));
function setTab(next:Tab,scroll=true){
 if(chip.value==='saved')chip.value='all';
 tab.value=next;
 const url=new URL(location.href);if(initialDetail)url.pathname=import.meta.env.BASE_URL;url.hash=next==='benefits'?'':next;
 if(url.href!==location.href)history.replaceState(history.state,'',url);
 route.value=url.hash;
 if(scroll)nextTick(()=>window.scrollTo({top:0,behavior:'instant'}));
}
function tabKey(event:KeyboardEvent,index:number){
 const step=event.key==='ArrowRight'?1:event.key==='ArrowLeft'?-1:0;if(!step)return;
 event.preventDefault();const next=TABS[(index+step+TABS.length)%TABS.length].id;setTab(next);
 nextTick(()=>document.getElementById('tab-'+next)?.focus());
}
import type {Benefit} from './benefits';
import {benefitKey,loadFavorites,saveFavorites,clearFavorites} from './favorites';
import {loadInterests,saveInterests,clearInterests,initialInterests} from './preferences';
import { attentionRank, isExhibition, groupBenefits, adapt, select, timing, coverageLabels, readFilters, filterUrl, formatDate, updatedLabel, minutesLabel, kstDay, monthDay } from './benefits';
const raw=ref<unknown>(undefined),loading=ref(true),error=ref(''),now=ref(Date.now());
// Parsed once per minute, not on every 1-second tick. Rounding down stays within the 5-minute
// future tolerance, so data collected minutes ago is not mistaken for future data (an hour key did that).
const groceryMinute=computed(()=>Math.floor(now.value/60000)*60000);
const groceries=computed(()=>parseGroceries(raw.value,groceryMinute.value));
const basket=computed(()=>parseBaselines(raw.value,groceryMinute.value));
const discounts=computed(()=>parseDiscounts(raw.value,groceryMinute.value));
const groceryPick=computed(()=>groceries.value?parsePick(raw.value,groceries.value):null);
// 서울·경기 청약 일정(2026-11-17): 혜택과 같은 레벨의 '청약' 탭(#subscriptions).
const subs=computed(()=>parseSubscriptions(raw.value,groceryMinute.value));
const subsPick=computed(()=>subs.value?parseSubscriptionPick(raw.value,subs.value):null);
function pageFilters(search:string){const value=readFilters(search);return {...value,category:'',region:DISTRICTS.includes(value.region)?value.region:''};}
const filters=reactive(pageFilters(location.search));
let localStore:Storage|null=null;
try{localStore=window.localStorage;}catch{/* Storage may be unavailable in private/restricted contexts. */}
// 2026-11-15 개편으로 없앤 개인화 설정·행동 기록은 남겨 두지 않고 지운다.
try{localStore?.removeItem('benefit-monitor:beta:v1');}catch{/* 지우지 못해도 화면은 그대로 쓴다. */}
// 한 줄 필터: 전체·곧 끝남·새로 올라옴·추천·저장한 것·주제(t:<id>) 가운데 하나만 고른다.
const chip=ref<string>(filters.status==='urgent'?'urgent':'all'),showTopics=ref(false);
const watches=ref(readWatches(localStore));
const watchChanges=computed(()=>subs.value?.items.filter(i=>changed(i,watches.value[i.id])).length||0);
const favorites=ref(loadFavorites(localStore)),favoriteNotice=ref('');
async function toggleFavorite(item:Benefit){
 const id=benefitKey(item),removing=!!favoriteOf(item);
 const next=removing?favorites.value.filter(value=>!related.value.get(id)?.some(i=>benefitKey(i)===value)):[...favorites.value,id];
 if(!saveFavorites(localStore,next)){favoriteNotice.value='저장하지 못했습니다. 최대 200개 한도와 브라우저 저장소 설정을 확인하세요.';return;}
 favorites.value=next;favoriteNotice.value=removing?'즐겨찾기에서 해제했습니다.':'이 브라우저의 즐겨찾기에 저장했습니다.';
 if(removing&&chip.value==='saved'){await nextTick();document.getElementById('results')?.focus();}
}
function clearSaved(){
 if(clearFavorites(localStore)){favorites.value=[];favoriteNotice.value='이 브라우저의 즐겨찾기를 모두 해제했습니다.';}
 else favoriteNotice.value='즐겨찾기를 삭제하지 못했습니다. 브라우저 저장소 설정을 확인하세요.';
}
const pins=ref(readPins(localStore));
const pinMessage=ref('');
function updatePins(keys:string[]){
 if(!writePins(localStore,keys)){pinMessage.value='저장하지 못했습니다. 브라우저 저장 설정과 200개 한도를 확인하세요.';return;}
 pins.value=keys;
 pinMessage.value='';
}
function togglePin(key:string){
 updatePins(pins.value.includes(key)?pins.value.filter(k=>k!==key):[...pins.value,key]);
}
const savedScope=ref<'all'|'benefits'|'subscriptions'|'places'>('all');
const inSaved=computed(()=>tab.value==='benefits'&&chip.value==='saved'&&!sharedBenefit.value);
const savedSubs=computed(()=>{
 const rows=(subs.value?.items||[]).filter(i=>watches.value[i.id]);
 return rows.map(item=>({item,change:changed(item,watches.value[item.id]),badge:subBadge(item,kstDate(groceryMinute.value))}))
  .sort((a,b)=>Number(!!b.change)-Number(!!a.change)||a.item.steps.at(-1)!.end.localeCompare(b.item.steps.at(-1)!.end));
});
const watchCount=computed(()=>Object.keys(watches.value).length);
const savedCount=computed(()=>savedItems.value.length+unavailableFavorites.value+watchCount.value+pins.value.length);
function toggleSaved(){
 const close=inSaved.value;
 favoriteNotice.value='';
 reset();
 savedScope.value='all';
 setTab('benefits',false);
 if(!close)chip.value='saved';
 nextTick(()=>{
  const el=document.getElementById(close?'site-tabs':'results');
  if(!close)el?.focus({preventScroll:true});
  else document.getElementById('tab-benefits')?.focus({preventScroll:true});
  if(close)window.scrollTo({top:0,behavior:'instant'});
  else el?.scrollIntoView({block:'start'});
 });
}
const showTiming=ref(false);
// 내 지역: 주소의 조건이 먼저이고, 없으면 이 브라우저에 기억한 구를 쓴다. 바꾸면 바로 기억한다.
const initial=initialInterests(location.search,loadInterests(localStore));
if(initial)Object.assign(filters,{region:DISTRICTS.includes(initial.region)?initial.region:'',category:''});
const storageNotice=ref('');
function forgetAll(){
 watches.value={};
 pins.value=[];pinMessage.value='';
 const ok=[writePins(localStore,[]),writeWatches(localStore,{}),clearFavorites(localStore),clearInterests(localStore),clearVisit(localStore)].every(Boolean);
 favorites.value=[];visit.value=null;if(['saved','new','related','closing'].includes(chip.value))chip.value='all';
 storageNotice.value=ok?'이 브라우저에 저장한 즐겨찾기·관심 청약·축제·보건소·내 지역·방문 기록을 지웠습니다.':'일부를 지우지 못했습니다. 브라우저 사이트 데이터를 삭제해 주세요.';
}
const draft=ref(filters.q);let debounce:ReturnType<typeof setTimeout>|undefined;
let interval:ReturnType<typeof setInterval>|undefined;let controller:AbortController|undefined;let navigation=false;
const data=computed(()=>{if(raw.value===undefined)return null;try{return adapt(raw.value,now.value);}catch{return null;}});
const validItems=computed(()=>(data.value?.items||[]).filter(isSeoulCandidate));
const groups=computed(()=>{
 // 추천 문장을 다른 원문에 옮기지 않고 해당 URL을 대표로 삼는다.
 const picked=new Set(parseBenefitPick(raw.value,validItems.value)?.picks.map(p=>benefitKey(p.item)));
 return groupBenefits(validItems.value,picked);
});
const all=computed(()=>groups.value.map(group=>group[0]));
const related=computed(()=>new Map(groups.value.flatMap(group=>group.map(item=>[benefitKey(item),group] as const))));
function favoriteOf(item:Benefit){
 return related.value.get(benefitKey(item))?.find(i=>favorites.value.includes(benefitKey(i)));
}
const pool=computed(()=>all.value.filter(item=>matchesHome(item,filters.region)));
const homeSub=computed(()=>{
 const items=subs.value?.items||[];
 const saved=items.filter(i=>watches.value[i.id]);
 const day=kstDate(groceryMinute.value);
 const featured=spotlight(saved.length?saved:items,day,filters.region);
 if(!featured)return null;
 return {item:featured.item,label:saved.length?'관심 청약':'이번 주 주목할 청약',timing:subBadge(featured.item,day).text};
});
const savedItems=computed(()=>all.value.filter(favoriteOf));
const savedCategories=computed(()=>new Set(savedItems.value.map(i=>i.category).filter(c=>c!=='기타')));
const relatedFresh=computed(()=>pool.value.filter(i=>isFresh(i)&&!favoriteOf(i)&&savedCategories.value.has(i.category)));
const savedClosing=computed(()=>savedItems.value.filter(isUrgent));
const dueThisWeek=computed(()=>savedClosing.value.flatMap(i=>i.deadline_at?[{title:'신청 마감 · '+i.title,link:i.url,when:Date.parse(i.deadline_at)}]:[]));
const unavailableFavorites=computed(()=>favorites.value.filter(key=>!related.value.has(key)).length);
const regions=DISTRICTS;
const isUrgent=(item:Benefit)=>timing(item,now.value).urgent;
const urgent=computed(()=>pool.value.filter(isUrgent).length);
// 이번 주 추천: 줄마다 카드에 붙이고, 요약 문장은 목록 위에 한 번 보인다.
const benefitPick=computed(()=>parseBenefitPick(raw.value,all.value));
const pickOf=computed(()=>new Map((benefitPick.value?.picks||[]).map(p=>[benefitKey(p.item),{source:benefitPick.value!.source,line:p.line}])));
const freeItems=computed(()=>pool.value.filter(i=>i.fee_status==='free'));
const exhibitions=computed(()=>pool.value.filter(isExhibition));
const picked=computed(()=>pool.value.filter(item=>pickOf.value.has(benefitKey(item))).length);
// 방문 기록은 유효한 목록을 처음 받았을 때 한 번만 갱신한다.
const visit=ref<Visit|null>(null);let visitDone=false;
watch(data,value=>{
 if(visitDone||value?.state!=='partial')return;visitDone=true;
 const next=nextVisit(loadVisit(localStore,now.value),validItems.value.map(visitKey),now.value);
 saveVisit(localStore,next.record);visit.value=next;
});
// 대표 원문만 바뀐 행사는 새 혜택으로 다시 표시하지 않는다.
const isFresh=(item:Benefit)=>(related.value.get(benefitKey(item))??[item]).every(row=>visit.value?.fresh.has(visitKey(row)));
const freshCount=computed(()=>pool.value.filter(isFresh).length);
const showIntro=computed(()=>Boolean(visit.value?.first&&!visit.value.record.introClosed));
function closeIntro(){if(!visit.value)return;visit.value={...visit.value,record:{...visit.value.record,introClosed:true}};saveVisit(localStore,visit.value.record);}
const since=computed(()=>{const at=visit.value?.previousAt;if(!at)return '';const d=new Date(at+9*3600000);return `${d.getUTCMonth()+1}월 ${d.getUTCDate()}일`;});
function goChip(value:string){setTab('benefits');chip.value=value;}
const topics=computed(()=>topicsFor(raw.value,pool.value,groceryMinute.value));
const majorTopics=computed(()=>topics.value.filter(t=>t.items.length>=MAJOR_TOPIC_COUNT));
const minorTopics=computed(()=>topics.value.filter(t=>t.items.length<MAJOR_TOPIC_COUNT));
const selectedTopic=computed(()=>chip.value.startsWith('t:')?topics.value.find(t=>'t:'+t.id===chip.value)||null:null);
const topicLabel=(t:{id:keyof typeof TOPIC_ICONS;title:string})=>(TOPIC_ICONS[t.id]||TOPIC_ICON_FALLBACK)+' '+t.title;
function foldTopics(){showTopics.value=false;if(minorTopics.value.some(t=>'t:'+t.id===chip.value))chip.value='all';}
const targetBenefit=computed(()=>sharedBenefit.value?groups.value.flat().find(i=>visitKey(i)===sharedBenefit.value):undefined);
const results=computed(()=>{
 if(targetBenefit.value)return [targetBenefit.value];
 if(inSaved.value&&['subscriptions','places'].includes(savedScope.value))return [];
 const c=chip.value,keys=selectedTopic.value?new Set(selectedTopic.value.items.map(benefitKey)):null;
 const base=c==='free'?freeItems.value:c==='exhibitions'?exhibitions.value:c==='related'?relatedFresh.value:c==='closing'?savedClosing.value:c==='saved'?savedItems.value:c==='new'?pool.value.filter(isFresh):c==='pick'?pool.value.filter(item=>pickOf.value.has(benefitKey(item))):keys?pool.value.filter(item=>keys.has(benefitKey(item))):pool.value;
 const search={...filters,region:'',category:''};
 const sorted=select(base,search,now.value);
 if(filters.region&&!active.value)sorted.sort((a,b)=>Number(b.districts.length===1)-Number(a.districts.length===1));
 const lead=primaryPick.value;
 if(!lead)return sorted;
 // 오늘 마감·시작하는 일반 항목도 주간 추천 뒤에 가려지지 않게 한다.
 const ranked=[lead,...sorted.filter(i=>benefitKey(i)!==benefitKey(lead))];
 const priority=(i:Benefit)=>filters.region&&i.districts.length!==1?3:Math.min(2,attentionRank(i,now.value,false));
 return ranked.sort((a,b)=>priority(a)-priority(b));
});
// Collection/publication time differs from human approval time.
const updated=computed(()=>data.value?.sourceReportAt||data.value?.generatedAt||null);
const failed=computed(()=>data.value?.sources.filter(s=>s.status==='failed').length||0);
const active=computed(()=>Boolean(filters.q||filters.status||filters.sort!=='deadline'||chip.value!=='all'));
const primaryPick=computed(()=>{
 if(sharedBenefit.value||active.value||draft.value)return null;
 const keys=new Set(pool.value.map(benefitKey));
 const picks=benefitPick.value?.picks.filter(p=>keys.has(benefitKey(p.item)))??[];
 const local=filters.region&&pool.value.some(i=>i.districts.length===1);
 const eligible=picks.filter(p=>!local||p.item.districts.length===1);
 const rank=(i:Benefit)=>attentionRank(i,now.value,isFresh(i));
 return eligible.sort((a,b)=>rank(a.item)-rank(b.item))[0]?.item??null;
});
const heading=computed(()=>selectedTopic.value?selectedTopic.value.title:({free:'무료 혜택',exhibitions:'전시회',related:'저장한 분야의 새 혜택',closing:'곧 끝나는 저장 혜택',urgent:'곧 끝나는 혜택',saved:'저장한 혜택',new:'새로 올라온 혜택',pick:'이번 주 추천 혜택'} as Record<string,string>)[chip.value]||'발견한 혜택');
const state=computed(()=>error.value?'load_error':raw.value!==undefined&&!data.value?'invalid':data.value?.state||'loading');
const notices:Record<string,{title:string;body:string}>={
 load_error:{title:'공개 데이터를 불러오지 못했습니다',body:'연결 상태를 확인한 뒤 다시 시도하세요. 이전 자료를 현재 혜택으로 대신 표시하지 않습니다.'},
 invalid:{title:'공개 데이터 확인이 필요합니다',body:'데이터 형식 또는 기준 시각을 확인할 수 없어 혜택을 표시하지 않았습니다.'},
 collection_failed:{title:'이번 수집을 완료하지 못했습니다',body:'수집 실패 또는 연결 미완료 상태입니다. 유효한 최신 목록을 확인할 수 없습니다.'},
 awaiting_verification:{title:'검증된 공개 혜택을 준비하고 있어요',body:'공개 승인된 검증 항목이 아직 없습니다. 실제 혜택이 없다는 뜻은 아닙니다.'},
};
const notice=computed(()=>notices[state.value]);
// 갱신 안내(2026-11-20): 오늘 갱신 전이면 이전 목록 기준임을, 갱신됐으면 준비에 걸린 시간을 한 줄로 보여 준다.
const clock=(iso:string)=>new Date(Date.parse(iso)+9*3600000).toISOString().slice(11,16);
const refresh=computed(()=>{
 const d=data.value;if(!d||d.state==='collection_failed')return null;
 const t=d.timing;
 const steps=t?[`크롤링 ${minutesLabel(t.crawlSeconds)}`,`AI 생각 ${minutesLabel(t.aiSeconds)}`,...(t.publishSeconds===null?[]:[`게시 ${minutesLabel(t.publishSeconds)}`])]:[];
 const span=t?`${clock(t.startedAt)} 시작${t.publishedAt?` → ${clock(t.publishedAt)} 공개`:''}`:'';
 if(d.carriedOver)return {kind:'carried',text:`새 데이터를 준비하는 중이라 ${updated.value?updatedLabel(updated.value,now.value).replace(/ 갱신$/,''):'이전'} 기준 목록을 보여 드려요. 끝난 항목은 빼고 보여 드려요.`,steps:[],span:''};
 const at=t?Date.parse(t.publishedAt||t.startedAt):NaN;
 return t?{kind:'timing',text:`${kstDay(at)===kstDay(now.value)?'오늘':monthDay(at)} 데이터 준비`,steps,span}:null;
});
// 탭 옆 건수. 각 탭이 처음 보여 주는 목록의 건수와 같다.
// 탭 숫자는 화면에 기본으로 보이는 건수: 접은 행정 공지와 취소·연기 축제는 뺀다(2026-11-20).
const checks=computed(()=>parseTabChecks(raw.value));
const festivals=computed(()=>parseFestivals(raw.value,groceryMinute.value)?.items.filter(i=>checks.value.festivals.get(i.id)?.note!=='cancelled'));
const healthRows=computed(()=>parseHealth(raw.value,groceryMinute.value)?.items.filter(i=>!checks.value.notices.has(i.url)));
const livePins=computed(()=>[...(festivals.value??[]).map(festivalPin),...(healthRows.value??[]).map(healthPin)]);
const savedPins=computed(()=>livePins.value.filter(i=>pins.value.includes(i.key)));
const localFestival=computed(()=>festivals.value?.find(i=>filters.region&&i.region.includes(filters.region))??festivals.value?.find(i=>i.province==='서울특별시')??festivals.value?.[0]);
const localHealth=computed(()=>healthRows.value?.find(i=>i.hint&&!/종료|마감/.test(i.title)&&(!filters.region||i.district===filters.region)));
const groceryToday=computed(()=>groceryPick.value?.picks[0]?.row);
const showBrief=computed(()=>!active.value&&!draft.value&&!sharedBenefit.value&&state.value==='partial'&&
 Boolean(showIntro.value||homeSub.value&&!watchChanges.value||localFestival.value||localHealth.value||groceryToday.value));
const counts=computed<Record<Tab,number|null>>(()=>({benefits:all.value.length,subscriptions:subs.value?.items.length??null,groceries:groceries.value?featuredRows(groceries.value.rows).length:null,festivals:festivals.value?.length??null,health:healthRows.value?.length??null}));
// 보건소 탭의 지역은 내 지역과 함께 움직인다. 서울 25개 구가 아닌 곳(성남시)은 그 탭 안에서만 쓴다.
const healthDistrict=ref(filters.region);
watch(()=>filters.region,value=>{healthDistrict.value=value;});
watch(healthDistrict,value=>{if(value===''||DISTRICTS.includes(value))filters.region=value;});
const statusIcon:Record<string,string>={failed:'⚠️ ',not_connected:'🔌 '};
async function load(){
 controller?.abort();const request=new AbortController();controller=request;loading.value=true;error.value='';raw.value=undefined;
 const timeout=setTimeout(()=>request.abort(),15000);
 const file=import.meta.env.MODE==='cloudflare'?'screen.json':'briefing.json';
 try{const response=await fetch(import.meta.env.BASE_URL+file,{signal:request.signal,cache:'no-store',credentials:'omit'});if(!response.ok)throw new Error('HTTP');const body=await response.text();if(body.length>2*1024*1024)throw new Error('Size');const parsed:unknown=JSON.parse(body);if(controller!==request)return;raw.value=parsed;now.value=Date.now();}
 catch{if(controller===request)error.value='공개 데이터를 불러오지 못했습니다';}
 finally{clearTimeout(timeout);if(controller===request)loading.value=false;}
}
// 초기화는 검색·필터만 되돌린다. 기억해 둔 내 지역은 그대로 둔다.
function reset(){chip.value='all';clearTimeout(debounce);draft.value='';Object.assign(filters,{...pageFilters(''),region:filters.region});}
function pop(){const next=pageFilters(location.search);if(Object.entries(next).every(([key,value])=>filters[key as keyof typeof filters]===value))return;navigation=true;clearTimeout(debounce);Object.assign(filters,pageFilters(location.search));draft.value=filters.q;queueMicrotask(()=>navigation=false);}
function tick(){now.value=Date.now();}
watch(draft,value=>{clearTimeout(debounce);if(value===filters.q)return;debounce=setTimeout(()=>filters.q=value,200);});
watch(filters,()=>{if(navigation)return;const url=filterUrl(new URL(location.href),filters);if(url.href!==location.href)history.pushState(null,'',url);});
watch(chip,value=>{filters.status=value==='urgent'?'urgent':'';});
watch(()=>filters.status,value=>{if(value==='urgent')chip.value='urgent';else if(chip.value==='urgent')chip.value='all';});
watch(()=>filters.region,value=>{if(!navigation)saveInterests(localStore,{region:value,category:''});});
watch(topics,()=>{if(chip.value.startsWith('t:')&&!selectedTopic.value&&!loading.value)chip.value='all';});
onMounted(()=>{history.replaceState(null,'',filterUrl(new URL(location.href),filters));void load();interval=setInterval(tick,1000);window.addEventListener('popstate',pop);window.addEventListener('focus',tick);document.addEventListener('visibilitychange',tick);});
onUnmounted(()=>{controller?.abort();clearInterval(interval);clearTimeout(debounce);window.removeEventListener('popstate',pop);window.removeEventListener('focus',tick);document.removeEventListener('visibilitychange',tick);});
</script>
<template>
  <a class="skip-link" href="#results">혜택 목록으로 건너뛰기</a>
  <header class="site-header"><div class="header-inner"><a class="brand" href="./" aria-label="Benefit Monitor 홈"><svg class="brand-mark" viewBox="0 0 40 40" aria-hidden="true" fill="none" stroke-width="3.4" stroke-linecap="round"><path d="M7 10v12" stroke="white"/><circle cx="12" cy="22" r="5" stroke="white"/><path d="M21 27v-7a3.3 3.3 0 0 1 6.6 0v7-7a3.3 3.3 0 0 1 6.6 0v7" stroke="#b4f0d7"/></svg>Benefit Monitor</a><button v-if="!loading&&updated&&refresh?.kind==='timing'" class="updated timing-toggle" :aria-expanded="showTiming" @click="showTiming=!showTiming">{{ updatedLabel(updated,now) }} {{ showTiming?'▴':'▾' }}</button><span v-else-if="!loading&&updated" class="updated">{{ updatedLabel(updated,now) }}</span><button type="button" class="saved-button" :aria-pressed="inSaved" @click="toggleSaved"><span aria-hidden="true">{{ inSaved?'★':'☆' }}</span> 저장함 <b>{{ savedCount }}</b></button></div></header>
  <main class="container">
    <h1 id="hero-title" class="sr-only">Benefit Monitor · 서울 생활 혜택</h1>
    <p v-if="since&&tab==='benefits'&&!sharedBenefit&&!inSaved&&state==='partial'" class="since">
      <span>{{ since }} 방문 이후{{ freshCount?'':' 새 혜택 없음' }}</span>
      <button v-if="freshCount" type="button" class="chip" @click="goChip('new')">새 혜택<small>{{ freshCount }}</small></button>
      <button v-if="urgent" type="button" class="chip" @click="goChip('urgent')">현재 마감 임박<small>{{ urgent }}</small></button>
    </p>
    <p v-if="!loading&&refresh&&(refresh.kind==='carried'||showTiming)" class="refresh-line" :class="'refresh-'+refresh.kind" role="status"><span aria-hidden="true">{{ refresh.kind==='carried'?'⏳':'⏱' }}</span> <span>{{ refresh.text+(refresh.span?' ':'') }}</span><span v-if="refresh.span" class="refresh-span">{{ refresh.span }}</span><template v-if="refresh.steps.length"> · <span v-for="(step,n) in refresh.steps" :key="step" class="refresh-step">{{ step }}<template v-if="n<refresh.steps.length-1"> · </template></span></template></p>
    <p v-if="pinMessage" role="alert">{{ pinMessage }}</p>
    <nav id="site-tabs" class="site-tabs" aria-label="보기 전환"><div role="tablist"><button v-for="(t,n) in TABS" :id="'tab-'+t.id" :key="t.id" type="button" role="tab" :aria-selected="tab===t.id" :aria-controls="'panel-'+t.id" :tabindex="tab===t.id?0:-1" @click="setTab(t.id)" @keydown="tabKey($event,n)">{{ t.label }}<span v-if="!loading&&counts[t.id]!==null" class="tab-count">{{ counts[t.id] }}</span></button></div></nav>
    <div id="panel-benefits" v-show="tab==='benefits'" role="tabpanel" aria-labelledby="tab-benefits" class="panel">
    <p v-if="sharedBenefit&&!loading" role="status">{{ targetBenefit?'공유받은 혜택':'공유받은 혜택의 유효성을 확인할 수 없어요.' }} <button @click="setTab('benefits',true)">목록으로</button></p>
    <section v-if="!targetBenefit&&!inSaved" class="tools" aria-label="혜택 검색 및 필터">
      <div class="field grow"><label for="search">검색</label><input id="search" v-model="draft" type="search" maxlength="200" placeholder="혜택, 기관, 지역" autocomplete="off" aria-controls="results"></div>
      <div class="field"><label for="region">내 지역</label><select id="region" v-model="filters.region"><option value="">서울 전체</option><option v-for="region in regions" :key="region">{{ region }}</option></select></div>
      <div class="field"><label for="sort">정렬</label><select id="sort" v-model="filters.sort"><option value="deadline">곧 끝나는 순</option><option value="verified">최근 확인 순</option><option value="title">이름 순</option></select></div>
    </section>
    <div v-if="!targetBenefit&&!inSaved" class="chips" role="group" aria-label="혜택 고르기">
      <button type="button" class="chip" :aria-pressed="chip==='all'" @click="chip='all'">전체<small>{{ pool.length }}</small></button>
      <button type="button" class="chip" :aria-pressed="chip==='urgent'" @click="chip=chip==='urgent'?'all':'urgent'">곧 끝남<small>{{ urgent }}</small></button>
      <button type="button" class="chip" :aria-pressed="chip==='free'" @click="chip=chip==='free'?'all':'free'">무료만<small>{{ freeItems.length }}</small></button>
      <button v-if="since&&freshCount" type="button" class="chip" :aria-pressed="chip==='new'" @click="chip=chip==='new'?'all':'new'">새로 올라옴<small>{{ freshCount }}</small></button>
      <button v-if="picked" type="button" class="chip" :aria-pressed="chip==='pick'" @click="chip=chip==='pick'?'all':'pick'">이번 주 추천<small>{{ picked }}</small></button>
      <button v-if="savedCount" type="button" class="chip" @click="toggleSaved">저장한 것<small>{{ savedCount }}</small></button>
      <button v-if="exhibitions.length || chip==='exhibitions'" type="button" class="chip" :aria-pressed="chip==='exhibitions'" aria-controls="results" @click="chip=chip==='exhibitions'?'all':'exhibitions'">전시회<small>{{ exhibitions.length }}</small></button>
      <button v-for="t in majorTopics" :key="t.id" type="button" class="chip topic-chip" :data-topic="t.id" :aria-pressed="chip==='t:'+t.id" aria-controls="results" @click="chip=chip==='t:'+t.id?'all':'t:'+t.id">{{ topicLabel(t) }}<small>{{ t.items.length }}</small></button>
      <button v-if="minorTopics.length&&!showTopics" type="button" class="chip" aria-expanded="false" @click="showTopics=true">주제 더보기<small>{{ minorTopics.length }}</small></button>
      <template v-if="showTopics"><button v-for="t in minorTopics" :key="t.id" type="button" class="chip topic-chip" :data-topic="t.id" :aria-pressed="chip==='t:'+t.id" aria-controls="results" @click="chip=chip==='t:'+t.id?'all':'t:'+t.id">{{ topicLabel(t) }}<small>{{ t.items.length }}</small></button><button v-if="minorTopics.length" type="button" class="chip" aria-expanded="true" @click="foldTopics">주제 접기</button></template>
      <button v-if="active" class="reset" type="button" @click="reset">필터 초기화</button>
    </div>
    <p v-if="filters.region&&!inSaved&&!sharedBenefit" class="region-hint">{{ filters.region }} 혜택과 서울·전국 공통 혜택을 함께 보여줘요. 지역은 안내 범위이며 개인 자격을 보장하지 않습니다.</p>

    <div v-if="!inSaved&&!sharedBenefit&&(savedClosing.length||relatedFresh.length||['related','closing'].includes(chip))" class="chips" role="group" aria-label="저장한 혜택 소식">
      <button v-if="savedClosing.length||chip==='closing'" class="chip" :aria-pressed="chip==='closing'" @click="chip=chip==='closing'?'all':'closing'">저장한 혜택 중 곧 끝남 <small>{{ savedClosing.length }}</small></button>
      <button v-if="relatedFresh.length||chip==='related'" class="chip" :aria-pressed="chip==='related'" @click="chip=chip==='related'?'all':'related'">저장한 분야의 새 혜택 <small>{{ relatedFresh.length }}</small></button>
    </div>
    <button v-if="watchChanges&&!inSaved&&!sharedBenefit&&!active" type="button" class="chip" @click="toggleSaved();savedScope='subscriptions'">관심 청약 변경 {{ watchChanges }}건 확인</button>
    <div v-if="loading" class="notice" role="status"><span class="status-dot" aria-hidden="true"></span><div><strong>공개 데이터를 확인하고 있어요</strong><p>검증 시각과 표시기한을 함께 확인합니다.</p></div></div>
    <div v-else-if="notice" class="notice warning" role="status"><span aria-hidden="true">!</span><div><strong>{{ notice.title }}</strong><p>{{ notice.body }}</p><button type="button" @click="load">다시 불러오기</button></div></div>
    <section id="results" class="results" aria-labelledby="results-title" tabindex="-1" :aria-busy="loading">
      <h2 id="results-title" :class="{'sr-only':!inSaved}">{{ inSaved?'내 저장함':heading }} <span aria-live="polite" aria-atomic="true">{{ inSaved?savedCount:results.length }}건</span></h2>
      <template v-if="inSaved">
        <div class="chips" role="group" aria-label="저장함 분류">
          <button class="chip" :aria-pressed="savedScope==='all'" @click="savedScope='all'">전체 {{ savedCount }}</button>
          <button class="chip" :aria-pressed="savedScope==='benefits'" @click="savedScope='benefits'">혜택 {{ savedCount-watchCount-pins.length }}</button>
          <button class="chip" :aria-pressed="savedScope==='subscriptions'" @click="savedScope='subscriptions'">청약 {{ watchCount }}</button>
          <button v-if="pins.length||savedScope==='places'" class="chip" :aria-pressed="savedScope==='places'" @click="savedScope='places'">축제·보건소 {{ pins.length }}</button>
          <button class="link-button" @click="toggleSaved">목록으로</button>
        </div>
        <p class="fine-print">이 브라우저에만 저장돼요. <span v-if="savedClosing.length"> · 혜택 마감 임박 {{ savedClosing.length }}건</span><span v-if="watchChanges"> · 청약 변경 {{ watchChanges }}건</span></p>
        <CalendarLink v-if="savedScope==='all'||savedScope==='benefits'" :rows="dueThisWeek" :now="now"/>
        <p v-if="unavailableFavorites||watchCount>savedSubs.length" class="fine-print">현재 유효성을 확인할 수 없는 저장 항목 {{ unavailableFavorites+watchCount-savedSubs.length }}건 · 종료 여부는 미확인입니다.</p>
        <div v-if="savedScope==='all'||savedScope==='places'" class="saved-places">
          <div class="saved-place" v-for="pin in savedPins" :key="pin.key">
            <a :href="pin.url" target="_blank" rel="noopener noreferrer"><small>{{ pin.kind }} · {{ pin.detail }}</small>{{ pin.title }} ↗</a>
            <PinButton :pin="pin" :pins="pins" @toggle="togglePin" />
          </div>
          <p v-if="savedPins.length<pins.length">지금 확인할 수 없는 축제·공지 {{ pins.length-savedPins.length }}건 <button class="link-button" @click="updatePins(savedPins.map(i=>i.key))">미확인 항목 지우기</button></p>
        </div>
        <div v-if="(savedScope==='subscriptions'||savedScope==='all')&&savedSubs.length" class="saved-subs">
          <a v-for="row in savedSubs" :key="row.item.id" :href="'#subscriptions/'+row.item.id">
            <small :class="{alert:row.change||row.badge.tone==='urgent'}">{{ row.change?row.change+' 변경 · ':'' }}{{ row.badge.text }}</small>
            <strong>{{ row.item.name }} →</strong>
          </a>
        </div>
        <p v-if="(savedScope==='all'||savedScope==='benefits')&&favorites.length" class="fine-print">저장한 혜택 · {{ savedItems.length }}건 표시 <button type="button" class="link-button" @click="clearSaved">즐겨찾기 모두 해제</button></p>
      </template>
      <p role="status" aria-live="polite" class="action-notice">{{ favoriteNotice }}</p>
      <details v-if="chip==='pick' && !sharedBenefit && benefitPick?.summary && results.length===benefitPick.picks.length" class="pick-context">
        <summary>이번 주 추천 전체 요약 · AI 작성</summary>
        <p class="pick-summary">{{ benefitPick.summary }}</p>
        <p class="fine-print">개인 정보 없이 공개된 혜택으로 작성한 공통 추천입니다.</p>
      </details>
      <div v-if="results.length" class="card-grid">
        <template v-for="(item,index) in results" :key="benefitKey(item)">
          <BenefitCard :featured="item===primaryPick" :item="item" :linked="!!targetBenefit" :now="now" :sources="related.get(benefitKey(item))" :saved="!!favoriteOf(item)" :failures="data?.sourceFailures" :pick="pickOf.get(benefitKey(item))" :fresh="isFresh(item)" @toggle-favorite="toggleFavorite(item)" />
          <section v-if="showBrief&&index===Math.min(results.length,2)-1" class="digest" aria-label="오늘의 생활 브리핑">
            <h2>오늘의 생활 브리핑</h2>
            <div class="digest-grid">
              <a v-if="homeSub&&!watchChanges" class="home-sub" :href="'#subscriptions/'+homeSub.item.id">
                <strong>{{ homeSub.label }} · {{ homeSub.timing }}</strong>
                <span>{{ homeSub.item.name }} →</span>
              </a>
              <button v-if="groceryToday" @click="setTab('groceries')"><strong>장보기 · 전국 평균</strong>{{ groceryToday.name }} {{ groceryToday.current.toLocaleString('ko-KR') }}원 / {{ groceryToday.unit.replace(/^원\//,'') }} →</button>
              <a v-if="localFestival" :href="localFestival.url" target="_blank" rel="noopener noreferrer"><strong>축제 · {{ localFestival.region }}</strong>{{ localFestival.name }} ↗</a>
              <a v-if="localHealth" :href="localHealth.url" target="_blank" rel="noopener noreferrer"><strong>보건소 공지 · {{ localHealth.district }}</strong>{{ localHealth.title }} ↗</a>
            </div>
            <section v-if="showIntro&&tab==='benefits'" class="intro" aria-label="서비스 소개"><div><strong>매일 확인하는 서울 생활 혜택</strong></div><button type="button" @click="closeIntro">닫기</button></section>
          </section>
        </template>
      </div>
      <div v-else-if="inSaved&&!loading" class="empty-state" v-show="savedScope==='benefits'||(savedScope==='subscriptions'?!savedSubs.length:savedScope==='places'?!pins.length:!savedSubs.length&&!pins.length)">
        <h3>{{ savedScope==='subscriptions'?'표시할 관심 청약이 없어요':savedScope==='benefits'?'표시할 저장 혜택이 없어요':'현재 표시할 저장 항목이 없어요' }}</h3>
        <button type="button" class="primary-button" @click="toggleSaved">혜택 둘러보기</button>
        <button type="button" @click="setTab('subscriptions',true)">청약 둘러보기</button>
      </div>
      <div v-else-if="!loading" class="empty-state"><span class="empty-symbol" aria-hidden="true">⌕</span><h3>{{ all.length?'조건에 맞는 검증 항목이 없어요':state==='partial'?'현재 표시 가능한 검증 항목이 없어요':'확인된 목록이 준비되면 여기에 표시됩니다' }}</h3><p>{{ all.length?'다른 검색어나 지역으로 찾아보세요.':'개별 표시기한 경과 또는 검증 보류일 수 있습니다. 실제 혜택이 없거나 행사가 종료됐다는 뜻은 아닙니다.' }}</p><button v-if="active" type="button" class="primary-button" @click="reset">필터 초기화</button></div>
    </section>
    </div>
    <div id="panel-subscriptions" v-show="tab==='subscriptions'" role="tabpanel" aria-labelledby="tab-subscriptions">
      <SubscriptionSection v-if="subs" v-model:watches="watches" :target="sharedSub" :store="localStore" v-model:region="filters.region" :bundle="subs" :now="groceryMinute" :pick="subsPick" />
      <p v-else-if="!loading" class="empty-state">이번 실행에서 청약 일정을 가져오지 못했어요. <a :href="CALENDAR_PAGE" target="_blank" rel="noopener noreferrer">청약홈 달력 보기 ↗</a></p>
    </div>
    <div id="panel-groceries" v-show="tab==='groceries'" role="tabpanel" aria-labelledby="tab-groceries">
      <GrocerySection v-if="groceries" :bundle="groceries" :weekly="groceryPick" :basket="basket" :discounts="discounts" @more="setTab('benefits',true)" />
      <p v-else-if="!loading" class="empty-state">이번 실행에서 장보기 시세를 가져오지 못했어요.</p>
    </div>
    <div id="panel-festivals" v-show="tab==='festivals'" role="tabpanel" aria-labelledby="tab-festivals">
      <FestivalSection :pins="pins" @pin="togglePin" :raw="raw" :now="now" :query="''" />
    </div>
    <div id="panel-health" v-show="tab==='health'" role="tabpanel" aria-labelledby="tab-health">
      <HealthSection :pins="pins" @pin="togglePin" v-if="!loading" v-model:district="healthDistrict" :raw="raw" :now="groceryMinute" />
    </div>
    <section class="trust-section" aria-labelledby="trust-title"><h2 id="trust-title" class="sr-only">수집 범위와 한계</h2>
      <p class="trust-note">공식 출처에 올라온 내용을 옮긴 것이며, 공식 확인과 신청 자격은 별개입니다. 개인 자격·잔여석·재고·조기 마감은 확인하지 않았으니 비용·최소 지출·결제 조건과 함께 신청 전 공식 안내를 확인하세요. 검증 시각은 수집 시각과 다르고, 전체 지역·모든 혜택을 수집한 서비스가 아닙니다.</p>
      <div class="collection-details"><details><summary>어디서 가져오나요? <span>{{ data?.sources.length||0 }}개 출처<template v-if="failed"> · ⚠️ 못 가져온 곳 {{ failed }}</template></span></summary><div class="coverage-body"><p v-if="data">생성 {{ formatDate(data.generatedAt) }}<br>수집 기준 {{ formatDate(data.sourceReportAt) }}<br>파일 표시기한 {{ formatDate(data.validThrough) }}<br>{{ data.runLabel }}</p><p>재검증 대기 {{ data?.pending||0 }}건 · 화면 검증에서 제외 {{ data?.withheldCount||0 }}건</p><p v-if="data">AI 원문 대조: 최근 실행 {{ data.aiQuality.checked ?? '–' }}건 확인 · 불일치로 보류 {{ data.aiQuality.held }}건 · 끝남·혜택 아님으로 대기 제외 {{ data.aiQuality.dismissed }}건 · 진행 중 우선 확인 {{ data.aiQuality.prioritized }}건</p><ul v-if="data?.aiQuality.findings.length" class="ai-findings"><li v-for="f in data.aiQuality.findings" :key="f.title+f.url"><strong><a v-if="f.url" :href="f.url" target="_blank" rel="noopener noreferrer">{{ f.title }}</a><template v-else>{{ f.title }}</template></strong><small v-for="c in f.claims" :key="c.claim">저장된 조건 “{{ c.claim }}” · 공식 원문 “{{ c.quotes.join(' / ') }}”</small></li></ul><p>표시기한 경과는 행사 종료나 잔여석 소진과 다릅니다. 0건은 실제 혜택이 없다는 뜻이 아닙니다.</p><ul><li v-for="row in data?.sources||[]" :key="row.source"><strong>{{ row.name }}</strong><span>{{ (statusIcon[row.status]||'')+(coverageLabels[row.status]||'상태 미확인') }}</span><small v-if="row.status==='failed'">
          {{ row.lastSuccess ? '마지막 수집 성공 '+formatDate(row.lastSuccess) : '마지막 수집 성공 시각 미확인' }}
          <template v-if="row.visibleCount"> · 표시 기한이 남은 혜택 {{ row.visibleCount }}건</template>
        </small><small v-if="row.scope">{{ row.scope }}</small></li></ul><h3 v-if="data?.districts.length">서울 자치구 수집 범위</h3><p>{{ data?.scope||'수집 범위 확인 필요' }}</p><ul><li v-for="row in data?.districts||[]" :key="row.name"><strong>{{ row.name }}</strong><span>{{ (statusIcon[row.status]||'')+(coverageLabels[row.status]||'상태 미확인') }}</span></li></ul></div></details></div>
      <p class="fine-print">즐겨찾기·관심 청약·축제·보건소·내 지역·지난 방문 때 보인 항목 표시는 이 브라우저에만 저장하고 서버로 보내지 않습니다. <button type="button" class="link-button" @click="forgetAll">저장한 것 모두 지우기</button> <span role="status" aria-live="polite">{{ storageNotice }}</span></p>
    </section>
    <div id="collection-notice" v-if="!loading&&!notice" class="notice" role="status"><span class="status-dot" aria-hidden="true"></span><div><strong>부분 수집 결과입니다<span v-if="failed"> · 수집 실패 {{ failed }}곳</span></strong><p>미검증 후보 제외 · 자격·재고·잔여석은 공식 안내에서 확인하세요.</p></div></div>
  </main>
  <footer class="site-footer"><div class="container footer-inner"><InstallApp /><div><strong>Benefit Monitor</strong><p>로그인 없이 발견하는 생활 혜택.</p></div><nav aria-label="데이터 및 정책"><a href="./briefing.json">공개 JSON ↗</a><a href="./briefing.md">텍스트 브리핑 ↗</a><a href="https://ktslab.xyz/privacy">개인정보처리방침</a></nav><p class="cost-note">이용 조건과 신청 가능 여부는 공식 안내에서 확인하세요.</p></div></footer>
</template>
