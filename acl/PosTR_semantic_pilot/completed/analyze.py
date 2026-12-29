"""Descriptive paired summaries; the unit is a stock-day, never a single generation."""
import csv
from collections import defaultdict
import numpy as np
from prepare import ROOT, read
from score import models, write

AXES={'direction':'positive_minus_negative_d','certainty':'weaker_minus_stronger_f'}
G=['d','f','J_Full','J_Compact','x_Full','x_Compact','x_PoolFirst']
DIFF=['J_Full_minus_Compact','x_Full_minus_Compact','x_Full_minus_PoolFirst']

def rows(name):
    with (ROOT/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def summarize():
    data=rows('scored_draws.csv')
    cases={r['item']:r for r in read(ROOT/'cases.jsonl')}
    supplied={(r['axis'],r['model']):r for r in rows('pilot_means.csv')}
    assert len(data)==450 and len(supplied)==10
    grouped=defaultdict(list)
    for r in data:
        k=(r['axis'],r['item'],r['model'])
        assert cases[k[1]]['stock']==r['stock'] and cases[k[1]]['date']==r['date']
        grouped[k].append(r)
    assert len(grouped)==150
    stockdays=[]
    fields=list(data[0])[6:]
    for (axis,uid,m),triple in sorted(grouped.items()):
        assert sorted(r['draw'] for r in triple)==['1','2','3']
        case=cases[uid]
        out=dict(item=uid,axis=axis,model=m,stock=case['stock'],date=case['date'],
                 edited_vs_para=case['edited_vs_para'])
        for k in fields:
            out[k]=np.mean([float(r[k]) for r in triple]) if triple[0][k] else ''
        for g in G:
            for code in ('para','edit'):
                out[g+'_'+code+'_abs']=out[g+'_repeat_abs']+out[g+'_'+code+'_net']
            np.testing.assert_allclose(out[g+'_edit_net']-out[g+'_para_net'],out[g+'_excess'],atol=1e-14)
        stockdays.append(out)
    write(ROOT/'stock_day_means.csv',stockdays)
    contrasts=[]
    signed=[]
    boot=[]
    for axis,target in AXES.items():
        uids=sorted(c for c,r in cases.items() if r['axis']==axis)
        dates=sorted({cases[c]['date'] for c in uids})
        clusters=[dates.index(cases[c]['date']) for c in uids]
        # Same dates for all methods, conditions, models and draws. Reweight stock-days.
        rng=np.random.default_rng(17335)
        weights=rng.multinomial(len(dates),np.full(len(dates),1/len(dates)),size=10000)[:,clusters]
        weights=weights/weights.sum(axis=1,keepdims=True)
        for model in models+['mean']:
            matched=[r for r in stockdays if r['axis']==axis and model in ('mean',r['model'])]
            def v(k):
                return np.array([np.mean([r[k] for r in matched if r['item']==u]) for u in uids])
            def avg(k):
                return v(k).mean()
            if model!='mean':
                for k in fields:
                    if matched[0][k]!='':
                        np.testing.assert_allclose(avg(k),float(supplied[axis,model][k]),atol=1e-14)
            for g in G:
                contrasts.append(dict(axis=axis,model=model,variable=g,
                    **{k:avg(g+'_'+k) for k in ('repeat_abs','para_abs','edit_abs','para_net','edit_net','excess')}))
            a=v(target)
            signed.append(dict(axis=axis,model=model,indicator=target,mean=a.mean(),median=np.median(a),
                               positive=int((a>1e-12).sum()),tie=int((abs(a)<=1e-12).sum()),
                               negative=int((a< -1e-12).sum()),stock_days=len(uids),dates=len(dates)))
            for metric in [target]+[g+suffix for g in G for suffix in ['_edit_net','_excess']]+DIFF:
                vals=v(metric)
                lo,hi=np.quantile(weights@vals,[.025,.975])
                boot.append(dict(axis=axis,model=model,metric=metric,mean=vals.mean(),
                                 lo=lo,hi=hi,stock_days=len(uids),dates=len(dates)))
    write(ROOT/'control_means.csv',contrasts)
    write(ROOT/'signed_effects.csv',signed)
    write(ROOT/'date_intervals.csv',boot)
    print('All 10 provided summaries agree with stock-day aggregation.')
    for r in boot:
        if r['model']=='mean':
            print(r['axis'],r['metric'],*[f"{r[k]:+.6f}" for k in ('mean','lo','hi')])
if __name__=='__main__':
    summarize()
