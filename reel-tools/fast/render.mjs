import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
const require=createRequire(new URL('../../package.json', import.meta.url).pathname);
const {bundle}=require('@remotion/bundler');
const {renderMedia,renderStill,selectComposition}=require('@remotion/renderer');
const [mode,folder]=process.argv.slice(2),root=path.resolve(folder);
const browserExecutable=(process.env.REEL_CHROMIUM || 'chromium');
const serveUrl=await bundle({entryPoint:path.join(root,'src/index.tsx'),publicDir:path.join(root,'public')});
const base={serveUrl,browserExecutable,logLevel:'error'};
const composition=await selectComposition({...base,id:mode==='cover'?'Cover':'Reel'});
if(mode==='master'){
 let last=-1;await renderMedia({...base,composition,codec:'h264',crf:18,pixelFormat:'yuv420p',concurrency:2,
  outputLocation:path.join(root,'video_master.mp4'),onProgress:({progress})=>{const p=Math.floor(progress*10)*10;if(p!==last){console.log(`Render ${p}%`);fs.writeFileSync(path.join(root,'render-progress.json'),JSON.stringify({phase:'master',percent:p}));last=p;}}});
}else if(mode==='cover'){
 await renderStill({...base,composition,output:path.join(root,'thumbnail.png'),imageFormat:'png'});
}else if(mode==='pilot'){
 fs.mkdirSync(path.join(root,'evidence'),{recursive:true});
 const story=JSON.parse(fs.readFileSync(path.join(root,'src/story.json')));
 const frames=story.timeline.scenes.map(s=>s.start+Math.min(95,s.frames-1));
 for(let i=0;i<frames.length;i++)await renderStill({...base,composition,frame:frames[i],imageFormat:'png',output:path.join(root,'evidence',`scene-${i+1}.png`)});
 // Include a real short motion sample, not only stills.
 await renderMedia({...base,composition,codec:'h264',crf:22,concurrency:2,frameRange:[0,Math.min(149,composition.durationInFrames-1)],outputLocation:path.join(root,'pilot.mp4')});
}else throw Error('Mode must be pilot, master or cover');
console.log(JSON.stringify({mode,frames:composition.durationInFrames,complete:true}));
