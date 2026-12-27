import React,{useState} from 'react';
import {AbsoluteFill,continueRender,delayRender,staticFile,useCurrentFrame,useVideoConfig,cancelRender} from 'remotion';
import {LINES,dur,Line} from '../timeline';import {clamp,ramp,spring,hit,E} from '../lib/math';import {TYPED,T0,DT} from '../scenes/keys';
/** The words over the picture: what is said, word by word, and the big titles. */
let fonts:Promise<any>|null=null;const load=()=>fonts??=Promise.all([['Readex Pro','fonts/readex-pro-latin.woff2','160 700'],['Hanken Grotesk','fonts/hanken.woff2','100 900']].map(async([n,u,weight])=>{const f=new FontFace(n,`url(${staticFile(u)})`,{weight});await f.load();document.fonts.add(f)}));
const RP='"Readex Pro",sans-serif',SH='0 2px 26px rgba(0,0,0,.75),0 0 3px rgba(0,0,0,.45)';

/* ---------- what is said ---------- */
const POS:Partial<Record<Line['id'],{y:number;size?:number;x?:number}>>={u_hey:{y:760},u_new:{y:760},a_idea:{y:760},a_budget:{y:84},u_control:{y:172},a_my:{y:172},a_speechless:{y:800,size:64},a_listen:{y:800}};
const say=(l:Line,t:number)=>{const d=dur(l.id),next=LINES.filter(o=>o.at>l.at)[0];const end=Math.min(l.at+d+(l.id==='a_my'?.12:l.id==='a_listen'?.1:l.id==='a_due'?.04:.55),next?next.at-.02:1e9);if(t<l.at-.1||t>end)return null;const p=POS[l.id]||{y:930};const w=l.text.split(' '),tot=w.join('').length+w.length*1.5;let acc=0;const out=ramp(t,end-.2,end,E.in2);
  return <div key={l.id} style={{position:'absolute',left:0,right:0,top:p.y,textAlign:'center',transform:`translateY(${-out*14}px)`,opacity:1-out,fontFamily:RP,fontWeight:500,fontSize:p.size||52,lineHeight:1.2,letterSpacing:'-.012em',color:l.who==='you'?'#FFD28A':'#D9FFF0',textShadow:SH}}>{w.map((x,i)=>{const at=l.at-.06+(l.w?l.w[i]:acc/tot*d*.92);acc+=x.length+1.5;const q=ramp(t,at,at+.24,E.out3);return <span key={i} style={{display:'inline-block',marginRight:'.26em',opacity:q,transform:`translateY(${(1-q)*22}px)`,filter:q<1?`blur(${(1-q)*8}px)`:undefined}}>{x}</span>})}</div>};

/* ---------- titles: letters that rise out of a line ---------- */
type T={a:number;b:number;s:string;x?:number;y:number;size?:number;al?:'left'|'center'|'right';w?:number;c?:string;f?:string;st?:number;ls?:string;fast?:boolean;grad?:string};
const MINT='linear-gradient(100deg,#ffffff 20%,#b8ffe4 60%,#7ff0ee)';const LIME='linear-gradient(100deg,#ffffff 10%,#e9ffb9 55%,#cbf26b)';const INK='linear-gradient(100deg,#ffffff 15%,#a9f6ff 60%,#b9a6ff)';
const m=(i:number,s:string):T=>({a:64+i+.02,b:65+i,s,x:110,y:872,size:92,al:'left',fast:true});const c=(i:number,s:string):T=>({a:47+i*.5,b:47.5+i*.5,s,y:884,size:84,fast:true,grad:INK});
const w=(i:number,s:string):T=>({a:72.25+i*.25,b:72.5+i*.25,s,y:458,size:150,fast:true});
export const TITLES:T[]=[
  {a:8.35,b:11.6,s:'The update.',y:838,size:120,grad:MINT},
  {a:12.7,b:15.75,s:'One voice. Every app.',y:890,size:96,grad:MINT},
  {a:24.3,b:25.95,s:'Moneo',y:884,size:138,w:800,f:'"Hanken Grotesk",sans-serif',grad:LIME,st:.045,ls:'-.045em'},{a:26.05,b:27.85,s:'Your money can talk now.',y:884,size:96,grad:LIME,st:.016},
  {a:46.12,b:46.98,s:'Control mode.',y:866,size:124,grad:INK,fast:true},
  c(0,'Your commands.'),c(1,'Your modes.'),c(2,'Your mail.'),c(3,'Your charts.'),c(4,'Your lamps.'),c(5,'Your settings.'),
  {a:60.75,b:63.85,s:'Its own browser.',x:110,y:96,size:92,al:'left',grad:MINT},{a:61.2,b:63.85,s:'It keeps watch. You only hear what’s new.',x:114,y:212,size:42,al:'left',w:400,c:'#a9d9c8',st:.014},
  m(0,'Won’t stop until you’re up.'),m(1,'It sings.'),m(2,'It draws on your screen.'),m(3,'“Movie mode.”'),m(4,'“Be my maths teacher.”'),m(5,'In your pocket.'),m(6,'Any look you like.'),m(7,'It even runs Codoh.'),
  w(0,'Memory'),w(1,'Ctrl + K'),w(2,'WhatsApp'),w(3,'Telegram'),w(4,'Gmail'),w(5,'Calendar'),w(6,'Lamps'),w(7,'Routines'),w(8,'Undo'),{...w(9,'Everything.'),b:75.1,grad:MINT},
  {a:76.3,b:78.05,s:'Say it. It’s done.',y:850,size:120,grad:MINT},
  {a:82.75,b:99,s:'Abdoh',y:560,size:170,grad:MINT},{a:83.25,b:99,s:'Say the word.',y:762,size:50,w:350,c:'#c9efe1'},
  {a:84.3,b:99,s:'mohdessam77.github.io/abdoh_the_assistant',y:884,size:36,w:500,c:'#3FE0A5',st:.008},{a:84.7,b:99,s:'Free and open source  ·  Windows 10 & 11',y:944,size:28,w:350,c:'#86ab9e',st:.006}];
const title=(o:T,t:number,k:number)=>{if(t<o.a||t>=o.b)return null;const size=o.size||90,al=o.al||'center',st=o.st??(o.fast?.007:.028),D=o.fast?.2:.7;const od=o.fast?.07:.35;const out=o.b>90?0:ramp(t,o.b-od,o.b,E.in3);let i=0;
  return <div key={k} style={{position:'absolute',left:al==='left'?o.x:0,right:al==='right'?o.x:0,top:o.y,textAlign:al,fontFamily:o.f||RP,fontWeight:o.w||700,fontSize:size,lineHeight:1.18,letterSpacing:o.ls||(size>60?'-.035em':'-.005em'),color:o.c||'#fff',opacity:1-out,transform:`translateY(${-out*size*.25}px) scale(${1+(o.fast?.05*hit(t,o.a,7):0)+Math.max(0,t-o.a)*.006})`,transformOrigin:al==='left'?'0 50%':'50% 50%',whiteSpace:'nowrap'}}>{o.s.split(' ').map((wd,j)=><React.Fragment key={j}>{j>0&&' '}<span style={{display:'inline-block',overflow:'hidden',padding:'.08em .05em .16em',margin:'-.08em -.05em -.16em'}}>{[...wd].map((ch,n)=>{const q=ramp(t,o.a+i*st,o.a+i*st+D,E.out5);i++;return <span key={n} style={{display:'inline-block',transform:`translateY(${(1-q)*112}%) rotate(${(1-q)*(o.fast?0:9)}deg)`,...(o.grad?{backgroundImage:o.grad,backgroundClip:'text',WebkitBackgroundClip:'text',color:'transparent',filter:'drop-shadow(0 3px 18px rgba(0,0,0,.55))'}:{textShadow:SH}),padding:'.1em .04em .18em',margin:'-.1em -.04em -.18em'}}>{ch}</span>})}</span></React.Fragment>)}</div>};

const typed=(t:number)=>{if(t<T0-.1||t>52.95)return null;const n=clamp(Math.floor((t-T0)/DT)+1,0,TYPED.length),out=ramp(t,52.7,52.95,E.in2);return <div style={{position:'absolute',left:0,right:0,top:128,textAlign:'center',fontFamily:RP,fontWeight:700,fontSize:132,letterSpacing:'-.03em',color:'#fff',textShadow:'0 0 40px rgba(45,226,230,.55),0 3px 24px rgba(0,0,0,.6)',opacity:1-out,whiteSpace:'pre'}}><span style={{position:'relative'}}>{TYPED.slice(0,n)}<span style={{position:'absolute',left:'100%',top:'.16em',marginLeft:14,width:9,height:'.95em',borderRadius:5,background:'#2de2e6',boxShadow:'0 0 24px #2de2e6',opacity:(t-T0-n*DT)<.3||Math.sin(t*12)>0?1:0}}/></span></div>};

export const Overlay:React.FC=()=>{const f=useCurrentFrame(),{fps}=useVideoConfig(),t=f/fps;const [h]=useState(()=>delayRender('fonts'));React.useEffect(()=>{load().then(()=>continueRender(h),cancelRender)},[h]);
  return <AbsoluteFill style={{opacity:1-ramp(t,87.2,87.95,E.io2)}}>{t>=64&&t<72&&<div style={{position:'absolute',inset:0,background:'linear-gradient(12deg,rgba(0,0,0,.72) 4%,rgba(0,0,0,.35) 20%,transparent 36%)'}}/>}{t>72&&t<75.2&&<div style={{position:'absolute',inset:0,opacity:ramp(t,72.1,72.3)*(1-ramp(t,74.7,75.1)),background:'radial-gradient(50% 34% at 50% 50%,rgba(0,0,0,.72),transparent)'}}/>}{LINES.map(l=>say(l,t))}{TITLES.map((o,i)=>title(o,t,i))}{typed(t)}</AbsoluteFill>};
