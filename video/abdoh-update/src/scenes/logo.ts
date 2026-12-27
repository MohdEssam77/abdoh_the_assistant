import * as THREE from 'three';import {Build} from '../stage';import {abdohTile,mirror,burst,ringWave,dust,words,font,gloss,halo,C} from '../lib/kit';import {ramp,E,hit,spring,shake,lerp,kfs} from '../lib/math';
// 8-12 s. The drop: the logo lands, the floor answers.
const build:Build=async({env})=>{const f=await font('bold');const scene=new THREE.Scene(),cam=new THREE.PerspectiveCamera(34,16/9,.1,200);scene.environment=env('green');
  const A=abdohTile(2.3);const lock=new THREE.Group();scene.add(lock);lock.add(A.g);
  const w=words(f,'Abdoh',1.72,.34,gloss(0xffffff,{roughness:.2,envMapIntensity:1.25}),{align:'l',track:-.01});w.g.position.set(1.72,-.6,-.1);lock.add(w.g);const total=1.72+w.width;
  const fl=mirror({y:-1.24,k:.75,tint:0xbfffe6,blur:1.1,ripple:.35,base:0x03110c});scene.add(fl);const b=burst(900,C.mint,5,9,-4,3,5);scene.add(b.m);const b2=burst(300,0xffffff,4,5,-3,8,4);scene.add(b2.m);
  const rw=ringWave(C.mint,2.2);rw.m.rotation.x=-Math.PI/2;rw.m.position.y=-1.22;scene.add(rw.m);const d=dust(260,[26,9,18],C.mint,.8,3,9);scene.add(d.m);const h=halo(C.teal,.8,17);h.m.position.set(0,.4,-4);scene.add(h.m);
  const key=new THREE.DirectionalLight(0xffffff,2.2);key.position.set(-3,5,6);scene.add(key);const rim=new THREE.PointLight(C.cyan,60,30);rim.position.set(5,2,-3);scene.add(rim);
  return {scene,cam,update(t,fx){const x=t-8;const s=spring(t,8,1.7,.42),open=ramp(t,8.95,9.7,E.out5),out=ramp(t,11.45,12,E.in3);
    const c=-total/2*open+ (0);lock.position.x=c;A.g.scale.setScalar(lerp(2.6,1,Math.min(1.12,s)));A.g.rotation.set(lerp(.5,0,s),lerp(-1.3,0,s)+Math.sin(x*.9)*.07,0);A.wave(t,1+hit(t,8,1.6)*2.2+Math.sin(x*3)*.25);A.waveMat.color.setScalar(1.6+hit(t,8,2)*8+out*4);
    w.letters.forEach((m,i)=>{const q=spring(t,9+i*.075,2.3,.42);m.position.set(-.5*(1-q),0,-2.4*(1-q));m.rotation.y=-1.5*(1-q);m.scale.setScalar(Math.max(.001,q));m.visible=t>9+i*.075});
    b.u.t.value=x;b2.u.t.value=x-.02;rw.u.r.value=x*11;rw.u.a.value=hit(t,8,2.2)*1.6;rw.u.w.value=.6+x;d.u.t.value=t;h.u.a.value=.28+hit(t,8,2)*2;(fl.material as any).uniforms.t.value=t;(fl.material as any).uniforms.rip.value=.3+hit(t,8,1.4)*4;
    const sh=shake(t,hit(t,8,5)*.22);const [a,y,r]=kfs(t,[[8,[-.42,.1,8.6]],[9,[-.16,.5,8.4]],[10.5,[.1,.75,9.4]],[12,[.3,.5,8.7]]]);
    cam.position.set(Math.sin(a)*r+sh[0],y+sh[1],Math.cos(a)*r-out*3.6);cam.lookAt(sh[0]*.6,-.05+sh[1]*.6,0);cam.fov=34+hit(t,8,4)*14;
    fx.flash=hit(t,8,9)*.95;fx.flashCol.setRGB(.75,1,.9);fx.ripple=x*1.9;fx.rippleAmt=hit(t,8,2.6)*.05;fx.ca=.0012+hit(t,8,4)*.012;fx.radial=hit(t,8,6)*.2+out*.3;fx.bloom=.55+hit(t,8,3)*.8;fx.tilt=.45}}};
export default build;
