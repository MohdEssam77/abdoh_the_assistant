// node render.mjs            the whole picture, scene by scene, into out/parts (a finished part is kept, so it can go on later)
// node render.mjs 24 28      only the parts that touch 24-28 s, again
// then (needs ffmpeg): node render.mjs mux  joins the parts, adds public/film.wav, writes ../abdoh-update.mp4
import {bundle} from '@remotion/bundler';import {openBrowser,selectComposition,renderMedia} from '@remotion/renderer';import {execFileSync} from 'child_process';import fs from 'fs';import path from 'path';import os from 'os';
const CUT=[0,4,8,12,16.75,21.5,24,28,31,34.5,39,43.75,46.5,50,52,54,56,60.35,64,68,72,76,79,83.5,88],FPS=60,P='out/parts';fs.mkdirSync(P,{recursive:true});const file=i=>`${P}/${String(i).padStart(2,'0')}.mp4`;
const [a,b]=process.argv.slice(2);const ff=args=>execFileSync('ffmpeg',['-hide_banner','-loglevel','error','-y',...args],{stdio:'inherit'});
if(a==='mux'){fs.writeFileSync('out/list.txt',CUT.slice(1).map((_,i)=>`file 'parts/${path.basename(file(i))}'`).join('\n'));const inp=['-f','concat','-i','out/list.txt'],v=['-vf','hqdn3d=1.4:1.1:3.5:3','-c:v','libx264','-preset','medium','-b:v',b||'8300k','-maxrate','26M','-bufsize','40M','-aq-mode','3','-pix_fmt','yuv420p','-profile:v','high','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-passlogfile','out/2p'];
  ff([...inp,...v,'-pass','1','-an','-f','null','/dev/null']);ff([...inp,'-i','public/film.wav',...v,'-pass','2','-map','0:v','-map','1:a','-c:a','aac','-b:a','256k','-ar','48000','-movflags','+faststart','../abdoh-update.mp4']);
  console.log((fs.statSync('../abdoh-update.mp4').size/1e6).toFixed(1)+' MB');process.exit()}
const X='/opt/pw-browsers/chromium_headless_shell',exe=fs.existsSync(X)?fs.realpathSync(X):null,chromiumOptions={gl:exe?'swangle':'angle'};
const serveUrl=await bundle({entryPoint:path.resolve('src/index.tsx'),publicDir:path.resolve('public'),outDir:fs.mkdtempSync(path.join(os.tmpdir(),'rd-'))});const inputProps={q:1,text:true};
for(let i=0;i<CUT.length-1;i++){const s=CUT[i],e=CUT[i+1];if(a!==undefined?!(e>+a&&s<+b):fs.existsSync(file(i)))continue;const t0=Date.now();
  for(let n=0;;n++)try{const br=await openBrowser('chrome',{browserExecutable:exe,chromiumOptions});const composition=await selectComposition({serveUrl,id:'Picture',inputProps,puppeteerInstance:br});
    await renderMedia({serveUrl,composition,inputProps,puppeteerInstance:br,chromiumOptions,codec:'h264',crf:13,x264Preset:'veryfast',pixelFormat:'yuv420p',colorSpace:'bt709',muted:true,imageFormat:'jpeg',jpegQuality:96,frameRange:[Math.round(s*FPS),Math.round(e*FPS)-1],outputLocation:file(i)+'.tmp.mp4',concurrency:4,timeoutInMilliseconds:240000,onBrowserLog:l=>{if(l.type==='error')console.log(l.text.slice(0,300))}});
    await br.close({silent:true});fs.renameSync(file(i)+'.tmp.mp4',file(i));console.log(`part ${i} ${s}-${e} s: ${((Date.now()-t0)/1000).toFixed(0)} s`);break}catch(err){console.log('part',i,'again',String(err.message).slice(0,300));if(n>2)throw err}}
console.log('done');process.exit();
