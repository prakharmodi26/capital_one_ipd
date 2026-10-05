import sys,json,itertools,numpy as np,torch
from transformers import CLIPModel, CLIPProcessor
from PIL import Image
from cliptestset import T
M="laion/CLIP-ViT-B-32-laion2B-s34B-b79K"
model=CLIPModel.from_pretrained(M).eval(); proc=CLIPProcessor.from_pretrained(M)
dev='mps' if torch.backends.mps.is_available() else 'cpu'; model.to(dev)
PAIRS={ # criterion -> list of (positive, negative) custom antonym prompts  (CLIP-IQA style: "[text] photo.")
 'lighting':[("Bright, naturally lit photo.","Dark, harshly lit photo."),("Soft natural light photo.","Harsh artificial light photo."),("Well-lit photo.","Dim photo.")],
 'framing':[("Well-balanced, well-framed photo.","Unbalanced, poorly framed photo.")],
 'focal_point':[("Photo with a clear focal point.","Photo with no clear focal point.")],
 'perspective':[("Eye-level photo.","Photo from an extreme angle.")],
 'depth_of_field':[("Sharp, detailed photo.","Photo with heavy background blur.")],
 'clutter':[("Clean, airy, uncluttered photo.","Cluttered, crowded photo.")],
 'simple_details':[("Simple photo.","Busy, complex photo.")],
 'brand_palette':[("Photo with natural, subtle colors.","Photo with oversaturated, garish colors.")],
 'color_hierarchy':[("Photo with strong contrast and dimension.","Flat, washed out photo.")],
 'color_harmony':[("Photo with harmonious colors.","Photo with clashing colors.")],
 'edit_naturalness':[("Natural photo.","Artificially color-edited photo.")],
 'edit_detail_kept':[("Photo with visible texture and detail.","Photo with flat, opaque color covering the details.")],
 'edit_clean_masks':[("Clean photo.","Photo with messy edges.")],
 'photo_illustration_mix':[("Photograph.","Photograph with cartoon illustrations on top.")],
 'retouch_ai':[("Real, natural photo.","Artificial, digitally manipulated photo.")],
}
GEN=[("Good photo.","Bad photo."),("Natural photo.","Synthetic photo."),("Simple photo.","Complex photo.")]
def T_(o):
    t=o if torch.is_tensor(o) else o.pooler_output
    assert t.shape[-1]==512, t.shape
    return t
def feats_text(texts):
    with torch.no_grad():
        x=proc(text=texts,return_tensors='pt',padding=True).to(dev); f=T_(model.get_text_features(**x)); return f/f.norm(dim=-1,keepdim=True)
def feat_img(path):
    im=Image.open(path).convert('RGB').resize((224,224))   # squash, no centre crop (keeps framing info)
    with torch.no_grad():
        x=proc(images=im,return_tensors='pt',do_resize=False,do_center_crop=False).to(dev); f=T_(model.get_image_features(**x)); return f/f.norm(dim=-1,keepdim=True)
def score(f,pos,neg):
    t=feats_text([pos,neg]); s=100*(f@t.T)[0]; return float(torch.softmax(s,0)[0])
res={}
for id_,attr,fn,exp,crit in T:
    f=feat_img(f'portal/clean/{fn}.png')
    res[id_]=dict(attr=attr,exp=exp,sc=[score(f,p,n) for p,n in PAIRS[attr]],gen=[score(f,p,n) for p,n in GEN])
json.dump(res,open('clipiqa_results.json','w'),indent=1)
def pairacc(key,idx=None):
    out={}
    for a in PAIRS:
        D=[np.mean(r[key]) if idx is None else r[key][idx] for r in res.values() if r['attr']==a and r['exp']]
        N=[np.mean(r[key]) if idx is None else r[key][idx] for r in res.values() if r['attr']==a and not r['exp']]
        out[a]=(np.mean([d>n for d in D for n in N]) if D and N else None, len(D),len(N))
    return out
pa=pairacc('sc'); tot=[v[0] for v in pa.values() if v[0] is not None]
print('CUSTOM antonym prompts: pairwise Do>Dont accuracy per criterion (mean of prompts):')
for a,v in pa.items(): print(f'  {a:24s} {v[0]:.2f}  (n_do={v[1]}, n_dont={v[2]})')
print('  MEAN over criteria %.2f   (chance = 0.50)'%np.mean(tot))
for gi,g in enumerate(GEN):
    pg=pairacc('gen',gi); print('GENERIC pair',g,'mean %.2f'%np.mean([v[0] for v in pg.values() if v[0] is not None]))
