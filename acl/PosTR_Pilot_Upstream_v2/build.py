"""Deterministic offline sampling. Reads only the two archived prepared request files."""
import sys,json,zipfile,hashlib,csv,random
from pathlib import Path
from traders_next import make
HERE=Path(__file__).resolve().parent
ROLES=['fundamental','narrative','momentum']
START={'main':'20260427','later':'20261029'}
def sha(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def writecsv(path,rows):
    with path.open('w',newline='',encoding='utf-8') as f:
        out=csv.DictWriter(f,fieldnames=list(rows[0]));out.writeheader();out.writerows(rows)
def build(path):
    manifest=[];reqs=[];schedule=[]
    with zipfile.ZipFile(path) as z:
        cfg=json.loads(z.read('PosTR_results/PosTR_formal/config/gpt.json'))
        for w,start in START.items():
            raw={}
            with z.open('PosTR_results/PosTR_formal/prepared/'+w+'.jsonl') as f:
                for l in f:
                    a=json.loads(l)
                    key=tuple(a['key']);assert key not in raw
                    raw[key]=a
            dates=sorted({k[1] for k in raw})
            assets=sorted({k[0] for k in raw})
            i=dates.index(start)
            assert i>0 and i+7<len(dates) and len(assets)==8
            for j,day in enumerate(dates[i:i+6]):
                yday=dates[i+j-1]
                for asset in assets:
                    current={};previous={}
                    for role in ROLES:
                        record=raw[asset,day,role]
                        spec=record['spec']
                        cur=json.loads(spec['messages'][1]['content'])
                        prev=json.loads(raw[asset,yday,role]['spec']['messages'][1]['content'])
                        assert cur['date']==day and prev['date']==yday
                        current[role]=cur['specialist'];previous[role]=prev['specialist']
                        obj={}
                        for arm in ('full','public'):
                            msgs=make(role,day,cur['market'],current[role],previous[role],yday,arm)
                            obj[arm]=msgs
                            body={**spec,'messages':msgs}
                            assert set(body)=={'model','reasoning_effort','max_completion_tokens','response_format','messages'}
                            assert body['max_completion_tokens']==190 and body['reasoning_effort']=='none' and body['model']==cfg['model']
                            sig=sha(body)
                            reqid='r%04d'%(len(reqs)+1)
                            reqs.append(dict(request_id=reqid,window=w,asset=asset,date=day,role=role,arm=arm,sha256=sig,spec=body))
                            for dr in [1,2]:
                                schedule.append(dict(request_id=reqid,draw=dr,smoke=int(w=='main' and j==0 and asset in ('AAPL','GOOGL'))))
                        assert obj['full'][0]==obj['public'][0]
                        u,v=[json.loads(a[1]['content']) for a in obj.values()]
                        assert v['specialist']=={} and v==dict(u,specialist={})
                    m=current['momentum'];n=current['narrative'];f=current['fundamental']
                    manifest.append(dict(window=w,date=day,previous=yday,asset=asset,score=int(j>0),cutoff=record['cutoff_et'],
                      report_or_eps_update=int(any(f[k]!=previous['fundamental'][k] for k in ['reports','results'])),
                      title_added=int(any(h not in previous['narrative']['headlines'] for h in n['headlines'])),
                      news_packet_unchanged=int(n==previous['narrative']),
                      momentum_conflict=int(m['trend_pct']['20']*m['relative_pct']['20']['sector']<0)))
    rng=random.Random(17335)
    rng.shuffle(schedule);schedule.sort(key=lambda x:-x['smoke'])
    assert len(manifest)==96 and len(reqs)==576 and len(schedule)==1152 and sum(r['smoke'] for r in schedule)==24
    assert len(set((a['request_id'],a['draw']) for a in schedule))==1152
    writecsv(HERE/'manifest.csv',manifest)
    writecsv(HERE/'schedule.csv',schedule)
    (HERE/'requests.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n' for r in reqs),encoding='utf-8')
    (HERE/'settings.json').write_text(json.dumps(cfg,indent=2),encoding='utf-8')
    for w in START:
        a=[r for r in manifest if r['window']==w and r['score']]
        print(w,len(a),sorted({r['date'] for r in a}),{k:sum(r[k] for r in a) for k in list(a[0])[-4:]})
    print('No model calls. Job count',len(schedule))
if __name__=='__main__':build(sys.argv[1])
