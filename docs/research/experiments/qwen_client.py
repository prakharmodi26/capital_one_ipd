import json,base64,sys,os,urllib.request,time
cfg=json.load(open(os.path.expanduser('~/.pi/agent/models.json')))['providers']['endeavour-vllm']
def chat(messages,max_tokens=1500,temperature=0.0,**kw):
    body={"model":"qwen3-vl-32b","messages":messages,"max_tokens":max_tokens,"temperature":temperature,**kw}
    req=urllib.request.Request(cfg['baseUrl']+'/chat/completions',json.dumps(body).encode(),{"Authorization":"Bearer "+cfg['apiKey'],"Content-Type":"application/json"})
    t=time.time(); r=json.load(urllib.request.urlopen(req,timeout=180)); r['_latency']=time.time()-t; return r
def img(path):
    ext=path.rsplit('.',1)[-1].lower(); mt={'jpg':'jpeg','jpeg':'jpeg','png':'png','webp':'webp'}[ext]
    return {"type":"image_url","image_url":{"url":f"data:image/{mt};base64,"+base64.b64encode(open(path,'rb').read()).decode()}}
if __name__=="__main__":
    r=chat([{"role":"user","content":"Reply with the single word: ready"}],max_tokens=10)
    print(r['choices'][0]['message']['content'], '| model:',r.get('model'),'| %.1fs'%r['_latency'],'| usage:',r.get('usage'))
