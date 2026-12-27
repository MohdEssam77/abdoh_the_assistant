// node preview.mjs <out.jpg> <q> t1 t2 ...   a contact sheet of single moments
import {bundle} from '@remotion/bundler';import {openBrowser,selectComposition,renderStill} from '@remotion/renderer';import {execFileSync} from 'child_process';import fs from 'fs';import path from 'path';import os from 'os';
const [out,q,...ts]=process.argv.slice(2);fs.rmSync(out,{force:true});const X='/opt/pw-browsers/chromium_headless_shell';const exe=fs.existsSync(X)?fs.realpathSync(X):null;
const chromiumOptions={gl:exe?'swangle':'angle'};const dir=fs.mkdtempSync(path.join(os.tmpdir(),'pv-'));
const serveUrl=await bundle({entryPoint:path.resolve('src/index.tsx'),publicDir:path.resolve('public'),outDir:path.join(dir,'b')});
const inputProps={q:+q,text:process.env.TEXT!=='0'};const br=await openBrowser('chrome',{browserExecutable:exe,chromiumOptions});const composition=await selectComposition({serveUrl,id:'Picture',inputProps,puppeteerInstance:br});
const jobs=ts.map((t,i)=>[+t,path.join(dir,String(i).padStart(3,'0')+'.jpeg')]);const names=jobs.map(j=>j[1]);let n=0;
await Promise.all([1,2,3,4].map(async()=>{while(jobs.length){const [t,o]=jobs.shift();try{await renderStill({serveUrl,composition,frame:Math.min(composition.durationInFrames-1,Math.round(t*60)),output:o,imageFormat:'jpeg',jpegQuality:92,scale:+q,inputProps,puppeteerInstance:br,chromiumOptions,timeoutInMilliseconds:240000,onBrowserLog:l=>{if(l.type==='error'||/THREE|rror/.test(l.text))if(!/deprecated/.test(l.text))console.log(t,l.text.slice(0,600))}})}catch(e){console.log('FAIL',t,String(e.message).slice(0,500))}}}));
await br.close({silent:true});
execFileSync('python3',['-c',`
import sys,math
from PIL import Image,ImageDraw
n=sys.argv[2].split(',');T=sys.argv[3].split(',');c=int(sys.argv[4]);ims=[]
import os
for f,t in zip(n,T):
  if os.path.exists(f):ims.append((Image.open(f).convert('RGB'),t))
w,h=ims[0][0].size;r=math.ceil(len(ims)/c);s=Image.new('RGB',(w*c,h*r))
for i,(im,t) in enumerate(ims):
  ImageDraw.Draw(im).text((8,6),t,fill=(255,255,0));s.paste(im,(i%c*w,i//c*h))
s.save(sys.argv[1],quality=90)`,out,names.join(','),ts.join(','),process.env.COLS||'3']);fs.rmSync(dir,{recursive:true,force:true});console.log('sheet',out);
