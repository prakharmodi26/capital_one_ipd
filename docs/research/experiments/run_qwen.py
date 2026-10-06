import sys,json,re,concurrent.futures as cf
sys.path.insert(0,'..'); sys.path.insert(0,'.')
from qwen import chat,img
from testset import T
SYS="You are a brand photography reviewer. Judge ONLY the single criterion given. Respond with JSON only."
def run(t):
    id_,attr,f,exp,crit=t
    p=f"Criterion from the brand photography guidelines:\n\"{crit}\"\n\nDoes the attached image meet this criterion? Return JSON: {{\"meets\": true|false, \"confidence\": 0.0-1.0, \"evidence\": \"one or two sentences describing what you observe\"}}"
    try:
        r=chat([{"role":"system","content":SYS},{"role":"user","content":[img(f'clean/{f}.png'),{"type":"text","text":p}]}],max_tokens=300)
        txt=r['choices'][0]['message']['content']; m=re.search(r'\{.*\}',txt,re.S); j=json.loads(m.group(0))
        return dict(id=id_,attr=attr,exp=exp,got=bool(j['meets']),conf=j.get('confidence'),ev=j.get('evidence'),lat=r['_latency'],tok=r['usage']['prompt_tokens'])
    except Exception as e: return dict(id=id_,attr=attr,exp=exp,got=None,err=str(e)[:100])
with cf.ThreadPoolExecutor(4) as ex: res=list(ex.map(run,T))
json.dump(res,open('qwen_results.json','w'),indent=1)
ok=[r for r in res if r.get('got') is not None]
print('accuracy %d/%d'%(sum(r['got']==r['exp'] for r in ok),len(ok)))
for r in res: print(('OK ' if r.get('got')==r['exp'] else 'XX ')+f"{r['id']:14s} exp={r['exp']!s:5} got={r.get('got')!s:5} conf={r.get('conf')} | {(r.get('ev') or r.get('err'))[:110]}")
