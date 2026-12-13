// Cloudflare 빌드에서 앱과 같은 공개 판정과 만료 기준을 사용한다.
import {readFileSync} from 'node:fs';
import {adapt,fees,timing} from '../frontend/src/benefits.ts';
import {visitKey} from '../frontend/src/visit.ts';
const raw=JSON.parse(readFileSync(0,'utf8'));
const now=Date.now();
const data=adapt({...raw,items:raw.items.filter(i=>['human','ai_auto'].includes(i?.review?.kind))},now);
const entries=data.carriedOver?[]:data.items.map(i=>({
 key:visitKey(i),title:i.title,url:i.url,summary:i.summary,conditions:i.conditions,
 source:i.sourceName,fee:fees[i.fee_status],checked:i.verified_at.slice(0,10),
 period:[i.valid_from,i.valid_until].some(Boolean)?[i.valid_from||'시작일 미확인',i.valid_until||'종료일 미확인'].join(' ~ '):i.validity_kind==='ongoing'?'상시':'기간 미확인',
 deadline:i.deadline_at,
 expires:new Date(Math.min(timing(i,now).cutoff,Date.parse(i.display_until),Date.parse(data.validThrough))).toUTCString()
}));
process.stdout.write(JSON.stringify(entries));
