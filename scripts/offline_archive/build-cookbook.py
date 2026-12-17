"""Extract attributed text from installed Kiwix books into a staging directory."""
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import quote

from lxml import html
from libzim.reader import Archive

root = Path('/mnt/argos-archive')
stage = Path(sys.argv[1])
dest = stage / 'core/food/kitchen'
dest.mkdir(parents=True, exist_ok=True)
index = []


def clean(s):
    return ' '.join(s.split())


def write(title, slug, body, tags, summary, source, license, origin):
    path = dest / (slug + '.md')
    if path.exists():
        raise ValueError(path)
    text = f'# {title}\n\nSource: {source}\nLicense: {license}\nArchive: {origin}\n\n{body}\n'
    path.write_text(text, encoding='utf8')
    index.append(dict(path=str(path.relative_to(stage)), title=title, tags=tags, summary=summary,
                      source=source, license=license))


def wiki(zim):
    book = Archive(zim)
    for i in range(book.entry_count):
        e = book.get_entry_by_id(i)
        if e.is_redirect or not e.path.startswith('Cookbook:'):
            continue
        doc = html.fromstring(bytes(e.get_item().content))
        nodes = doc.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," mw-parser-output ")]')
        if not nodes or not doc.xpath('//a[contains(@href,"creativecommons.org/licenses/by-sa/4.0")]'):
            continue
        node = nodes[0]
        for x in node.xpath('.//script|.//style|.//img|.//figure|.//noscript|.//sup[@class="reference"]|.//*[contains(@class,"navbox")]'):
            x.drop_tree()
        lines, ingredients, intro = [], [], []
        section = ''
        for x in node:
            if not isinstance(x.tag, str):
                continue
            text = clean(x.text_content())
            if not text or text.startswith('Cookbook |'):
                continue
            if x.get('class','').startswith('mw-heading') or x.tag in ('h2','h3','h4'):
                if x.tag == 'h2' or x.xpath('./h2'):
                    section = text.lower()
                lines.append('## ' + text)
                continue
            if 'ingredient' in section:
                ingredients.append(text)
            if x.tag == 'p' and not section:
                intro.append(text)
            if x.tag in ('ol','ul'):
                parts = [clean(li.text_content()) for li in x.xpath('./li')]
                text = '\n'.join((f'{j}. ' if x.tag=='ol' else '- ') + v
                                 for j,v in enumerate(parts,1) if v)
            if x.tag == 'table':
                text = '\n'.join(' | '.join(clean(c.text_content()) for c in tr.xpath('./th|./td'))
                                  for tr in x.xpath('.//tr'))
            if text:
                lines.append(text)
        body = '\n\n'.join(lines)
        if len(body) < 40:
            continue
        title = e.path[9:].replace('_',' ')
        kind = 'recipe' if ingredients and any(re.match('## (procedure|method|directions|preparation|instructions)', l,re.I) for l in lines) else 'reference'
        words = list(dict.fromkeys(re.findall(r"[a-z]{3,}", ' '.join(ingredients).lower())))[:90]
        slug = re.sub('[^a-z0-9]+','-',title.lower()).strip('-')[:60]+'-'+hashlib.sha256(e.path.encode()).hexdigest()[:12]
        url = 'https://en.wikibooks.org/wiki/'+quote(e.path)
        write(title,slug,body,['cooking',kind,'wikibooks']+words,
              (clean(' '.join(intro)) or clean(' '.join(ingredients)) or clean(body))[:235],
              'Wikibooks contributors, '+url+' (history at '+url+'?action=history)',
              'CC BY-SA 4.0 unless otherwise indicated. Text reformatted, media omitted. https://creativecommons.org/licenses/by-sa/4.0/',
              zim.name+' / '+e.path)
    print('Wikibooks pages',len(index),'recipe headings',sum('recipe'==r['tags'][1] for r in index),flush=True)


if __name__ == '__main__':
    wiki(next((root/'zim/wikibooks').glob('wikibooks_en_all_maxi_*.zim')))
    (stage/'kitchen.json').write_text(json.dumps(index,ensure_ascii=False))
