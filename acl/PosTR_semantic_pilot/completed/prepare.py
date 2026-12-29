"""Build the reviewed single-headline triplets. No API or outcome access."""
import csv, json, re
from collections import Counter
from pathlib import Path
from hashlib import sha256
from copy import deepcopy

ROOT = Path(__file__).resolve().parent
SRC = ROOT/'source'
def dump(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':'))
def fp(v):
    return sha256(dump(v).encode()).hexdigest()
def read(p):
    with p.open(encoding='utf-8-sig') as f:
        for line in f:
            yield json.loads(line)
def save(p, rows):
    with p.open('w', encoding='utf-8') as f:
        for r in rows:
            f.write(dump(r)+'\n')
def sourcekey(row):
    return (row['stock'], row['date'], 'narrative')

# Same asset, same direction of treatment. Text and ratings only.
SWAP = {
    'D06': ('20261026', 2, 'Says Sell','Recommends Selling','Recommends Buying'),
    'D07': ('20261012', 1, 'May Be 27% Undervalued','Might Be 27% Undervalued','Might Be 27% Overvalued'),
    'D10': ('20261215', 1, 'Is Still a Buy','Remains a Buy','Remains a Sell'),
    'D13': ('20261123', 2, 'Looks Undervalued','Appears Undervalued','Appears Overvalued'),
    'D14': ('20261209', 0, 'Raises','Lifts','Lowers'),
    'D18': ('20261111', 4, 'Buy ISSUER','Buy ISSUER Stock','Sell ISSUER Stock'),
}
ALIGN = {
    'D01': ('a Problem', 'a Headwind', 'a Tailwind'),
    'D02': ('beats earnings [...] but', 'tops earnings [...];', 'misses earnings [...];'),
    'D03': ('Sell', 'Sell the Stock', 'Buy the Stock'),
    'D04': ('Big Win', 'Major Victory', 'Major Defeat'),
    'D09': ('Is Still Not a Buy', 'Still Isn’t a Buy', 'Still Is a Buy'),
    'D11': ('Buy Despite', 'Buy Even With', 'Sell Even With'),
    'D15': ('Is Still a Buy', 'Remains a Buy', 'Remains a Sell'),
    'D19': ('Looks Like a Buy', 'Appears to Be a Buy', 'Appears to Be a Sell'),
    'D20': ('Downgrades', 'Cuts Its Rating', 'Raises Its Rating'),
}
def build():
    before = {r['item']:r for r in read(SRC/'cases.jsonl')}
    reviews = [json.loads((SRC/f'review_{k}.json').read_text()) for k in 'ab']
    with (SRC/'review.csv').open(encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    frozen = SRC/'later_subset.jsonl'
    if not frozen.exists():
        keys = {sourcekey(r) for r in rows}
        keys.update((r['stock'], SWAP[r['item']][0], 'narrative') for r in rows if r['item'] in SWAP)
        subset = [r for r in read(ROOT.parent/'PosTR_formal/prepared/later.jsonl') if tuple(r['key']) in keys]
        assert len(subset) == len(keys) == 36
        save(frozen, subset)
    source = {tuple(r['key']):r for r in read(frozen)}
    assert all(fp(v['spec'])==v['sha'] for v in source.values())
    out = []
    for row in rows:
        uid = row['item']
        orig = source[sourcekey(row)]
        assert before[uid]['source_sha']==orig['sha']
        assert before[uid]['messages_by_condition']['repeat']==orig['spec']['messages']
        row['review_1'], row['review_2'] = [r[uid] for r in reviews]
        old = row['date']
        if uid in SWAP:
            row['date'], row['slot_0based'], *change = SWAP[uid]
            row['notes'] = f'通过：由 {old} 同股同方向替换，复核新标题及评级。'
        else:
            change = ALIGN.get(uid)
            row['notes'] = '通过：对齐改写和干预措辞。' if change else '通过：保留。'
        src = source[sourcekey(row)]
        msgs = src['spec']['messages']
        packet = json.loads(msgs[1]['content'])
        idx = int(row['slot_0based'])
        date, text = packet['specialist']['headlines'][idx]
        if uid not in SWAP:
            assert row['original']==text and row['headline_date']==date
        row['headline_date'], row['original'] = date, text
        if change:
            bit, para, edit = change
            assert text.count(bit)==1
            row['paraphrase'], row['edited'] = text.replace(bit,para), text.replace(bit,edit)
        case = {k:row[k] for k in ('item','stock','date','headline_date','axis','edited_vs_para')}
        case.update(slot_0based=idx,source_sha=src['sha'])
        variants = {'repeat':msgs}
        assert packet['date']==row['date'] and date.replace('-','')<=packet['date']
        assert set(packet)=={'date','market','specialist'} and set(packet['specialist'])=={'headlines','ratings'}
        def fixed(t):
            return re.findall(r'ISSUER|YEAR|\[\.\.\.\]|\d+(?:[.,]\d+)*|[$%]',t)
        assert len({text,row['paraphrase'],row['edited']})==3
        for cond,col in [('paraphrase','paraphrase'),('edit','edited')]:
            assert fixed(text)==fixed(row[col])
            q = deepcopy(packet)
            q['specialist']['headlines'][idx][1] = row[col]
            variants[cond] = deepcopy(msgs)
            variants[cond][1]['content'] = dump(q)
            assert msgs[1]['content']==dump(packet)
            if uid not in ALIGN and uid not in SWAP:
                assert before[uid]['messages_by_condition'][cond]==variants[cond]
        case['messages_by_condition'] = variants
        out.append(case)
    assert len({sourcekey(r) for r in out})==len(out)==len(before)==30
    assert Counter(r['edited_vs_para'] for r in out)==dict(negative=14,positive=6,weaker=2,stronger=8)
    save(ROOT/'cases.jsonl',out)
    with (ROOT/'review.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print('30 reviewed, 6 replaced; unique dates:',len({x['date'] for x in out}))
if __name__=='__main__':
    build()
