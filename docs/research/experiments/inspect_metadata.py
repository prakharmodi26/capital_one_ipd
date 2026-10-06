import sys, io, re, json, glob, os
from PIL import Image, ImageCms, ExifTags
import exifread

def _walk(d, out, pre=''):
    if isinstance(d, dict):
        for k,v in d.items(): _walk(v, out, k)
    elif isinstance(d, (list,tuple)):
        for v in d: _walk(v, out, pre)
    else: out.append((pre, str(d)))

def xmp_fields(im):
    out = {}
    try: x = im.getxmp()
    except Exception: x = {}
    flat=[]; _walk(x, flat)
    want = {'DigitalSourceType','DigitalSourceFileType','CreatorTool','Credit','title','description','creator','Rights','rights'}
    for k,v in flat:
        if k in want and k not in out: out['xmp:'+k]=v
    return out

def c2pa_summary(path):
    try:
        import c2pa
        with c2pa.Reader(path) as r:
            j = json.loads(r.json())
        am = j.get('active_manifest'); m = j['manifests'][am]
        acts=[]
        for a in m.get('assertions',[]):
            if a['label'].startswith('c2pa.actions'):
                for x in a['data'].get('actions',[]):
                    acts.append(x.get('action')+ (':'+x['digitalSourceType'].rsplit('/',1)[-1] if x.get('digitalSourceType') else ''))
        si = m.get('signature_info',{})
        return {'c2pa.claim_generator': m.get('claim_generator') or m.get('claim_generator_info'),
                'c2pa.issuer': si.get('issuer'), 'c2pa.time': si.get('time'),
                'c2pa.title': m.get('title'), 'c2pa.actions': acts,
                'c2pa.validation': j.get('validation_state'),
                'c2pa.n_manifests': len(j['manifests'])}
    except Exception as e:
        return {'c2pa': 'ABSENT/err: %s' % str(e)[:60]}

EXIF_TAGS = ['Orientation','FocalLength','FocalLengthIn35mmFilm','FNumber','ExposureTime','ISOSpeedRatings','Flash','Make','Model','Software','DateTime','ColorSpace','XResolution','YResolution','ResolutionUnit']
def inspect(path):
    A, B, C = {}, {}, {}
    im = Image.open(path)
    # (B) decoded
    B['format']=im.format; B['mode']=im.mode; B['size(WxH)']=im.size
    bits = {'1':1,'L':8,'P':8,'RGB':8,'RGBA':8,'CMYK':8,'I;16':16,'I':32,'F':32,'LA':8}.get(im.mode)
    B['bits/channel']=bits
    # (A) EXIF via Pillow
    ex = im.getexif()
    ifd0 = {ExifTags.TAGS.get(k,k):v for k,v in ex.items()}
    sub = {ExifTags.TAGS.get(k,k):v for k,v in ex.get_ifd(0x8769).items()}
    for t in EXIF_TAGS:
        if t in ifd0: A['exif.'+t+' [IFD0]']=ifd0[t]
        elif t in sub: A['exif.'+t+' [ExifIFD]']=sub[t]
        else: A['exif.'+t]='ABSENT'
    C['pillow: top-level getexif() has FocalLength?'] = 'FocalLength' in ifd0
    C['pillow: needs get_ifd(0x8769) for FocalLength?'] = 'FocalLength' in sub and 'FocalLength' not in ifd0
    # ICC
    icc = im.info.get('icc_profile')
    if icc:
        try:
            p = ImageCms.ImageCmsProfile(io.BytesIO(icc)); A['icc.description']=ImageCms.getProfileDescription(p).strip()
        except Exception as e: A['icc.description']='unparsable'
    else: A['icc.description']='ABSENT'
    A['dpi']=im.info.get('dpi','ABSENT')
    # XMP
    xmp = im.info.get('xmp') or (im.getxmp() and None)
    raw = im.info.get('xmp')
    if raw is None:
        try:
            d = open(path,'rb').read(); m = re.search(rb'<x:xmpmeta.*?</x:xmpmeta>', d, re.S); raw = m.group(0) if m else None
        except: pass
    xf = xmp_fields(im)
    A['xmp.present'] = bool(raw)
    A.update(xf)
    A['xmp.DigitalSourceType'] = xf.get('xmp:DigitalSourceType','ABSENT')
    A.update(c2pa_summary(path))
    # (C) computed
    w,h = im.size; C['aspect_ratio']=round(w/h,4); C['megapixels']=round(w*h/1e6,3)
    fl = ifd0.get('FocalLength', sub.get('FocalLength')); f35 = sub.get('FocalLengthIn35mmFilm')
    if f35: C['eff_35mm_focal']='read directly: %s'%f35
    elif fl:
        # need sensor size: FocalPlaneXResolution/Unit + pixel dims
        fx = sub.get('FocalPlaneXResolution'); fu = sub.get('FocalPlaneResolutionUnit'); pw = sub.get('ExifImageWidth') or sub.get('PixelXDimension') or w
        if fx and fu:
            mm={2:25.4,3:10.0,4:1.0,5:0.001}.get(fu,25.4); sensor_w = pw/float(fx)*mm
            ok = 3 <= sensor_w <= 40
            C['eff_35mm_focal']=('computed %.1fmm (crop=%.2f; sensor_w=%.2fmm from FocalPlaneXRes, ExifImageWidth=%s)'%(float(fl)*36/sensor_w, 36/sensor_w, sensor_w, pw)) if ok else 'IMPLAUSIBLE sensor_w=%.2fmm (file resized/edited; FocalPlaneXRes stale vs ExifImageWidth=%s) -> reject'%(sensor_w,pw)
        else: C['eff_35mm_focal']='NOT computable (FocalLength=%s mm but no sensor size / FocalPlane res; would need Make+Model lookup DB)'%fl
    else: C['eff_35mm_focal']='NOT computable (no FocalLength)'
    C['is_grayscale_mode']= im.mode in ('L','LA','1','I;16')
    try:
        import numpy as np
        a = np.asarray(im.convert('RGB')).astype(int)
        C['is_grayscale_content (R==G==B)'] = bool((abs(a[...,0]-a[...,1]).max()<=2) and (abs(a[...,1]-a[...,2]).max()<=2))
    except Exception as e: pass
    cs = sub.get('ColorSpace')
    if icc: 
        d=A['icc.description']; C['colorspace_decision'] = 'ICC: '+d+(' (sRGB-like)' if 'srgb' in d.lower() else ' (NOT sRGB -> convert)')
    elif cs==1: C['colorspace_decision']='no ICC, EXIF ColorSpace=1 -> sRGB'
    elif cs==65535: C['colorspace_decision']='no ICC, EXIF ColorSpace=Uncalibrated (often AdobeRGB) -> unknown'
    else: C['colorspace_decision']='no ICC, no EXIF ColorSpace -> assume sRGB (convention)'
    return A,B,C

if __name__=='__main__':
    for p in sys.argv[1:]:
        try: A,B,C = inspect(p)
        except Exception as e: print('###',p,'ERROR',e); continue
        print('\n###', os.path.basename(p))
        for name,d in (('(A) READ DIRECTLY',A),('(B) FROM DECODED IMAGE',B),('(C) COMPUTED / DERIVED',C)):
            print(' ',name)
            for k,v in d.items(): print('    %-48s %s'%(k, str(v)[:110]))
