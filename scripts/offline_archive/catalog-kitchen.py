"""Assemble local reader and provenance inventory from the two staged extracts."""
from pathlib import Path
from datetime import datetime, timezone
from html import unescape
import json
import sys

stage = Path(sys.argv[1])
rows = json.loads((stage/'kitchen.json').read_text()) + json.loads((stage/'history.json').read_text())
items = []
lines = ['# Kitchen sources', '', 'Compiled '+datetime.now(timezone.utc).isoformat(),
         'Wikibooks English 2026-10 and historical English Gutenberg LCC T 2026-03.',
         'The Gutenberg source volume was verified against SHA-256 362c9f07d79363802fe2b2e5e97c1b8e717d730bbcfaff478938652dbf12a2fd from https://download.kiwix.org/zim/gutenberg/gutenberg_en_lcc-t_2026-03.zim.meta4 .',
         'Markdown text extracts omit images. Ingredient tags and recipe classification use headings. Check original formatting for fractions and tables.',
         '', '| Path | Bytes | Source | License |', '|---|---:|---|---|']
for r in rows:
    if r['tags'][0]=='historical':
        for key in ('title','source','summary'):
            r[key]=' '.join(unescape(r[key]).split())
        file=stage/r['path']
        contents=file.read_text()
        file.write_text('# '+r['title']+'\n'+contents.partition('\n')[2])
    raw = (stage/r['path']).read_bytes()
    text = raw.decode()
    if len(raw) > 160000:
        print('Long article',r['path'])
    kind = 'historical' if r['tags'][0]=='historical' else r['tags'][1]
    items.append([r['title'],kind,text.partition('\n')[2].strip(),r['path']])
    lines.append('| '+' | '.join(str(x).replace('|','&#124;') for x in [r['path'],len(raw),r['source'],r['license']])+' |')
payload = json.dumps(items,ensure_ascii=False).replace('<',r'\u003c')
(stage/'entries.json').write_text(json.dumps(rows,ensure_ascii=False))
page = (stage/'kitchen.html').read_text().replace('__BOOKS__',payload)
(stage/'Argos-Kitchen.html').write_text(page)
(stage/'KITCHEN.md').write_text('\n'.join(lines)+'\n')
print(len(rows),len(page),len(set(x['source'] for x in rows if x['tags'][0]=='historical')))
