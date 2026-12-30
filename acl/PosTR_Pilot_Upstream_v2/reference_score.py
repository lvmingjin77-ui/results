"""Offline prespecified pilot metrics. Never runs a model. Input files described in README.md."""
from pathlib import Path
import json,sys,csv,zipfile,io
import numpy as np
from build import ROLES,sha,HERE,writecsv
from traders_next import validate
import market

def readcsv(file):
    with open(file,encoding='utf-8',newline='') as f:return list(csv.DictReader(f))
def load(z,name):
    with np.load(io.BytesIO(z.read(name+'.npz')),allow_pickle=False) as a:return dict(a)
def book(root,w):
    with zipfile.ZipFile(root/'PosTR_v3.zip') as arch:
        d=load(arch,'PosTR_formal/panels/gpt/'+w)
        total=d if w=='main' else load(arch,'PosTR_formal/prepared/continuous')
    start=len(total['dates'])-len(d['dates'])
    assert np.array_equal(total['dates'][start:],d['dates'])
    with zipfile.ZipFile(root/'PosTR_v2.zip') as v:
        a=load(v,'PosTR_v2/results/ledgers/gpt/'+('main' if w=='main' else 'later_warm'))
    assert np.array_equal(d['assets'],a['assets']) and np.array_equal(a['dates'],d['dates'])
    for lag,lab,slot in [(1,'close','x_close'),(2,'returns','x_refit')]:
        y=total[lab];m=total['market']
        b,v=market.public(m,y,lag)
        u=market.positions(b,v)[:-lag]
        daily=(u*y-market.COST*abs(np.diff(u,axis=0,prepend=0.))).mean(1)
        first=second=0.;decay=np.exp(-.05);z=np.zeros(len(m))
        for i,g in enumerate(daily,lag):
            first=first*decay+g;second=second*decay+g*g
            if second>0:z[i]=first/np.sqrt(second)
        x=market.positions(b[start:],(v*np.exp(-np.arcsinh(z))[:,None])[start:])
        ref=a[slot][...,list(a['arms']).index('Market')]
        np.testing.assert_allclose(ref,np.broadcast_to(x[...,None],ref.shape),rtol=0,atol=1e-9)
        np.testing.assert_allclose(d[lab],y[start:])
        d['e'+str(lag)]=(y[start:]-b[start:-lag])/m[start:-lag,:,3]
    return d
def cov(x,y):
    return ((x-x.mean(axis=1,keepdims=True))*(y-y.mean(axis=1,keepdims=True))).mean(axis=1)
def df(p):return np.stack((p[...,0]-p[...,2],p[...,1]),-1)
def retreat(p,pool=False):
    # time x stock x role x draw x LFS
    if pool:p=p.mean(axis=2,keepdims=True)
    return (-(p[:-1,...,0]-p[:-1,...,2])*np.maximum(np.diff(p[...,1],axis=0),0)).mean((2,3))
def readanswers(path):
    req={a['request_id']:a for a in (json.loads(l) for l in (HERE/'requests.jsonl').read_text().splitlines())}
    scheduled={(a['request_id'],int(a['draw'])) for a in readcsv(HERE/'schedule.csv')}
    assert len(req)==576 and len(scheduled)==1152
    values={};seen=set();meta=[]
    with open(path,encoding='utf-8') as f:
        for l in f:
            a=json.loads(l);k=a['request_id'],a['draw']
            if k in seen or k not in scheduled:raise ValueError('Unexpected/duplicate slot '+str(k))
            seen.add(k);r=req[k[0]]
            if a['sha256']!=r['sha256'] or a['sha256']!=sha(r['spec']):raise ValueError('request hash mismatch')
            p,_=validate(a['text'],r['spec']['messages'])
            key=tuple(r[z] for z in ('window','date','asset','role','arm'))+(k[1],)
            values[key]=p
            meta.append(dict(request_id=k[0],draw=k[1],**{q:r[q] for q in ['window','date','asset','role','arm']},evidence=json.loads(a['text'])['evidence']))
    if seen!=scheduled:raise ValueError('Incomplete input. Missing '+str(len(scheduled-seen))+' slots')
    assert len(values)==1152
    return values,meta
def evaluate(root,answers,out):
    values,meta=readanswers(answers)
    manifest=readcsv(HERE/'manifest.csv')
    dates=[];reps=[];summary=[];deletions=[]
    for w in ('main','later'):
        d=book(root,w)
        days=sorted({r['date'] for r in manifest if r['window']==w})
        ind=[list(d['dates']).index(day) for day in days]
        assert len(ind)==6 and np.all(np.diff(ind)==1) and ind[-1]<len(d['e2'])
        def arm(tag):
            return np.array([[[[values[w,t,a,r,tag,j] for j in [1,2]] for r in ROLES] for a in d['assets']] for t in days])
        full,pub=arm('full'),arm('public')
        old=d['p'][ind,:,:2].transpose(0,1,3,2,4)
        arms={'full':full,'public':pub,'legacy':old}
        delta=df(full)-df(pub)
        rev=np.diff(delta,axis=0)
        rep=(rev[:,:,:,0,:]*rev[:,:,:,1,:]).sum(-1)
        for j,role in enumerate(ROLES):
            rw=dict(window=w,role=role,change_repro=float(rep[:,:,j].mean()))
            for name,p in arms.items():
                rw[name+'_repeat_tv']=abs(p[1:,:,j,0]-p[1:,:,j,1]).sum(-1).mean()/2.
                rw[name+'_mean_flat']=p[1:,:,j,:,1].mean()
            reps.append(rw)
        D={k:df(p)[1:,...,0].mean(axis=(2,3)) for k,p in arms.items()}
        D['gain']=D['full']-D['public']
        D['vs_legacy']=D['full']-D['legacy']
        D['withdraw_delta']=retreat(full)-retreat(pub)
        D['withdraw_role_advantage']=D['withdraw_delta']-(retreat(full,True)-retreat(pub,True))
        for j,k in enumerate(ROLES):D['role_'+k]=delta[1:,:,j,:,0].mean(-1)
        for lag in [1,2]:
            err=d['e'+str(lag)][ind[1:]]
            assert np.isfinite(err).all()
            g={k:cov(a,err) for k,a in D.items()}
            g['uncentered']=(D['gain']*err).mean(axis=1)
            for ix,day in enumerate(days[1:]):dates.append(dict(window=w,lag=lag,date=day,**{k:float(v[ix]) for k,v in g.items()}))
            for i,stock in enumerate(d['assets']):
                keep=np.arange(len(d['assets']))!=i
                deletions.append(dict(window=w,lag=lag,drop=stock,gain=cov(D['gain'][:,keep],err[:,keep]).mean()))
    for lag in (1,2):
        for w in ('main','later','both'):
            rows=[a for a in dates if a['lag']==lag and (w=='both' or a['window']==w)]
            g=np.array([a['gain'] for a in rows])
            summary.append(dict(window=w,lag=lag,dates=len(g),positive_days=int(sum(g>0)),min_drop_date=float(((g.sum()-g)/(len(g)-1)).min()),
                **{k:np.mean([a[k] for a in rows]) for k in rows[0] if k not in ['window','lag','date']}))
    out.mkdir(parents=True,exist_ok=False)
    for name,arr in [('daily',dates),('summary',summary),('repeat',reps),('drop_stock',deletions),('evidence',meta)]:writecsv(out/(name+'.csv'),arr)
    return summary
if __name__=='__main__':
    if len(sys.argv)!=4:raise SystemExit('python score.py path/to/results/acl accepted.jsonl new_output_dir')
    print(evaluate(Path(sys.argv[1]),sys.argv[2],Path(sys.argv[3])))
