"""Offline PosTR scoring for the Later warm-start semantic pilot. No network or model calls."""
import sys, csv, io, zipfile, json, argparse
from pathlib import Path
import numpy as np
SIDE=np.array([1.,0.,-1.])
def div(x,y):
    return np.divide(x,y,out=np.zeros(np.broadcast_shapes(np.shape(x),np.shape(y))),where=np.asarray(y)!=0)
def before(v):return np.concatenate([v[:1],v[:-1]])
def cumulative(q,lag):return np.pad(q.cumsum(0)[:-lag],[(lag,0)]+[(0,0)]*(q.ndim-1))
def fit(v,target,lag):
    n=np.maximum(1,np.arange(len(v))+1-lag).reshape(-1,*([1]*(v.ndim-1)))
    target=np.pad(target,[(0,lag),(0,0)]).reshape(target.shape[0]+lag,target.shape[1],*([1]*(v.ndim-2)))
    mean=cumulative(v,lag)/n
    beta=(cumulative(v*target,lag)-mean*cumulative(target,lag))/(1+cumulative(v*v,lag)-n*mean**2)
    return beta*(v-mean), beta
def probs(x):
    f=(1-abs(x))/2
    return np.stack([1-f+x,2*f,1-f-x],axis=-1)*.5
def ref(x):
    return np.stack([np.maximum(x,0),1-abs(x),np.maximum(-x,0)],axis=-1)
def residual(u,e):return (u-div((u*e).sum(-1),(e*e).sum(-1))[...,None]*e)@SIDE
def public(m,y,lag):
    sigma=m[...,3]
    v=div(m[...,:3],abs(m[...,:3])+sigma[...,None]*np.sqrt([1,5,20]))
    q=probs(v)
    e=ref(div(m[...,0],abs(m[...,0])+before(sigma)))[:,:,None,:]-before(q)
    xi=np.stack([np.median(abs(v)+.5*abs(v-before(v)),axis=-1),np.median(residual(q-before(q),e),axis=-1)],axis=-1)
    n=np.maximum(0,np.arange(len(m))+1-lag)[:,None]+20
    yy=np.pad(y,[(0,lag),(0,0)])
    b=(cumulative(yy.mean(1,keepdims=True),lag)+np.log1p(m[0,:,2]).mean())/n+.5*fit(xi,y,lag)[0].sum(-1)
    r=(cumulative(yy*yy,lag)+20*sigma[0]**2)/n
    for h in (20,60):
        xx=np.zeros_like(sigma)
        xx[h:]=y[:len(m)-h]
        b+=sigma*fit(div(xx,sigma),div(y,sigma[:-lag]),lag)[0]
    return b,r
root=Path(__file__).resolve().parent
cases=[json.loads(x) for x in (root/'cases.jsonl').read_text().splitlines()]
arms=['Full','Compact','PoolFirst']
models=['gpt','deepseek','qwen','grok','kimi']
conditions=['repeat','paraphrase','edit']
def read(z,path):
    with np.load(io.BytesIO(z.read('PosTR_formal/'+path+'.npz')),allow_pickle=False) as q:
        return dict(q)
def shape(p,s,arm):
    if arm=='PoolFirst':return p.mean(-2,keepdims=True)
    if arm=='Full':return p
    d=np.round(p[...,0]-p[...,2],12)
    hi=1-abs(d)
    f=(np.minimum(hi,(1+abs(d))/3)+(s==0)*hi)/2
    return np.stack([1-f+d,2*f,1-f-d],axis=-1)*.5
def feat(p,a,b,paid):
    def J(v):return np.linalg.norm(v,axis=-1).mean(-1)-np.linalg.norm(v.mean(-2),axis=-1)
    return np.stack([J(p-a),J(p-b),residual(p-a,paid-a).mean(-1)],-1)
def baseline(z,m):
    main,late=[read(z,'panels/'+m+'/'+w) for w in ('main','later')]
    panel=read(z,'prepared/continuous')
    refbook=read(z,'analysis/results/'+m+'/later_warm/ledger')
    start=len(main['p'])
    dates=list(late['dates']);assets=list(late['assets'])
    assert np.array_equal(refbook['dates'],dates) and np.array_equal(panel['dates'][start:],dates)
    assert all(np.array_equal(q['assets'],assets)for q in [main,refbook,panel])
    p=np.concatenate([main['p'],late['p']]);s=np.concatenate([main['s'],late['s']])
    market,y=panel['market'],panel['close']
    vol=market[...,3];base,risk=public(market,y,1)
    paid=np.pad(ref(div(y,abs(y)+vol[:-1])),((1,0),(0,0),(0,0)))[:,:,None,None,:]
    entries=[]
    for arm in arms:
        a=shape(p,s,arm)
        f=feat(a,np.roll(a,1,0),np.roll(a,5,0),paid)
        mu=base[...,None]+np.zeros_like(f[...,0]);coef=np.zeros_like(f)
        for k,h in enumerate([1,5,1]):
            sc,be=fit(f[h:,...,k],div(y[h:],vol[h:-1]),1)
            scale=vol[h:,:,None]*[.5,.5,.25][k]
            mu[h:]+=sc*scale;coef[h:,...,k]=be*scale
        old=refbook['x_close'][...,list(refbook['arms']).index(arm)]
        prev=np.concatenate([np.zeros_like(old[:1]),old[:-1]])
        num=mu[start:]+.0005*prev
        xp=np.tanh(div(num,risk[start:,:,None]))
        np.testing.assert_allclose(old,xp,atol=1e-9,rtol=0)
        entries.append((a,f,coef,num))
    def evaluate(item,draw,news=None):
        u=dates.index(item['date']);t=u+start;i=assets.index(item['stock']);j=draw-1
        q=p[t,i,j].copy();y0=s[t,i,j].copy()
        if news is not None:
            prob=np.array([float(news[key])for key in 'LFS'])
            pos=['L','F','S'].index(news['position'])
            if not (np.isfinite(prob).all() and (prob>=0).all() and (prob<=1).all() and abs(prob.sum()-1)<=1.e-6 and prob[pos]==max(prob)):raise ValueError(news)
            q[1]=prob;y0[1]=1-pos
        res={'d':q[1,0]-q[1,2],'f':q[1,1]}
        for (a,raw,coeff,num),arm in zip(entries,arms):
            f=feat(shape(q,y0,arm),a[t-1,i,j],a[t-5,i,j],paid[t,i,0])
            numerator=num[u,i,j]+(f-raw[t,i,j])@coeff[t,i,j]
            res['x_'+arm]=float(np.tanh(numerator/risk[t,i]))
            if arm!='PoolFirst':res['J_'+arm]=f[0]
        return res
    return evaluate
def write(out,rows):
    with out.open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def run():
    cli=argparse.ArgumentParser()
    cli.add_argument('archive');cli.add_argument('answers',nargs='?')
    args=cli.parse_args()
    replies={}
    if args.answers:
        for line in Path(args.answers).read_text(encoding='utf-8-sig').splitlines():
            row=json.loads(line);key=tuple(row[k]for k in ['item','model','draw','condition'])
            if key in replies:raise ValueError('Duplicate response '+str(key))
            replies[key]=row
        expected={(r['item'],m,j,c) for r in cases for m in models for j in range(1,4) for c in conditions}
        if set(replies)!=expected:raise ValueError(f'Missing {len(expected-set(replies))}, unexpected {len(set(replies)-expected)}')
    rows=[]
    with zipfile.ZipFile(args.archive) as z:
        for m in models:
            score=baseline(z,m)
            for item in cases:
                for j in range(1,4):
                    b=score(item,j)
                    if not replies:continue
                    y=[score(item,j,replies[item['item'],m,j,c]) for c in conditions]
                    r,p,e=y
                    result=dict(item=item['item'],model=m,draw=j,axis=item['axis'],date=item['date'],stock=item['stock'])
                    result['positive_minus_negative_d']=('' if item['axis']!='direction' else (1 if item['edited_vs_para']=='positive' else -1)*(e['d']-p['d']))
                    result['weaker_minus_stronger_f']=('' if item['axis']!='certainty' else (1 if item['edited_vs_para']=='weaker' else -1)*(e['f']-p['f']))
                    for k,v in b.items():
                        result[k+'_repeat_abs']=abs(r[k]-v)
                        result[k+'_para_net']=abs(p[k]-v)-abs(r[k]-v)
                        result[k+'_edit_net']=abs(e[k]-v)-abs(r[k]-v)
                        result[k+'_excess']=abs(e[k]-v)-abs(p[k]-v)
                    for key,other in [('J','Compact'),('x','Compact'),('x','PoolFirst')]:
                        result[key+'_Full_minus_'+other]=result[key+'_Full_excess']-result[key+'_'+other+'_excess']
                    rows.append(result)
    print('Archived Full/Compact/PoolFirst positions reproduced for the five models, tolerance 1e-9.')
    if not replies:
        print('Validation only. No semantic responses loaded, no outcomes estimated.');return
    write(root/'scored_draws.csv',rows)
    groups=[]
    for m in models:
        for axis in ['direction','certainty']:
            matches=[q for q in rows if q['model']==m and q['axis']==axis]
            stats=dict(model=m,axis=axis,stock_days=len(matches)//3)
            for k in list(matches[0])[6:]:
                if matches[0][k]!='':stats[k]=np.mean([q[k] for q in matches])
            groups.append(stats)
    for q in groups:q.setdefault('weaker_minus_stronger_f','');q.setdefault('positive_minus_negative_d','')
    write(root/'pilot_means.csv',groups)
if __name__=='__main__':run()
