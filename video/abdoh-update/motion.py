"""Finds frames that jump: python motion.py [part numbers]. Prints times where one frame differs far more than its neighbours, and frozen or black runs."""
import sys,subprocess,numpy as np,glob,os
CUT=[0,4,8,12,16.75,21.5,24,28,31,34.5,39,43.75,46.5,50,52,54,56,60.35,64,68,72,76,79,83.5,88]
for i in (map(int,sys.argv[1:]) if len(sys.argv)>1 else range(24)):
    f=f'out/parts/{i:02d}.mp4'
    if not os.path.exists(f): continue
    b=subprocess.run(['ffmpeg','-v','error','-i',f,'-vf','scale=240:135','-f','rawvideo','-pix_fmt','gray','-'],capture_output=True).stdout; a=np.frombuffer(b,np.uint8).reshape(-1,135,240).astype(float)
    want=round((CUT[i+1]-CUT[i])*60); d=np.abs(np.diff(a,axis=0)).mean((1,2)); med=np.array([np.median(d[max(0,k-6):k+7]) for k in range(len(d))]); s=[(round(CUT[i]+(k+1)/60,2),round(d[k],1)) for k in range(len(d)) if d[k]>4 and d[k]>3.5*med[k]+1]
    print(f'{i:02d} {CUT[i]}-{CUT[i+1]} frames {len(a)}/{want} mean light {a.mean():.0f} still {(d<.02).sum()} jumps {s}')
