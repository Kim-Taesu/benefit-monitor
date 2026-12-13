"""청약홈의 텍스트 PDF 중 단위와 납부 합계를 확인할 수 있는 표만 처리한다."""
import re
import zlib


def _objects(body):
    if not body.startswith(b'%PDF-') or len(body) > 2*1024*1024 or b'/Encrypt' in body:
        raise ValueError('Unsupported PDF')
    objects, streams = {}, {}
    remaining = 24*1024*1024
    for match in re.finditer(rb'(?<!\d)(\d+)\s+0\s+obj\b(.*?)endobj', body, re.S):
        key, obj = match.groups()
        if key in objects or len(objects) >= 3000:
            raise ValueError('Ambiguous object')
        objects[key] = obj
        parts = re.split(rb'\bstream\r?\n', obj, maxsplit=1)
        if len(parts) != 2 or b'/Image' in parts[0]:
            continue
        header, data = parts
        data = data.rsplit(b'endstream', 1)[0]
        if b'FlateDecode' in header:
            decoder = zlib.decompressobj()
            data = decoder.decompress(data, remaining+1)
            if not decoder.eof:
                raise ValueError('Incomplete stream')
        remaining -= len(data)
        if remaining < 0:
            raise ValueError('Large stream')
        streams[key] = data
        if b'/ObjStm' in header:
            offset = int(re.search(rb'/First\s+(\d+)', header)[1])
            entries = re.findall(rb'(\d+)\s+(\d+)', data[:offset])
            if len(entries) > 3000:
                raise ValueError('Large object index')
            for i, (number, start) in enumerate(entries):
                end = offset+int(entries[i+1][1]) if i+1 < len(entries) else len(data)
                objects[number] = data[offset+int(start):end]
    return objects, streams


def _cmap(data):
    table = {}
    for section in re.findall(rb'beginbfchar(.*?)endbfchar', data, re.S):
        for src, dest in re.findall(rb'<([0-9a-fA-F]{4})>\s*<([0-9a-fA-F]{4})>', section):
            table[int(src, 16)] = chr(int(dest, 16))
    for section in re.findall(rb'beginbfrange(.*?)endbfrange', data, re.S):
        for start, end, dest in re.findall(rb'<(\w{4})>\s*<(\w{4})>\s*<(\w{4})>', section):
            first, last, value = (int(x, 16) for x in (start, end, dest))
            if last-first > 4096 or len(table)+last-first > 65536:
                raise ValueError('Large character map')
            for code in range(first, last+1):
                table[code] = chr(value+code-first)
    return table


def _text(block, fonts):
    font = re.search(rb'/(F\d+)\s+[\d.]+\s+Tf', block)
    if not font or font[1] not in fonts:
        return ''
    chars = fonts[font[1]]
    values = []
    for token in re.finditer(rb'<([0-9A-Fa-f]+)>|\(((?:[^\\()]|\\.)*)\)\s*Tj', block, re.S):
        if token[1]:
            value = bytes.fromhex(token[1].decode())
        else:
            value = re.sub(rb'\\([\\()])', rb'\1', token[2])
        values.extend(chars.get(int.from_bytes(value[i:i+2], 'big'), '�') for i in range(0, len(value), 2))
    return ''.join(values).strip()


def pages(body):
    objects, streams = _objects(body)
    maps = {}
    for page in objects.values():
        if not re.search(rb'/Type\s*/Page\b', page):
            continue
        resource = re.search(rb'/Resources\s*(\d+) 0 R', page)
        resources = objects[resource[1]] if resource else page
        fonts = {}
        for name, target in re.findall(rb'/(F\d+)\s+(\d+) 0 R', resources):
            ref = re.search(rb'/ToUnicode\s*(\d+) 0 R', objects[target])
            if ref:
                if ref[1] not in maps:
                    maps[ref[1]] = _cmap(streams[ref[1]])
                fonts[name] = maps[ref[1]]
        content = re.search(rb'/Contents\s*\[?\s*(\d+) 0 R', page)
        if not content:
            continue
        lines = []
        for block in re.findall(rb'\bBT\b(.*?)\bET\b', streams[content[1]], re.S):
            xy = re.search(rb'([-\d.]+)\s+([-\d.]+)\s+Tm', block)
            if xy:
                text = _text(block, fonts)
                if text:
                    lines.append((float(xy[1]), float(xy[2]), text))
        yield lines


_MONEY = r'[0-9]{1,3}(?:,[0-9]{3}){2,3}'
_ROW = re.compile(r'층\|(?:이상\|)?([0-9]{1,4})\|(' + _MONEY + r'(?:\|' + _MONEY + r'){4,14})(?=\||$)')
# PDF 생성기가 공백을 제거해 각 열의 자릿수까지 한정할 수 있는 형식만 허용한다.
_MILLIONS = r'([0-9]{1,3},[0-9]{3},[0-9]{3})'
_PACKED = re.compile(r'층(?:\([^)]{1,16}\))?([1-9])' + _MILLIONS*2 + r'([1-9],\d{3},\d{3},\d{3})' + _MILLIONS*3)


def table_prices(table, item):
    labels = [r['label'] for r in item['types']]
    if not labels or len(set(labels)) != len(labels) or not item['units']:
        return {}
    totals = {}
    count = 0
    parts = 3 if table.startswith(('대지비|건축비|부가세|총분양가|', '대지비|건축비|부가가치세|계|')) else 2

    def add(label, units, amounts):
        nonlocal count
        values = [int(v.replace(',', '')) for v in amounts]
        total = values[parts]
        if (label not in labels or not units or total % 10000 or not 0 < total <= 10**11
                or sum(values[:parts]) != total or sum(values[parts+1:]) != total):
            raise ValueError('Inconsistent supply table')
        count += units
        totals[label] = max(totals.get(label, 0), total // 10000)

    if table.startswith('대지비|건축비|계|계약시|입주지정일|') and item['units'] == 1:
        match = re.match(r'[^|]+\|([0-9]{1,3}[A-Z]{0,4})\d{3}-\d{3}' + _MILLIONS*5 + r'\|', table.split('|', 5)[5])
        if match:
            add(match[1], 1, match.groups()[1:])
    elif table.startswith('대지비|건축비|총분양가|계약금|(10%)|잔금(90%)'):
        chunks = re.split(r'([0-9]{2,3}[A-Z])\|(?=\d{3}동)', table)
        for label, text in zip(chunks[1::2], chunks[2::2]):
            for row in _PACKED.finditer(re.sub(r'[\s|]', '', text)):
                add(label, int(row[1]), row.groups()[1:])
    elif parts == 3 or table.startswith('대지비|건축비|계|'):
        label, pos = None, 0
        for row in _ROW.finditer(table):
            heading = table[pos:row.start()]
            hits = re.findall(r'\|(\d{1,3}[A-Z]{0,4})\|(?=\d{3,4}\|동\|)', heading)
            if len(hits) > 1:
                return {}
            if hits:
                label = hits[0]
            if len(labels) == 1 and f'|{labels[0]}T|{item["units"]}|' in heading:
                label = labels[0]
            add(label, int(row[1]), row[2].split('|'))
            pos = row.end()
    return totals if count == item['units'] and set(totals) == set(labels) else {}


def extract(body, item):
    texts = ['|'.join(t for _, _, t in page) for page in pages(body)]
    compact = re.sub(r'[\s|]', '', ''.join(texts))
    if not re.search(r'(?<!\d)' + re.escape(item['id']) + r'(?!\d)', compact):
        return {}
    found = []
    for text in texts:
        for match in re.finditer(r'대지비\|건축비\|', text):
            before = re.sub(r'[\s|]', '', text[max(0,match.start()-1500):match.start()])
            if not re.search(r'단위:?(?:세대,)?원', before):
                continue
            table = text[match.start():match.start()+20000]
            if len(item['types']) == 1:
                row = item['types'][0]
                if f'|{row["label"]}T|' in table:
                    # 약식 표기가 다르면 전용면적·접미사와 약식 표기의 직접 대응까지 확인한다.
                    suffix = re.sub(r"^\d+", "", row["label"])
                    pattern = re.escape(str(row["area"])) + r"\d{0,3}" + suffix + row["label"] + "T"
                    if not suffix or not re.search(pattern, compact):
                        continue
            prices = table_prices(table, item)
            if prices:
                found.append(prices)
    return found[0] if len(found) == 1 else {}
