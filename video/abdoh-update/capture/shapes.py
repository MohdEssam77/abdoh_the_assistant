"""Exact outlines of the two hero logos: Moneo's own app icon (public/icon-512.png of github.com/indkhan/Moneo)
and Abdoh's (src/abdoh/logo.py)."""
import json, numpy as np
from PIL import Image, ImageDraw
from skimage.measure import find_contours, approximate_polygon
im=np.asarray(Image.open('public/moneo-512.png').convert('RGB')).astype(float)
bg,fg=np.array([15,16,17.]),np.array([203,242,107.])
m=((im-bg)@(fg-bg))/((fg-bg)@(fg-bg))
def outline(mask,n,cx,cy,tol):
    c=max(find_contours(mask,.5),key=len); c=approximate_polygon(c,tol)[:-1]
    return [[round((x-cx)/n,5),round((cy-y)/n,5)] for y,x in c]
out={'moneo':outline(m,512,255.5,255.5,.12)}
S=128; W=24*S; a=Image.new('L',(W,W)); d=ImageDraw.Draw(a); P=[(3.2,21.5),(12,2.5),(20.8,19+2.5)]
d.line([(x*S,y*S) for x,y in P],fill=255,width=int(3.7*S))
for x,y in P: r=1.85*S; d.ellipse((x*S-r,y*S-r,x*S+r,y*S+r),fill=255)
a=np.asarray(a.resize((1536,1536),Image.LANCZOS))/255
out['abdoh']=outline(a,1536,767.5,767.5,.15)
json.dump(out,open('src/shapes.json','w')); print({k:len(v) for k,v in out.items()})
