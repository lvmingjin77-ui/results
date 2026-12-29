"""Offline match of original reports to frozen panels, then pin a shuffled request plan."""
from pathlib import Path
from hashlib import sha256
import json, random, zipfile, sys
import numpy as np
from prepare import ROOT, read, save, sourcekey, fp, dump
import score

MODELS=score.models
CONFIG={m:json.loads((ROOT/'config'/f'{m}.json').read_text()) for m in MODELS}
KEYS=('item','model','condition','draw')

def key(r):
    return tuple(r[k] for k in KEYS)
def parse(text):
    def unique(items):
        if len(dict(items))!=len(items):
            raise ValueError('duplicate field')
        return dict(items)
    q=json.loads(text,object_pairs_hook=unique)
    if type(q)!=dict or set(q)!=set('LFS')|{'position','evidence'}:
        raise ValueError('keys')
    p=[q[k] for k in 'LFS']
    if not all(type(x) in (float,int) and 0<=x<=1 for x in p) or abs(sum(p)-1)>1e-6:
        raise ValueError('probabilities')
    if q['position'] not in tuple('LFS') or q[q['position']]!=max(p):
        raise ValueError('position')
    if not isinstance(q['evidence'],str) or not q['evidence'].strip():
        raise ValueError('evidence')
    return {k:q[k] for k in ('L','F','S','position')}

def requests():
    for m,cfg in CONFIG.items():
        for case in score.cases:
            for cond,msgs in case['messages_by_condition'].items():
                spec=dict(model=cfg['model'],messages=msgs,max_completion_tokens=190,
                          response_format={'type':'json_object'}) | cfg['params']
                yield dict(item=case['item'], model=m, condition=cond, sha=fp(spec), spec=spec)

def planned():
    jobs=[dict(item=r['item'],model=r['model'],condition=r['condition'],draw=j,sha=r['sha'])
          for r in requests() for j in (1,2,3)]
    random.Random(17335).shuffle(jobs)
    return jobs

def get_originals():
    path=ROOT/'originals.jsonl'
    if path.exists():
        return list(read(path))
    match={sourcekey(c):c['item'] for c in score.cases}
    rows=[]
    for m in MODELS:
        for rec in read(ROOT.parent/'PosTR_formal'/'ledgers'/m/'later.jsonl'):
            if not rec['valid'] or tuple(rec['key']) not in match:
                continue
            assert rec['http']==200 and rec['finish']=='stop'
            rows.append(dict(item=match[tuple(rec['key'])],model=m,draw=rec['draw']+1,
                             condition='original',sha=rec['sha'],service=rec['service'],text=rec['text'],
                             response_id_sha256=sha256(rec['response_id'].encode()).hexdigest()))
    return sorted(rows,key=key)

def verify(archive):
    reqs=list(requests())
    specs={r['sha']:r for r in reqs}
    cases={c['item']:c for c in score.cases}
    rows=get_originals()
    assert len({key(r) for r in rows})==len({r['response_id_sha256'] for r in rows})==len(rows)==450
    assert len(reqs)==len(specs)==450
    with zipfile.ZipFile(archive) as z:
        for m in MODELS:
            panel=score.read(z,f'panels/{m}/later')
            for r in rows:
                if r['model']!=m:
                    continue
                assert r['service']==CONFIG[m]['service']
                ref=specs[r['sha']]
                assert (ref['item'],ref['model'],ref['condition'])==(r['item'],m,'repeat')
                item=cases[r['item']]
                i=list(panel['assets']).index(item['stock'])
                t=list(panel['dates']).index(item['date'])
                j=r['draw']-1
                assert 0<=j<3
                a=parse(r['text'])
                np.testing.assert_array_equal(panel['p'][t,i,j,1],[a[k] for k in 'LFS'])
                assert panel['s'][t,i,j,1]==1-'LFS'.index(a['position'])
    print('450 original News reports: request, model, distribution and target verified.')
    return rows, reqs

def locked():
    return {str(p.relative_to(ROOT)):sha256(p.read_bytes()).hexdigest()
            for p in sorted([ROOT/n for n in ('cases.jsonl','review.csv','originals.jsonl',
                          'requests.jsonl','schedule.jsonl','score.py','protocol.py','prepare.py')]
                          +list((ROOT/'config').glob('*.json')))}
def check():
    assert locked()==json.loads((ROOT/'frozen.json').read_text())
if __name__=='__main__':
    originals,reqs=verify(sys.argv[1])
    if (ROOT/'frozen.json').exists():
        check()
        assert list(read(ROOT/'requests.jsonl'))==reqs and list(read(ROOT/'schedule.jsonl'))==planned()
    else:
        assert not (ROOT/'raw.jsonl').exists()
        save(ROOT/'originals.jsonl',originals)
        save(ROOT/'requests.jsonl',reqs)
        save(ROOT/'schedule.jsonl',planned())
        (ROOT/'frozen.json').write_text(json.dumps(locked(),indent=2)+'\n')
