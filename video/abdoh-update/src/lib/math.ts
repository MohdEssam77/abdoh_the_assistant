export const clamp=(x:number,a=0,b=1)=>Math.min(b,Math.max(a,x));
export const lerp=(a:number,b:number,t:number)=>a+(b-a)*t;
export const E={
  lin:(t:number)=>t, in2:(t:number)=>t*t, out2:(t:number)=>1-(1-t)**2, io2:(t:number)=>t<.5?2*t*t:1-(-2*t+2)**2/2,
  in3:(t:number)=>t**3, out3:(t:number)=>1-(1-t)**3, io3:(t:number)=>t<.5?4*t**3:1-(-2*t+2)**3/2,
  in5:(t:number)=>t**5, out5:(t:number)=>1-(1-t)**5, io5:(t:number)=>t<.5?16*t**5:1-(-2*t+2)**5/2,
  outX:(t:number)=>t>=1?1:1-2**(-10*t), inX:(t:number)=>t<=0?0:2**(10*t-10),
  back:(t:number)=>{const c=1.70158*1.1;return 1+(c+1)*(t-1)**3+c*(t-1)**2},
  sine:(t:number)=>.5-.5*Math.cos(Math.PI*t),
};
export type Ease=(t:number)=>number;
/** 0..1 between a and b, eased */
export const ramp=(t:number,a:number,b:number,e:Ease=E.io3)=>e(clamp((t-a)/(b-a)));
/** in at a (for d seconds), out at b */
export const pulse=(t:number,a:number,b:number,din=.35,dout=.35)=>ramp(t,a,a+din,E.out3)*(1-ramp(t,b-dout,b,E.in3));
/** a hit at time a that decays with half-life-ish k */
export const hit=(t:number,a:number,k=6)=>t<a?0:Math.exp(-(t-a)*k);
/** a damped spring from 0 to 1 starting at a */
export const spring=(t:number,a:number,f=2.2,z=.32)=>{if(t<=a)return 0;const w=2*Math.PI*f,x=t-a,wd=w*Math.sqrt(1-z*z);return 1-Math.exp(-z*w*x)*(Math.cos(wd*x)+z*w/wd*Math.sin(wd*x))};
type K<T>=[number,T,Ease?];
export function kf(t:number,ks:K<number>[]):number{ if(t<=ks[0][0])return ks[0][1]; for(let i=1;i<ks.length;i++){const [t1,v1,e]=ks[i],[t0,v0]=ks[i-1]; if(t<=t1)return lerp(v0,v1,(e||E.io3)((t-t0)/(t1-t0||1)))} return ks[ks.length-1][1]}
export function kfv(t:number,ks:K<number[]>[]):number[]{ if(t<=ks[0][0])return ks[0][1]; for(let i=1;i<ks.length;i++){const [t1,v1,e]=ks[i],[t0,v0]=ks[i-1]; if(t<=t1){const k=(e||E.io3)((t-t0)/(t1-t0||1));return v0.map((a,j)=>lerp(a,v1[j],k))}} return ks[ks.length-1][1]}
/** smooth (Catmull-Rom) through every key: for camera flights that never stop */
export function kfs(t:number,ks:[number,number[]][]):number[]{ const n=ks.length; if(t<=ks[0][0])return ks[0][1]; if(t>=ks[n-1][0])return ks[n-1][1]; let i=1; while(t>ks[i][0])i++;
  const p1=ks[i-1],p2=ks[i],p0=ks[i-2]||p1,p3=ks[i+1]||p2,h=p2[0]-p1[0],u=(t-p1[0])/h,u2=u*u,u3=u2*u;
  return p1[1].map((_,j)=>{const m1=p2[0]===p0[0]?0:(p2[1][j]-p0[1][j])/(p2[0]-p0[0])*h,m2=p3[0]===p1[0]?0:(p3[1][j]-p1[1][j])/(p3[0]-p1[0])*h;
    return (2*u3-3*u2+1)*p1[1][j]+(u3-2*u2+u)*m1+(-2*u3+3*u2)*p2[1][j]+(u3-u2)*m2})}
export const rng=(s:number)=>()=>{s|=0;s=s+0x6D2B79F5|0;let t=Math.imul(s^s>>>15,1|s);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296};
export const shake=(t:number,amt:number,s=0)=>[Math.sin(t*61+s)*Math.sin(t*37+s*2),Math.sin(t*53+s*3)*Math.sin(t*41+s),Math.sin(t*47+s)*Math.sin(t*59)].map(v=>v*amt) as [number,number,number];
