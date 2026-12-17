<script setup lang="ts">
import {cardContent} from './cardContent';
import {publicLink} from './publicLink';
import ShareLink from './ShareLink.vue';
import {visitKey} from './visit';
import {watch, computed, ref, useId, onMounted, onBeforeUnmount } from 'vue';
import type {Comparison} from './benefitGroups';
import type { Benefit } from './benefits';
import { fees, timing, timingBadge, verifiedAge, formatDate, benefitValueLabel, categoryLabel } from './benefits';
import { grade, GRADES } from './grade';
// pick: 이번 주 추천에 든 항목. line은 AI가 쓴 한 줄(검증 통과분)이고 없으면 규칙으로 고른 항목이다.
const props=defineProps<{item:Benefit;featured?:boolean;weeklySummary?:string|null;sources?:Benefit[];comparisons?:Comparison[];linked?:boolean;now:number;saved?:boolean;failures?:Record<string,number>;pick?:{source:'ai'|'rule';line:string|null}|null;fresh?:boolean}>();
const emit=defineEmits<{toggleFavorite:[]}>();
const dialog=ref<HTMLDialogElement|null>(null),titleId=useId();
const opener=ref<HTMLButtonElement|null>(null);
const shareUrl=computed(()=>publicLink('benefits',visitKey(props.item)));
onMounted(()=>{if(props.linked)openDetails();});
watch(()=>props.linked,linked=>{if(linked)openDetails();});
let previousOverflow='',returnFocus=false;
function openDetails(){if(dialog.value?.open)return;previousOverflow=document.body.style.overflow;document.body.style.overflow='hidden';returnFocus=true;history.pushState({...history.state,benefitDialog:titleId},'');dialog.value?.showModal();}
function closeDetails(){if(!dialog.value?.open)return;dialog.value.close();document.body.style.overflow=previousOverflow;if(history.state?.benefitDialog===titleId)history.back();}
function popDetails(){if(dialog.value?.open){dialog.value.close();document.body.style.overflow=previousOverflow;}if(returnFocus){returnFocus=false;setTimeout(()=>opener.value?.focus({preventScroll:true}),0);}}
function backdrop(event:MouseEvent){const element=dialog.value;if(!element||event.target!==element)return;const r=element.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)closeDetails();}
onMounted(()=>window.addEventListener('popstate',popDetails));
onBeforeUnmount(()=>{window.removeEventListener('popstate',popDetails);if(dialog.value?.open){document.body.style.overflow=previousOverflow;dialog.value.close();if(history.state?.benefitDialog===titleId){const state={...history.state};delete state.benefitDialog;history.replaceState(state,'');}}});
const badge=computed(()=>timingBadge(props.item,props.now));
const status=computed(()=>timing(props.item,props.now));
const age=computed(()=>verifiedAge(props.item,props.now));
const trust=computed(()=>{const g=grade(props.item,props.failures??{},props.now);return {...g,title:GRADES.find(x=>x.grade===g.grade)!.title};});
const aiReview=computed(()=>props.item.review.kind==='ai_auto'?props.item.review:null);
// 구 이름이 다른 지역 표기 안에 이미 들어 있으면 한 번만 보인다.
const differs=(field:string)=>props.comparisons?.some(c=>c.differences.includes(field));
const cost=computed(()=>differs('비용')?'비용 확인 필요':fees[props.item.fee_status]);
const region=computed(()=>differs('지역')?'지역 확인 필요':props.item.regions.filter((r,_,all)=>!all.some(other=>other!==r&&other.includes(r))).join(' · '));
const content=computed(()=>cardContent(props.item));
const conditions=computed(()=>props.item.conditions.split(/\s+(?=(?:비용|결제 조건):\s)/));
// 문장형 비용은 전체 문구가 짧은 경우에만 함께 표시한다. 숫자를 혜택 수치로 재해석하지 않는다.
const costNote=computed(()=>{
  if (props.comparisons?.length || props.item.fee_status!=='paid') return '';
  const note=conditions.value.find(line=>line.startsWith('비용: '));
  return note && note.length<=56 && !props.item.summary.includes(note.slice(4)) ? note : '';
});
const paymentNames:Record<string,string>={method:'결제 방식',funding_source:'결제 재원',excluded_methods:'제외 수단',minimum_spend:'최소 지출',limit:'혜택 한도'};
// Approved payment terms always carry all five fields; otherwise none are known.
const paymentRows=computed(()=>Object.entries(paymentNames).filter(([key])=>props.item.payment_terms[key]).map(([key,label])=>({key,label,value:props.item.payment_terms[key]})));
const period=computed(()=>props.item.validity_kind==='ongoing'?'끝나는 날이 정해지지 않음':`${formatDate(props.item.valid_from)} ~ ${formatDate(props.item.valid_until)}`);
const missing=computed(()=>[['대상',props.item.labels.audience],['신청 마감',props.item.deadline_at],['이용 방법',props.item.labels.action],['결제 조건',paymentRows.value.length?'y':'']].filter(row=>!row[1]).map(row=>row[0]));
</script>
<template>
  <article class="benefit-card bcard" :class="{'benefit-pick':featured}">
    <div class="bcard-top">
      <span class="category">{{ categoryLabel(item.category) }}</span>
      <span class="badge timing" :class="{urgent:badge.urgent}">{{ badge.label }}</span>
    </div>
    <div v-if="item.benefitValue" class="card-value">
      <p class="money-lead">{{ benefitValueLabel(item.benefitValue) }}</p>
      <p>{{ item.benefitValue.conditions }}</p>
    </div>
    <h3 class="bcard-title"><button ref="opener" class="card-open" type="button" aria-haspopup="dialog" @click="openDetails">{{ content.heading }}</button></h3>
    <p v-if="content.description" class="bcard-lead">{{ content.description }}</p>
    <p v-if="costNote" class="bcard-lead">{{ costNote }}</p>
    <p v-if="pick?.line" class="bcard-lead pick-line">{{ pick.line }}</p>
    <p class="bcard-facts">{{ [region||'지역 조건 확인 필요',item.labels.audience,cost,item.labels.action].filter(Boolean).join(' · ') }}</p>
    <p v-if="fresh || pick || aiReview || featured || trust.grade==='C'" class="card-notes">
      <span v-if="featured" class="featured-label">이번 주 주목할 혜택</span>
      <span v-if="fresh" class="badge new">새로 올라옴</span>
      <span v-if="pick" class="pick-badge">{{ pick.source==='ai'&&pick.line?'AI 작성':'자동 선정' }}</span>
      <span v-if="aiReview" class="ai-badge">AI 정리</span>
      <span v-if="trust.grade==='C'" class="badge urgent recheck" :title="trust.reason">⚠️ 재확인 필요</span>
    </p>
    <details v-if="featured&&weeklySummary" class="pick-context">
      <summary>이번 주 추천 요약 · AI 작성</summary>
      <p class="pick-summary">{{ weeklySummary }}</p>
      <p class="fine-print">개인 정보 없이 공개된 혜택으로 작성한 공통 추천입니다.</p>
    </details>
    <p class="bcard-foot"><span>{{ item.sourceName }} · {{ age }}</span><b aria-hidden="true">자세히 ›</b></p>
    <button class="favorite-toggle bcard-fav" type="button" :aria-pressed="Boolean(saved)" :aria-label="content.heading+' 즐겨찾기'" @click="emit('toggleFavorite')"><span aria-hidden="true">{{ saved?'★':'☆' }}</span></button>
    <dialog ref="dialog" class="benefit-modal sheet" :aria-labelledby="titleId" @cancel.prevent="closeDetails" @click="backdrop">
      <div class="sheet-head"><h2 :id="titleId">{{ content.heading }}</h2><button type="button" class="modal-close sheet-close" aria-label="상세 조건 닫기" autofocus @click="closeDetails"><span aria-hidden="true">✕</span></button></div>
      <div class="sheet-body details-body">
        <p class="sheet-tags"><span class="badge">{{ categoryLabel(item.category) }}</span><span class="badge" :class="{urgent:badge.urgent}">{{ status.label }}</span><span v-if="pick" class="badge" :class="pick.source==='ai'&&pick.line?'ai':''">{{ pick.source==='ai'&&pick.line?'AI 작성':'자동 선정' }}</span></p>
        <p v-if="content.description" class="sheet-description">{{ content.description }}</p>
        <p v-if="pick?.line" class="sheet-pick">{{ pick.line }}</p>
        <dl class="detail-list">
          <dt>적용기간</dt><dd>{{ period }}</dd>
          <template v-if="item.deadline_at"><dt>신청 마감</dt><dd>{{ formatDate(item.deadline_at) }}</dd></template>
          <dt>참여 비용</dt><dd>{{ cost }}</dd>
          <template v-if="item.labels.audience"><dt>대상</dt><dd>{{ item.labels.audience }}</dd></template>
          <dt>지역</dt><dd>{{ region || '공식 안내 확인 필요' }}</dd>
          <template v-if="item.labels.action"><dt>이용 방법</dt><dd>{{ item.labels.action }}</dd></template>
        </dl>
        <p class="fine-print">개인 자격과 잔여석·재고는 공식 안내에서 확인하세요.</p>
        <section v-if="comparisons?.length" class="payment-terms">
          <h3>비슷한 안내와 표기가 달라요</h3>
          <p>기사에 나온 장소와 신청 가능한 거주지는 다를 수 있어요. 참여 전 원문에서 이용 장소와 비용을 확인하세요.</p>
          <p>이 안내 · {{ item.regions.join(' · ') || '지역 미확인' }} · {{ fees[item.fee_status] }}</p>
          <p v-for="{other} in comparisons" :key="other.url">
            <a :href="other.url" target="_blank" rel="noopener noreferrer">{{ other.title }} ↗</a>
            · {{ other.regions.join(' · ') || '지역 미확인' }} · {{ fees[other.fee_status] }}
          </p>
        </section>
        <section v-if="paymentRows.length" class="payment-terms" :aria-labelledby="titleId+'-payment'">
          <h3 :id="titleId+'-payment'">결제 조건</h3>
          <dl><template v-for="row in paymentRows" :key="row.key"><dt>{{ row.label }}</dt><dd>{{ row.value }}</dd></template></dl>
          <a v-if="item.payment_terms.evidence_url" :href="item.payment_terms.evidence_url" target="_blank" rel="noopener noreferrer">결제 조건 원문 <span aria-hidden="true">↗</span><span class="sr-only"> (새 창)</span></a>
        </section>
        <section v-if="item.benefitValue" class="value-evidence" aria-label="혜택 수치 근거"><p><strong>{{ benefitValueLabel(item.benefitValue) }}</strong></p><p>수치 적용 조건: {{ item.benefitValue.conditions }}</p><details><summary>수치 검증 근거</summary><p>근거 문구: {{ item.benefitValue.evidence_quote }}</p><a :href="item.benefitValue.evidence_url" target="_blank" rel="noopener noreferrer">금액 근거 원문<span class="sr-only"> (새 창)</span></a><p class="fine-print">공식 확인 시점의 조건부 수치이며 개인별 수령·절약액을 보장하지 않습니다. 참여 비용·최소 지출·결제 한도와 구분하세요.</p></details></section>
        <details v-if="sources&&sources.length>1">
          <summary>동일 조건의 공식 원문 {{ sources.length }}건</summary>
          <p v-for="(source,n) in sources" :key="source.url"><a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.sourceName }} 원문 {{ n+1 }}</a> · {{ formatDate(source.verified_at) }} 확인</p>
        </details>
        <ShareLink :url="shareUrl" :title="item.summary"/>
        <section><h3>조건</h3><div class="full-conditions"><p v-for="(line,index) in conditions" :key="index">{{ line || '공식 안내 확인 필요' }}</p></div>
          <p v-if="missing.length" class="fine-print">따로 정리되지 않은 항목: {{ missing.join('·') }}. 구체적 금액과 추가 비용을 포함해 공식 안내에서 확인하세요.</p></section>
        <section v-if="aiReview" class="ai-review" :aria-labelledby="titleId+'-ai'">
          <h3 :id="titleId+'-ai'">AI 정리 · 공식 원문 {{ aiReview.documentCount }}곳 대조</h3>
          <p>사람이 검수하지 않고 AI가 공식 원문을 서로 대조해 정리한 항목입니다. 대조한 원문은 아래에서 직접 확인하세요. (확인 {{ formatDate(aiReview.checkedAt) }})</p>
          <ul><li v-for="(doc,n) in aiReview.documents" :key="doc.url+n"><a :href="doc.url" target="_blank" rel="noopener noreferrer">{{ doc.title || doc.url }}<span aria-hidden="true"> ↗</span><span class="sr-only"> (새 창)</span></a></li></ul>
        </section>
        <section class="sheet-trust">
          <p>{{ item.sourceName }} 공식 안내 · 공식 확인 {{ formatDate(item.verified_at) }} · <span class="grade-badge" :class="'grade-'+trust.grade">신뢰도 {{ trust.grade }}</span> {{ trust.title }}<template v-if="trust.reason"> · {{ trust.reason }}</template></p>
          <p v-if="item.title!==content.heading && item.title!==item.summary" class="original-title">원문 제목: {{ item.title }}</p>
          <details class="grade-details"><summary>신뢰도 등급이란?</summary>
            <p>A·B·C는 <strong>지금도 유효한지 얼마나 확실하게 확인했는지</strong>를 나타내요. 혜택이 좋고 나쁨이나 신청 자격과는 관계없어요.</p>
            <dl class="grade-list"><template v-for="g in GRADES" :key="g.grade"><dt><span class="grade-badge" :class="'grade-'+g.grade">{{ g.grade }}</span> {{ g.title }}</dt><dd>{{ g.body }}</dd></template></dl>
            <p class="fine-print">등급은 공개 데이터의 날짜·확인 시각·출처 수집 상태만으로 코드가 매겨요. AI 문장으로 정하지 않아요.</p>
          </details>
          <p class="fine-print">표시 유효기한 {{ formatDate(item.display_until) }} · 검증 유효기한이며 행사 종료와 다를 수 있습니다. 조기 마감 여부는 확인하지 않았습니다. 신청 마감과 실제 이용 기간은 다를 수 있습니다.</p>
        </section>
      </div>
      <div class="sheet-foot"><button type="button" class="sheet-fav" :aria-pressed="Boolean(saved)" @click="emit('toggleFavorite')"><span aria-hidden="true">{{ saved?'★':'☆' }}</span> {{ saved?'저장됨':'저장' }}</button><a class="official-link" :href="item.url" target="_blank" rel="noopener noreferrer" :aria-label="item.summary+' 공식 안내 보기 (새 창)'">공식 안내 보기 <span aria-hidden="true">↗</span></a></div>
    </dialog>
  </article>
</template>
