import * as THREE from 'three';
import {RoundedBoxGeometry} from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import {SVGLoader} from 'three/examples/jsm/loaders/SVGLoader.js';
import {Font} from 'three/examples/jsm/loaders/FontLoader.js';
import {TextGeometry} from 'three/examples/jsm/geometries/TextGeometry.js';
import {Reflector} from 'three/examples/jsm/objects/Reflector.js';
import {toCreasedNormals} from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import {staticFile} from 'remotion';
import SHAPES from '../shapes.json';
import LOGOS from '../logos.json';
import {rng} from './math';

export const C={green:0x0d9668,teal:0x13b2a3,mint:0x3fe0a5,cyan:0x35c9dc,ink:0x2de2e6,violet:0xa78bfa,lime:0xcbf26b,moneo:0x0f1011,amber:0xffc163,night:0x050b09};
export const col=(h:number,k=1)=>new THREE.Color(h).multiplyScalar(k);

/* ---------- files ---------- */
const files=new Map<string,Promise<any>>();
export const tex=(name:string):Promise<THREE.Texture>=>{const url=staticFile(name.includes('.')?name:`ui/${name}.png`);if(!files.has(url))files.set(url,(async()=>{const im=new Image();im.src=url;await im.decode();const bmp=await createImageBitmap(im,{imageOrientation:'flipY'});const t=new THREE.Texture(bmp);t.flipY=false;t.colorSpace=THREE.SRGBColorSpace;t.anisotropy=8;t.generateMipmaps=true;t.minFilter=THREE.LinearMipmapLinearFilter;t.needsUpdate=true;t.userData.w=bmp.width;t.userData.h=bmp.height;return t})());return files.get(url)!};
export const forget=()=>{files.forEach((p,k)=>{if(k.includes('/ui/'))p.then(t=>{t.dispose();t.image?.close?.()})});[...files.keys()].filter(k=>k.includes('/ui/')).forEach(k=>files.delete(k))};
export const font=(w:'bold'|'medium'|'light'):Promise<Font>=>{const u=staticFile(`fonts/readex-${w}.json`);if(!files.has(u))files.set(u,fetch(u).then(r=>r.json()).then(b=>new Font(b)));return files.get(u)!};

/* ---------- light: a studio made of glowing panels, for reflections ---------- */
export function studio(r:THREE.WebGLRenderer,a:THREE.ColorRepresentation,b:THREE.ColorRepresentation,k=1,base=.02){const s=new THREE.Scene();s.background=new THREE.Color(base,base,base);
  const p=(c:THREE.ColorRepresentation,i:number,w:number,h:number,x:number,y:number,z:number)=>{const m=new THREE.Mesh(new THREE.PlaneGeometry(w,h),new THREE.MeshBasicMaterial({color:new THREE.Color(c).multiplyScalar(i*k),side:THREE.DoubleSide}));m.position.set(x,y,z);m.lookAt(0,0,0);s.add(m)};
  p(0xffffff,9,9,1.2,0,8,1);p(0xffffff,4,1,8,7,2,5);p(a,7,1.6,9,-8,1,2);p(b,6,1.6,9,8,0,-4);p(a,2,12,2,0,-6,-5);p(0xffffff,5,.35,9,-4,2,8);p(b,4,7,.6,2,5,8);p(0xffffff,2.5,5,.5,-3,-4,8);
  const g=new THREE.PMREMGenerator(r);const t=g.fromScene(s,.015).texture;g.dispose();return t}

/* ---------- materials ---------- */
export const gloss=(c:THREE.ColorRepresentation,o:Partial<THREE.MeshPhysicalMaterialParameters>={})=>new THREE.MeshPhysicalMaterial({color:c,roughness:.24,metalness:0,clearcoat:1,clearcoatRoughness:.08,envMapIntensity:1,...o});
export const metal=(c:THREE.ColorRepresentation,o:Partial<THREE.MeshStandardMaterialParameters>={})=>new THREE.MeshStandardMaterial({color:c,roughness:.22,metalness:1,envMapIntensity:1.2,...o});
export const glow=(c:THREE.ColorRepresentation,k=3,o:Partial<THREE.MeshBasicMaterialParameters>={})=>new THREE.MeshBasicMaterial({color:new THREE.Color(c).multiplyScalar(k),toneMapped:false,...o});
/** paint a vertical/diagonal gradient on an object's own x+y */
export function gradient(m:THREE.MeshPhysicalMaterial,a:number,b:number,size=1){const ca=new THREE.Color(a),cb=new THREE.Color(b);m.onBeforeCompile=s=>{s.uniforms.ga={value:ca};s.uniforms.gb={value:cb};s.vertexShader=s.vertexShader.replace('#include <common>','#include <common>\nvarying vec3 vO;').replace('#include <begin_vertex>','#include <begin_vertex>\nvO=position;');s.fragmentShader=s.fragmentShader.replace('#include <common>','#include <common>\nvarying vec3 vO;uniform vec3 ga,gb;').replace('#include <color_fragment>',`#include <color_fragment>\ndiffuseColor.rgb*=mix(ga,gb,clamp((vO.x-vO.y)/${(size*1.6).toFixed(3)}+.5,0.,1.));`)};m.customProgramCacheKey=()=>'grad'+size;return m}

/* ---------- shapes ---------- */
const smooth=(g:THREE.BufferGeometry,a=.55)=>{const n=toCreasedNormals(g,a);g.dispose();return n};
export function extrude(sh:THREE.Shape|THREE.Shape[],depth:number,bevel:number,seg=3,curve=10){const g=new THREE.ExtrudeGeometry(sh,{depth,bevelEnabled:bevel>0,bevelSize:bevel,bevelThickness:bevel,bevelOffset:-bevel,bevelSegments:seg,curveSegments:curve});g.translate(0,0,-depth/2);return smooth(g)}
export const outline=(k:'moneo'|'abdoh',s=1)=>(SHAPES as any)[k].map(([x,y]:number[])=>new THREE.Vector2(x*s,y*s)) as THREE.Vector2[];
export const rrect=(w:number,h:number,r:number)=>{const s=new THREE.Shape(),x=-w/2,y=-h/2;s.moveTo(x+r,y);s.lineTo(x+w-r,y);s.absarc(x+w-r,y+r,r,-Math.PI/2,0,false);s.lineTo(x+w,y+h-r);s.absarc(x+w-r,y+h-r,r,0,Math.PI/2,false);s.lineTo(x+r,y+h);s.absarc(x+r,y+h-r,r,Math.PI/2,Math.PI,false);s.lineTo(x,y+r);s.absarc(x+r,y+r,r,Math.PI,Math.PI*1.5,false);return s};
export const box=(w:number,h:number,d:number,r=.05,s=3)=>new RoundedBoxGeometry(w,h,d,s,r);
/** Abdoh's tile: the gradient tile, the A, and its wave (a live line). wave(t,amp) moves it. */
export function abdohTile(size=2){const g=new THREE.Group();
  const tile=new THREE.Mesh(extrude(rrect(size,size,size*.25),size*.16,size*.035,5,14),gradient(gloss(0xffffff,{roughness:.3}),0x0d9668,0x13b2a3,size));g.add(tile);
  const a=new THREE.Mesh(extrude(new THREE.Shape(outline('abdoh',size*.72)),size*.08,size*.016,3),gloss(0xffffff,{roughness:.32,emissive:0xffffff,emissiveIntensity:.16}));a.position.z=size*.16;g.add(a);
  const N=48,R=8,wm=glow(0xffffff,1.5);const geo=new THREE.BufferGeometry();const pos=new Float32Array((N+1)*(R+1)*3),nor=new Float32Array(pos.length),ix:number[]=[];for(let i=0;i<N;i++)for(let j=0;j<R;j++){const p=i*(R+1)+j;ix.push(p,p+1,p+R+1,p+1,p+R+2,p+R+1)}geo.setAttribute('position',new THREE.BufferAttribute(pos,3));geo.setAttribute('normal',new THREE.BufferAttribute(nor,3));geo.setIndex(ix);
  const w=new THREE.Mesh(geo,wm);w.frustumCulled=false;w.position.z=size*.16;g.add(w);
  const S=size*.72/24;const wave=(t:number,amp=1)=>{const rad=1.15*S;for(let i=0;i<=N;i++){const u=i/N,x=(6.6+10.8*u-12)*S,y=(12-(15.6-1.9*Math.sin(u*Math.PI*2)*amp*Math.cos(t*5)))*S;const e=Math.min(1,Math.min(u,1-u)*12+.0);const q=rad*Math.sqrt(Math.max(0,1-(1-e)**2));for(let j=0;j<=R;j++){const a=j/R*Math.PI*2,k=(i*(R+1)+j)*3;pos[k]=x;pos[k+1]=y+Math.cos(a)*q;pos[k+2]=Math.sin(a)*q}}geo.attributes.position.needsUpdate=true};
  wave(0,1);return {g,tile,a,w,wave,waveMat:wm}}
/** Moneo's own app icon: the lime M on its near-black tile. */
export function moneoTile(size=2){const g=new THREE.Group();const tile=new THREE.Mesh(extrude(rrect(size,size,size*.25),size*.16,size*.035,5,14),gloss(0x0f1011,{roughness:.3}));g.add(tile);
  const m=new THREE.Mesh(extrude(new THREE.Shape(outline('moneo',size)),size*.07,size*.014,3),gloss(C.lime,{roughness:.35,emissive:C.lime,emissiveIntensity:.35}));m.position.z=size*.15;g.add(m);return {g,tile,m}}
/** A service's logo, standing out of a dark glass tile. */
export function serviceTile(key:keyof typeof LOGOS,size=1.3){const g=new THREE.Group();const tile=new THREE.Mesh(extrude(rrect(size,size,size*.26),size*.14,size*.03,4,10),gloss(0x0e1714,{roughness:.28}));g.add(tile);
  const parsed=new SVGLoader().parse(LOGOS[key]);const S=size*.58/24,L=new THREE.Group();const mats:THREE.MeshPhysicalMaterial[]=[];
  const root=/<svg[^>]*fill="(#[0-9a-fA-F]+)"/.exec(LOGOS[key]);
  for(const p of parsed.paths){const f=(p.userData as any).style.fill;let c=f&&f.startsWith('#')?f:root?root[1]:'#ffffff';if(!f||f==='currentColor'||f==='#000000'||f==='#000')c=root?root[1]:'#ffffff';if(key==='github'||key==='notion'||key==='openai')c='#ffffff';if(f&&f.startsWith('url'))continue;const m=gloss(c,{roughness:.35,emissive:new THREE.Color(c),emissiveIntensity:.3});mats.push(m);
    const ge=new THREE.ExtrudeGeometry((p as any).toShapes(),{depth:1.6,bevelEnabled:true,bevelSize:.12,bevelOffset:-.12,bevelThickness:.12,bevelSegments:2,curveSegments:8});ge.translate(-12,-12,0);ge.scale(S,-S,S);const ix=ge.index;/* mirrored in y: turn the faces round */const po=ge.attributes.position as THREE.BufferAttribute;for(let i=0;i<po.count;i+=3){for(const at of [po,ge.attributes.uv as THREE.BufferAttribute]){for(let k=0;k<at.itemSize;k++){const a=at.getComponent(i+1,k);at.setComponent(i+1,k,at.getComponent(i+2,k));at.setComponent(i+2,k,a)}}}ge.computeVertexNormals();L.add(new THREE.Mesh(smooth(ge),m))}
  L.position.z=size*.09;g.add(L);return {g,tile,L,mats}}
/** 3D words */
export function words(f:Font,s:string,size:number,depth:number,mat:THREE.Material|THREE.Material[],o:{bevel?:number;track?:number;align?:'c'|'l'}={}){const g=new THREE.Group();const letters:THREE.Mesh[]=[];let x=0;const res=(f.data as any).resolution,sc=size/res;
  for(const ch of s){const gl=(f.data as any).glyphs[ch]||(f.data as any).glyphs['?'];if(ch!==' '){const b=o.bevel??size*.018;const ge=new TextGeometry(ch,{font:f,size,depth,curveSegments:8,bevelEnabled:b>0,bevelSize:b,bevelThickness:b,bevelOffset:-b*.4,bevelSegments:3} as any);const m=new THREE.Mesh(smooth(ge,.6),mat);const p=new THREE.Group();p.position.x=x;p.add(m);g.add(p);(m as any).home=x;letters.push(m)}x+=gl.ha*sc+(o.track||0)*size}
  if(o.align!=='l')g.children.forEach(c=>c.position.x-=x/2);return {g,letters,width:x}}
/** a screen of the real app, as a thin glowing slab */
export function panel(t:THREE.Texture,w:number,o:{r?:number;depth?:number;edge?:number;k?:number;alpha?:boolean}={}){const h=w*(t.userData.h/t.userData.w),r=o.r??w*.022,g=new THREE.Group();
  const s=new THREE.ShapeGeometry(rrect(w,h,r),12);const p=s.attributes.position,u=s.attributes.uv;for(let i=0;i<p.count;i++)u.setXY(i,p.getX(i)/w+.5,p.getY(i)/h+.5);
  const face=new THREE.MeshBasicMaterial({map:t,transparent:true,color:new THREE.Color(1,1,1).multiplyScalar(o.k??1)});const f=new THREE.Mesh(s,face);const d=o.depth??.05;f.position.z=d/2+.004;g.add(f);
  let edge:THREE.Mesh|undefined;if(!o.alpha){edge=new THREE.Mesh(extrude(rrect(w+.03,h+.03,r+.015),d*.6,d*.2,2,10),metal(o.edge??0x20302a,{roughness:.35,transparent:true}));g.add(edge)}
  const setAlpha=(a:number)=>{face.opacity=a;f.visible=a>.003;if(edge){(edge.material as any).opacity=a;edge.visible=a>.003}};return {g,f,face,edge,w,h,setAlpha}}

/* ---------- the string: Abdoh's voice as many fine threads of light ---------- */
export class Silk{mesh:THREE.Mesh;u:any;constructor(public n=26,public seg=220,len=16){
  const v=(seg+1)*2*n,a=new Float32Array(v*3),ix=new Uint32Array(seg*6*n);let q=0,k=0;for(let s=0;s<n;s++)for(let i=0;i<=seg;i++){for(const e of [-1,1]){a[q*3]=i/seg;a[q*3+1]=e;a[q*3+2]=n>1?s/(n-1):.5;q++}if(i<seg){const b=q-2;ix[k++]=b;ix[k++]=b+1;ix[k++]=b+2;ix[k++]=b+1;ix[k++]=b+3;ix[k++]=b+2}}
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.BufferAttribute(a,3));g.setIndex(new THREE.BufferAttribute(ix,1));
  this.u={len:{value:len},amp:{value:0},t:{value:0},spread:{value:1},thick:{value:.012},tunnel:{value:0},rad:{value:2.2},ca:{value:col(C.mint)},cb:{value:col(C.cyan)},k:{value:2.2},reveal:{value:1},rest:{value:.05},pinch:{value:1},asp:{value:16/9}};
  const m=new THREE.ShaderMaterial({uniforms:this.u,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending,side:THREE.DoubleSide,vertexShader:`
   uniform float len,amp,t,spread,thick,tunnel,rad,reveal,rest,pinch,asp;varying float vS,vN,vE;
   vec3 at(float s,float n){float x=(s-.5)*len;float w=pow(sin(3.14159*s),mix(.4,2.2,pinch));float o=(n-.5)*spread;
     float a=amp*w*(1.-.55*abs(n-.5)*2.);
     float y=a*(sin(x*1.7-t*7.+o*3.1)*.62+sin(x*3.9+t*9.+o*5.3)*.3+sin(x*8.3-t*13.+o*9.)*.16)*(.35+.65*cos(o*2.4))+rest*w*sin(x*.7+t*.9+o*2.6)*(.2+abs(n-.5)*2.);
     float z=a*.9*sin(x*1.3+t*4.+o*6.)+rest*2.*w*cos(x*.5-t*.6+o*4.);
     float th=n*6.28318*1.0+x*.18+t*.25;float R=rad*(1.+.12*sin(x*.9-t*3.+n*40.)+amp*.25*sin(n*31.+x*2.-t*8.));
     return mix(vec3(x,y,z),vec3(x,cos(th)*R,sin(th)*R),tunnel);}
   void main(){float s=position.x,n=position.z;vS=s;vN=n;vE=position.y;vec4 p=modelViewMatrix*vec4(at(s,n),1.),q=modelViewMatrix*vec4(at(s+.002,n),1.);
     vec4 a=projectionMatrix*p,b=projectionMatrix*q;vec2 d=(b.xy/max(b.w,.01)-a.xy/max(a.w,.01))*vec2(asp,1.);d=length(d)>1e-6?normalize(d):vec2(1.,0.);vec2 m=vec2(-d.y,d.x)/vec2(asp,1.);
     a.xy+=m*position.y*thick*max(1.,a.w*.12)*(a.w<.05?0.:1.)*1.;gl_Position=a;}`,fragmentShader:`
   uniform vec3 ca,cb;uniform float k,reveal,tunnel;varying float vS,vN,vE;void main(){if(vS>reveal)discard;float e=1.-abs(vE);float f=smoothstep(0.,.08,vS)*smoothstep(1.,.92,vS);f=mix(f,1.,tunnel);
     float core=mix(.35,1.,pow(1.-abs(vN-.5)*2.,2.));vec3 c=mix(ca,cb,clamp(vS+(vN-.5)*.6,0.,1.));float tip=reveal<1.?smoothstep(.06,0.,reveal-vS)*3.:0.;gl_FragColor=vec4(c*k*(core+tip)*pow(e,1.3)*f,1.);}`});
  this.mesh=new THREE.Mesh(g,m);this.mesh.frustumCulled=false}
  set(o:Record<string,number>){for(const i in o)this.u[i].value=o[i];return this}}

/* ---------- a cable of light that grows, with pulses running along it ---------- */
export function cable(pts:THREE.Vector3[],r:number,a:number,b:number,k=2.5,seg=90){const c=new THREE.CatmullRomCurve3(pts,false,'centripetal');const g=new THREE.TubeGeometry(c,seg,r,7,false);
  const u={rv:{value:0},ph:{value:0},ca:{value:col(a)},cb:{value:col(b)},k:{value:k},base:{value:.5},pw:{value:3}};
  const m=new THREE.ShaderMaterial({uniforms:u,transparent:true,blending:THREE.AdditiveBlending,depthWrite:false,vertexShader:'varying float s;varying vec3 n,e;void main(){s=uv.x;vec4 p=modelViewMatrix*vec4(position,1.);n=normalize(normalMatrix*normal);e=normalize(-p.xyz);gl_Position=projectionMatrix*p;}',
   fragmentShader:'uniform float rv,ph,k,base,pw;uniform vec3 ca,cb;varying float s;varying vec3 n,e;void main(){if(s>rv)discard;float f=pow(max(dot(n,e),0.),1.5);float p=pow(max(0.,1.-abs(fract(s-ph)-.5)*7.),2.);float tip=smoothstep(.07,0.,rv-s)*step(rv,.999);gl_FragColor=vec4(mix(ca,cb,s)*k*(base+p*pw+tip*4.)*f,1.);}'});
  const mesh=new THREE.Mesh(g,m);mesh.frustumCulled=false;return {mesh,u,c}}

/* ---------- floor: a wet black mirror ---------- */
export function mirror(o:{y?:number;size?:number;tint?:number;k?:number;res?:number;blur?:number;base?:number;ripple?:number}={}){const R=new Reflector(new THREE.PlaneGeometry(o.size??80,o.size??80),{textureWidth:o.res??960,textureHeight:Math.round((o.res??960)*9/16),multisample:0,clipBias:.001,shader:{name:'wet',uniforms:{color:{value:null},tDiffuse:{value:null},textureMatrix:{value:null},tint:{value:col(o.tint??0xffffff)},k:{value:o.k??.5},blur:{value:o.blur??1},base:{value:col(o.base??0x020504)},rip:{value:o.ripple??0},t:{value:0},fogd:{value:26}},
   vertexShader:'uniform mat4 textureMatrix;varying vec4 q;varying vec3 w;varying float d;void main(){q=textureMatrix*vec4(position,1.);vec4 p=modelMatrix*vec4(position,1.);w=p.xyz;vec4 e=viewMatrix*p;d=-e.z;gl_Position=projectionMatrix*e;}',
   fragmentShader:`uniform vec3 color,tint,base;uniform sampler2D tDiffuse;uniform float k,blur,rip,t,fogd;varying vec4 q;varying vec3 w;varying float d;
    float h(vec2 p){vec3 a=fract(vec3(p.xyx)*.1031);a+=dot(a,a.yzx+33.33);return fract((a.x+a.y)*a.z);}
    float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
    void main(){vec2 u=q.xy/q.w;float g=n(w.xz*1.3)*.6+n(w.xz*5.)*.4;vec2 o=(vec2(n(w.xz*3.+t*.6),n(w.xz*3.+9.-t*.5))-.5)*rip;o+=vec2(0.,(n(vec2(w.x*2.,w.z*7.-t*1.4))-.5)*rip*1.6);u+=o*.05;
     float b=blur*(.35+g)*.0075;vec3 c=vec3(0.);float W=0.;for(int i=-2;i<=2;i++)for(int j=-1;j<=1;j++){float z=exp(-float(i*i+j*j)*.35);c+=min(texture2D(tDiffuse,u+vec2(float(j)*.55,float(i))*b).rgb,vec3(6.))*z;W+=z;}c/=W;
     float f=exp(-d*d/(fogd*fogd));gl_FragColor=vec4((c*tint*k*(.65+.35*g)+base*(.5+g*.6))*f,1.);}`}} as any);
  R.rotation.x=-Math.PI/2;R.position.y=o.y??0;(R as any).getRenderTarget().texture.type=THREE.HalfFloatType;return R as unknown as THREE.Mesh&{material:THREE.ShaderMaterial}}

/* ---------- dust and sparks ---------- */
export function dust(n:number,size:[number,number,number],c:number,k=1.2,px=3,seed=1){const r=rng(seed),p=new Float32Array(n*3),s=new Float32Array(n);for(let i=0;i<n;i++){p[i*3]=(r()-.5)*size[0];p[i*3+1]=(r()-.5)*size[1];p[i*3+2]=(r()-.5)*size[2];s[i]=r()}
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.BufferAttribute(p,3));g.setAttribute('s',new THREE.BufferAttribute(s,1));const u={t:{value:0},c:{value:col(c,k)},px:{value:px},a:{value:1},hs:{value:(globalThis as any).__H||1080}};
  const m=new THREE.Points(g,new THREE.ShaderMaterial({uniforms:u,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending,vertexShader:'attribute float s;uniform float t,px,hs;varying float v;void main(){vec3 p=position+vec3(sin(t*.3+s*40.),sin(t*.23+s*70.),cos(t*.27+s*90.))*.35;vec4 q=modelViewMatrix*vec4(p,1.);v=(.3+.7*s)*(.6+.4*sin(t*2.+s*60.))*smoothstep(.2,1.5,-q.z);gl_PointSize=clamp(px*(.4+s)*hs/1080.*6./max(-q.z,.3),1.,42.);gl_Position=projectionMatrix*q;}',fragmentShader:'uniform vec3 c;uniform float a;varying float v;void main(){float d=length(gl_PointCoord-.5)*2.;gl_FragColor=vec4(c*v*a*pow(max(0.,1.-d),2.),1.);}'}));m.frustumCulled=false;return {m,u}}
/** sparks flying from a point: a closed formula, so any frame can be drawn alone */
export function burst(n:number,c:number,k=4,speed=6,g=-5,seed=3,px=5){const r=rng(seed),d=new Float32Array(n*3),s=new Float32Array(n);for(let i=0;i<n;i++){const a=r()*6.283,z=r()*2-1,q=Math.sqrt(1-z*z),v=.25+.75*r()**1.6;d[i*3]=Math.cos(a)*q*v;d[i*3+1]=z*v;d[i*3+2]=Math.sin(a)*q*v;s[i]=r()}
  const ge=new THREE.BufferGeometry();ge.setAttribute('position',new THREE.BufferAttribute(d,3));ge.setAttribute('s',new THREE.BufferAttribute(s,1));const u={t:{value:-1},c:{value:col(c,k)},sp:{value:speed},g:{value:g},px:{value:px},life:{value:1.6},hs:{value:(globalThis as any).__H||1080}};
  const m=new THREE.Points(ge,new THREE.ShaderMaterial({uniforms:u,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending,vertexShader:'attribute float s;uniform float t,sp,g,px,life,hs;varying float v;void main(){float q=max(t,0.);float D=(1.-exp(-q*2.6))/2.6;vec3 p=position*sp*D*2.2+vec3(0.,g*q*q*.5*(.3+s),0.);v=t<0.?0.:max(0.,1.-q/(life*(.45+.75*s)));vec4 e=modelViewMatrix*vec4(p,1.);gl_PointSize=clamp(px*(.5+s)*hs/1080.*6./max(-e.z,.3),1.,48.);gl_Position=v<=0.?vec4(9.,9.,9.,1.):projectionMatrix*e;}',fragmentShader:'uniform vec3 c;varying float v;void main(){float d=length(gl_PointCoord-.5)*2.;gl_FragColor=vec4(c*v*pow(max(0.,1.-d),1.6),1.);}'}));m.frustumCulled=false;return {m,u}}
/** a flat ring of light that runs outwards */
export function ringWave(c:number,k=3){const u={r:{value:0},w:{value:.5},a:{value:0},c:{value:col(c,k)}};const m=new THREE.Mesh(new THREE.PlaneGeometry(60,60),new THREE.ShaderMaterial({uniforms:u,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending,side:THREE.DoubleSide,vertexShader:'varying vec2 p;void main(){p=position.xy;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',fragmentShader:'uniform float r,w,a;uniform vec3 c;varying vec2 p;void main(){float d=length(p)-r;float f=d>0.?exp(-d*d/(w*w*.03)):exp(d/w);gl_FragColor=vec4(c*f*a,1.);}'}));return {m,u}}
/** soft light sprite */
export function halo(c:number,k=1,size=6){const u={c:{value:col(c,k)},a:{value:1}};const m=new THREE.Mesh(new THREE.PlaneGeometry(size,size),new THREE.ShaderMaterial({uniforms:u,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending,vertexShader:'varying vec2 v;void main(){v=uv-.5;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',fragmentShader:'uniform vec3 c;uniform float a;varying vec2 v;void main(){float d=max(0.,1.-length(v)*2.);gl_FragColor=vec4(c*a*d*d*d,1.);}'}));return {m,u}}
