import raw from '../voice-env.json';
const env=raw as {fps:number;you:number[];abdoh:number[]};
const at=(a:number[],t:number)=>{const x=Math.max(0,t*env.fps),i=Math.floor(x),f=x-i;return (a[i]||0)*(1-f)+(a[i+1]||0)*f};
/** how loud each voice is right now, 0..1 */
export const you=(t:number)=>at(env.you,t), abdoh=(t:number)=>at(env.abdoh,t), voice=(t:number)=>Math.max(you(t),abdoh(t));
