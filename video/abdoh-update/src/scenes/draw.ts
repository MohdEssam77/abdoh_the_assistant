import * as THREE from 'three';import {Build} from '../stage';import {cable,outline,Silk,dust,halo,mirror,C,extrude,gloss} from '../lib/kit';import {ramp,E,kf,lerp} from '../lib/math';import {abdoh} from '../lib/voice';
// 21.5-24 s. Quiet. The line draws a letter: Moneo's M, exactly as on its icon.
const build:Build=async({env})=>{const scene=new THREE.Scene(),cam=new THREE.PerspectiveCamera(34,16/9,.1,200);scene.environment=env('lime');
  const P=outline('moneo',5).map(v=>new THREE.Vector3(v.x,v.y,0));let st=0;P.forEach((p,i)=>{if(p.y<P[st].y-.001||(Math.abs(p.y-P[st].y)<.02&&p.x<P[st].x))st=i});const R=[...P.slice(st),...P.slice(0,st)];R.push(R[0].clone());
  const c=cable(R,.026,C.lime,0xe8ffb0,2.4,700);scene.add(c.mesh);const c2=cable(R.map(p=>p.clone().multiplyScalar(1.0).setZ(-.55)),.012,C.lime,C.lime,1,500);scene.add(c2.mesh);
  const M=new THREE.Mesh(extrude(new THREE.Shape(outline('moneo',5)),.5,.03),gloss(0x0a0d08,{roughness:.18}));M.position.z=-.28;scene.add(M);
  const fl=mirror({y:-1.62,k:.8,tint:0xeaffc0,blur:1,ripple:.25,base:0x030402});scene.add(fl);const s=new Silk(20,200,13);s.u.ca.value.set(C.lime);s.u.cb.value.set(C.mint);s.mesh.position.set(0,-1.15,1.1);scene.add(s.mesh);
  const d=dust(240,[18,8,12],C.lime,.7,3,6);scene.add(d.m);const h=halo(C.lime,.5,13);h.m.position.z=-2.4;scene.add(h.m);
  return {scene,cam,update(t,fx){const v=abdoh(t),r=ramp(t,21.75,23.72,E.io2),up=ramp(t,23.3,24,E.in3);c.u.rv.value=r;c.u.ph.value=t*1.6;c.u.k.value=2+up*9;c.u.pw.value=1.5;c2.u.rv.value=ramp(t,22.0,23.8,E.io2);c2.u.ph.value=t;c2.u.k.value=.8;
    s.set({t,amp:v*.6,rest:.02,thick:.004,k:(.7+v*2)*(1-ramp(t,22.4,23)),spread:.8});d.u.t.value=t;h.u.a.value=.06+r*.2+up*2.4;(fl.material as any).uniforms.t.value=t;scene.environmentIntensity=.05+r*.35+up;
    const a=kf(t,[[21.5,-.55],[24,.06,E.io2]]);const R0=kf(t,[[21.5,9.5],[23.3,8.6,E.io2],[24,6.6,E.in3]]);cam.position.set(Math.sin(a)*R0,lerp(-.3,-.1,r),Math.cos(a)*R0);cam.lookAt(0,-.05,0);
    fx.fade=1-ramp(t,21.5,21.8);fx.bloom=.8+up*.9;fx.radial=up*.25;fx.ca=.001+up*.008;fx.vig=.7;fx.flash=ramp(t,23.85,24,E.in3);fx.flashCol.set(C.lime)}}};
export default build;
