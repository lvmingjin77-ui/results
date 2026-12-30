"""Public features + expanding univariate ridge. Prices enter only once settled."""
import numpy as np
COST=.0005
def prev(x):return np.concatenate([x[:1],x[:-1]])

def div(x,y):
    a,b=np.broadcast_arrays(x,y)
    return np.divide(a,b,out=np.zeros_like(a,dtype=float),where=b!=0)

def prefix(z,lag):
    return np.concatenate([np.zeros_like(z[:lag]),z.cumsum(0)[:-lag]])

def predict(z,target,lag,shared=False,penalty=1.0):
    """z: T, stock, ...; target: T-lag, stock. No signed coefficient restriction."""
    if lag not in (1,2) or z.shape[0]!=len(target)+lag:raise ValueError('clock')
    y=np.pad(target,((0,lag),(0,0))).reshape(z.shape[:2]+(1,)*(z.ndim-2))
    def agg(q):
        return prefix(q.sum(1,keepdims=True) if shared else q,lag)
    n=np.maximum(1,np.arange(len(z))+1-lag).reshape((-1,)+(1,)*(z.ndim-1))
    if shared:n=n*z.shape[1]
    mean=agg(z)/n
    beta=(agg(z*y)-mean*agg(y))/(penalty+agg(z*z)-n*mean**2)
    return beta*(z-mean)

def revisions(m):
    vol=m[...,3]
    z=div(m[...,:3],abs(m[...,:3])+vol[...,None]*np.sqrt([1.,5.,20.]))
    level=abs(z)+.5*abs(z-prev(z))
    f=(1-abs(z))/2
    q=np.stack([.5*(1-f+z),f,.5*(1-f-z)],-1)
    r=div(m[...,0],abs(m[...,0])+prev(vol))
    y=np.stack([r.clip(min=0),1-abs(r),(-r).clip(min=0)],-1)
    e=y[:,:,None]-prev(q)
    change=q-prev(q)
    innov=change-div((change*e).sum(-1),(e*e).sum(-1))[...,None]*e
    return np.stack([np.median(level,axis=-1),np.median(innov[...,0]-innov[...,2],axis=-1)],-1)

def public(m,y,lag,horizons=(20,60),weight=.5):
    if horizons and min(horizons)<lag:raise ValueError('unsettled')
    vol=m[...,3]
    count=np.maximum(0,np.arange(len(m))+1-lag)[:,None]+20
    paid=np.pad(y,((0,lag),(0,0)))
    drift=(prefix(paid.mean(1,keepdims=True),lag)+np.log1p(m[0,:,2]).mean())/count
    risk=(prefix(paid**2,lag)+20*vol[0]**2)/count
    prior=drift+weight*predict(revisions(m),y,lag).sum(-1)
    for h in horizons:
        delayed=np.zeros_like(vol)
        if h<len(vol): delayed[h:]=y[:len(vol)-h]
        prior+=vol*predict(div(delayed,vol),div(y,vol[:-lag]),lag)
    return prior,risk

def positions(mu,risk):
    x=np.zeros_like(mu)
    last=0.
    for t in range(len(mu)):
        x[t]=last=np.tanh(div(mu[t]+COST*last,risk[t].reshape((-1,)+(1,)*(mu.ndim-2))))
    return x
