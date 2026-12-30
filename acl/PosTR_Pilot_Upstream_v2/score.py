"""Independent upstream pilot. No model calls, training, Market fits, policy or PnL gate."""
import sys,json,zipfile
from pathlib import Path
from collections import defaultdict
import numpy as np
from build import ROLES,HERE,writecsv
from reference_score import readanswers,readcsv,load,df

def rank(x):
    x=np.round(np.asarray(x),12)
    return 1+(x[:,None]>x).sum(1)+.5*((x[:,None]==x).sum(1)-1)
def corr(x,y):
    x=np.asarray(x,dtype=float);y=np.asarray(y,dtype=float)
    if len(x)<2 or np.ptp(x)<1e-12 or np.ptp(y)<1e-12:return np.nan
    a=x-x.mean();b=y-y.mean()
    return np.dot(a,b)/np.sqrt((a@a)*(b@b))
def ric(x,y):return corr(rank(x),rank(y))
def avg(x):
    a=np.asarray(x,dtype=float)
    return a[np.isfinite(a)].mean() if np.isfinite(a).any() else np.nan
def summ(g):
    good=np.array(g)[np.isfinite(g)]
    return dict(days=len(g),valid_days=len(good),mean=avg(good),positive_days=int((good>0).sum()),
                min_drop_day=((good.sum()-good)/(len(good)-1)).min() if len(good)>1 else np.nan)
def group(rows,keys,measures):
    out=[]
    for w in ('main','later','both'):
        groups=defaultdict(list)
        for r in rows:
            if w=='both' or r['window']==w:groups[tuple(r[k] for k in keys)].append(r)
        for k,rs in groups.items():
            out.append(dict(window=w,**dict(zip(keys,k)),n=len(rs),dates=len(set(z['date'] for z in rs)),
                            **{j:avg([z[j] for z in rs]) for j in measures}))
    return out
def jstats(u):
    length=np.linalg.norm(u,axis=-1).mean(-1)
    j=np.maximum(0,length-np.linalg.norm(u.mean(-2),axis=-1))
    return j,((length>1e-12)&(j>=length/2-1e-12)).astype(float)
def pair_metrics(p):
    # [date, stock, role, draw, L/F/S], average pairings within a stock-date first
    diffs=[p[1:,:,:,b]-p[:-1,:,:,a] for a in (0,1) for b in (0,1)]
    within=[v[:,:,:,0]-v[:,:,:,1] for v in (p[1:],p[:-1])]
    def calc(d):
        j,h=np.mean([jstats(v) for v in d],axis=0)
        tv=np.mean([.5*abs(v).sum(-1) for v in d],axis=0)
        return j,h,tv
    return calc(diffs),calc(within)
def matched(y,f,c):
    # Mean of two per-draw RankIC differences. A constant cross section gives no ranking.
    return avg([ric(f[:,r],y)-ric(c[:,r],y) for r in range(2)])
def prediction(y,x,prev):
    out=[]
    for r in range(2):
        a=x[:,r];d=a-a.mean();nonzero=(abs(a)>1e-12)&(abs(y)>1e-12)
        # raw gross long-short spread, no costs, gross exposure one; zero spread when no signal
        gross=0 if np.abs(d).sum()<1e-12 else 1e4*d@y/np.abs(d).sum()
        out.append(dict(ic=corr(a,y),rankic=ric(a,y),delta_rankic=ric(a-prev[:,r],y),
            direction_accuracy=avg((a[nonzero]*y[nonzero]>0).astype(float)),direction_n=nonzero.sum(),
            gross_spread_bp=gross))
    return dict(rankic_1=out[0]['rankic'],rankic_2=out[1]['rankic'],
        **{k:avg([v[k] for v in out]) for k in out[0]})
def run(root,answers,out):
    values,meta=readanswers(answers)
    req={v['request_id']:v for v in map(json.loads,(HERE/'requests.jsonl').read_text().splitlines())}
    modes={};audit=[]
    with open(answers,encoding='utf-8') as f:
        for line in f:
            r=json.loads(line)
            if type(r['draw']) is not int:raise ValueError('Use integer draw IDs')
            t=req[r['request_id']];m=json.loads(r['text'])
            key=tuple(t[k] for k in ('window','date','asset','role','arm'))+(r['draw'],)
            modes[key]=1-'LFS'.index(m['position'])
            audit.append(dict(request_id=r['request_id'],draw=r['draw'],window=t['window'],date=t['date'],
                asset=t['asset'],role=t['role'],arm=t['arm'],packet=t['spec']['messages'][1]['content'],
                evidence=m['evidence'],position=m['position'],fact_correct='',date_correct='',
                citation_supported='',direction_justified='',note=''))
    manifest=readcsv(HERE/'manifest.csv')
    manifest_map={(r['window'],r['date'],r['asset']):r for r in manifest}
    assert len(manifest_map)==96
    # Select before reading any future returns. Same stock-day for both draws and both arms.
    selected={}
    for w in ('main','later'):
        for role,flag,value in [('fundamental','report_or_eps_update','1'),('narrative','title_added','1'),
                        ('narrative','news_packet_unchanged','1'),('momentum','momentum_conflict','1'),
                        ('momentum','momentum_conflict','0')]:
            records=[x for x in manifest if x['score']=='1' and x['window']==w and x[flag]==value]
            assert len(records)>=4
            for x in records[:4]:selected[w,x['date'],x['asset'],role]=flag+'='+value
    for x in audit:x['audit_group']=selected.get(tuple(x[k] for k in ('window','date','asset','role')),'')
    audit.sort(key=lambda x:tuple(x[k] for k in ('audit_group','window','date','asset','role','arm','draw')))
    focus=[x for x in audit if x['audit_group']]
    assert len(focus)==160
    detail=[];changes=[];cancel=[];daily=[];margins=[]
    for w in ('main','later'):
        with zipfile.ZipFile(root/'PosTR_v3.zip') as z:d=load(z,'PosTR_formal/panels/gpt/'+w)
        days=sorted({a['date'] for a in manifest if a['window']==w})
        ix=[list(d['dates']).index(s) for s in days]
        assets=d['assets'].tolist()
        assert len(ix)==6 and np.all(np.diff(ix)==1) and len(assets)==8 and ix[-1]<len(d['close'])
        for i,day in enumerate(days):
            for a in assets:assert int(manifest_map[w,day,a]['score'])==int(i>0)
        def ar(src,arm):
            return np.array([[[[src[w,t,a,role,arm,k] for k in [1,2]] for role in ROLES] for a in assets] for t in days])
        P={arm:ar(values,arm) for arm in ('full','public')}
        S={arm:ar(modes,arm) for arm in ('full','public')}
        P['legacy']=d['p'][ix,:,:2].transpose(0,1,3,2,4)
        S['legacy']=d['s'][ix,:,:2].transpose(0,1,3,2)
        y=d['close'][ix[1:]]
        assert np.all(np.isfinite(y))
        # Local interventions: both dates of a role come from the same input condition.
        for j,r in enumerate(ROLES):
            h=P['full'].copy();h[:,:,j]=P['public'][:,:,j]
            P['drop_'+r]=h
        rows=lambda:((i,t,b,a) for i,t in enumerate(days[1:]) for b,a in enumerate(assets))
        z=df(P['full'])-df(P['public']); dz=np.diff(z,axis=0)
        for i,t,b,a in rows():
            meta=manifest_map[w,t,a]
            for j,role in enumerate(ROLES):
                event=['report_or_eps_update','title_added','momentum_conflict'][j]
                ctx=dict(window=w,date=t,asset=a,role=role,flag=event,flagged=int(meta[event]))
                q=z[i+1,b,j];u=dz[i,b,j]
                changes.append(dict(**ctx,delta_d=q[:,0].mean(),delta_f=q[:,1].mean(),
                    level_cross_d=q[0,0]*q[1,0],level_cross_f=q[0,1]*q[1,1],
                    change_cross_d=u[0,0]*u[1,0],change_cross_f=u[0,1]*u[1,1],
                    change_cross_df=u[0]@u[1]))
        for arm,p in P.items():
            (jc,hc,tvc),(jw,hw,tvw)=pair_metrics(p)
            if arm in S:
                s=S[arm]
                same=(s[:,:,:,0]==s[:,:,:,1]).all(2)
                fixed=same[1:]&same[:-1]&(s[1:,:,:,0]==s[:-1,:,:,0]).all(2)&(np.ptp(s[1:,:,:,0],axis=-1)>0)
                for i,t,b,a in rows():
                    for j,role in enumerate(ROLES):
                        v=p[i+1,b,j];r=s[i+1,b,j]
                        detail.append(dict(window=w,date=t,asset=a,arm=arm,role=role,
                            flat_rate=np.mean(r==0),pF=v[:,1].mean(),repeat_flip=float(r[0]!=r[1]),
                            tv_same_endpoints=tvw[i,b,j],tv_across=tvc[i,b,j],extra_tv=tvc[i,b,j]-tvw[i,b,j]))
            for i,t,b,a in rows():
                q=dict(window=w,date=t,asset=a,arm=arm,across=jc[i,b],same=jw[i,b],extra=jc[i,b]-jw[i,b],
                       half_across=hc[i,b],half_same=hw[i,b])
                cancel.append(dict(q,subset='all'))
                if arm in S and fixed[i,b]:cancel.append(dict(q,subset='fixed_matched'))
            for i,t in enumerate(days[1:]):
                daily.append(dict(window=w,date=t,arm=arm,role='team_J1_abs_y',rankic=ric(jc[i],abs(y[i])),
                    rankic_1=np.nan,rankic_2=np.nan,ic=corr(jc[i],abs(y[i])),delta_rankic=np.nan,
                    direction_accuracy=np.nan,direction_n=np.nan,gross_spread_bp=np.nan))
        dirs={k:df(p)[...,0] for k,p in P.items()}
        for j,role in enumerate(ROLES+['team']):
            vec={k:(a.mean(2) if role=='team' else a[:,:,j]) for k,a in dirs.items() if role=='team' or k in S}
            for i,t in enumerate(days[1:]):
                for name,v in vec.items():
                    daily.append(dict(window=w,date=t,arm=name,role=role,**prediction(y[i],v[i+1],v[i])))
                f=vec['full'][i+1]
                for ref,v in vec.items():
                    if ref=='full':continue
                    c=v[i+1]
                    a1,a2=[ric(f[:,r],y[i])-ric(c[:,r],y[i]) for r in (0,1)]
                    margins.append(dict(window=w,date=t,role=role,control=ref,paired=avg([a1,a2]),
                        draw1=a1,draw2=a2,increment_rankic=avg([ric((f-c)[:,r],y[i]) for r in (0,1)]),
                        leave_stock=[matched(np.delete(y[i],b),np.delete(f,b,0),np.delete(c,b,0)) for b in range(8)]))
    contrasts=[]
    for w in ('main','later','both'):
        for role,ref in sorted({(r['role'],r['control']) for r in margins}):
            rs=[r for r in margins if (w=='both' or r['window']==w) and r['role']==role and r['control']==ref]
            drops=np.array([avg([r['leave_stock'][k] for r in rs]) for k in range(8)])
            contrasts.append(dict(window=w,role=role,control=ref,**summ([r['paired'] for r in rs]),
                draw1=avg([r['draw1'] for r in rs]),draw2=avg([r['draw2'] for r in rs]),
                valid_draw_pairs=sum(int(np.isfinite(r[k])) for r in rs for k in ('draw1','draw2')),
                min_drop_stock=drops.min() if np.isfinite(drops).all() else np.nan,
                increment_rankic=avg([r['increment_rankic'] for r in rs])))
    for r in margins:del r['leave_stock']
    resp=group(detail,['role','arm'],['flat_rate','pF','repeat_flip','tv_same_endpoints','tv_across','extra_tv'])
    head=group(changes,['role'],['delta_d','delta_f','level_cross_d','level_cross_f','change_cross_d','change_cross_f','change_cross_df'])
    news=[dict(a,flag='news_packet_unchanged',flagged=int(manifest_map[a['window'],a['date'],a['asset']]['news_packet_unchanged']))
          for a in changes if a['role']=='narrative']
    strata=group(changes+news,['role','flag','flagged'],['delta_d','delta_f','change_cross_d','change_cross_f','change_cross_df'])
    cs=group(cancel,['arm','subset'],['across','same','extra','half_across','half_same'])
    sig=group(daily,['role','arm'],['ic','rankic','delta_rankic','direction_accuracy','direction_n','gross_spread_bp'])
    for r in sig:r['valid_rank_days']=sum(1 for v in daily if (r['window']=='both' or r['window']==v['window']) and r['role']==v['role'] and r['arm']==v['arm'] and np.isfinite(v['rankic']))
    out.mkdir(parents=True,exist_ok=False)
    for key,records in [('01_repro',head),('02_noise',resp),('03_rank_gaps',contrasts),('04_ranks',sig),('05_J',cs),
                        ('events',strata),('daily',daily),('daily_gaps',margins),('by_event',changes),('J_detail',cancel),('blind_audit',audit),('blind_subset',focus)]:
        writecsv(out/(key+'.csv'),records)
    return head,resp,contrasts,cs
if __name__=='__main__':
    if len(sys.argv)!=4 or not __debug__:raise SystemExit('python -B score.py /path/to/results/acl accepted.jsonl new_output_directory')
    run(Path(sys.argv[1]),sys.argv[2],Path(sys.argv[3]))
    print('Finished upstream-only diagnostics in',sys.argv[3])
