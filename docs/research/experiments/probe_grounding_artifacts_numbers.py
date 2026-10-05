import sys,json,re
sys.path.insert(0,'..'); sys.path.insert(0,'.')
from qwen import chat,img
import cv2,numpy as np
def ask(f,text,mt=600):
    r=chat([{"role":"user","content":[img(f'clean/{f}.png'),{"type":"text","text":text}]}],max_tokens=mt); return r['choices'][0]['message']['content'],r['_latency']
# H3 grounding: boxes
for f,q in [('il-std-ph-6','the old man'),('il-std-ph-12',"the main subject"),('il-std-ph-18','the woman wearing the straw hat')]:
    txt,lat=ask(f,f'Locate "{q}" in the image. Output JSON only: [{{"bbox_2d":[x1,y1,x2,y2],"label":"..."}}] with coordinates relative to a 0-1000 grid.',200)
    print('GROUND',f,'%.1fs'%lat,txt[:200].replace('\n',' '))
    m=re.search(r'\[.*\]',txt,re.S)
    try:
        b=json.loads(m.group(0))[0]['bbox_2d']; im=cv2.imread(f'clean/{f}.png'); h,w=im.shape[:2]
        x1,y1,x2,y2=[int(b[0]*w/1000),int(b[1]*h/1000),int(b[2]*w/1000),int(b[3]*h/1000)]
        cv2.rectangle(im,(x1,y1),(x2,y2),(0,0,255),4); cv2.imwrite(f'ground_{f}.png',im)
    except Exception as e: print(' parse fail',e)
# H4 targeted artifact prompt
for f in ['webimage-il-std-ph-OfficeDont','webimage-il-std-ph-OfficeDo','webimage-il-std-ph-YogaDont']:
    txt,lat=ask(f,'Carefully inspect this photo for signs of digital manipulation or AI-generated/edited elements: count visible hands and arms per person, check poses, objects floating or out of place, impossible physics. Return JSON {"anomalies":[...], "likely_manipulated":true|false}.',500)
    print('ARTIFACT',f,'%.1fs'%lat,txt.replace('\n',' ')[:420])
# H5 numeric estimates vs measured
files=['il-std-ph-6','il-std-ph-7','il-std-ph-9','il-std-ph-8','il-std-ph-21','il-std-ph-20','il-std-ph-26','il-std-ph-25']
rows=[]
for f in files:
    txt,lat=ask(f,'Estimate for this image: (1) mean brightness on a 0-255 scale (0 black, 255 white), (2) the 3 most dominant colors as hex codes with approximate area percentages, (3) fraction of the image that is very dark (luminance<40) in percent. JSON only: {"mean_brightness":n,"dominant":[{"hex":"#rrggbb","pct":n}],"dark_pct":n}',300)
    j=json.loads(re.search(r'\{.*\}',txt,re.S).group(0))
    im=cv2.imread(f'clean/{f}.png'); g=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
    mean=float(g.mean()); dark=float((g<40).mean()*100)
    # measured dominant via kmeans
    px=cv2.resize(im,(80,80)).reshape(-1,3).astype(np.float32)
    _,lab,cen=cv2.kmeans(px,3,None,(cv2.TERM_CRITERIA_EPS+cv2.TERM_CRITERIA_MAX_ITER,20,1),3,cv2.KMEANS_PP_CENTERS)
    cnt=np.bincount(lab.ravel()); order=np.argsort(-cnt)
    meas=['#%02x%02x%02x'%tuple(int(v) for v in cen[i][::-1]) for i in order]
    def hx(h): h=h.lstrip('#'); return np.array([int(h[i:i+2],16) for i in (0,2,4)])
    # distance from Qwen's top colour to nearest measured colour
    qd=min(np.linalg.norm(hx(j['dominant'][0]['hex'])-hx(m)) for m in meas)
    rows.append((f,j['mean_brightness'],mean,j['dark_pct'],dark,j['dominant'][0]['hex'],meas,qd))
    print('NUM',f,'bright qwen=%s meas=%.0f | dark%% qwen=%s meas=%.0f | topcolor qwen=%s measured=%s (RGB dist to nearest %.0f)'%(j['mean_brightness'],mean,j['dark_pct'],dark,j['dominant'][0]['hex'],meas,qd))
q=np.array([r[1] for r in rows],float); m=np.array([r[2] for r in rows])
print('brightness: mean abs err %.0f, corr %.2f'%(np.abs(q-m).mean(),np.corrcoef(q,m)[0,1]))
