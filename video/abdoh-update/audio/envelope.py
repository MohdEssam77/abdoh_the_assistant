"""How loud each voice is at each frame (src/voice-env.json): the string moves with the real voices."""
import json,re,numpy as np,soundfile as sf
T=open('src/timeline.ts').read(); L=re.findall(r"id:'(\w+)',at:([\d.]+),who:'(\w+)'",T); F=60; N=88*F
E={'you':np.zeros(N+F),'abdoh':np.zeros(N+F)}
for i,a,w in L:
    x,sr=sf.read(f'public/vo/{i}.wav'); h=sr//F; r=np.array([np.sqrt(np.mean(x[max(0,k*h-h):k*h+h]**2)) for k in range(len(x)//h+1)])
    s=round(float(a)*F); E[w][s:s+len(r)]=np.maximum(E[w][s:s+len(r)],r)
out={'fps':F}
for w,e in E.items():
    e=e/np.percentile(e[e>.01],92); y=np.zeros_like(e); v=0
    for k in range(len(e)): x=e[min(k+2,len(e)-1)]; v+=(x-v)*(.42 if x>v else .17); y[k]=v
    out[w]=[round(float(min(1.15,q)),3) for q in y]
json.dump(out,open('src/voice-env.json','w')); print(len(L),'lines')
