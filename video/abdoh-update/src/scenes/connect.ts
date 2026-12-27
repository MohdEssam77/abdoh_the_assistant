import * as THREE from 'three';import {Build} from '../stage';import {abdohTile,serviceTile,cable,mirror,dust,ringWave,halo,burst,rrect,C,glow,box,Silk} from '../lib/kit';import {ramp,E,hit,spring,kfs,lerp,shake} from '../lib/math';import {you} from '../lib/voice';
// 12-21.5 s. The string becomes cables. One app on every beat. Then one place is still empty.
const APPS=[['github',-3.6,1.5,.6,0xffffff],['whatsapp',3.5,1.75,.2,0x25d366],['notion',-5.6,-.05,-1.6,0xffffff],['google',5.7,.35,-1.5,0x4285f4],['todoist',-1.9,2.75,-1.5,0xe44332],['linear',-7.6,2.1,-3.4,0x7a86ff],['telegram',2.0,3.0,-1.7,0x26a5e4],['homeassistant',7.7,2.3,-3.6,0x18bcf2],['zapier',-4.0,3.9,-4.2,0xff4f00]] as const;
const SOCK:[number,number,number]=[0,4.35,-3.2];
const build:Build=async({env})=>{const scene=new THREE.Scene(),cam=new THREE.PerspectiveCamera(38,16/9,.1,200);scene.environment=env('green');scene.fog=new THREE.Fog(0x020806,12,34);
  const A=abdohTile(2);scene.add(A.g);const fl=mirror({y:-1.5,k:.7,tint:0xc8ffe8,blur:1.2,ripple:.3,base:0x020d09});scene.add(fl);const d=dust(420,[34,13,24],C.mint,.8,3,2);scene.add(d.m);
  const key=new THREE.DirectionalLight(0xffffff,1.6);key.position.set(-3,6,7);scene.add(key);const h=halo(C.teal,.7,20);h.m.position.z=-5;scene.add(h.m);
  const apps=APPS.map(([k,x,y,z,c],i)=>{const T=serviceTile(k as any,1.35);const p=new THREE.Vector3(x,y,z);scene.add(T.g);const side=Math.sign(x);
    const cb=cable([new THREE.Vector3(side*.6,-.2,-.05),new THREE.Vector3(side*1.6,-.75+.12*i,.5),new THREE.Vector3(x*.72,y-1.1,z+.55),new THREE.Vector3(x,y-.55,z-.05)],.028,C.mint,c as number,2.2);scene.add(cb.mesh);const b=burst(90,c as number,4,2.6,-3,20+i,4);b.m.position.copy(p);scene.add(b.m);const hl=halo(c===0xffffff?0x7fa99c:c as number,.7,4.2);hl.m.position.set(x,y,z-.35);scene.add(hl.m);return {T,p,cb,b,hl,at:12.5+i*.375,i}});
  const sock=new THREE.Group();sock.position.set(...SOCK);scene.add(sock);const seg:THREE.Mesh[]=[];const pts=rrect(1.6,1.6,.42).getSpacedPoints(24);for(let i=0;i<24;i++){const a=pts[i],b=pts[(i+1)%24];const m=new THREE.Mesh(box(a.distanceTo(b)*.55,.035,.035,.015,2),glow(C.lime,2.5));m.position.set((a.x+b.x)/2,(a.y+b.y)/2,0);m.rotation.z=Math.atan2(b.y-a.y,b.x-a.x);sock.add(m);seg.push(m)}
  const silk=new Silk(18,160,7);silk.mesh.position.set(0,-1.02,1.3);scene.add(silk.mesh);silk.u.ca.value.set(C.amber);silk.u.cb.value.set(0xff7a3a);
  const talk:[number,number,number][]=[[0,16.05,17.55],[4,17.6,19.15],[6,19.2,20.7]];
  return {scene,cam,update(t,fx){const dim=1-ramp(t,20.6,21.1,E.io3)*.97;const beat=hit((t%.5),0,7);
    A.wave(t,1+you(t)*2);A.waveMat.color.setScalar((1.6+you(t)*4)*dim);A.g.rotation.y=Math.sin(t*.8)*.12;A.g.position.y=Math.sin(t*1.3)*.04;
    for(const a of apps){const q=spring(t,a.at,2,.4),vis=t>a.at-.02;a.T.g.visible=vis;a.T.g.scale.setScalar(Math.max(.001,q));a.T.g.position.set(a.p.x,a.p.y+Math.sin(t*1.1+a.i)*.06,a.p.z);
      const me=talk.find(x=>x[0]===a.i),on=me?ramp(t,me[1]-.1,me[1]+.2)*(1-ramp(t,me[2]-.15,me[2]+.1)):0;
      a.T.g.rotation.set(-.6*(1-q),(1-q)*3.4-a.p.x*.045+on*Math.sin(t*3)*.16,0);a.T.g.scale.multiplyScalar(1+on*.16);a.T.mats.forEach(m=>m.emissiveIntensity=(.3+hit(t,a.at,3)*1.6+on*.7)*dim);
      a.cb.u.rv.value=ramp(t,a.at-.42,a.at,E.in2);a.cb.u.ph.value=t*.9+a.i*.17;a.cb.u.k.value=(1.5+on*3+hit(t,a.at,3)*3)*dim;a.b.u.t.value=t-a.at;a.hl.u.a.value=vis?(.35+hit(t,a.at,2.5)*2.4+on*1.1)*dim:0}
    const s=ramp(t,20.75,21.2);sock.visible=t>20.7;sock.scale.setScalar(lerp(.6,1,s));sock.rotation.z=0;seg.forEach((m,i)=>(m.material as THREE.MeshBasicMaterial).color.set(C.lime).multiplyScalar(s*(1.2+2.6*Math.max(0,Math.sin(t*9-i*.52)))));
    silk.set({t,amp:you(t)*.62,rest:.015,thick:.004,k:t>15.6&&t<20.7?1.6+you(t)*2:0});
    d.u.t.value=t;d.u.a.value=dim;h.u.a.value=(.3+beat*.2)*dim;(fl.material as any).uniforms.t.value=t;(fl.material as any).uniforms.k.value=.7*lerp(.35,1,dim);scene.environmentIntensity=lerp(.04,1,dim);key.intensity=1.6*dim;
    const c=kfs(t,[[12,[0,.1,3.4, 0,.1,0]],[12.9,[-1.8,.35,7.2, -.5,.6,0]],[14.4,[1.6,1.3,11, .2,1.2,-1]],[15.75,[-1.4,1.8,12.4, -.4,1.5,-1]],[16.55,[-3.0,1.55,5.1, -2.75,1.2,.3]],[17.35,[-2.5,1.8,5.0, -2.4,1.5,.1]],[18.2,[-.7,2.75,3.7, -1.35,2.45,-1.3]],[18.95,[-.2,2.85,3.7, -1.1,2.45,-1.3]],[19.8,[1.5,3.0,3.7, 1.55,2.7,-1.6]],[20.4,[1.7,3.3,4.6, 1.3,3.0,-1.9]],[21.5,[0,4.35,1.3, 0,4.35,-3.2]]]);
    const inn=1-ramp(t,12,12.5,E.out3);cam.position.set(c[0],c[1],c[2]);cam.lookAt(c[3],c[4],c[5]);cam.fov=38;
    fx.radial=inn*.3+hit(t,16.05,7)*.07;fx.bloom=.55+beat*.12*dim;fx.tilt=.35;fx.ca=.0012+inn*.006;fx.flash=0}}};
export default build;
