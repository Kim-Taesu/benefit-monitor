"""Stage and verify the separately deployed public benefit site."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from scripts.assemble_pages import assemble

SITE = 'https://ktslab.xyz/benefit-monitor/'
DELIVERY = Path('delivery/cloudflare')
PUBLIC_FILES = ('briefing.json', 'briefing.md')
HTML_MARKER = 'benefit-monitor-release'
ASSET_PREFIX = '/benefit-monitor/assets/'
HEADERS = """/benefit-monitor/
  Cache-Control: no-store
/benefit-monitor/briefing.json
  Cache-Control: no-store
/benefit-monitor/briefing.md
  Cache-Control: no-store
/benefit-monitor/release.json
  Cache-Control: no-store
"""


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
    index = page / 'index.html'
    body = index.read_text(encoding='utf-8')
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
    request = Request(SITE + path, headers={'Cache-Control': 'no-cache'})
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
    if verify:
        if current != release:
            raise ValueError('The public release differs from this deployment')
        # Cloudflare may rewrite markup, so check release identity and the app's entry points.
        public_page = PublicPage(fetch('').decode('utf-8'))
        expected_html = release['html']
        if (public_page.markers != [expected_html['marker']] or not public_page.app
                or public_page.assets != set(expected_html['assets'])):
            raise ValueError('Unexpected release marker or app markup in index.html')
        for name, expected in release['files'].items():
            if hashlib.sha256(fetch(name)).hexdigest() != expected:
                raise ValueError(f'Unexpected response for {name}')
    elif not isinstance(current.get('run_number'), int) or current['run_number'] >= release['run_number']:
        raise ValueError('A release with this or a newer workflow number is already deployed')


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
            check_deployed(release, verify=True)


if __name__ == '__main__':
    main()
