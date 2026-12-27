import React,{useEffect,useLayoutEffect,useRef,useState} from 'react';
import {AbsoluteFill,continueRender,delayRender,useCurrentFrame,useVideoConfig,cancelRender} from 'remotion';
import {Stage} from './stage';import {Overlay} from './overlay/Overlay';
export const Film:React.FC<{q?:number;text?:boolean}>=({q=1,text=true})=>{const f=useCurrentFrame(),{fps,width,height}=useVideoConfig();const cv=useRef<HTMLCanvasElement>(null),st=useRef<Stage|null>(null);const busy=useRef<Promise<void>>(Promise.resolve());
  const w=Math.round(width*q),h=Math.round(height*q);
  useLayoutEffect(()=>{const id=delayRender('3d '+f,{timeoutInMilliseconds:240000});const t=(f+.0001)/fps;busy.current=busy.current.then(async()=>{try{st.current??=new Stage(cv.current!,w,h);await st.current.ensure(t);st.current.draw(t);const g=st.current.r.getContext(),p=new Uint8Array(4);g.readPixels(0,0,1,1,g.RGBA,g.UNSIGNED_BYTE,p);continueRender(id)}catch(e){cancelRender(e as Error)}})},[f]);
  return <AbsoluteFill style={{background:'#000'}}><canvas ref={cv} width={w} height={h} style={{width,height,position:'absolute'}}/>{text&&<Overlay/>}</AbsoluteFill>};
