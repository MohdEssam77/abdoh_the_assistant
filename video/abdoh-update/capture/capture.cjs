// Real app pages (demo data) -> textures for the film. Usage: node capture/capture.cjs [only]
const {chromium}=require('playwright');const http=require('http'),fs=require('fs'),path=require('path');
const R=path.resolve(__dirname,'../../../src');const out=path.resolve(__dirname,'../public/ui');
const dirs={abdoh:R+'/abdoh/ui/web',phone:R+'/abdoh/phone/web',codoh:R+'/codoh/ui/web',codohphone:R+'/codoh/phone/web'};const shared=R+'/abdoh_core/web';
const T={'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.png':'image/png','.woff2':'font/woff2','.json':'application/json'};
const moneo='data:image/png;base64,'+fs.readFileSync(path.resolve(__dirname,'../public/moneo-512.png')).toString('base64');
function patch(app,f,b){ if(app==='abdoh'&&f==='bridge.js'){let s=b.toString();
  s=s.replace('demoConnector("github", "GitHub", "#24292f", 31, 0, {','demoConnector("moneo","Moneo","#0f1011",87,56,{sign_in:"oauth",host:"localhost:3000"}),\n      demoConnector("github", "GitHub", "#24292f", 31, 0, {');
  s=s.replace(/"You: What time is it\?",[\s\S]*?easy to call out\.",/,'...JSON.parse(params.get("chatlines")||"[]"),');
  s=s.replace('status: "sign in", status_text: "Sign in again", error: "Sign in again.",','');return s}
 return b}
const srv=http.createServer((q,r)=>{const u=new URL(q.url,'http://x');const [,app,...rest]=u.pathname.split('/');let f=rest.join('/').replace(/^shared\//,'')||'index.html';
 for(const d of [dirs[app],shared]){const p=path.join(d||'/nope',f);if(fs.existsSync(p)&&fs.statSync(p).isFile()){r.writeHead(200,{'content-type':T[path.extname(p)]||'application/octet-stream'});return r.end(patch(app,f,fs.readFileSync(p)))}}
 r.writeHead(404);r.end()});
const chat=l=>'&chatlines='+encodeURIComponent(JSON.stringify(l));
const D=[1240,775],P=[390,844];
const M=chat(["You: Am I over budget?","Abdoh: Only on eating out. 163 euros of 150.","You: Put 50 aside for Japan","Abdoh: Moneo: add 50 euros to Japan. Should I go ahead?","You: Do it","Abdoh: Done."]);
const J=[
 ['home','abdoh','page=home'+M,D],['connectors','abdoh','page=connectors',D,async p=>{await p.evaluate(()=>{const h=[...document.querySelectorAll('h2')].find(e=>e.textContent.trim()==='Connected');h.scrollIntoView({block:'start'})})}],['browser','abdoh','page=browser',D],
 ['control','abdoh','page=home'+chat(["You: Control my laptop","Abdoh: You're in control mode. Just tell me what to do."]),D,async p=>{await p.evaluate(()=>{});await p.getByText('Control',{exact:true}).first().click();await p.waitForTimeout(500)}],
 ['wake','abdoh','page=home'+M,D,async p=>{await p.evaluate(()=>{const w=document.getElementById('wake-call');w.hidden=false;document.getElementById('wake-call-text').textContent='7:00 AM. Time to get up!'})}],
 ['modes','abdoh','page=modes',D],['lamps','abdoh','page=lamps',D],['roles','abdoh','page=roles&role=Math%20teacher',D],['memory','abdoh','page=memory',D],['commands','abdoh','page=commands',D],['catalog','abdoh','page=catalog',D],['permissions','abdoh','page=permissions',D],['settings','abdoh','page=settings',D],
 ['chart','abdoh','page=home&chart',D],['mail','abdoh','page=home&mail',D],['picture','abdoh','page=roles&picture',D],['away','abdoh','page=connectors&away',D],
 ['palette','abdoh','page=home'+M,D,async p=>{await p.keyboard.press('Control+k');await p.waitForTimeout(300);await p.keyboard.type('mode');await p.waitForTimeout(500)}],
 ['homelight','abdoh','page=home&theme=light'+M,D],
 ['ph-chat','phone','demo',P],['ph-controls','phone','demo&show=controls',P],['ph-screen','phone','demo&show=screen',P],['ph-ring','phone','demo&ring',P],
 ['codoh','codoh','chat=demo-1',[1280,803]],['codohsteps','codoh','chat=demo-4&steps=done',[1280,803]],
 ...['ocean','twilight','raspberry','ember','honey'].map(l=>['look-'+l,'abdoh','page=home'+M,D,async p=>{await p.evaluate(l=>{window.__l=l;try{window.Looks.wear({colours:l})}catch(e){console.log('look',e.message,Object.keys(window.Looks||{}))}},l);await p.waitForTimeout(400)}]),
];
srv.listen(0,async()=>{const port=srv.address().port;const b=await chromium.launch();const only=process.argv[2];
 const jobs=J.filter(j=>!only||new RegExp(only).test(j[0]));
 const work=async()=>{let j;while(j=jobs.shift()){const [n,app,q,[w,h],act]=j;const c=await b.newContext({viewport:{width:w,height:h},deviceScaleFactor:2,colorScheme:'dark',reducedMotion:'reduce',locale:'en-US'});const p=await c.newPage();p.on('console',m=>/look/.test(m.text())&&console.log(m.text()));p.on('pageerror',e=>console.log(n,e.message));
  await p.goto(`http://127.0.0.1:${port}/${app}/index.html?demo&${q}${q.includes('theme')?'':'&theme=dark'}`);await p.waitForTimeout(2200);
  await p.evaluate(m=>document.querySelectorAll('.cn-card,.cn-row,[class*=cn-]').forEach(e=>{const t=e.querySelector?.(':scope .cn-tile');if(t&&!t.classList.contains('logo')&&t.textContent==='M'){t.innerHTML=`<img src="${m}" style="width:100%;height:100%;border-radius:inherit;display:block">`;t.style.background='none';t.style.padding=0;t.style.overflow='hidden'}}),moneo);
  if(!/^(ph-|codoh)/.test(n))await p.addStyleTag({content:'#banner,#jobs{display:none!important}'});
  if(act)try{await act(p)}catch(e){console.log(n,'act',e.message.slice(0,200))}
  await p.waitForTimeout(300);await p.screenshot({path:`${out}/${n}.png`});await c.close()}};
 await Promise.all([1,2,3,4].map(work));await b.close();srv.close()});
