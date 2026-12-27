"""The soundtrack, made from nothing: every drum, string, coin and shard is computed here. 120 BPM, a bar is 2 s.
Usage (from the video folder): python audio/score.py   ->  public/film.wav (48 kHz stereo, 88 s)"""
import json, re, os, numpy as np, soundfile as sf, numba as nb
from scipy.signal import butter, sosfilt, sosfiltfilt, fftconvolve
from pedalboard import Pedalboard, Reverb, Limiter, Compressor, HighpassFilter, HighShelfFilter, LowShelfFilter, PeakFilter, Delay
os.makedirs('out',exist_ok=True); SR=48000; LEN=88; N=SR*LEN; R=np.random.default_rng(7)
bus={k:np.zeros((2,N),np.float32) for k in ('drum','bass','syn','fx','hall','room','vox')}
T=lambda d:np.arange(int(d*SR))/SR
hz=lambda m:440*2**((np.asarray(m,float)-69)/12)
db=lambda x:10**(x/20)

# ---------------------------------------------------------------- tools
@nb.njit(cache=True)
def saw(f,ph,n):
    y=np.empty(n); p=ph
    for i in range(n):
        d=f[i]/48000.; v=2*p-1
        if p<d: q=p/d; v-=q+q-q*q-1
        elif p>1-d: q=(p-1)/d; v-=q*q+q+q+1
        y[i]=v; p+=d
        if p>=1:p-=1
    return y
@nb.njit(cache=True)
def svf(x,fc,q,mode):
    y=np.empty(len(x)); a=b=0.
    for i in range(len(x)):
        g=np.tan(np.pi*min(fc[i],20000.)/48000.); k=1/q; a1=1/(1+g*(g+k)); a2=g*a1; a3=g*a2
        v3=x[i]-b; v1=a1*a+a2*v3; v2=b+a2*a+a3*v3; a=2*v1-a; b=2*v2-b
        y[i]=v2 if mode==0 else (v1 if mode==1 else x[i]-k*v1-v2)
    return y
@nb.njit(cache=True)
def pluck_ks(f,n,noise,damp,bright):
    L=48000./f; M=int(L); fr=L-M; buf=noise[:M+2].copy(); y=np.empty(n); lp=0.; i0=0; m=M+2
    for i in range(n):
        a=buf[(i0+m-M)%m]; b=buf[(i0+m-M-1)%m]; v=a*(1-fr)+b*fr; lp=bright*v+(1-bright)*lp; y[i]=v; buf[i0]=lp*damp; i0=(i0+1)%m
    return y
def filt(x,fc,q=.8,mode=0):
    fc=np.full(len(x),float(fc)) if np.isscalar(fc) else fc[:len(x)]; return svf(np.asarray(x,float),fc,q,mode)
def hp(x,f,o=2): return sosfilt(butter(o,f,'high',fs=SR,output='sos'),x)
def lp(x,f,o=2): return sosfilt(butter(o,f,'low',fs=SR,output='sos'),x)
def bp(x,a,b,o=2): return sosfilt(butter(o,(a,b),'band',fs=SR,output='sos'),x)
def fade(x,a=.003,b=.01):
    x=np.array(x,float); n=x.shape[-1]; i=min(n,max(1,int(a*SR))); j=min(n,max(1,int(b*SR))); x[...,:i]*=np.linspace(0,1,i); x[...,-j:]*=np.linspace(1,0,j); return x
def put(b,t,x,g=1.,pan=0.,hall=0.,room=0.):
    x=np.asarray(x); x=np.stack([x*np.cos((pan+1)*np.pi/4)*1.414,x*np.sin((pan+1)*np.pi/4)*1.414]) if x.ndim==1 else x
    i=int(round(t*SR)); 
    if i<0: x=x[:,-i:]; i=0
    n=min(x.shape[1],N-i)
    if n<=0:return
    for k,a in ((b,g),('hall',g*hall),('room',g*room)):
        if a: bus[k][:,i:i+n]+=(x[:,:n]*a).astype(np.float32)
nz=lambda d:R.standard_normal(int(d*SR))
def cv(ts,vs,n): return np.interp(np.arange(n)/SR,ts,vs)
def xcv(ts,vs,n): return np.exp(np.interp(np.arange(n)/SR,ts,np.log(vs)))

# ---------------------------------------------------------------- instruments
def supersaw(notes,d,fc,q=.7,det=.16,nv=5,att=.005,rel=.05):
    n=int(d*SR); L=np.zeros(n); Q=np.zeros(n)
    for m in notes:
        for v in range(nv):
            c=(v-(nv-1)/2)/((nv-1)/2 or 1); y=saw(np.full(n,hz(m+c*det)),R.random(),n); p=c*.85; L+=y*np.sqrt((1-p)/2); Q+=y*np.sqrt((1+p)/2)
    k=1/np.sqrt(len(notes)*nv); return fade(np.stack([filt(L*k,fc,q),filt(Q*k,fc,q)]),att,rel)
def bell(f,d=1.6,b=1.,r=3.5):
    t=T(d); return fade(np.sin(2*np.pi*f*t+b*2.2*np.exp(-t*7)*np.sin(2*np.pi*f*r*t))*np.exp(-t*r)+.35*np.sin(2*np.pi*f*2.0*t)*np.exp(-t*6),.001,.05)
def marimba(f,d=.7):
    t=T(d); return fade(np.sin(2*np.pi*f*t)*np.exp(-t*9)+.45*np.sin(2*np.pi*f*3.93*t)*np.exp(-t*22)+.12*np.sin(2*np.pi*f*9.2*t)*np.exp(-t*45),.0008,.03)
def pl(m,d=.35,c=3200,g=1.):
    n=int(d*SR); t=T(d); f=hz(m); y=saw(np.full(n,f),R.random(),n)+.7*saw(np.full(n,f*1.006),R.random(),n)+.3*np.sign(np.sin(2*np.pi*f/2*t)); return fade(filt(y,180+c*np.exp(-t*13),1.6)*np.exp(-t*5),.001,.04)*.5
def koto(m,d=2.2,br=.55,bend=0):
    f=hz(m); n=int(d*SR); no=R.uniform(-1,1,4000); no=lp(no,6500,1); y=pluck_ks(f,n,no,.9965,br)
    if bend: 
        t=np.arange(n)/SR; p=np.arange(n)+bend*SR*.0009*(1-np.exp(-t*9))*np.sin(2*np.pi*5.2*t)*np.exp(-t*2); y=np.interp(p,np.arange(n),y)
    y=y+.5*bp(y,1800,5200)+.25*bp(nz(d),2500,7000)*np.exp(-np.arange(n)/SR*160); return fade(y,.0008,.2)*.9
def kick(d=.42,f0=170,f1=47,dr=1.6):
    t=T(d); f=f1+(f0-f1)*np.exp(-t*32)+500*np.exp(-t*260); y=np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-t*7.2); return fade(np.tanh(y*dr)/np.tanh(dr)+.12*hp(nz(d),3000)*np.exp(-t*260),.0004,.05)
def clap(d=.32):
    t=T(d); e=sum(np.where(t>o,np.exp(-(t-o)*150),0) for o in (0,.011,.022))*.55+np.where(t>.03,np.exp(-(t-.03)*17),0); return fade(bp(nz(d),900,8500)*e,.0005,.05)*.8
def snare(d=.3):
    t=T(d); return fade(np.tanh(1.4*(np.sin(2*np.pi*(185*t+18*(1-np.exp(-t*40))/1))*np.exp(-t*20)*.9+hp(nz(d),1400)*np.exp(-t*15)*.55)),.0004,.05)
def hat(d=.05,o=False):
    d=.24 if o else d; t=T(d); return fade(hp(nz(d),7800,4)*np.exp(-t*(13 if o else 75)),.0004,.01)*.5
def tom(f=90,d=.8,dr=2):
    t=T(d); return fade(np.tanh(dr*np.sin(2*np.pi*(f*t+f*.09*(1-np.exp(-t*16))))*np.exp(-t*5.4))+.35*lp(nz(d),900)*np.exp(-t*38),.0008,.1)
def crash(d=2.6): 
    t=T(d); return fade(np.stack([hp(nz(d),3800,2)*np.exp(-t*2.1) for _ in 'LR']),.001,.4)*.35
def boom(d=2.8,f0=120,f1=31,dr=2.6):
    t=T(d); f=f1+(f0-f1)*np.exp(-t*5.5); s=np.tanh(dr*np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-t*1.55)); return fade(s*.9+.6*lp(nz(d),1500)*np.exp(-t*9)+.3*hp(nz(d),1500)*np.exp(-t*26),.0006,.5)
def riser(d,a=250,b=9000,tone=None):
    n=int(d*SR); u=np.linspace(0,1,n); o=[]
    for _ in 'LR':
        y=filt(R.standard_normal(n),a*(b/a)**u,3.,1)*u**1.8*1.3; o.append(y)
    y=np.stack(o)
    if tone: f=hz(tone)*2**(u**1.4*2); y=y*.7+.35*np.stack([saw(f*k,R.random(),n) for k in (.996,1.005)])*u**2
    return fade(y,.02,.006)
def whoosh(d=.7,a=300,b=3800,peak=.55,p0=-.7,p1=.7):
    n=int(d*SR); u=np.linspace(0,1,n); e=np.where(u<peak,(u/peak)**2.2,((1-u)/(1-peak))**1.6); fc=a*(b/a)**np.where(u<peak,u/peak,1-(u-peak)/(1-peak)*.6); y=filt(R.standard_normal(n),fc,1.4,1)*e; p=(np.linspace(p0,p1,n)+1)*np.pi/4; return np.stack([y*np.cos(p),y*np.sin(p)])*1.5
def rev(x): return np.ascontiguousarray(np.asarray(x)[...,::-1])
def coin(d=.5):
    t=T(d); f=R.uniform(3100,5600); return fade(sum(a*np.sin(2*np.pi*f*r*t+R.random()*6)*np.exp(-t*k) for r,a,k in ((1,1,11),(1.47,.8,14),(2.09,.6,20),(2.71,.35,30))),.0004,.05)*.4
def shard(f=None,d=None):
    f=f or np.exp(R.uniform(np.log(1900),np.log(9800))); d=d or R.uniform(.08,.5); t=T(d); return fade(sum(R.uniform(.3,1)*np.sin(2*np.pi*f*r*t)*np.exp(-t*k/d*R.uniform(.8,1.3)) for r,k in ((1,5),(1.83,7),(2.71,9)) if f*r<21000),.0003,.02)*.35
def click(f=2600,d=.05): 
    t=T(d); return fade(bp(nz(d),1200,9000)*np.exp(-t*220)+.6*np.sin(2*np.pi*f*t)*np.exp(-t*130),.0002,.01)
def keyclick(deep=0):
    t=T(.16); return fade(bp(nz(.16),1500,8000)*np.exp(-t*170)*.9+np.sin(2*np.pi*R.uniform(170,230)*t)*np.exp(-t*55)*(.5+deep)+.5*np.r_[np.zeros(int(.07*SR)),bp(nz(.09),2500,9000)*np.exp(-T(.09)*260)][:len(t)],.0002,.02)
def chime(ms,d=1.4): 
    y=np.zeros(int((d+.1*len(ms))*SR))
    for i,m in enumerate(ms): b=bell(hz(m),d,.45,2.5); k=int(i*.085*SR); y[k:k+len(b)]+=b*.6
    return y
def choir(m,d,vow=((730,90),(1090,110),(2440,160))):
    n=int(d*SR); t=T(d); o=[]
    for s in (-1,1):
        y=sum(saw(hz(m+s*.05*k+.06*np.sin(2*np.pi*(5.1+k*.3)*t+k)*np.minimum(1,t*4)),R.random(),n) for k in (1,2,3)); o.append(sum(filt(y,f,f/b,1)*a for (f,b),a in zip(vow,(1,.7,.35))))
    return fade(np.stack(o)*.55,.03,.09)
def sub(m,d,dr=1.3): t=T(d); return fade(np.tanh(dr*np.sin(2*np.pi*hz(m)*t)),.006,.03)
def growl(m,d,a=1.,lfo=4):
    n=int(d*SR); t=T(d); y=sum(saw(np.full(n,hz(m)*k),R.random(),n) for k in (.992,1,1.009))/2; fc=140+a*2400*(.5-.5*np.cos(2*np.pi*lfo*t))**1.5+a*1500*np.exp(-t*24); y=np.tanh(2.6*filt(y,fc,2.4)); return fade(y*.6+.5*np.sin(2*np.pi*hz(m)*t),.003,.02)

# ---------------------------------------------------------------- score
Bb=(34,[58,62,65,69,72]);C=(36,[60,64,67,71-1,74]);Dm=(38,[57,62,65,69,76]);F=(29,[57,60,65,69,72]);D=(38,[57,62,66,69,76]);Gm=(31,[58,62,67,70,74])
C=(36,[60,62,67,72,76])
kicks=[]
def K(t,g=1.,**k): kicks.append(t); put('drum',t,kick(**k),.85*g)
def pad(ch,t,d,c0=500,c1=1400,g=.3,**k): n=int(d*SR); put('syn',t,supersaw(ch[1],d,xcv([0,d],[c0,c1],n),att=k.pop('att',.05),rel=k.pop('rel',.12),**k),g,hall=.35)
def stab(ch,t,d=.4,c=5200,g=.55,up=0): n=int(d*SR); x=np.arange(n)/SR; put('syn',t,supersaw([m+up for m in ch[1]]+[ch[0]+12],d,250+c*np.exp(-x*7),.9,.2,7)*np.exp(-x*2.2),g,hall=.3)
def arp(ch,t,d,g=.16,step=.125,c=2600,pat=(0,2,1,3,2,4,3,1),up=12):
    for i in range(int(round(d/step))): put('syn',t+i*step,pl(ch[1][pat[i%len(pat)]%5]+up,.3,c),g*(1 if i%4==0 else .75),pan=.55*np.sin(i*1.9),room=.35)
def impact(t,g=1.,cr=True): 
    put('fx',t,boom(),.95*g,hall=.35); K(t,.9*g); 
    if cr: put('fx',t,crash(),.7*g,hall=.25)

# 0-8 open: a hum, one breath, then the lift
t=T(8); hum=sum(a*np.sin(2*np.pi*hz(m)*t+.4*np.sin(2*np.pi*.21*t*k)) for m,a,k in ((38,.5,1),(50,.35,1.3),(57,.18,.8),(62,.1,1.7))); put('syn',0,fade(hum*cv([0,2.5,6,7.8,8],[0,.5,.8,1,1],len(t)),.5,.02),.2,hall=.4)
n=int(4*SR); put('syn',3.9,supersaw(Dm[1],4,xcv([0,2,4],[180,500,5200],n),att=1.2,rel=.01),.3,hall=.3)
for i in range(16): put('drum',4+i*.25,tom(70,.3),.10+.02*i,pan=.3*(-1)**i,hall=.2)
for i in range(8): put('drum',7+i*.125,snare(.14),.08+.055*i,hall=.1)
put('fx',5.4,riser(2.52,300,11000,50),.34); put('fx',.35,chime([74,81],1.8),.10,hall=.8); put('fx',6.6,rev(crash(1.3)),.7)
# 8-12 the update
impact(8,1.15); 
for i,ch in enumerate((Bb,C)): pad(ch,8+2*i,2,5200,1500,.62,rel=.05,nv=7,det=.2); put('bass',8+2*i,sub(ch[0],1.9,1.8),.5); arp(ch,8+2*i,2,.2)
for t0 in (8.75,10,10.75,11.25): K(t0,.9)
for t0 in (9,11): put('drum',t0,snare(),.75,hall=.18); put('drum',t0,clap(),.55,room=.3)
for i in range(16): put('drum',8+i*.25,hat(o=i%4==2),.30,pan=.25)
put('drum',11.5,snare(),.4);put('drum',11.75,snare(),.6);put('fx',11.4,riser(.6,800,9000),.3);put('fx',10.0,whoosh(.8),.35)
# 12-21.5 connectors: every plug has its note
imp=(12,);K(12);put('fx',12,crash(),.35,hall=.2)
seq=[62,65,69,72,74,77,81,84,86]
for i,m in enumerate(seq):
    a=12.5+i*.375; p=(-1)**(i+1)*(.35+.05*i); put('syn',a,marimba(hz(m)),.55,pan=p,room=.5,hall=.3); put('syn',a,bell(hz(m+12),1.2,.6),.16,pan=p,hall=.6); put('fx',a-.1,whoosh(.22,900,5200,.6,p,p),.22); put('fx',a,click(),.4,pan=p); put('drum',a,tom(105+i*6,.35),.32,room=.2)
g4=[(Bb,12),(C,14),(Dm,16),(Bb,18),(C,20)]
for ch,a in g4:
    d=2 if a<20 else 1.5; q=a>=16
    pad(ch,a,d,700,2600 if not q else 1100,.34 if not q else .26); arp(ch,a,d,.17 if not q else .10,c=2600 if not q else 1500)
    for i in range(int(d/.5)):
        b=a+i*.5; (K(b,.95 if not q else .7) if b>12 else 0); put('bass',b+.25,growl(ch[0]+(12 if i%4==3 else 0),.22,.35,2),.36); put('drum',b+.25,hat(o=True),.3 if not q else .2,pan=.2)
        for j in (0,1,3): put('drum',b+j*.125,hat(),.2 if j else .14,pan=-.25)
        if i%2 and not q: put('drum',b,clap(),.5,room=.3)
        elif i%2: put('drum',b,clap(),.28,room=.3)
for a,p in ((17.55,.2),(19.1,-.2)): put('fx',a-.25,whoosh(.6,250,2600,.5,-p*3,p*3),.4)
put('fx',21.1,rev(crash(.45)),.5)
# 21.5-24 a line of light draws the M
n=int(2.42*SR);x=np.arange(n)/SR; f=hz(50)*2**np.interp(x,[0,.3,1,1.5,2.42],[0,0,.9,1.1,2.02]); y=np.stack([filt(saw(f*k,.1,n)+.5*saw(f*1.5*k,.4,n),xcv([0,2.42],[300,7000],n),2.2) for k in (.995,1.006)]); put('syn',21.5,fade(y*cv([0,.4,2.42],[0,.35,1],n),.05,.01),.24,hall=.5)
sp=hp(nz(2.1),5200,3)*(.5+.5*np.sin(2*np.pi*17*T(2.1))**2)*cv([0,.1,2.1],[0,.3,1],int(2.1*SR)); put('fx',21.72,fade(sp,.02,.02),.09,hall=.5)
put('fx',21.9,riser(2.05,250,12000,50),.36); put('syn',21.5,fade(sub(26,2.4,2),.6,.05),.28)
for i in range(16): put('drum',22.9+i*.0625,snare(.1),.04+.035*i)
# 24-28 the money drop
impact(24,1.25)
for ch,a in ((Dm,24),(Bb,26)):
    pad(ch,a,2,6000,1400,.6,nv=7,det=.22,rel=.05)
    for o,d,m in ((0,.7,0),(.75,.2,0),(1,.45,12),(1.5,.22,10),(1.75,.22,7)): put('bass',a+o,growl(ch[0]-0+m*(m!=0),d,.9,4 if o else 2),.5)
    for o in (0,.75,1.25): (K(a+o) if a+o>24 else 0)
    put('drum',a+1,snare(),.9,hall=.2); put('drum',a+1,clap(),.6,room=.3)
    for i in range(16): put('drum',a+i*.125,hat(o=i%8==6),.24 if i%2==0 else .15,pan=.3*(-1)**i)
    for i,m in enumerate((74,77,81,84,81,77,86,84) if a==24 else (74,77,82,86,82,77,89,86)): put('syn',a+i*.25,marimba(hz(m),.6),.34,pan=.5*np.sin(i*2.),room=.4,hall=.25)
for _ in range(105): a=24.05+R.random()**1.15*3.4; put('fx',a,coin(),R.uniform(.05,.17),pan=R.uniform(-.9,.9),hall=.25)
put('fx',26.0,whoosh(.5,400,5000,.9,-.8,0),.5); put('fx',26.48,click(1800,.08),.8); put('fx',26.48,tom(75,.6),.6); put('syn',26.5,chime([74,81,86],1.2),.32,hall=.5)
for i in range(4): put('drum',27.5+i*.125,snare(.16),.3+.12*i)
# 28-34.5 the budget: hold the breath, break the glass
put('fx',28,boom(2,80,33),.4,hall=.3)
for i in range(7): put('syn',28+i*.5,pl(38,.4,900),.40,room=.4); put('syn',28.25+i*.5,pl(45 if i%2 else 41,.3,700),.24,room=.4)
for i,(a,m) in enumerate(((28.95,50),(29.03,53),(29.07,57),(29.15,62),(29.25,65))): put('syn',a,marimba(hz(m),.9),.42,pan=(i-2)*.3,hall=.35); put('fx',a,whoosh(.6,150,1400,.7,(i-2)*.3,(i-2)*.3),.25)
put('fx',29.9,chime([93,98],1.2),.2,hall=.6); pad(Gm,28.5,2.9,220,1500,.24,att=.8,rel=.02)
n=int(.85*SR); put('fx',30.6,fade(bp(nz(.85),180,900)*np.abs(np.sin(2*np.pi*np.cumsum(xcv([0,.85],[9,42],n))/SR))**6*cv([0,.85],[.1,1],n),.05,.01),.75); put('fx',30.2,riser(1.24,200,7000,45),.34)
for i in range(18): a=30.75+.68*np.sqrt(R.random()); put('fx',a,shard(),.16,pan=R.uniform(-.5,.5))
SM=31.5; impact(SM,1.3,False); t=T(.5); put('fx',SM,np.stack([hp(nz(.5),2200)*np.exp(-t*11) for _ in 'LR']),.55,hall=.4)
for _ in range(150): put('fx',SM+R.random()**2*.35,shard(),R.uniform(.15,.5),pan=R.uniform(-.95,.95),hall=.3)
for _ in range(110): q=R.random(); put('fx',SM+.35+q*2.4,shard(np.exp(R.uniform(7.2,8.6)),R.uniform(.25,.9)),.26*(1-q)**1.2+.02,pan=R.uniform(-.95,.95),hall=.7)
n=int(3*SR); put('syn',SM,supersaw([38,45,50,57,62],3,xcv([0,.4,3],[3500,500,260],n),nv=5,rel=.6),.42,hall=.5); put('fx',32.55,rev(boom(.9,60,40)),.3)
put('syn',32.2,marimba(hz(69),1),.3,hall=.5);put('syn',32.35,marimba(hz(65),1),.3,hall=.5)
# 34.5-43.75 Japan: koto, taiko, a gate, then the sun
INS=[50,51,55,57,60,62,63,67,69,72,74,75]
put('fx',34.45,tom(58,1.6,2.4),.9,hall=.55)
mel=[(34.75,62),(35.0,63),(35.25,67),(35.75,69),(36.0,67),(36.25,63),(36.5,62),(37.5,57),(38.0,62),(38.5,63),(38.75,62),(39.25,57),(39.5,60),(39.75,62),(40.0,67),(40.25,69),(40.5,74),(41.0,75),(41.125,74),(41.25,72),(41.375,69),(41.5,67),(41.625,69),(41.75,72),(41.875,74)]
for i,(a,m) in enumerate(mel): put('syn',a,koto(m,2.4,.6,1 if i%3==0 else 0),.42 if a<37 or a>40.4 else .30,pan=.35*np.sin(i*1.3),hall=.45)
for a,m in ((34.5,38),(36.5,38),(38.5,34),(40.5,33)): put('syn',a,koto(m,3,.35),.5,hall=.4); n=int(2.1*SR); put('syn',a,supersaw([m+12,m+19,m+24],2.1,xcv([0,2.1],[260,620],n),att=.4,rel=.4),.2,hall=.5)
for a,g in ((36.5,.6),(36.95,.8),(37.0,.35),(38.5,.45),(39.5,.35),(40.5,.6),(41,.5),(41.25,.45),(41.5,.55),(41.625,.6),(41.75,.7),(41.875,.8)): put('fx',a,tom(66 if g>.55 else 88,1.1,2.2),g*.8,hall=.4)
n=int(5*SR);x=np.arange(n)/SR; fl=np.sin(2*np.pi*np.cumsum(hz(np.interp(x,[0,.2,1.4,1.5,2.6,2.7,5],[73.4,74,74,75,75,74,74])+.18*np.sin(2*np.pi*4.8*x)*np.minimum(1,x)))/SR); put('syn',36.2,fade((fl*.5+bp(nz(5),900,2600)*.10)*cv([0,.5,1.3,1.6,3,5],[0,1,.7,1,.5,0],n),.1,.5),.12,pan=-.3,hall=.7)
put('fx',36.75,whoosh(.45,300,3000,.6),.4); put('syn',36.98,chime([86,93],1.0),.2,hall=.4)
put('fx',40.95,click(1500,.07),.9); put('fx',40.95,chime([81,86],.6),.22); put('fx',41.0,whoosh(1.0,300,6500,.93,-.7,.1),.6); put('fx',41.05,coin(.8),.35,hall=.3)
impact(42,.85,True); put('fx',42,tom(48,2.4,2.5),1.,hall=.6); put('fx',42,chime([74,81,86,90],2),.30,hall=.6)
n=int(1.95*SR); put('syn',42,supersaw(D[1]+[50,78],1.95,xcv([0,.5,1.95],[900,5200,700],n),nv=7,det=.2,att=.03,rel=.5),.62,hall=.5)
for i,m in enumerate((74,78,81,86,90,93)): put('syn',42.05+i*.09,koto(m,2,.7),.25,pan=(i-2.5)*.25,hall=.5)
# 43.75-46 the laptop wakes
n=int(2.2*SR); put('syn',43.75,fade(growl(26,2.2,.5,1)*cv([0,2.2],[.3,1],n),.4,.01),.36,hall=.15); put('fx',43.8,whoosh(1.4,90,900,.7,-.2,.2),.5); put('fx',45.08,click(700,.09),.7); put('syn',45.2,chime([69,74],.8),.2,hall=.5)
put('fx',44.6,riser(1.32,250,12000,50),.36)
for i in range(4): put('drum',44+i*.5,tom(55,.7),.35,hall=.3)
# 46-50 control: hard, and a click on every beat
impact(46,1.25); ln=[(0,26),(.375,26),(.5,29),(.75,26),(1,38),(1.25,26),(1.5,24),(1.75,36)]
for b in range(2):
    for o,m in ln: put('bass',46+2*b+o,growl(m+12*(m<24)+(0 if b==0 else -4 if m<34 else -4),.235,1.25,8 if o in(1,1.75) else 4),.62)
    for o in (0,.5,1,1.5): (K(46+2*b+o,1.05) if b or o else 0)
    for o in (.5,1.5): put('drum',46+2*b+o,snare(),.85,hall=.15); put('drum',46+2*b+o,clap(),.6,room=.3)
    for i in range(16): put('drum',46+2*b+i*.125,hat(o=i%4==2),.3 if i%2==0 else .2,pan=.3*(-1)**i)
    stab(Dm if b==0 else Bb,46+2*b,.5,6500,.7); stab(Dm if b==0 else Bb,46.75+2*b,.25,4500,.45); stab(C if b else Dm,47.25+2*b,.25,4500,.45)
for i in range(6): 
    a=47+i*.5; p=(-.5,.5,-.3,.3,-.7,.7)[i]; put('fx',a,click(2300,.07),1.1,pan=p); put('syn',a,marimba(hz((74,77,81,84,86,89)[i]),.6),.6,pan=p,hall=.35); put('fx',a-.2,whoosh(.26,700,6000,.8,-p,p),.45)
put('fx',49.55,riser(.45,600,9000),.4)
# 50-54 the keys, then Esc, Esc
for i,ch in enumerate('look no hands'):
    a=50.05+i*.2; put('fx',a,keyclick(.6 if ch==' ' else 0),.95,pan=.5-.07*i,room=.25); put('syn',a,pl((50,53,57,62,57,53,50,57,60,62,65,69,74)[i],.3,2600),.42,pan=.4*np.sin(i),room=.35); put('bass',a,growl(26 if i%3 else 38,.12,.7,6),.42)
    if i%2==0: K(a,.75)
n=int(.5*SR); put('fx',52.5,riser(.48,400,8000),.35)
put('fx',53,keyclick(1),1.5); impact(53,.75,False); put('fx',53.5,keyclick(1),1.6); impact(53.5,1.1,True); stab(Dm,53.5,.3,3000,.5)
# 54-56 it's yours again
pad(Bb,54,2.1,300,900,.34,att=.3,rel=.2); put('syn',54.75,chime([69,74],1.2),.2,hall=.6); put('fx',55.3,riser(.72,400,9000),.35)
# 56-60.35 through the web
put('fx',56,whoosh(1.5,200,5200,.3,-.6,.6),.7); impact(56,.8)
for ch,a in ((Gm,56),(Bb,58)):
    pad(ch,a,2,600,1900,.30); arp(ch,a,2,.17,c=2300)
    for i in range(4):
        b=a+i*.5; (K(b,.8) if b>56 else 0); put('bass',b+.25,growl(ch[0]+12*(ch[0]<32),.22,.45,2),.42); put('drum',b+.25,hat(o=True),.26); put('drum',b+.125,hat(),.16,pan=-.3); put('drum',b+.375,hat(),.16,pan=.3)
        if i%2: put('drum',b,clap(),.4,room=.3)
for i in range(6): put('fx',56.1+i*.2,whoosh(.35,500,4200,.5,(-1)**i,-(-1)**i),.3)
put('fx',57.45,fade(np.sin(2*np.pi*np.cumsum(xcv([0,.9],[900,2600],int(.9*SR)))/SR)*(.5+.5*np.sign(np.sin(2*np.pi*24*T(.9)))),.02,.05),.07,hall=.4)
put('syn',58.36,chime([81,86,93],1.2),.34,hall=.4); put('fx',58.34,tom(80,.6),.6); put('fx',59.85,whoosh(.55,250,5200,.9),.55)
# 60.35-64 night watch
put('fx',60.35,boom(2.5,70,31),.5,hall=.4)
n=int(3.65*SR); put('syn',60.35,supersaw([50,57,60,65,67],3.65,xcv([0,3.65],[300,900],n),att=.3,rel=.05),.32,hall=.5)
for i,a in enumerate((60.5,61.5,62.5,63.25)): put('drum',a,kick(.35,110,45,1.2),.5); put('bass',a,sub(34 if a<62.5 else 36,.8),.3)
for i in range(12): put('syn',60.5+i*.25,pl([69,72,74,77,79,77][i%6],.4,1100),.13,pan=.5*np.sin(i*1.7),hall=.45)
for i,a in enumerate((61,61.5,62,62.5)): put('syn',a,chime(((81,86),(84,89),(86,91),(89,93))[i],1.3),.36,pan=.35,hall=.4); put('fx',a-.12,whoosh(.25,600,4200,.7,.9,.3),.25)
for i in range(8): put('drum',63+i*.125,snare(.14),.1+.075*i)
put('fx',62.7,riser(1.27,300,12000,50),.36)
# 64-72 eight things in eight seconds
for k,(ch,a) in enumerate(((Bb,64),(C,66),(Dm,68),(F,70))):
    (impact(a,.8) if k in (0,2) else 0); pad(ch,a,2,2600,1700,.42,nv=7,det=.2,rel=.04); arp(ch,a,2,.17,c=3200); r=ch[0]+12*(ch[0]<30)
    for i in range(4):
        b=a+i*.5; (K(b) if not(i==0 and k in(0,2)) else 0); put('drum',b+.25,hat(o=True),.34,pan=.2)
        for o,m in ((.125,0),(.25,12),(.375,0)): put('bass',b+o,growl(r+m,.115,.7,4),.46)
        for j in range(4): put('drum',b+j*.125,hat(),.17,pan=-.3)
        if i%2: put('drum',b,clap(),.65,room=.3); put('drum',b,snare(),.35)
    stab(ch,a,.45,6000,.55); stab(ch,a+.75,.2,4200,.36); stab(ch,a+1,.45,6000,.5); stab(ch,a+1.75,.2,4200,.36)
for i in range(1,8): put('fx',64+i-.22,whoosh(.4,500,6500,.55,-(-1)**i,(-1)**i),.42)
t=T(.8); put('fx',64.05,fade((np.sin(2*np.pi*2090*t)+np.sin(2*np.pi*2620*t))*np.abs(np.sin(2*np.pi*13*t))**.5*(np.sin(2*np.pi*1.25*t)>-.2),.004,.05),.10,hall=.2)
for o,m,d in ((0,65,.25),(.25,67,.25),(.5,69,.25),(.75,65,.25)): put('syn',65+o,choir(m,d+.06),.5,hall=.4); put('syn',65+o,choir(m+7 if m!=67 else m+5,d+.06),.25,hall=.4)
put('fx',66.12,fade(bp(nz(.4),1800,6000)*(.6+.4*np.sin(2*np.pi*11*T(.4))),.03,.05),.16,pan=.3); put('syn',66.5,chime([88,93],.8),.24,hall=.3)
put('fx',67.45,click(900,.09),1.1); put('fx',67.45,tom(62,.7),.6); put('syn',67.45,bell(hz(84),1.,.5),.22,hall=.4)
for i in range(5): put('fx',68.1+i*.12,fade(bp(nz(.08),1200,5200),.004,.04),.22,pan=.4)
put('fx',69.05,fade(np.tanh(3*np.sin(2*np.pi*165*T(.32)))*(np.sin(2*np.pi*27*T(.32))>-.3),.005,.02),.16); put('syn',69.5,chime([86,81,89],.7),.22)
for i in range(5): put('syn',70.09+i/5.4,marimba(hz((77,79,81,84,89)[i]),.5),.45,pan=(i-2)*.35,room=.4); put('fx',70.09+i/5.4,click(),.35)
put('syn',71.02,chime([74,81,86],.9),.28,hall=.3); put('fx',71.15,riser(.3,900,5000),.2)
# 72-76 the wall, and the pull inwards
impact(72,.9)
for ch,a,d in ((Bb,72,2),(C,74,.75)):
    n=int(d*SR); pad(ch,a,d,1400,5200,.5,nv=7,det=.22,rel=.02)
    for i in range(int(d/.25)):
        b=a+i*.25; (K(b,.8) if i%2==0 and b>72 else 0); put('syn',b,marimba(hz(ch[1][i%5]+12+12*(i%8>4)),.5),.42,pan=.4*np.sin(i*2),room=.4); put('bass',b,growl(ch[0],.2,.8,4),.46); put('drum',b+.125,hat(o=True),.26)
for i in range(11): put('drum',72.25+i*.25,snare(.2),.22+.03*i,hall=.12); put('fx',72.25+i*.25,click(1900,.05),.5)
for i in range(12): put('drum',74+i*.0625,snare(.1),.08+.03*i)
put('fx',73.2,riser(1.55,250,9000,50),.38)
n=int(.76*SR); put('fx',74.75,np.stack([filt(R.standard_normal(n),xcv([0,.76],[9000,120],n),1.5,1)*np.linspace(.2,1,n)**2 for _ in 'LR']),.8); put('fx',74.6,rev(boom(.9,150,34)),.9); put('fx',74.75,fade(np.sin(2*np.pi*np.cumsum(xcv([0,.74],[1400,45],int(.74*SR)))/SR),.02,.01),.3)
put('fx',75.48,tom(44,.5),.5); put('syn',75.5,fade(np.sin(2*np.pi*hz(62)*T(.5))*.4,.02,.03),.10)
# 76-78.5 the last hit
impact(76,1.45); put('fx',76,tom(46,2.4,2.6),.9,hall=.4)
n=int(2.4*SR); x=np.arange(n)/SR; put('syn',76,supersaw([50,57,62,66,69,74,76,81],2.4,xcv([0,.15,2.4],[9000,6000,1500],n),nv=7,det=.22),.74,hall=.4); put('bass',76,sub(26+12,2.3,2.2),.95); put('bass',76,growl(38,2.2,.5,.5),.5)
for m in (62,69,74,78): put('syn',76.02,choir(m,2.2),.32,hall=.5)
for i,m in enumerate((74,78,81,86,88,90,93,98)): put('syn',76.12+i*.125,marimba(hz(m),.8),.4,pan=(i-3.5)*.22,hall=.5)
for a in (76.75,77,77.5): K(a,.8)
put('drum',77,snare(),.8,hall=.25); put('drum',77,clap(),.6,room=.3); put('fx',77.75,rev(crash(.4)),.4)
# 82.5 the little sound that says who it was
put('fx',82.28,whoosh(.4,300,3000,.6),.22); put('fx',82.5,boom(2.2,70,36),.38,hall=.4)
for a,m,g in ((82.5,74,.5),(82.68,81,.5),(82.95,78,.55),(83.25,88,.4)): put('syn',a,marimba(hz(m),1.2),g,hall=.6); put('syn',a,bell(hz(m),2.4,.5,2),g*.35,hall=.7)
n=int(5.4*SR); put('syn',82.5,supersaw([38,50,57,62,66,69,76],5.4,xcv([0,.6,5.4],[250,1100,320],n),nv=5,att=.12,rel=2.4),.40,hall=.5); put('syn',82.5,koto(50,3.5,.4),.3,hall=.5)

# ---------------------------------------------------------------- voices
src=open('src/timeline.ts').read(); lines=[(a,float(b),c) for a,b,c in re.findall(r"\{id:'(\w+)',at:([\d.]+),who:'(\w+)'",src)]
for i,at,who in lines:
    v,_=sf.read(f'public/vo/{i}.wav'); v=hp(v,90 if who=='you' else 130); quiet=at>78 or at<6; put('vox',at,v,{'a_done':1.45,'a_my':1.2,'u_due':1.4,'a_yours':1.1}.get(i,1.),pan=0,room=.10,hall=.16 if quiet else .05)
vx=Pedalboard([Compressor(-20,3,4,90),PeakFilter(300,-2,1),PeakFilter(3200,2.5,.8),HighShelfFilter(9000,2.5)])(bus['vox'],SR)

# ---------------------------------------------------------------- mix
tt=np.arange(N)/SR
def env(x,a,r):
    e=np.abs(x).max(0); k=SR//200; m=e[:len(e)//k*k].reshape(-1,k).max(1); o=np.zeros(len(m)); s=0.
    for i,v in enumerate(m): s=v if v>s else s*np.exp(-1/(200*r))+v*(1-np.exp(-1/(200*r))); o[i]=s
    w=max(1,int(a*200)); o=np.array([o[i:i+w+1].max() for i in range(len(o))]); o=np.convolve(o,np.ones(w)/w,'same'); return np.interp(np.arange(N),np.arange(len(o))*k,o)
duck=1/(1+np.clip(env(vx,.09,.22)/.09,0,1)*3.5)
for a,b in ((31.42,31.9),(41.98,42.4),(34.44,34.7)): i,j=int(a*SR),int(b*SR); duck[i:j]=np.maximum(duck[i:j],np.linspace(1,duck[j],j-i)) # these hits must land, whoever is talking
pump=np.ones(N)
for a in kicks: i=int(a*SR); q=np.arange(min(N-i,int(.32*SR)))/SR; pump[i:i+len(q)]=np.minimum(pump[i:i+len(q)],1-.72*np.exp(-q*11)*np.clip(1-q/.32,0,1))
# holes: the quiet just before each hit
hole=np.ones(N)
def cut(a,b,lv=0.,ra=.03,rb=.002):
    i,j=int(a*SR),int(b*SR); hole[i:j]*=lv; k=int(ra*SR); hole[i-k:i]*=np.linspace(1,lv,k)
for a,b in ((7.9,8),(23.93,24),(31.43,31.5),(45.93,46),(63.94,64)): cut(a,b)
cut(53.32,53.5,.05,.08); cut(75.56,76,.10,.05); hole*=np.interp(tt,[0,77.95,78.45,82.2,82.21,87,87.9],[1,1,0,0,1,1,0])
hall_ir=np.stack([lp(R.standard_normal(int(3.2*SR))*np.exp(-T(3.2)*2.1),6500,1) for _ in 'LR']); hall_ir/=np.sqrt((hall_ir**2).sum(1,keepdims=True)); pre=np.zeros((2,int(.018*SR))); hall_ir=np.concatenate([pre,hall_ir],1)
hall=np.stack([fftconvolve(hp(bus['hall'][c],180),hall_ir[c])[:N] for c in (0,1)])*.95
room=Pedalboard([HighpassFilter(250),Reverb(.45,.4,1.,0.,1.)])(bus['room'],SR)
delay=Pedalboard([HighpassFilter(500),Delay(.375,.35,1.)])((bus['room']*.5).astype(np.float32),SR)
rms=lambda x:20*np.log10(np.sqrt(np.mean(x**2))+1e-9)
bass=np.stack([sosfiltfilt(butter(2,30,'high',fs=SR,output='sos'),b) for b in bus['bass']])
music=bus['drum']*.92+bass*pump*.62+bus['syn']*(.25+.75*pump)*.95+bus['fx']*.85+hall*(.4+.6*pump)*.8+room*.55+delay*.35
side=(music[0]-music[1])/2; side=side-lp(side,130,1); music=np.stack([music.mean(0)+side,music.mean(0)-side]) # the lows stay in the middle
music=music*hole*duck
print('stems dB',{k:round(rms(v),1) for k,v in bus.items()})
mus=Pedalboard([LowShelfFilter(90,-.5),PeakFilter(350,-1.5,.8),HighShelfFilter(9000,.3),Compressor(-14,2,12,140)])(music.astype(np.float32),SR)
vhall=np.stack([fftconvolve(vx[c]*np.where((tt<7)|(tt>78),.22,.05),hall_ir[c])[:N] for c in (0,1)])
mix=np.tanh((mus*.80)*1.05)/1.05+vx*2.0+vhall*np.interp(tt,[0,82.2,82.4],[1,1,.6])
mix=np.stack([hp(m,24,2) for m in mix]); mix*=np.interp(tt,[0,.05,87.4,87.95],[0,1,1,0])
import sys
G=float(sys.argv[1]) if len(sys.argv)>1 else 2.
x=mix*db(G); ceil=db(-1.3)
@nb.njit(cache=True)
def gr(p,c,look,rel):
    n=len(p); g=np.ones(n); s=1.
    need=np.minimum(1.,c/np.maximum(p,1e-9))
    for i in range(n-2,-1,-1): need[i]=min(need[i],need[i+1]+(1-need[i+1])*look) # ease in before the peak
    for i in range(n): s=min(need[i],s+(1-s)*rel); g[i]=s
    return g
from scipy.signal import resample_poly
pk=np.zeros(N)
for c in (0,1): pk=np.maximum(pk,np.abs(resample_poly(x[c],4,1)).reshape(-1,4).max(1))
g=gr(np.maximum(pk,np.roll(pk,-1)),ceil,.02,1/(SR*.09)); out=x*g; print('limiter: most %.1f dB, busy %.1f %%'%(20*np.log10(g.min()),100*(g<.89).mean()))
sf.write('public/film.wav',out.T,SR,subtype='PCM_24')
sf.write('out/music.wav',(mus*.8*db(G)).T,SR); sf.write('out/voice.wav',(vx*2.0*db(G)).T,SR)
