import * as THREE from 'three';
/** What the film does to the finished 3D picture. Scenes set these every frame. */
export type Fx={exposure:number;bloom:number;radial:number;cx:number;cy:number;ca:number;vig:number;grain:number;flash:number;flashCol:THREE.Color;fade:number;ripple:number;rippleAmt:number;tilt:number;tiltY:number;sat:number;lens:number};
export const newFx=():Fx=>({exposure:1,bloom:.55,radial:0,cx:.5,cy:.5,ca:.0012,vig:.55,grain:.035,flash:0,flashCol:new THREE.Color(1,1,1),fade:0,ripple:-1,rippleAmt:0,tilt:0,tiltY:.5,sat:1.06,lens:0});
const vs='varying vec2 v;void main(){v=uv;gl_Position=vec4(position.xy,0.,1.);}';
const HF=THREE.HalfFloatType,LV=6;
export class Post{
  main:THREE.WebGLRenderTarget;down:THREE.WebGLRenderTarget[]=[];up:THREE.WebGLRenderTarget[]=[];
  quad=new THREE.Mesh(new THREE.PlaneGeometry(2,2));cam=new THREE.OrthographicCamera(-1,1,1,-1,0,1);
  mDown=new THREE.ShaderMaterial({uniforms:{t:{value:null},px:{value:new THREE.Vector2()},first:{value:0}},vertexShader:vs,depthTest:false,depthWrite:false,fragmentShader:`
    varying vec2 v;uniform sampler2D t;uniform vec2 px;uniform float first;
    vec3 g(vec2 o){vec3 c=texture2D(t,v+o*px).rgb;c=min(c,vec3(24.));if(first>.5){float l=max(c.r,max(c.g,c.b));c*=smoothstep(.55,1.5,l)*.9+.06;c/=1.+l*.06;}return c;}
    void main(){vec3 c=g(vec2(0.))*4.;c+=g(vec2(-1.,-1.))+g(vec2(1.,-1.))+g(vec2(-1.,1.))+g(vec2(1.,1.));gl_FragColor=vec4(c/8.,1.);}`});
  mUp=new THREE.ShaderMaterial({uniforms:{t:{value:null},b:{value:null},px:{value:new THREE.Vector2()},k:{value:1}},vertexShader:vs,depthTest:false,depthWrite:false,fragmentShader:`
    varying vec2 v;uniform sampler2D t,b;uniform vec2 px;uniform float k;
    void main(){vec3 c=texture2D(t,v).rgb*4.;for(int i=0;i<4;i++){float a=float(i)*1.5708;vec2 d=vec2(cos(a),sin(a));c+=texture2D(t,v+d*px).rgb*2.;d=vec2(cos(a+.7854),sin(a+.7854))*1.414;c+=texture2D(t,v+d*px).rgb;}
    gl_FragColor=vec4(c/16.*k+texture2D(b,v).rgb,1.);}`});
  mEnd=new THREE.ShaderMaterial({uniforms:{t:{value:null},bl:{value:null},soft:{value:null},asp:{value:16/9},time:{value:0},...Object.fromEntries(['exposure','bloom','radial','ca','vig','grain','flash','fade','ripple','rippleAmt','tilt','tiltY','sat','lens'].map(k=>[k,{value:0}])),c:{value:new THREE.Vector2(.5,.5)},flashCol:{value:new THREE.Color()}},vertexShader:vs,depthTest:false,depthWrite:false,fragmentShader:`
    varying vec2 v;uniform sampler2D t,bl,soft;uniform float asp,time,exposure,bloom,radial,ca,vig,grain,flash,fade,ripple,rippleAmt,tilt,tiltY,sat,lens;uniform vec2 c;uniform vec3 flashCol;
    float h(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
    vec3 neutral(vec3 x){float s=.8-.04,d=.15;float m=min(x.r,min(x.g,x.b));float o=m<.08?m-6.25*m*m:.04;x-=o;float p=max(x.r,max(x.g,x.b));if(p<s)return x;float e=1.-s;float n=1.-e*e/(p+e-s);x*=n/p;float g=1.-1./(d*(p-n)+1.);return mix(x,vec3(n),g);}
    vec3 srgb(vec3 x){return mix(x*12.92,1.055*pow(max(x,vec3(0.)),vec3(1./2.4))-.055,step(.0031308,x));}
    vec3 at(vec2 u){vec2 d=(u-.5);vec3 r;if(ca>0.00001){vec2 o=d*dot(d,d)*ca*14.;r=vec3(texture2D(t,u+o).r,texture2D(t,u).g,texture2D(t,u-o).b);}else r=texture2D(t,u).rgb;
      if(tilt>0.){float w=smoothstep(.16,.55,abs(u.y-tiltY))*tilt;r=mix(r,texture2D(soft,u).rgb,clamp(w,0.,1.));}return r;}
    void main(){vec2 u=v;vec2 q=(u-.5);
      if(lens!=0.)u=.5+q*(1.+lens*dot(q,q)*2.-lens*.5*.25);
      if(rippleAmt>0.){vec2 e=(u-c)*vec2(asp,1.);float l=length(e);float w=exp(-pow((l-ripple)*9.,2.))*rippleAmt;u-=normalize(e+1e-5)*w*vec2(1./asp,1.);}
      vec3 col;
      if(radial>.0005){col=vec3(0.);float j=h(gl_FragCoord.xy+time)*.9;float W=0.;for(int i=0;i<12;i++){float k=(float(i)+j)/12.;vec2 p=mix(u,c,k*radial);col+=at(p);W+=1.;}col/=W;}else col=at(u);
      col+=texture2D(bl,u).rgb*bloom;col*=exposure;
      float g=dot(col,vec3(.2126,.7152,.0722));col=mix(vec3(g),col,sat);
      col*=1.-vig*smoothstep(.25,.95,length(q*vec2(1.05,1.25)));
      float fl=clamp(flash,0.,1.);col=mix(col*(1.+fl*1.4),flashCol*1.25,pow(fl,4.))+flashCol*fl*fl*.07;col=srgb(neutral(max(col,0.)));
      col+=(h(gl_FragCoord.xy*1.7+fract(time*7.13)*911.)-.5)*grain*(1.-.55*dot(col,vec3(.333)));
      col*=1.-fade;gl_FragColor=vec4(col,1.);}`});
  constructor(public r:THREE.WebGLRenderer,public w:number,public h:number){
    this.main=new THREE.WebGLRenderTarget(w,h,{type:HF,samples:4});
    for(let i=0;i<LV;i++){const W=Math.max(2,w>>(i+1)),H=Math.max(2,h>>(i+1));this.down.push(new THREE.WebGLRenderTarget(W,H,{type:HF,depthBuffer:false}));if(i<LV-1)this.up.push(new THREE.WebGLRenderTarget(W,H,{type:HF,depthBuffer:false}))}
    this.quad.frustumCulled=false;}
  pass(m:THREE.ShaderMaterial,to:THREE.WebGLRenderTarget|null){this.quad.material=m;this.r.setRenderTarget(to);this.r.render(this.quad,this.cam)}
  render(sc:THREE.Scene,cam:THREE.Camera,fx:Fx,t:number){const r=this.r;r.toneMapping=THREE.NoToneMapping;r.outputColorSpace=THREE.LinearSRGBColorSpace;
    r.setRenderTarget(this.main);r.clear();r.render(sc,cam);
    let src=this.main.texture;this.down.forEach((d,i)=>{const u=this.mDown.uniforms;u.t.value=src;u.first.value=i===0?1:0;u.px.value.set(1/(this.w>>i),1/(this.h>>i));this.pass(this.mDown,d);src=d.texture});
    let prev=this.down[LV-1].texture;for(let i=LV-2;i>=0;i--){const u=this.mUp.uniforms;u.t.value=prev;u.b.value=this.down[i].texture;u.px.value.set(1/(this.w>>(i+2)),1/(this.h>>(i+2)));u.k.value=.95;this.pass(this.mUp,this.up[i]);prev=this.up[i].texture}
    const u=this.mEnd.uniforms;u.t.value=this.main.texture;u.bl.value=prev;u.time.value=t;
    if(fx.tilt>0){/* a soft copy for the tilt-shift edges */const q=this.mUp.uniforms;const k=this.soft();u.soft.value=k}
    for(const k of ['exposure','radial','ca','vig','grain','flash','fade','ripple','rippleAmt','tilt','tiltY','sat','lens'] as const)u[k].value=fx[k];u.bloom.value=fx.bloom*.22;u.c.value.set(fx.cx,fx.cy);u.flashCol.value.copy(fx.flashCol);
    this.pass(this.mEnd,null);r.setRenderTarget(null)}
  s1?:THREE.WebGLRenderTarget;s2?:THREE.WebGLRenderTarget;mZero?:THREE.Texture;
  soft(){const mk=(k:number)=>new THREE.WebGLRenderTarget(this.w>>k,this.h>>k,{type:HF,depthBuffer:false});this.s1??=mk(1);this.s2??=mk(2);
    const u=this.mDown.uniforms;u.first.value=0;u.t.value=this.main.texture;u.px.value.set(1.5/this.w,1.5/this.h);this.pass(this.mDown,this.s1);u.t.value=this.s1.texture;u.px.value.set(3/this.w,3/this.h);this.pass(this.mDown,this.s2);
    if(!this.mZero){const d=new THREE.DataTexture(new Uint8Array([0,0,0,255]),1,1);d.needsUpdate=true;this.mZero=d}
    const q=this.mUp.uniforms;q.t.value=this.s2.texture;q.b.value=this.mZero;q.k.value=1;q.px.value.set(4/this.w,4/this.h);this.pass(this.mUp,this.s1);return this.s1.texture}
}
