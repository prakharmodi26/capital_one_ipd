import sys,json,re,itertools,concurrent.futures as cf
sys.path.insert(0,'..'); sys.path.insert(0,'.')
from qwen import chat,img
VOCAB=["authentic","candid","posed","staged","bright","airy","dark","moody","warm","cool","clinical","cheerful","calm","energetic","serious","playful","premium","minimalist","cluttered","casual","cinematic","vibrant","muted","family-oriented","carefree","intimate","corporate","aspirational"]
P=("Describe the mood and vibe of this photograph for a brand reviewer.\n"
 f"Choose 3 to 5 descriptors ONLY from this list: {', '.join(VOCAB)}.\n"
 'Return JSON only: {"descriptors":[...],"posed_vs_candid":"posed|mixed|candid","summary":"one sentence on the overall feeling","evidence":["concrete visual details that support it"]}')
files=['il-std-ph-6','il-std-ph-7','il-std-ph-8','il-std-ph-9','il-std-ph-14','il-std-ph-20','il-std-ph-24','il-std-ph-25','il-std-ph-26','il-std-ph-27']
def one(a):
    f,t=a
    r=chat([{"role":"user","content":[img(f'clean/{f}.png'),{"type":"text","text":P}]}],max_tokens=400,temperature=t)
    j=json.loads(re.search(r'\{.*\}',r['choices'][0]['message']['content'],re.S).group(0)); return f,t,j
jobs=[(f,0.0) for f in files]+[(f,0.7) for f in files for _ in range(3)]
with cf.ThreadPoolExecutor(3) as ex: res=list(ex.map(one,jobs))
by={}
for f,t,j in res: by.setdefault(f,{}).setdefault(t,[]).append(j)
jac=lambda a,b: len(set(a)&set(b))/max(1,len(set(a)|set(b)))
for f in files:
    g=by[f][0.0][0]; runs=by[f][0.7]
    pj=[jac(a['descriptors'],b['descriptors']) for a,b in itertools.combinations(runs,2)]
    out_of_vocab=[d for r in runs+[g] for d in r['descriptors'] if d not in VOCAB]
    print(f"{f}: {g['descriptors']} | {g['posed_vs_candid']} | {g['summary'][:110]}")
    print(f"     stability(Jaccard across 3 samples @T=0.7) mean={sum(pj)/len(pj):.2f}  off-vocab={out_of_vocab}")
json.dump(res,open('vibe_results.json','w'),indent=1)
