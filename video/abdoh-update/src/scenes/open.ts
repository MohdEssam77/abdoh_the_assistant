import * as THREE from 'three';import {Build} from '../stage';import {Silk,dust,halo,col,C} from '../lib/kit';import {ramp,E,kf,lerp} from '../lib/math';import {you,abdoh} from '../lib/voice';
// 0-8 s. Black. A single line. It hears you, it answers, and then it takes you inside.
const build:Build=async()=>{const scene=new THREE.Scene(),cam=new THREE.PerspectiveCamera(36,16/9,.05,200);
  const s=new Silk(44,260,15);scene.add(s.mesh);const d=dust(260,[22,9,14],C.mint,.55,3,4);scene.add(d.m);const h=halo(C.teal,.35,18);h.m.position.z=-3;scene.add(h.m);
  const amber=col(C.amber),orange=col(0xff7a3a),mint=col(C.mint),cy=col(C.cyan);
  return {scene,cam,update(t,fx){const Y=you(t),A=abdoh(t),v=Math.max(Y,A);const dive=ramp(t,5.55,7.0,E.io3),go=ramp(t,5.9,8.05,E.in3);
    const warm=t>4?0:kf(t,[[1.15,0],[1.3,1],[3.6,1],[4.05,0]]);s.u.ca.value.copy(mint).lerp(amber,warm);s.u.cb.value.copy(cy).lerp(orange,warm);
    s.set({t,reveal:ramp(t,.25,1.15,E.io3),amp:v*1.15*(1-dive)+dive*.25,rest:lerp(.02,.075,ramp(t,1.2,4))+dive*.1,spread:lerp(.25,1.1,ramp(t,1.1,3)),thick:lerp(.005,.0062,dive)*(1+v*.35),tunnel:dive,len:lerp(15,95,ramp(t,5.3,6.5,E.io2)),rad:lerp(1.1,2.1,dive),k:(1.7+v*1.6)*lerp(1,2.6,dive),pinch:1-dive});
    d.u.t.value=t;d.u.a.value=ramp(t,.6,3)*(1-dive*.4);h.u.a.value=(.12+v*.6)*(1-dive);
    const z=kf(t,[[0,8.6],[5.5,6.6,E.lin]]);const ax=-7+go*46;cam.position.set(lerp(0,ax,dive),lerp(.12,0,dive),lerp(z,0,dive));
    const lx=lerp(0,ax+10,dive);cam.up.set(0,Math.cos(go*1.4),Math.sin(go*1.4));cam.lookAt(lx,0,0);cam.fov=lerp(36,82,ramp(t,5.7,7.9,E.in2));
    fx.radial=go*.34;fx.ca=.001+v*.0016+go*.012;fx.bloom=.75+v*.35+go*.6;fx.fade=1-ramp(t,0,.5);fx.vig=.8;fx.flash=ramp(t,7.78,8,E.in3);fx.flashCol.setRGB(.75,1,.9)}}};
export default build;
