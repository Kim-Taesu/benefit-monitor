// 공유 시 지역·검색어와 브라우저 저장 상태를 주소에 넣지 않는다.
export function publicLink(kind:'subscriptions'|'benefits',key:string){
 const path=kind+'/'+key;
 return new URL(import.meta.env.MODE==='cloudflare'?path+'/':'#'+path,location.origin+import.meta.env.BASE_URL).href;
}
