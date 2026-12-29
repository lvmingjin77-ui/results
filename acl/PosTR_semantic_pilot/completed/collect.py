"""News-only pilot. Requests are immutable, isolated, and retried only on technical failure."""
import asyncio, collections, fcntl, json, logging, os, time
from datetime import datetime, timezone
from hashlib import sha256
from protocol import ROOT, MODELS, CONFIG, parse, key, check, read, dump, fp

RAW=ROOT/'raw.jsonl'
LIMITS={'gpt':(16,10.),'deepseek':(14,2.5),'kimi':(14,4.),'qwen':(6,2.5),'grok':(48,1.8)}
RETRY={0,408,424,429,500,502,503,504}
def client():
    from openai import AsyncAzureOpenAI
    from azure.identity import AzureCliCredential, ManagedIdentityCredential, ChainedTokenCredential, get_bearer_token_provider
    cred=ChainedTokenCredential(AzureCliCredential(),ManagedIdentityCredential())
    return AsyncAzureOpenAI(azure_endpoint=os.environ['AZURE_OPENAI_ENDPOINT'],
        azure_ad_token_provider=get_bearer_token_provider(cred,os.environ['AZURE_OPENAI_SCOPE']),
        api_version=os.getenv('TRAPI_API_VERSION','2025-04-01-preview'),max_retries=0,timeout=130)

def utc():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')
def accepted(rec):
    if rec['http']!=200 or rec['finish']!='stop' or not rec.get('response_id_sha256'):
        return None
    if rec['service']!=CONFIG[rec['model']]['service']:
        return None
    try:
        return parse(rec['text'])
    except (ValueError,KeyError,TypeError):
        return None

async def call(c,job,spec,attempt):
    from openai import APIStatusError,APIConnectionError
    start=time.monotonic()
    rec=dict(job,attempt=attempt,time=utc(),http=0)
    headers={}
    try:
        raw=await c.chat.completions.with_raw_response.create(**spec)
        headers=raw.headers
        ans=raw.parse()
        choice=ans.choices[0]
        rec.update(http=raw.status_code,service=ans.model,finish=choice.finish_reason,
            text=choice.message.content or '',tokens=ans.usage.total_tokens if ans.usage else None,
            response_id_sha256=sha256(ans.id.encode()).hexdigest() if ans.id else '')
    except (APIStatusError,APIConnectionError) as exc:
        headers=getattr(getattr(exc,'response',None),'headers',{})
        rec.update(http=getattr(exc,'status_code',0),error=type(exc).__name__)
        delay=headers.get('retry-after','')
        if delay.replace('.','',1).isdigit():
            rec['retry_after']=float(delay)
    except Exception as exc:
        rec.update(http=-1,error=type(exc).__name__)
    if headers.get('x-ratelimit-abusepenalty-active',headers.get('abusepenalty-active','')).lower()=='true':
        rec['blocked']=True
    rec['duration_sec']=round(time.monotonic()-start,3)
    rec['valid']=accepted(rec) is not None
    with RAW.open('a') as f:
        f.write(dump(rec)+'\n')
    return rec

def state():
    check()
    specs={r['sha']:r for r in read(ROOT/'requests.jsonl')}
    jobs={key(j):j for j in read(ROOT/'schedule.jsonl')}
    assert len(jobs)==1350 and len(specs)==450
    for k,j in jobs.items():
        r=specs[j['sha']]
        assert fp(r['spec'])==r['sha'] and all(j[n]==r[n] for n in ('item','model','condition'))
    history=collections.defaultdict(list)
    answers={}
    if RAW.exists():
        for rec in read(RAW):
            k=key(rec)
            assert k not in answers and rec['sha']==jobs[k]['sha'] and rec['attempt']==len(history[k])+1
            a=accepted(rec)
            assert rec['valid']==(a is not None)
            history[k].append(rec)
            if a:
                answers[k]=a
    return specs,jobs,history,answers

async def lane(c,m,shared,specs,jobs,hist,done):
    width,rate=LIMITS[m]
    todo=iter(j for k,j in jobs.items() if j['model']==m and k not in done)
    lock=asyncio.Lock()
    next_at=0.
    stop=False
    reason=''
    n=sum(k[1]==m for k in done)
    first=asyncio.Event()
    async def worker(i):
        nonlocal next_at,stop,n,reason
        if i:
            await first.wait()
        for job in todo:
            k=key(job)
            fails=0
            while not stop:
                gen=[r for r in hist[k] if r['http']==200]
                if len(gen)>=6:
                    if len(gen)>=9 or not all(r['finish']=='length' and not r['text'] for r in gen[:6]):
                        break
                    if len(gen)==6:
                        await asyncio.sleep(30)
                async with lock:
                    while time.monotonic()<next_at and not stop:
                        await asyncio.sleep(min(.5,next_at-time.monotonic()))
                    if stop or (ROOT/'PAUSE').exists():
                        return
                    await shared.acquire()
                    next_at=time.monotonic()+1/rate
                try:
                    rec=await call(c,job,specs[job['sha']]['spec'],len(hist[k])+1)
                finally:
                    shared.release()
                hist[k].append(rec)
                status=rec['http']
                if rec.get('blocked') or (status==200 and rec['service']!=CONFIG[m]['service']):
                    stop=True
                    reason='blocked or model mismatch'
                elif status!=200:
                    if status not in RETRY or fails>=4:
                        stop=True
                        reason=f"{status} {rec.get('error')}"
                    else:
                        wait=max((20 if status==424 else 6)*2**fails,rec.get('retry_after',0))
                        next_at=max(next_at,time.monotonic()+wait)
                        fails+=1
                else:
                    first.set()
                    if rec['valid']:
                        done[k]=accepted(rec)
                        n+=1
                        if n%50==0 or n in (1,270):
                            print(utc(),m,n,flush=True)
                        break
                    if rec['finish'] not in ('length','stop'):
                        break
            if stop:
                first.set()
                return
        first.set()
    await asyncio.gather(*(worker(i) for i in range(width)))
    print(m,'valid',n,'of 270',reason,flush=True)

async def main():
    logging.disable(logging.WARNING)
    specs,jobs,hist,done=state()
    if len(done)==len(jobs):
        return
    shared=asyncio.Semaphore(96)
    async with client() as c:
        await asyncio.gather(*(lane(c,m,shared,specs,jobs,hist,done) for m in MODELS))
    if len(done)!=1350:
        raise SystemExit('Incomplete: '+str(len(done)))

if __name__=='__main__':
    with (ROOT/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        asyncio.run(main())
