"""공개본에서 공유용 진입 페이지와 홈 화면 아이콘을 만든다."""
import html
import json
import re
import struct
import zlib

BASE = '/benefit-monitor/'
ORIGIN = 'https://ktslab.xyz'


def benefit_id(source, url):
    """frontend/src/visit.ts의 UTF-16 지문과 일치시킨다."""
    a, b = 2166136261, 5381
    for (code,) in struct.iter_unpack('<H', (source + '\n' + url).encode('utf-16-le')):
        a = ((a ^ code) * 16777619) & 0xffffffff
        b = ((b * 33) ^ code) & 0xffffffff
    return f'{a:08x}{b:08x}'


def _chunk(tag, content):
    return struct.pack('>I', len(content)) + tag + content + struct.pack('>I', zlib.crc32(tag + content))


def brand_png(width, height):
    """청록색 바탕에 흰색 bm을 그린다. 미리보기에는 날짜와 금액을 넣지 않는다."""
    teal, white, mint = bytes.fromhex('006a68'), bytes.fromhex('ffffff'), bytes.fromhex('b4f0d7')
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        v = y / height
        for x in range(width):
            u = (x - width / 2) / height + .5
            b = (.15 <= u <= .23 and .24 <= v <= .72) or .095 <= ((u-.305)**2+(v-.55)**2)**.5 <= .175
            m = (.51 <= u <= .59 or .67 <= u <= .75 or .83 <= u <= .91) and .5 <= v <= .72
            if v <= .51:
                m |= any(.04 <= ((u-c)**2+(v-.51)**2)**.5 <= .12 for c in (.63, .79))
            rows.extend(white if b else mint if m else teal)
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', header) + _chunk(b'IDAT', zlib.compress(rows)) + _chunk(b'IEND', b'')


def write_brand(page):
    icons = []
    for size in (192, 512):
        name = f'icon-{size}.png'
        (page / name).write_bytes(brand_png(size, size))
        icons.append(dict(src=BASE+name, sizes=f'{size}x{size}', type='image/png'))
    (page / 'preview.png').write_bytes(brand_png(1200, 630))
    manifest = dict(name='Benefit Monitor · 오늘의 혜택', short_name='오늘의 혜택',
                    start_url=BASE, scope=BASE, display='standalone', lang='ko',
                    theme_color='#006a68', background_color='#f7f9fa', icons=icons)
    (page / 'manifest.webmanifest').write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')


def entries(data):
    if data.get('status') not in ('partial', 'awaiting_verification'):
        return
    for item in data.get('items', []) if data['status'] == 'partial' else []:
        key = benefit_id(item['source'], item['url'])
        yield 'benefits', key, item['title']
    for item in (data.get('subscriptions') or {}).get('items', []):
        if re.fullmatch(r'[0-9]{6,12}', item['id']):
            yield 'subscriptions', item['id'], item['name']


def write_entries(page, data):
    # 기본은 색인 금지다. 검증된 혜택만 enable_search에서 정적 본문을 추가한다.
    for kind, key, title in entries(data):
        target = page / kind / key
        target.mkdir(parents=True, exist_ok=True)
        link = BASE + '#' + kind + '/' + key
        name = html.escape(title[:120], quote=True)
        label = '청약 일정과 공고 확인' if kind == 'subscriptions' else '혜택 조건과 공식 안내 확인'
        (target / 'index.html').write_text(f'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{name} · Benefit Monitor</title>
<meta property="og:title" content="{name}">
<meta property="og:description" content="{label} · 현재 공개 여부는 페이지에서 확인하세요.">
<meta property="og:type" content="website">
<meta property="og:url" content="{ORIGIN}{BASE}{kind}/{key}/">
<meta property="og:image" content="{ORIGIN}{BASE}preview.png">
<meta http-equiv="refresh" content="0;url={link}">
</head><body><a href="{link}">{label}</a></body></html>''', encoding='utf-8')


def write_unavailable(page):
    """이전 공유 주소에서 철회 내용을 되살리지 않고 최신 목록으로 이동할 수 있게 한다."""
    (page / '404.html').write_text(f'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>현재 확인할 수 없는 페이지 · Benefit Monitor</title>
<style>
body{{margin:0;background:#f7f9fa;color:#172c39;font:1rem/1.6 system-ui,sans-serif;word-break:keep-all}}
main{{max-width:32rem;margin:12vh auto;padding:1.5rem}}
h1{{font-size:1.55rem;line-height:1.4}}
a{{display:inline-block;padding:.75rem 1rem;background:#006a68;color:white;border-radius:.6rem;margin:.25rem 0}}
</style></head>
<body><main><strong>Benefit Monitor</strong><h1>현재 공개 목록에서 찾을 수 없어요</h1>
<p>주소가 바뀌었거나 지금은 공개 여부를 확인할 수 없어요. 실제 접수나 행사가 끝났는지는 공식 공고에서 확인해 주세요.</p>
<nav><a href="{BASE}">최신 혜택 보기</a> <a href="{BASE}#subscriptions">청약 일정 보기</a></nav>
</main></body></html>''', encoding='utf-8')


def enable_search(page, data, shell):
    """공개 검증을 통과한 상세와 그 목록만 색인을 허용한다."""
    from pathlib import Path
    import subprocess

    if data.get('status') != 'partial' or not data.get('items') or not data.get('valid_through'):
        return shell
    records = json.loads(subprocess.run(
        ['node', str(Path(__file__).with_name('indexable.mjs'))],
        input=json.dumps(data).encode(), stdout=subprocess.PIPE, check=True, timeout=30,
    ).stdout)
    if not records:
        return shell
    loading = '<p role="status">공개 데이터를 불러오는 중입니다.</p>'
    if loading not in shell or 'noindex,nofollow' not in shell:
        raise ValueError('Missing public shell placeholders')
    links = []
    home = shell.replace('noindex,nofollow', 'index,follow')
    for record in records:
        row = {k: html.escape(v or '') for k, v in record.items()}
        key = row['key']
        if not re.fullmatch('[a-f0-9]{16}', key):
            raise ValueError('Invalid benefit key')
        path = BASE + 'benefits/' + key + '/'
        title, summary = row['title'], row['summary']
        links.append(f'<li><a href="{path}">{title}</a></li>')
        detail = home.replace('href="' + ORIGIN + BASE + '"', 'href="' + ORIGIN + path + '"')
        detail = detail.replace('<head>', f'<head><base href="{BASE}"><meta property="og:url" content="{ORIGIN}{path}">')
        detail = detail.replace('index,follow', 'index,follow,unavailable_after: ' + row['expires'])
        detail = re.sub(r'<title>[^<]*</title>', lambda _: f'<title>{title} · Benefit Monitor</title>', detail)
        for attr, value in [('property="og:title"', title), ('property="og:description"', summary),
                            ('name="description"', summary)]:
            detail = re.sub(f'<meta {attr} content="[^"]*">', lambda _: f'<meta {attr} content="{value}">', detail)
        deadline = f'<p>신청 마감 {row["deadline"]}</p>' if row['deadline'] else ''
        content = f'''<main class="container"><a href="{BASE}">오늘의 혜택</a>
<h1>{title}</h1><p>{summary}</p><p>{row["period"]} · {row["fee"]}</p>{deadline}
<p>{row["conditions"]}</p><p>{row["checked"]} 확인 · 자격과 잔여 수량은 공식 안내에서 확인하세요.</p>
<a href="{row["url"]}">{row["source"]} 공식 안내</a></main>'''
        (page / 'benefits' / key / 'index.html').write_text(detail.replace(loading, content), encoding='utf-8')
    return home.replace(loading, '<main class="container"><h1>오늘의 혜택</h1><ul>' + ''.join(links) + '</ul></main>')
