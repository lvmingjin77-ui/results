"""Recover the first valid report of each job; fail closed on partial or drifted data."""
import collections, json, sys
from protocol import ROOT, MODELS, KEYS, check, key, read, save, verify
from collect import state

def export(archive):
    check()
    original,reqs=verify(archive)
    specs,jobs,hist,answers=state()
    assert list(specs.values())==reqs
    assert set(answers)==set(jobs)
    base_ids={r['response_id_sha256'] for r in original}
    seen=set()
    records=[]
    for k in sorted(jobs):
        last=hist[k][-1]
        assert last['valid'] and not any(r['valid'] for r in hist[k][:-1])
        rid=last['response_id_sha256']
        if rid in base_ids or rid in seen:
            raise ValueError('Check reused service response ID for '+repr(k))
        seen.add(rid)
        records.append(dict(zip(KEYS,k))|answers[k])
    assert len(records)==1350
    save(ROOT/'answers.jsonl',records)
    audit=[]
    for m in MODELS:
        attempts=[r for k in jobs if k[1]==m for r in hist[k]]
        by_condition={}
        for c in ('original','repeat','paraphrase','edit'):
            subset=original if c=='original' else [r for r in attempts if r['valid']]
            groups=collections.defaultdict(list)
            for r in subset:
                if r['model']==m and r['condition']==c:
                    parsed=json.loads(r['text'])
                    groups[r['item']].append(tuple(parsed[k] for k in 'LFS'))
            assert len(groups)==30 and all(len(seq)==3 for seq in groups.values())
            by_condition[c]=sum(len(set(seq))==1 for seq in groups.values())
        stats=dict(model=m, attempts=len(attempts), valid=sum(r['valid'] for r in attempts),
                   invalid=sum(r['http']==200 and not r['valid'] for r in attempts),
                   errors=sum(r['http']!=200 for r in attempts),
                   all_three_probability_vectors_equal=by_condition)
        audit.append(stats)
        print(stats)
    (ROOT/'audit.json').write_text(json.dumps(audit,indent=2)+'\n')
if __name__=='__main__':
    export(sys.argv[1])
