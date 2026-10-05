import sys,json,os,io,base64,math,urllib.request,concurrent.futures as cf,time,threading
sys.path.insert(0,'../..')
from qwen import chat
from PIL import Image
D=json.load(open('test.json')); os.makedirs('imgs',exist_ok=True)
BASE="https://huggingface.co/datasets/Thunderbolt215215/ArtiMuse-10K/resolve/main/image/"
def get(name):
    p='imgs/'+name
    if not os.path.exists(p):
        for _ in range(3):
            try: open(p,'wb').write(urllib.request.urlopen(BASE+name,timeout=60).read()); break
            except Exception as e: time.sleep(2)
    return p
def b64(p):
    im=Image.open(p).convert('RGB'); im.thumbnail((1024,1024)); b=io.BytesIO(); im.save(b,'JPEG',quality=90)
    return {"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+base64.b64encode(b.getvalue()).decode()}}
PA="Please rate the aesthetic quality of this image and provide a score between 0 and 100, where 0 represents the lowest quality and 100 represents the highest. Your response should contain only an integer value."
PB="Rate the aesthetic quality of this image. Answer with exactly one word from: excellent, good, fair, poor, bad."
MAP={'ex':5,'excel':5,'good':4,'fair':3,'poor':2,'bad':1}
lock=threading.Lock(); out=open('bench_results.jsonl','a')
done={json.loads(l)['image'] for l in open('bench_results.jsonl')} if os.path.getsize('bench_results.jsonl') else set()
def run(e):
    if e['image'] in done: return
    try:
        p=get(e['image']); im=b64(p)
        ra=chat([{"role":"user","content":[im,{"type":"text","text":PA}]}],max_tokens=6)
        sa=ra['choices'][0]['message']['content'].strip()
        rb=chat([{"role":"user","content":[im,{"type":"text","text":PB}]}],max_tokens=2,logprobs=True,top_logprobs=12)
        tl=rb['choices'][0]['logprobs']['content'][0]['top_logprobs']
        pr={}
        for t in tl:
            k=t['token'].strip().lower().lstrip('.-')
            for key,v in MAP.items():
                if k==key and v not in pr: pr[v]=math.exp(t['logprob'])
        z=sum(pr.values()); ev=sum(v*p/z for v,p in pr.items()) if z>0 else None
        rec=dict(image=e['image'],gt=e['gt_score'],a=sa,b_ev=ev,b_probs=pr)
        with lock: out.write(json.dumps(rec)+'\n'); out.flush()
    except Exception as ex:
        with lock: out.write(json.dumps(dict(image=e['image'],gt=e['gt_score'],err=str(ex)[:80]))+'\n'); out.flush()
open('bench_results.jsonl','a').close()
with cf.ThreadPoolExecutor(3) as ex: list(ex.map(run,D))
print('DONE')
