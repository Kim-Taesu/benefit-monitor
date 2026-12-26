import { fingerprint } from './visit.ts';
import type {Festival} from './festivals.ts';
import type {HealthNotice} from './health.ts';

// 주소·제목은 저장하지 않으며 현재 검사를 통과한 자료에서만 다시 찾는다.
export const PIN_KEY='benefit-monitor:local-pins:v1';
export type Pin={key:string;kind:'축제'|'보건소';title:string;url:string;detail:string};
export function festivalPin(i:Festival):Pin {
 return {key:'f-'+fingerprint(i.id),kind:'축제',title:i.name,url:i.url,detail:i.region+' · '+i.start+' ~ '+i.end};
}
export function healthPin(i:HealthNotice):Pin {
 return {key:'h-'+fingerprint(i.district+'|'+i.url+'|'+i.id),kind:'보건소',title:i.title,url:i.url,detail:i.center+' · '+i.date+' 게시 · 접수 여부 원문 확인'};
}
export function readPins(storage:Storage|null):string[]{
 try{
  const keys:unknown=JSON.parse(storage?.getItem(PIN_KEY)??'[]');
  return Array.isArray(keys)&&keys.length<=200&&keys.every(k=>typeof k==='string'&&/^[fh]-[0-9a-f]{16}$/.test(k))?[...new Set<string>(keys)]:[];
 }catch{return [];}
}
export function writePins(storage:Storage|null,keys:string[]){
 if(!storage||keys.length>200)return false;
 try{
  if(keys.length)storage.setItem(PIN_KEY,JSON.stringify(keys));
  else storage.removeItem(PIN_KEY);
  return true;
 }catch{return false;}
}
