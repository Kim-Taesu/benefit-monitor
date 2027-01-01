"""Public-safe observations, separate from human-approved benefit facts."""
from contextlib import contextmanager
from hashlib import sha256
from datetime import datetime, timedelta
from dataclasses import replace
from .models import Benefit


def digest(text):
    return sha256(' '.join(text.split()).encode()).hexdigest()


BODY_HASH_VERSION=4
# Page chrome after the article body: related lists, comments, popularity rankings.
BODY_END_MARKERS=('이 자료는 텍스트에 한하여 공공누리','기사 관련 태그','댓글은 자유로운',
                  '최근 본 서비스','다른 이용자가 함께 본 서비스','실시간 인기뉴스')
# Counters that change on every visit without any change to the official facts.
VOLATILE=(r'조회\s*[\d,]+',r'좋아요\s*[\d,]+',r'공감수\s*[\d,]+',r'\(\s*[\d,]+\s*건\s*\)')


def article_text(content):
    """Legacy v2 normalization, used only to compare during migration."""
    import re
    cuts=[i for i in (content.find(m) for m in BODY_END_MARKERS) if i>0]
    if cuts:content=content[:min(cuts)]
    for pattern in VOLATILE:content=re.sub(pattern,' ',content)
    return ' '.join(content.split())


def observe(state, incoming, approved, now):
    stamp=now.isoformat()
    records=state.setdefault('items',{})
    state['schema_version']=1
    for data in incoming:
        item=Benefit(**data)
        row=records.setdefault(item.id,dict(source=item.source,first_seen_at=stamp))
        hashed=digest(item.title)
        if row.get('title_hash') and row['title_hash'] != hashed:
            row.update(hold_at=stamp,hold_reason='title_changed')
        row.update(title_hash=hashed,last_seen_at=stamp)
    result=[]
    for item in approved:
        row=records.setdefault(item.id,dict(source=item.source,first_seen_at=stamp))
        if row.get('hold_at'):
            if item.verified_at and datetime.fromisoformat(item.verified_at)>datetime.fromisoformat(row['hold_at']):
                row.pop('hold_at',None);row.pop('hold_reason',None)
            else:
                item=replace(item,needs_recheck=True)
        result.append(item)
    return result


ABSENT_DAYS=3
TIMEOUT_STAGES = ('robots', 'robots_cached', 'listing', 'detail')


@contextmanager
def timeout_stage(stage):
    from urllib.error import URLError
    try:
        yield
    except (TimeoutError, URLError) as error:
        cause = getattr(error, 'reason', error)
        if isinstance(cause, TimeoutError):
            cause.timeout_stage = stage
        raise


def absent_without_deadline(row, now):
    seen = row.get('last_seen_at') or row.get('first_seen_at')
    return (not row.get('deadline') and not row.get('pending_deadline') and bool(seen)
            and now - datetime.fromisoformat(seen) >= timedelta(days=ABSENT_DAYS))


def queue(report,state,now,max_age=7,successful=None):
    """Review backlog. An unreviewed candidate without its own deadline leaves the queue once its
    source was collected successfully but the candidate has not been listed for ABSENT_DAYS;
    while its source fails it stays, so a transient outage never drops it."""
    rows=[]
    if successful is None:successful=report.get('collection',{}).get('successful_sources',[])
    successful=set(successful)
    records=state.setdefault('items',{})
    for group in ('new','changed','still_valid','upcoming','expired','excluded'):
        for data in report.get(group,[]):
            row=records.get(Benefit(**data).id,{})
            row.pop('pending_reason',None);row.pop('pending_deadline',None)
    for item in report['needs_recheck']:
        key=Benefit(**item).id
        if records.get(key,{}).get('ai_dismissed') and not records[key].get('hold_at'):
            # AI triage confirmed ended or not a benefit (code-checked quote); out of the review queue.
            records[key].pop('pending_reason',None);records[key].pop('pending_deadline',None)
            continue
        observation=state.get('items',{}).get(key,{})
        reason=observation.get('hold_reason') or ('verification_expired' if item.get('verified_at') and now-datetime.fromisoformat(item['verified_at'])>=timedelta(days=max_age) else 'manual_review')
        deadline=item.get('deadline_at') or item.get('valid_until')
        row=records.setdefault(key,dict(source=item['source'],first_seen_at=now.isoformat()))
        row['pending_reason']=reason
        if deadline:row['pending_deadline']=deadline
        rows.append(dict(id=key,source=item['source'],reason=reason,
                         first_seen_at=observation.get('first_seen_at'),
                         last_seen_at=observation.get('last_seen_at'),deadline=deadline))
    present={row['id'] for row in rows}
    for key,row in records.items():
        if key in present or not row.get('pending_reason') or row.get('ai_dismissed'):continue
        deadline=row.get('pending_deadline')
        expired=deadline and (datetime.fromisoformat(deadline)<=now if 'T' in deadline else deadline<now.date().isoformat())
        delisted=row['source'] in successful and absent_without_deadline(row, now)
        if expired or delisted:
            row.pop('pending_reason',None);row.pop('pending_deadline',None)
            continue
        rows.append(dict(id=key,source=row['source'],reason=row['pending_reason'],
                         first_seen_at=row.get('first_seen_at'),last_seen_at=row.get('last_seen_at'),deadline=deadline))
    # AI triage marks current or upcoming candidates; they come first for the human reviewer.
    rows.sort(key=lambda x:(records.get(x['id'],{}).get('ai_triage') is None,x['deadline'] or '9999',x['first_seen_at'] or '',x['id']))
    return rows


def check_bodies(state,items,sources,now,limit,auto=None,takedowns=(),reader=None):
    """Detect text changes only; a successful fetch never renews human verification.

    auto (the AI approval dict) is checked after the human items with reader (an OfficialReader:
    per-host robots cache, no redirects, text/html only, same HTTP budget). Up to 20 displayable
    records; only checked_at and the withdrawn fields change there.
    """
    errors=[]
    _check_human(state,items,sources,now,limit,errors)
    if auto and reader is not None:errors+=check_auto(auto,takedowns,sources,now,reader)
    return errors


GONE_CODES=(401,403,404,410,451)


def check_auto(approved,takedowns,sources,now,reader):
    """Exact body hash of each record's original official page (the hash the AI decision used).

    cli.run calls this before the AI stages (after collection in a collection run). A record left unchecked for lack of budget is reported
    (category 'budget_exhausted'), since it disappears from the page 30 hours after its last check."""
    from urllib.error import HTTPError
    from urllib.parse import urlsplit
    from .auto_release import mark_checked,recheck_targets,rule_withdrawals
    from .official_reader import press_view
    from .research_probe import RedirectBlocked
    from . import cost_policy
    errors=[]
    # The current gate's hold rules reach records published before the rule existed (2026-11-26). No request.
    for cid,reason in rule_withdrawals(approved,now).items():
        errors.append(dict(source=approved[cid].get('source'),item_id=cid,error_type='RuleWithdrawal',category='rule_'+reason))
    targets=recheck_targets(approved,takedowns,sources,now)
    # 공유누리 resources come from one OpenAPI detail call per 50 (approved 2026-12-08), not one each.
    prefetch=getattr(reader,'prefetch_eshare',None)
    if prefetch:prefetch([approved[c].get('url','') for c in targets])
    for n,cid in enumerate(targets):
        record=approved[cid]
        # One page request each; robots.txt is fetched once per host and cached by the reader.
        host=reader.state['hosts'].get(urlsplit(record['url']).netloc,{})
        # A 정책브리핑 press release view also reads its HWPX attachment (2026-12-09).
        need=1+(now.timestamp()>=host.get('robots_until',0))+press_view(record['url'])
        if cost_policy.budget.limit-cost_policy.budget.used<need:
            errors+=[dict(source=approved[c].get('source'),item_id=c,error_type='BudgetExhausted',category='budget_exhausted')
                     for c in targets[n:]]
            break
        try:
            try:doc=reader.read({'source':record['source'],'url':record['url']},cooldown_on_failure=False)
            except HTTPError as e:
                e.close()
                # A robots.txt refusal says nothing about the page: leave the record (30h hides it).
                if e.code in GONE_CODES and not str(e.url or e.filename or '').endswith('/robots.txt'):
                    mark_checked(approved,cid,None,now);continue
                raise
            except RedirectBlocked:
                # The page now redirects elsewhere, so the original cannot be confirmed: withdraw. A redirect
                # of robots.txt says nothing about the page; robots is cached only after it was read.
                if now.timestamp()<reader.state['hosts'].get(urlsplit(record['url']).netloc,{}).get('robots_until',0):
                    mark_checked(approved,cid,None,now);continue
                raise
            except ValueError as e:
                # A page that lost its body is treated as changed (hidden until the AI re-decides).
                if str(e)!='insufficient official body':raise
                mark_checked(approved,cid,'',now);continue
            mark_checked(approved,cid,doc['body_hash'],now,root=reader.root)
        except Exception as error:
            errors.append(dict(source=record.get('source'),item_id=cid,**error_info(error)))
    return errors


def _check_human(state,items,sources,now,limit,errors):
    from html.parser import HTMLParser
    from urllib.parse import urlsplit
    from urllib.error import HTTPError
    from .collectors import rss
    from .collectors.body import extract_body
    from .robots import allowed
    from . import cost_policy
    class Text(HTMLParser):
        def __init__(self):
            super().__init__();self.skip=0;self.parts=[]
        def handle_starttag(self,tag,attrs):
            if tag in ('script','style','nav','footer','header'): self.skip+=1
        def handle_endtag(self,tag):
            if tag in ('script','style','nav','footer','header'): self.skip=max(0,self.skip-1)
        def handle_data(self,text):
            if not self.skip:self.parts.append(text)
    if not limit:return errors
    records=state.setdefault('items',{})
    active=[i for i in items if not i.excluded_reason and not i.needs_recheck
            and (not i.valid_until or i.valid_until>=now.date().isoformat())
            and (not i.deadline_at or datetime.fromisoformat(i.deadline_at)>now)]
    ordered=sorted(active,key=lambda i:(records.get(i.id,{}).get('body_attempted_at',''),i.deadline_at or i.valid_until or '9999',i.id))
    for item in ordered[:min(limit,10)]:
        if cost_policy.budget.limit-cost_policy.budget.used<4:break
        row=records.setdefault(item.id,dict(source=item.source,first_seen_at=now.isoformat()))
        row['body_attempted_at']=now.isoformat()
        row.pop('body_comparison',None)
        try:
            source=sources[item.source]
            target=item.payment_terms.get('evidence_url',item.url)
            target_hash=digest(target)
            if row.get('body_target_hash')!=target_hash and (row.get('body_target_hash') or target!=item.url):
                row.pop('body_hash',None)
            row['body_target_hash']=target_hash
            u=urlsplit(target)
            try:robot=rss.fetch(f'{u.scheme}://{u.netloc}/robots.txt',source['domains']).decode('utf-8')
            except HTTPError as e:
                if e.code!=404:raise
                robot=''
            if not allowed(robot,target,rss.AGENT):raise ValueError('robots_denied')
            page=rss.fetch(target,source['domains']).decode('utf-8')
            content,mode=extract_body(page,target)
            if len(content)<80:raise ValueError('insufficient_text')
            hashed=digest(content)
            comparison='baseline'
            if row.get('body_hash'):
                if row.get('body_hash_version')==BODY_HASH_VERSION:
                    comparison='same' if row['body_hash']==hashed else 'changed'
                elif row.get('body_hash_version')==3:
                    if row['body_hash']!=digest(extract_body(page)[0]):
                        comparison='changed'
                elif row.get('body_hash_version')==2:
                    # Preserve v2's known comparison during the first v4 snapshot.
                    legacy=Text();legacy.feed(page)
                    old_text=' '.join(' '.join(legacy.parts).split())
                    if row['body_hash']!=digest(article_text(old_text)):
                        comparison='changed'
            if comparison=='changed':
                row.update(hold_at=now.isoformat(),hold_reason='body_changed')
            row.update(body_hash=hashed,body_hash_version=BODY_HASH_VERSION,body_parse_mode=mode,
                       body_comparison=comparison,body_checked_at=now.isoformat(),body_status='checked')
        except Exception as error:
            row['body_status']='failed'
            errors.append(dict(source=item.source,item_id=item.id,**error_info(error)))
    return errors


def classify_history(report,state):
    import json
    records=state.setdefault('items',{})
    for group in ('new','changed','still_valid'):
        entries=report[group][:]
        for data in entries:
            item=Benefit(**data);row=records.setdefault(item.id,dict(source=item.source))
            hashed=digest(json.dumps(item.content(),sort_keys=True,ensure_ascii=False))
            previous=row.get('approved_hash')
            if group=='new' and previous:
                report[group].remove(data)
                report['still_valid' if previous==hashed else 'changed'].append(data)
    for group in ('new','changed','still_valid','upcoming'):
        for data in report[group]:
            item=Benefit(**data)
            records.setdefault(item.id,dict(source=item.source))['approved_hash']=digest(json.dumps(item.content(),sort_keys=True,ensure_ascii=False))


def sanitize(state,source_ids,now):
    """Project onto a bounded metadata-only schema; never serialize raw input."""
    import re
    if not state:return dict(schema_version=1,items={},sources={})
    if state.get('schema_version')!=1 or not isinstance(state.get('items'),dict) or len(state['items'])>5000:
        raise ValueError('Invalid operational state')
    clean=dict(schema_version=1,items={},sources={})
    for key,row in state['items'].items():
        if not re.fullmatch('[0-9a-f]{24}',key) or not isinstance(row,dict):raise ValueError('Invalid item state')
        if row.get('source') not in source_ids:continue
        out=dict(source=row['source'])
        for field in ('title_hash','body_hash','approved_hash','body_target_hash'):
            if field in row:
                if not isinstance(row[field],str) or not re.fullmatch('[0-9a-f]{64}',row[field]):raise ValueError('Invalid hash')
                out[field]=row[field]
        for field in ('first_seen_at','last_seen_at','body_attempted_at','body_checked_at','hold_at'):
            if row.get(field):
                date=datetime.fromisoformat(row[field])
                if date.tzinfo is None or date>now:raise ValueError('Invalid observation time')
                out[field]=date.isoformat()
        if row.get('hold_reason') in ('title_changed','body_changed','ai_contradicted'):out['hold_reason']=row['hold_reason']
        if row.get('ai_triage') in ('ongoing','upcoming'):out['ai_triage']=row['ai_triage']
        dismissed=row.get('ai_dismissed')
        if (isinstance(dismissed,dict) and dismissed.get('reason') in ('ended','not_benefit')
                and isinstance(dismissed.get('body_hash'),str) and re.fullmatch('[0-9a-f]{64}',dismissed['body_hash'])
                and isinstance(dismissed.get('at'),str)):
            when=datetime.fromisoformat(dismissed['at'])
            if when.tzinfo is None or when>now:raise ValueError('Invalid observation time')
            out['ai_dismissed']=dict(reason=dismissed['reason'],body_hash=dismissed['body_hash'],at=when.isoformat())
        if row.get('body_status') in ('checked','failed'):out['body_status']=row['body_status']
        if row.get('body_parse_mode') in ('seoul_news','main','article','document'):out['body_parse_mode']=row['body_parse_mode']
        if row.get('body_comparison') in ('baseline','same','changed'):out['body_comparison']=row['body_comparison']
        if type(row.get('body_hash_version')) is int and 1<=row['body_hash_version']<=99:out['body_hash_version']=row['body_hash_version']
        if row.get('pending_reason') in ('title_changed','body_changed','verification_expired','manual_review','ai_contradicted'):
            out['pending_reason']=row['pending_reason']
            if row.get('pending_deadline'):
                value=row['pending_deadline']
                parsed=datetime.fromisoformat(value)
                if 'T' in value and parsed.tzinfo is None:raise ValueError('Invalid pending deadline')
                out['pending_deadline']=value

        if bool(out.get('hold_at')) != bool(out.get('hold_reason')):raise ValueError('Incomplete review hold')
        last=out.get('last_seen_at') or out.get('first_seen_at')
        if last and now-datetime.fromisoformat(last)>timedelta(days=90) and not out.get('hold_at'):continue
        clean['items'][key]=out
    for key,row in state.get('sources',{}).items():
        if key not in source_ids:continue
        count=row.get('consecutive_failures',0)
        if type(count) is not int or not 0<=count<=100000:raise ValueError('Invalid failure count')
        out=dict(consecutive_failures=count)
        for field in ('last_attempt_at','last_success_at'):
            if row.get(field):
                stamp=datetime.fromisoformat(row[field])
                if stamp.tzinfo is None or stamp>now:raise ValueError('Invalid health time')
                out[field]=stamp.isoformat()
        category=row.get('error_category','')
        if category in ('dns','tls','timeout','connection','robots_denied','request_budget','parse_or_empty','no_eligible_link','other') or re.fullmatch('http_[1-5][0-9]{2}',category):
            out['error_category']=category
        if category == 'timeout' and row.get('timeout_stage') in TIMEOUT_STAGES:
            out['timeout_stage'] = row['timeout_stage']
        clean['sources'][key]=out
    return clean


def error_info(error):
    import socket
    import ssl
    from urllib.error import HTTPError,URLError
    from .collectors.public import NoEligibleLink
    kind=type(error).__name__
    if isinstance(error,HTTPError):category='http_'+str(error.code)
    elif isinstance(error,URLError):return error_info(error.reason) | {'error_type':kind}
    elif isinstance(error,ssl.SSLError):category='tls'
    elif isinstance(error,socket.gaierror):category='dns'
    elif isinstance(error,TimeoutError):category='timeout'
    elif isinstance(error,ConnectionError):category='connection'
    elif 'robots' in str(error).lower():category='robots_denied'
    elif 'budget' in str(error).lower():category='request_budget'
    elif isinstance(error,NoEligibleLink):category='no_eligible_link'
    elif isinstance(error,(ValueError,UnicodeError)):category='parse_or_empty'
    else:category='other'
    info = dict(category=category,error_type=kind)
    if category == 'timeout' and getattr(error, 'timeout_stage', None) in TIMEOUT_STAGES:
        info['timeout_stage'] = error.timeout_stage
    return info


def health(state,successes,failures,now):
    records=state.setdefault('sources',{})
    for source in successes:
        records[source]=dict(last_attempt_at=now.isoformat(),last_success_at=now.isoformat(),consecutive_failures=0)
    for failure in failures:
        if failure.get('district') or failure['source'] in successes:continue
        row=records.setdefault(failure['source'],{})
        row.update(last_attempt_at=now.isoformat(),
                   consecutive_failures=row.get('consecutive_failures',0)+1,
                   error_category=failure.get('category','other'))
        row.pop('timeout_stage', None)
        if row['error_category'] == 'timeout' and failure.get('timeout_stage') in TIMEOUT_STAGES:
            row['timeout_stage'] = failure['timeout_stage']
