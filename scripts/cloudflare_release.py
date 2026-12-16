"""Stage and verify the separately deployed public benefit site."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from scripts.assemble_pages import assemble
from scripts.growth_pages import enable_search, write_brand, write_entries, write_unavailable

SITE = 'https://ktslab.xyz/benefit-monitor/'
DELIVERY = Path('delivery/cloudflare')
PUBLIC_FILES = ('briefing.json', 'briefing.md', 'screen.json', 'manifest.webmanifest', 'icon-192.png', 'icon-512.png', 'preview.png')
HTML_MARKER = 'benefit-monitor-release'
ASSET_PREFIX = '/benefit-monitor/assets/'
VERIFY_WAIT_SECONDS = 120
VERIFY_POLL_SECONDS = 5
USER_AGENT = 'benefit-monitor-release-check/1.0'
HEADERS = ''.join(f'/benefit-monitor/{name}\n  Cache-Control: no-store\n'
                  + ('  X-Robots-Tag: noindex\n' if name.endswith(('.json', '.md')) else '')
                  for name in ('', 'benefits/*', 'subscriptions/*', 'release.json', *PUBLIC_FILES))


class ReleaseNotReady(ValueError):
    """A public response may still be serving an older version."""


class PublicPage(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.markers = []
        self.app = False
        self.assets = set()
        self.feed(body)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and attrs.get('name') == HTML_MARKER:
            self.markers.append(attrs.get('content'))
        if tag == 'div' and attrs.get('id') == 'app':
            self.app = True
        asset = None
        if tag == 'script':
            asset = attrs.get('src')
        elif tag == 'link':
            asset = attrs.get('href')
        if asset and asset.startswith(ASSET_PREFIX):
            self.assets.add(asset)


def blob_sha(repository, filename, ref='briefing-data', *, missing_ok=False):
    result = subprocess.run(
        ['gh', 'api', f'repos/{repository}/contents/{filename}?ref={ref}', '--jq', '.sha'],
        capture_output=True, text=True,
    )
    if result.returncode and missing_ok and 'HTTP 404' in result.stderr:
        return None
    sha = result.stdout.strip()
    if result.returncode or not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError(f'Cannot read the public data revision for {filename}')
    return sha


def capture_takedowns(repository):
    return blob_sha(repository, 'ai-takedowns.json', missing_ok=True)


def screen_bytes(briefing):
    """공개 원본은 그대로 유지하고 화면에서 쓰지 않는 운영 이력만 제외한다."""
    data = json.loads(briefing)
    for key in ('operational_state', 'review_queue'):
        data.pop(key, None)
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def prepare(root, repository, code, run_number, takedowns, snapshot=None):
    briefing = root / 'delivery/public/briefing.json'
    if snapshot:
        if not re.fullmatch(r'[0-9a-f]{40}', snapshot):
            raise ValueError('Expected an immutable snapshot commit')
        source = blob_sha(repository, 'briefing.json', snapshot)
    else:
        source = subprocess.check_output(
            ['git', 'hash-object', str(briefing)], cwd=root, text=True,
        ).strip()
    check_source(repository, source, takedowns)
    assets = assemble(root, cloudflare=True)
    (assets / '_headers').write_text(HEADERS)
    page = assets / 'benefit-monitor'
    (page / 'screen.json').write_bytes(screen_bytes((page / 'briefing.json').read_bytes()))
    write_brand(page)
    write_unavailable(page)
    data = json.loads((page / 'screen.json').read_bytes())
    write_entries(page, data)
    index = page / 'index.html'
    body = index.read_text(encoding='utf-8')
    body = body.replace('</head>', '<link rel="manifest" href="/benefit-monitor/manifest.webmanifest">\n'
                        '<link rel="apple-touch-icon" href="/benefit-monitor/icon-192.png">\n</head>', 1)
    body = enable_search(page, data, body)
    parsed = PublicPage(body)
    if parsed.markers or not parsed.app or not parsed.assets or '</head>' not in body:
        raise ValueError('Invalid public app HTML')
    marker = hashlib.sha256(f'{code}:{run_number}:'.encode() + body.encode()).hexdigest()
    index.write_text(
        body.replace('</head>', f'<meta name="{HTML_MARKER}" content="{marker}">\n</head>', 1),
        encoding='utf-8',
    )
    release = {
        'code': code,
        'run_number': run_number,
        'source': source,
        'takedowns': takedowns,
        'html': {'marker': marker, 'assets': sorted(parsed.assets)},
        'files': {name: hashlib.sha256((page / name).read_bytes()).hexdigest() for name in PUBLIC_FILES},
    }
    (page / 'release.json').write_text(json.dumps(release) + '\n')
    return release


def check_source(repository, source, takedowns):
    if blob_sha(repository, 'briefing.json') != source:
        raise ValueError('A newer briefing exists. Publish from the current briefing.')
    if capture_takedowns(repository) != takedowns:
        raise ValueError('The withdrawal list changed. Apply the current withdrawals before publishing.')


def fetch(path):
    # The zone's Browser Integrity Check rejects the default Python-urllib agent with 403 (error 1010).
    request = Request(SITE + path, headers={'Cache-Control': 'no-cache', 'User-Agent': USER_AGENT})
    with urlopen(request, timeout=20) as response:
        if response.url != request.full_url:
            raise ValueError('Unexpected redirect from the public benefit site')
        cache_control = response.headers.get('Cache-Control', '')
        if 'no-store' not in {value.strip().lower() for value in cache_control.split(',')}:
            raise ValueError(f'Public response for {path or "index.html"} must use Cache-Control: no-store')
        limit = 5 * 1024 * 1024
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError('Public response exceeds 5 MiB')
        return body


def check_deployed(release, *, verify=False, bootstrap=False):
    try:
        current = json.loads(fetch('release.json'))
    except HTTPError as exc:
        if exc.code == 404 and bootstrap and not verify:
            return
        raise
    public_run = current.get('run_number') if isinstance(current, dict) else None
    if type(public_run) is not int:
        raise ValueError('Public release.json does not contain a valid workflow number')
    if verify:
        if current != release:
            expected_run = release['run_number']
            difference = ', '.join(sorted(key for key in current.keys() | release.keys()
                                           if current.get(key) != release.get(key)))
            details = f'expected run {expected_run}, observed run {public_run}; differing fields: {difference}'
            if public_run < expected_run:
                raise ReleaseNotReady(f'Public release.json still serves an older release ({details})')
            raise ValueError(f'Public release.json serves a conflicting or newer release ({details})')
        # Cloudflare may rewrite markup, so check release identity and the app's entry points.
        public_page = PublicPage(fetch('').decode('utf-8'))
        expected_html = release['html']
        if (public_page.markers != [expected_html['marker']] or not public_page.app
                or public_page.assets != set(expected_html['assets'])):
            raise ReleaseNotReady('index.html does not have the expected release marker or app markup')
        for name, expected in release['files'].items():
            if hashlib.sha256(fetch(name)).hexdigest() != expected:
                raise ReleaseNotReady(f'{name} does not match the SHA-256 in release.json')
    elif public_run >= release['run_number']:
        raise ValueError(f'A release with this or a newer workflow number is already deployed '
                         f'(expected run {release["run_number"]}, observed run {public_run})')


def verify_public_release(release):
    deadline = time.monotonic() + VERIFY_WAIT_SECONDS
    attempt = 1
    while True:
        try:
            check_deployed(release, verify=True)
        except (ReleaseNotReady, URLError, TimeoutError) as error:
            if isinstance(error, HTTPError) and error.code not in (404, 408, 429, 500, 502, 503, 504):
                raise
            details = f'{error.filename}: {error}' if isinstance(error, HTTPError) else str(error)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError(f'Public verification timed out after {attempt} attempts: {details}') from error
            print(f'Public verification attempt {attempt}: {details}', file=sys.stderr, flush=True)
            time.sleep(min(VERIFY_POLL_SECONDS, remaining))
            attempt += 1
        else:
            print(f'Verified public release {release["run_number"]} on attempt {attempt}', flush=True)
            return


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('operation', choices=('capture', 'prepare', 'preflight', 'verify'))
    args = cli.parse_args()
    root = Path(__file__).resolve().parents[1]
    repository = os.environ['GITHUB_REPOSITORY']
    if args.operation == 'capture':
        print(capture_takedowns(repository) or 'absent')
    elif args.operation == 'prepare':
        takedowns = os.environ['TAKEDOWNS_SHA']
        prepare(root, repository, os.environ['GITHUB_SHA'], int(os.environ['GITHUB_RUN_NUMBER']),
                None if takedowns == 'absent' else takedowns, os.environ.get('SNAPSHOT_COMMIT'))
    else:
        release = json.loads((root / DELIVERY / 'benefit-monitor/release.json').read_text())
        if args.operation == 'preflight':
            check_deployed(release, bootstrap=os.environ.get('CLOUDFLARE_BOOTSTRAP') == 'true')
            check_source(repository, release['source'], release['takedowns'])
        else:
            verify_public_release(release)


if __name__ == '__main__':
    main()
