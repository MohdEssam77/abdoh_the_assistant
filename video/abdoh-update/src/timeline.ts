import D from '../audio/durations.json';
/** Everything is cut to a 120 BPM grid: a beat is 0.5 s, a bar 2 s. */
export const FPS=60, LEN=88;
export type Line={id:keyof typeof D;at:number;who:'you'|'abdoh';text:string;gain?:number;w?:number[]};
export const LINES:Line[]=[
  {id:'u_hey',at:1.2,who:'you',text:'Hey Abdoh.'},
  {id:'u_new',at:2.75,who:'you',text:"What's new?"},
  {id:'a_idea',at:4.1,who:'abdoh',text:'Oh, you have no idea.'},
  {id:'u_sara',at:16.05,who:'you',text:'What did Sara push today?'},
  {id:'u_milk',at:17.6,who:'you',text:'Add milk to my shopping list.'},
  {id:'u_late',at:19.2,who:'you',text:"Tell Omar I'll be late."},
  {id:'a_money',at:21.1,who:'abdoh',text:'And now, your money.'},
  {id:'u_budget',at:28.0,who:'you',text:'Abdoh, am I over budget?'},
  {id:'a_budget',at:30.0,who:'abdoh',text:'Only on eating out. 163 euros, of 150.',w:[0,.2,.38,.68,1.87,2.95,3.6,3.72]},
  {id:'u_japan',at:34.5,who:'you',text:'Ouch. Put 50 aside for Japan.'},
  {id:'a_ask',at:37.0,who:'abdoh',text:'Moneo: add 50 euros to Japan. Should I go ahead?'},
  {id:'u_do',at:40.6,who:'you',text:'Do it.'},
  {id:'a_done',at:42.4,who:'abdoh',text:'Done.'},
  {id:'u_control',at:43.75,who:'you',text:'Control my laptop.'},
  {id:'a_my',at:45.25,who:'abdoh',text:'My turn.'},
  {id:'a_yours',at:54.1,who:'abdoh',text:"Okay, it's yours."},
  {id:'u_due',at:56.25,who:'you',text:"What's due this week?"},
  {id:'a_due',at:58.0,who:'abdoh',text:'Sheet 4. Friday, 2 PM.'},
  {id:'a_speechless',at:79.0,who:'abdoh',text:'Speechless?'},
  {id:'a_listen',at:80.4,who:'abdoh',text:"Take your time. I'm listening."},
];
export const dur=(id:string)=>(D as Record<string,number>)[id];
export const SCENES=[
  ['open',0,8],['logo',8,12],['connect',12,21.5],['draw',21.5,24],['moneo',24,28],['bars',28,34.5],['japan',34.5,43.75],
  ['laptop',43.75,50],['keys',50,54],['back',54,56],['browser',56,64],['montage',64,72],['wall',72,76],['finale',76,88],
] as const;
export type SceneId=typeof SCENES[number][0];
export const sceneAt=(t:number)=>SCENES.find(([,a,b])=>t>=a&&t<b)||SCENES[SCENES.length-1];
