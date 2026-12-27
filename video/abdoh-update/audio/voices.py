"""Voices: Abdoh = its own default Piper voice (en_US lessac), the person = Kokoro. Usage: voices.py <models dir>"""
import sys, json, io, wave, numpy as np, soundfile as sf
from scipy.signal import resample_poly
M=sys.argv[1]; OUT='public/vo'
from piper import PiperVoice, SynthesisConfig
from kokoro_onnx import Kokoro
P=PiperVoice.load(f'{M}/piper/en-us-lessac-medium.onnx'); K=Kokoro(f'{M}/kokoro-v1.0.onnx',f'{M}/voices-v1.0.bin')
U={'u_hey':("Hey Abdoh.",1.0),'u_new':("What's new?",1.05),
 'u_sara':("What did Sara push today?",1.12),'u_milk':("Add milk to my shopping list.",1.15),'u_late':("Tell Omar I'll be late.",1.12),
 'u_budget':("Abdoh, am I over budget?",1.05),'u_japan':("Ouch. Put fifty aside for Japan.",1.05),'u_do':("Do it.",1.0),
 'u_control':("Control my laptop.",1.0),'u_due':("What's due this week?",1.08)}
A={'a_idea':("Oh, you have no idea.",1.02),'a_money':("And now, your money.",1.05),
 'a_budget':("Only on eating out. One hundred sixty-three euros, of one hundred fifty.",.92),
 'a_ask':("Moneo: add fifty euros to Japan. Should I go ahead?",.95),'a_done':("Done.",1.0),
 'a_my':("My turn.",1.05),'a_yours':("Okay, it's yours.",1.0),'a_due':("Sheet four. Friday, two p.m.",.98),
 'a_speechless':("Speechless?",1.08),'a_listen':("Take your time. I'm listening.",1.1)}
def trim(x,sr):
    e=np.abs(x)>0.012; i=np.flatnonzero(e); a=max(0,i[0]-int(.015*sr)); b=min(len(x),i[-1]+int(.09*sr)); x=x[a:b].copy()
    n=int(.008*sr); x[:n]*=np.linspace(0,1,n); m=int(.05*sr); x[-m:]*=np.linspace(1,0,m); return x
D={}
def out(n,x,sr):
    x=trim(np.asarray(x,float),sr); x=resample_poly(x,48000,sr) ; x=x/np.sqrt(np.mean(x[np.abs(x)>.02]**2))*.14; x=np.tanh(x*1.1)/1.1
    sf.write(f'{OUT}/{n}.wav',x,48000); D[n]=round(len(x)/48000,3)
for n,(t,s) in U.items():
    ph=K.tokenizer.phonemize(t,'en-us'); x,sr=K.create(t,voice='am_michael',speed=s,lang='en-us'); out(n,x,sr)
    if 'Abdoh' in t: print(ph)
for n,(t,l) in A.items():
    b=io.BytesIO()
    with wave.open(b,'wb') as f: P.synthesize_wav(t,f,syn_config=SynthesisConfig(length_scale=l,noise_scale=.6,noise_w_scale=.7))
    b.seek(0); x,sr=sf.read(b); out(n,x,sr)
json.dump(D,open('audio/durations.json','w'),indent=1); print(D)

# "Only on eating out." | the glass breaks | "One hundred sixty-three euros, of one hundred fifty."
x,s=sf.read(f'{OUT}/a_budget.wav'); e=np.abs(x)>.02; k=int(.12*s); q=next(i for i in range(int(.8*s),len(x)-k) if not e[i:i+k].any()); r=q+int(np.argmax(e[q+k:]))+k-int(.03*s)
y=np.concatenate([x[:q],np.zeros(max(0,int(1.85*s)-q)),x[r:]]); sf.write(f'{OUT}/a_budget.wav',y,s); D['a_budget']=round(len(y)/s,3); json.dump(D,open('audio/durations.json','w'),indent=1)
