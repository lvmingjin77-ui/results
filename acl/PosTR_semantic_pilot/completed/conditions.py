"""Expose the four underlying condition values, and check all paired contrasts against score.py."""
import csv, sys, zipfile
import numpy as np
import score
from prepare import ROOT, read
from protocol import parse, key

def expose(archive):
    inputs={key(r):parse(r['text']) for r in read(ROOT/'originals.jsonl')}
    inputs.update({key(r):r for r in read(ROOT/'answers.jsonl')})
    with (ROOT/'scored_draws.csv').open(encoding='utf-8-sig') as f:
        contrasts={(r['item'],r['model'],int(r['draw'])):r for r in csv.DictReader(f)}
    assert len(inputs)==1800 and len(contrasts)==450
    out=[]
    errors=[]
    with zipfile.ZipFile(archive) as z:
        for m in score.models:
            evaluate=score.baseline(z,m)
            for case in score.cases:
                uid=case['item']
                for j in (1,2,3):
                    ref=contrasts[uid,m,j]
                    observed=[]
                    for c in ['original',*score.conditions]:
                        q=inputs[uid,m,c,j]
                        obs=evaluate(case,j,None if c=='original' else q)
                        observed.append(obs)
                        out.append(dict(item=uid,model=m,draw=j,condition=c,axis=case['axis'],
                                        date=case['date'],stock=case['stock'],
                                        **{k:q[k] for k in ('L','F','S','position')},**obs))
                    o,r,p,e=observed
                    for k in o:
                        a,b,h=(abs(row[k]-o[k]) for row in (r,p,e))
                        for suffix,val in [('repeat_abs',a),('para_net',b-a),('edit_net',h-a),('excess',h-b)]:
                            errors.append(abs(val-float(ref[k+'_'+suffix])))
                    if case['axis']=='direction':
                        pos,neg=(e,p) if case['edited_vs_para']=='positive' else (p,e)
                        errors.append(abs(pos['d']-neg['d']-float(ref['positive_minus_negative_d'])))
                    else:
                        weak,strong=(e,p) if case['edited_vs_para']=='weaker' else (p,e)
                        errors.append(abs(weak['f']-strong['f']-float(ref['weaker_minus_stronger_f'])))
    assert np.max(errors)<1e-12
    score.write(ROOT/'condition_values.csv',out)
    print('Four-condition rows:',len(out),'largest contrast error:',np.max(errors))
if __name__=='__main__':
    expose(sys.argv[1])
