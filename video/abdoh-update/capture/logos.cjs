const fs=require('fs');global.window={};eval(fs.readFileSync(__dirname+'/../../../src/abdoh_core/web/logos.js','utf8'));
const o={};for(const k of ['github','notion','todoist','linear','homeassistant','zapier','google','whatsapp','telegram','claude','openai','gemini'])o[k]=window.Logos.svg(k);
fs.writeFileSync(__dirname+'/../src/logos.json',JSON.stringify(o));console.log(Object.keys(o));for(const k in o)console.log(k,o[k].replace(/ d="[^"]*"/g,' d').slice(0,300));
