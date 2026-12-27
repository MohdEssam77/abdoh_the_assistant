import React from 'react';import {Composition,registerRoot,Audio,staticFile,AbsoluteFill} from 'remotion';import {Film} from './Film';import {FPS,LEN} from './timeline';
const Full:React.FC<any>=p=><AbsoluteFill><Film {...p}/><Audio src={staticFile('film.wav')}/></AbsoluteFill>;
registerRoot(()=><><Composition id="Picture" component={Film} width={1920} height={1080} fps={FPS} durationInFrames={LEN*FPS} defaultProps={{q:1,text:true}}/><Composition id="AbdohUpdate" component={Full} width={1920} height={1080} fps={FPS} durationInFrames={LEN*FPS} defaultProps={{q:1,text:true}}/></>);
