#!/usr/bin/env python3
"""Collect local archive acceptance evidence after an operator disconnects networking."""

import argparse
import datetime
import json
import os
import pathlib
import subprocess
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


ARCHIVE = pathlib.Path('/mnt/argos-archive')
KIWIX = 'http://127.0.0.1:8080'
OLLAMA = 'http://127.0.0.1:11435'
GATEWAY = 'http://127.0.0.1:18889'
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def command(*args):
    return subprocess.check_output(args, text=True, timeout=10).strip()


def fetch(base, path, payload=None, timeout=10):
    request = urllib.request.Request(
        base + path, data=json.dumps(payload).encode() if payload is not None else None,
        headers={'Content-Type': 'application/json'},
    )
    with HTTP.open(request, timeout=timeout) as response:
        if urllib.parse.urlsplit(response.geturl()).netloc != urllib.parse.urlsplit(base).netloc:
            raise ValueError('Service redirected away from its local endpoint')
        return response.read(2_000_000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=pathlib.Path,
                        help='new private JSON receipt path')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('choose a new output path')

    report = {
        'checked_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'boot_id': pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
        'operator_must_confirm_physical_disconnect': True,
        'checks': {},
    }
    checks = report['checks']
    try:
        interfaces = json.loads(command('ip', '-j', 'link', 'show'))
        links = [i['ifname'] for i in interfaces
                 if i['ifname'] != 'lo' and 'LOWER_UP' in i.get('flags', [])]
        physical_links = [
            name for name in links
            if (pathlib.Path('/sys/class/net') / name / 'device').exists()
        ]
        checks['physical_links_with_carrier'] = physical_links
        checks['virtual_links_with_carrier'] = sorted(set(links) - set(physical_links))
        routes = [json.loads(command('ip', '-j', version, 'route', 'show', 'default'))
                  for version in ('-4', '-6')]
        checks['default_route_count'] = sum(map(len, routes))
        if physical_links or any(routes):
            raise ValueError('a physical network link or default route is still present')

        if not ARCHIVE.is_mount():
            raise ValueError('the archive SSD is not mounted')
        checks['archive_mount'] = command(
            'findmnt', '-no', 'SOURCE,FSTYPE,LABEL', str(ARCHIVE))
        for filename in ('README_FIRST.txt', 'MANIFEST.md', 'SHA256SUMS'):
            if not (ARCHIVE / filename).is_file():
                raise ValueError(f'missing archive file {filename}')

        catalog = ET.fromstring(fetch(KIWIX, '/catalog/v2/entries?count=100'))
        checks['kiwix_books'] = len(catalog.findall('{http://www.w3.org/2005/Atom}entry'))
        if not checks['kiwix_books']:
            raise ValueError('Kiwix returned an empty catalog')
        search = fetch(KIWIX, '/search?pattern=water&books.filter.lang=eng')
        checks['kiwix_search_has_article_link'] = b'/content/' in search
        if not checks['kiwix_search_has_article_link']:
            raise ValueError('Kiwix returned no article links for the smoke query')

        fetch(GATEWAY, '/')
        checks['gateway_http'] = True
        config = json.loads((ARCHIVE / 'software/openclaw/offline/openclaw.json').read_text())
        model = config['agents']['defaults']['model']['primary'].removeprefix('ollama/')
        result = json.loads(fetch(OLLAMA, '/api/generate', {
            'model': model, 'prompt': 'Reply with the two letters OK.',
            'think': False, 'stream': False, 'options': {'num_predict': 16},
        }, timeout=180))
        checks['model'] = model
        checks['generation_complete'] = result.get('done') is True and bool(result.get('response', '').strip())
        if not checks['generation_complete']:
            raise ValueError('the local model did not finish with visible output')

        env = os.environ.copy()
        for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY'):
            env.pop(key, None)
            env.pop(key.lower(), None)
        env['OLLAMA_NO_CLOUD'] = '1'
        question = ('Open core/water/emergency-drinking-water.md using the local '
                    'archive. Report only its title and local path.')
        answer = subprocess.check_output(
            [str(ARCHIVE / 'software/openclaw/offline/ask-offline.sh'), question],
            cwd=ARCHIVE, env=env, text=True, timeout=330,
        )
        checks['agent_named_local_guide'] = 'core/water/emergency-drinking-water.md' in answer
        if not checks['agent_named_local_guide']:
            raise ValueError('the archive assistant did not identify the local guide')
        report['result'] = 'local_checks_passed'
    except (OSError, ValueError, KeyError, ET.ParseError, subprocess.SubprocessError) as error:
        report['result'] = 'failed'
        report['error'] = str(error)

    with args.output.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2)
        output.write('\n')
    print(report['result'], args.output)
    return 0 if report['result'] == 'local_checks_passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
