import * as THREE from 'three';
import {Post,newFx,Fx} from './lib/post';
import {studio,forget} from './lib/kit';
import {sceneAt,SceneId} from './timeline';
export type Ctx={r:THREE.WebGLRenderer;env:(k:'green'|'lime'|'cyan'|'warm'|'white')=>THREE.Texture;w:number;h:number};
export type Built={scene:THREE.Scene;cam:THREE.PerspectiveCamera;update:(t:number,fx:Fx,cam:THREE.PerspectiveCamera)=>void};
export type Build=(c:Ctx)=>Promise<Built>;
import open_ from './scenes/open';
import logo_ from './scenes/logo';
import connect_ from './scenes/connect';
import draw_ from './scenes/draw';
import moneo_ from './scenes/moneo';
import bars_ from './scenes/bars';
import japan_ from './scenes/japan';
import laptop_ from './scenes/laptop';
import keys_ from './scenes/keys';
import back_ from './scenes/back';
import browser_ from './scenes/browser';
import montage_ from './scenes/montage';
import wall_ from './scenes/wall';
import finale_ from './scenes/finale';
const load:Record<SceneId,Build>={open:open_,logo:logo_,connect:connect_,draw:draw_,moneo:moneo_,bars:bars_,japan:japan_,laptop:laptop_,keys:keys_,back:back_,browser:browser_,montage:montage_,wall:wall_,finale:finale_};
export class Stage{r:THREE.WebGLRenderer;post:Post;cur?:{id:SceneId;b:Built};envs=new Map<string,THREE.Texture>();
  constructor(cv:HTMLCanvasElement,public w:number,public h:number){(globalThis as any).__H=h;this.r=new THREE.WebGLRenderer({canvas:cv,antialias:false,preserveDrawingBuffer:true,powerPreference:'high-performance'});this.r.setPixelRatio(1);this.r.setSize(w,h,false);this.r.setClearColor(0,1);this.post=new Post(this.r,w,h)}
  env=(k:string)=>{if(!this.envs.has(k)){const [a,b,i,base]=({green:[0x22e6a0,0x18b8e0,1,.012],lime:[0xc8ff40,0x8fe03a,1.05,.012],cyan:[0x20e0ff,0x8f6bff,1,.012],warm:[0xff9a50,0xff4f70,1,.015],white:[0xffffff,0xcfe8ff,1,.03]} as any)[k];this.envs.set(k,studio(this.r,a,b,i,base))}return this.envs.get(k)!};
  async ensure(t:number){const id=sceneAt(t)[0];if(this.cur?.id===id)return;if(this.cur){this.cur.b.scene.traverse((o:any)=>{o.geometry?.dispose();for(const m of [o.material].flat())m?.dispose?.();o.dispose?.()});forget()}
    const b=await load[id]({r:this.r,env:this.env,w:this.w,h:this.h});this.cur={id,b}}
  draw(t:number){const {scene,cam,update}=this.cur!.b;const fx=newFx();cam.aspect=this.w/this.h;cam.up.set(0,1,0);update(t,fx,cam);cam.updateProjectionMatrix();cam.updateMatrixWorld();scene.updateMatrixWorld();this.post.render(scene,cam,fx,t)}
}
