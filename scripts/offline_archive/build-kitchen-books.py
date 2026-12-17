"""Extract only US public domain cookery texts from a verified Kiwix snapshot."""
from pathlib import Path
import hashlib
import json
import re
import sys
from libzim.reader import Archive
from lxml import html

stage = Path(sys.argv[1])
path = stage/'books.zim'
if (stage/'books.zim.aria2').exists() or path.stat().st_size != 13154803470:
    raise SystemExit('Incomplete volume')
with path.open('rb') as f:
    assert hashlib.file_digest(f,'sha256').hexdigest() == '362c9f07d79363802fe2b2e5e97c1b8e717d730bbcfaff478938652dbf12a2fd'
books = Archive(path)
index = []
dest = stage/'core/food/kitchen'
seen = set()
for i in range(books.entry_count):
    entry = books.get_entry_by_id(i)
    match = re.search(r'\.(\d+)$',entry.path)
    if not match or entry.is_redirect or entry.get_item().mimetype != 'text/html':
        continue
    ident = match[1]
    if ident in seen:
        continue
    doc = html.fromstring(bytes(entry.get_item().content))
    def meta(name):
        return ' '.join(' '.join(doc.xpath('//meta[@name=$n]/@content',n=name)).split())
    title = meta('dc.title') or entry.title
    subject = meta('dc.subject')
    if 'Public domain in the USA' not in meta('dc.rights') or meta('dc.language') != 'en':
        continue
    if not re.search(r'\b(cookery|cookbooks?|cooking|cook books?|recipes?|kitchen|baking|breads?|cakes?|vegetarian|confectionery|pastry|soups?|salads?|desserts?|meal planning|food preparation)\b',title+' '+subject,re.I):
        continue
    if re.search(r'industrial|chemical|manufactur|medical|medicine|poison|explosive|munition|gunsmith',title+' '+subject,re.I):
        continue
    for x in doc.xpath('//script|//style|//nav|//noscript|//img|//*[@id="pg-header" or @id="pg-footer"]'):
        x.drop_tree()
    for x in doc.xpath('//br|//td|//th|//li|//p|//tr|//h1|//h2|//h3|//h4|//h5|//div'):
        x.tail = ('  |  ' if x.tag in ('td','th') else '\n') + (x.tail or '')
    lines = [' '.join(line.split()) for line in doc.xpath('//body')[0].text_content().splitlines() if line.strip()]
    if not lines:
        continue
    source = (meta('dc.creator') or 'Author unspecified') + ', https://www.gutenberg.org/ebooks/'+ident
    license = 'Public domain in the USA. Text reformatted from the Kiwix Gutenberg English LCC T edition, 2026-03.'
    chunks = ['']
    for line in lines:
        if len(chunks[-1])+len(line)>42000:
            chunks.append('')
        chunks[-1] += line+'\n'
    for n,chunk in enumerate(chunks,1):
        f = dest/f'historical-{ident}-{n:03}.md'
        heading = f'Historical cookbook · {title} ({n}/{len(chunks)})'
        text = f'# {heading}\n\nSource: {source}\nLicense: {license}\nEdition: {meta("dcterms.modified")}\n\nHistorical reference only. For food safety and preservation use the current food safety guides in core/food. Check quantities against the original page. A recipe may continue in the next part.\n\n'
        f.write_text(text+chunk,encoding='utf8')
        index.append(dict(title=heading,path=str(f.relative_to(stage)),source=source,license=license,
                          tags=['historical','cooking','cookbook'],summary=(subject+' · '+chunk[:155].replace('\n',' '))[:300]))
    seen.add(ident)
print(len(seen),'books',len(index),'sections')
(stage/'history.json').write_text(json.dumps(index,ensure_ascii=False))
