"""Sees what it can't hear: loudness over time, voice against music, spectrum. python audio/check.py <png>"""
import sys, numpy as np, soundfile as sf, matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as p
from scipy.signal import spectrogram
x,sr=sf.read('public/film.wav'); m,_=sf.read('out/music.wav'); v,_=sf.read('out/voice.wav')
def l(a,w=.1): k=int(sr*w); a=a.mean(1); a=a[:len(a)//k*k].reshape(-1,k); return np.arange(len(a))*w,10*np.log10((a**2).mean(1)+1e-9)
f,ax=p.subplots(3,1,figsize=(24,14)); s,t,S=spectrogram(x.mean(1),sr,nperseg=4096,noverlap=2048); ax[0].pcolormesh(t,s,10*np.log10(S+1e-12),vmin=-110,vmax=-30); ax[0].set_yscale('log'); ax[0].set_ylim(30,20000)
for a,n in ((x,'mix'),(m,'music'),(v,'voice')): ax[1].plot(*l(a),label=n)
ax[1].set_ylim(-60,0); ax[1].legend(); ax[1].grid(); ax[1].set_xticks(range(0,89,2)); ax[2].plot(np.arange(0,len(x),40)/sr,x[::40,0],lw=.3); ax[2].set_xticks(range(0,89,2))
for a in ax: a.set_xlim(0,88)
p.tight_layout(); p.savefig(sys.argv[1],dpi=70)
import re
src=open('src/timeline.ts').read()
import json; D=json.load(open('audio/durations.json'))
for i,at in re.findall(r"\{id:'(\w+)',at:([\d.]+)",src):
    a=int(float(at)*sr); b=a+int(D[i]*sr); r=lambda z:10*np.log10((z[a:b]**2).mean()+1e-9); print(i,at,'voice %.1f music %.1f  -> %+.1f dB'%(r(v),r(m),r(v)-r(m)))
