"""Self-test with synthetic answers. Outputs only the matched old-prompt reference."""
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np, json,sys
import score
if not __debug__: raise ValueError('Run with assertions enabled.')
root=Path(sys.argv[1])
np.testing.assert_allclose(score.rank([3,3,5,1]),[2.5,2.5,4,1])
assert np.isnan(score.ric([0,0],[0,1]))
a=np.zeros((2,1,3,2,3))
a[0,:,:,:,:]=[.25,.5,.25];a[1]=a[0]
a[1,:,0]+=[.1,0,-.1];a[1,:,1]+=[-.1,0,.1]
(j,h,tv),(w,hw,tw)=score.pair_metrics(a)
assert h.item()==1 and w.item()==0 and hw.item()==0
np.testing.assert_allclose(j,2*np.sqrt(.02)/3)
req=list(map(json.loads,(score.HERE/'requests.jsonl').read_text().splitlines()))
assets=sorted({r['asset'] for r in req})
with TemporaryDirectory() as td:
    p=Path(td)/'fake.jsonl'
    for test in [0,1,2]:
        with p.open('w') as f:
            for r in req:
                for k in [1,2]:
                    u=(assets.index(r['asset'])-3.5)*.012 if test!=2 else 0.
                    if test==1 and r['role']=='fundamental' and r['arm']=='full':
                        u+=(-1 if int(r['date'][-2:])%2 else 1)*.08
                    a=json.dumps(dict(L=.2+u,F=.6,S=.2-u,position='F',evidence='[NONE] Test only.'))
                    f.write(json.dumps(dict(request_id=r['request_id'],draw=k,sha256=r['sha256'],text=a))+'\n')
        out=Path(td)/str(test)
        head,rep,gaps,cs=score.run(root,p,out)
        assert len(head)==9 and len(rep)==27 and len(gaps)==33
        assert len(score.readcsv(out/'blind_audit.csv'))==1152
        assert len(score.readcsv(out/'blind_subset.csv'))==160
        if test==0:
            assert all(r['mean']==0 for r in gaps if r['control']=='public')
            assert all(r['change_cross_df']==0 for r in head)
            assert all(r['across']==0 for r in cs if r['arm']!='legacy')
            for r in rep:
                if r['arm']=='legacy' and r['window']=='both':print(r)
        if test==1:
            assert all((r['change_cross_df']>0)==(r['role']=='fundamental') for r in head)
            assert all(r['mean']==0 for r in gaps if r['control'] in ['drop_momentum','drop_narrative'])
        if test==2:
            assert all(r['valid_days']==0 and np.isnan(r['mean']) for r in gaps)
print('PASS. Equal-input, role replacement, tie, constant and cancellation checks. No model calls.')
