import {fingerprint} from './visit.ts';
export function escapeText(s:string){
 return s.replace(/\\/g,'\\\\').replace(/\r\n?|\n/g,'\\n').replace(/[;,]/g,'\\$&');
}
export function fold(line:string){
 const encoder=new TextEncoder();
 let out='',size=0;
 for(const ch of line){
  const bytes=encoder.encode(ch).length;
  if(size+bytes>75){out+='\r\n ';size=1;}
  out+=ch;size+=bytes;
 }
 return out;
}

const utc=(ms:number)=>new Date(ms).toISOString().replace(/[-:]/g,'').slice(0,15)+'Z';
function event(title:string,link:string,when:number,now:number){
 return ['BEGIN:VEVENT','UID:'+fingerprint(link+'|'+when)+'@ktslab.xyz','DTSTAMP:'+utc(now),
  'DTSTART:'+utc(when),'SUMMARY:'+escapeText(title),'DESCRIPTION:'+escapeText('일정 변경은 반영되지 않습니다. 공식 안내 확인 '+link),
  ...((when-now)>86400000?['BEGIN:VALARM','TRIGGER:-P1D','ACTION:DISPLAY','DESCRIPTION:'+escapeText(title),'END:VALARM']:[]),
  'END:VEVENT'];
}
export function reminders(rows:{title:string;link:string;when:number}[],now:number){
 const entries=rows.filter(i=>Number.isFinite(i.when)&&i.when>now);
 if(!entries.length)return '';
 return ['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Benefit Monitor//Reminders//KO',
  ...entries.flatMap(i=>event(i.title,i.link,i.when,now)),'END:VCALENDAR',''].map(fold).join('\r\n');
}
