import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {compareText} from './text-integrity.mjs';
import {createRequire} from 'node:module';
const require=createRequire(new URL('../../package.json', import.meta.url).pathname);
const {bundle}=require('@remotion/bundler');
const {openBrowser,selectComposition,renderFrames}=require('@remotion/renderer');
const project=path.resolve(process.argv[2]);
const policy=JSON.parse(fs.readFileSync(path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../agent-prompts/production-policy.json')));
const planPath=path.join(project,policy.text_integrity.canonical);
const planBytes=fs.readFileSync(planPath);const canonical=JSON.parse(planBytes);
const spec=JSON.parse(fs.readFileSync(path.join(project,'project.json')));
const cues=JSON.parse(fs.readFileSync(path.join(project,'src/captions.json')));
const timelinePath=path.join(project,'src/timeline.json');
const timeline=fs.existsSync(timelinePath)?JSON.parse(fs.readFileSync(timelinePath)):[];
const frames=[...new Set([0,1,3,9,spec.durationInFrames-1,...Array.from({length:Math.ceil(spec.durationInFrames/15)},(_,i)=>i*15),...cues.map(c=>Math.round((c.startMs+c.endMs)/2000*spec.fps)),...timeline.flatMap(s=>[-3,-1,0,1,3,9].map(d=>s.from+d))])].filter(f=>f>=0&&f<spec.durationInFrames).sort((a,b)=>a-b);
const captures=[];
const browser=await openBrowser('chrome',{logLevel:'error',browserExecutable:(process.env.REEL_CHROMIUM || 'chromium')});
const originalNewPage=browser.newPage.bind(browser);
browser.newPage=async (...args)=>{
 const page=await originalNewPage(...args);
 const post=page.screenshotTaskQueue.postTask.bind(page.screenshotTaskQueue);
 page.screenshotTaskQueue.postTask=(task)=>post(async()=>{
  const data=await page.evaluate(()=>{
   const visible=(el)=>{let op=1;for(let n=el;n&&n instanceof Element;n=n.parentElement){const s=getComputedStyle(n);if(s.display==='none'||s.visibility==='hidden')return false;op*=Number(s.opacity);}return op>.05;};
   const texts=[];const walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
   let n;let nodeIndex=0;while(n=walk.nextNode()){nodeIndex++;
    if(!n.textContent.trim()||['STYLE','SCRIPT'].includes(n.parentElement?.tagName)||!visible(n.parentElement))continue;
    const r=document.createRange();r.selectNodeContents(n);const s=getComputedStyle(n.parentElement);
    for(const b of r.getClientRects())if(b.width&&b.height)texts.push({nodeIndex,text:n.textContent.trim(),x:b.x,y:b.y,width:b.width,height:b.height,font:s.fontFamily,fontSize:Number.parseFloat(s.fontSize),caption:!!n.parentElement.closest('[data-caption]')});
   }
   const elements=Array.from(document.querySelectorAll('[data-essential]')).filter(visible).map(el=>{const b=el.getBoundingClientRect();return {text:el.textContent?.trim().slice(0,140),x:b.x,y:b.y,width:b.width,height:b.height,scrollHeight:el.scrollHeight,clientHeight:el.clientHeight,scrollWidth:el.scrollWidth,clientWidth:el.clientWidth,overflow:getComputedStyle(el).overflow,caption:el.hasAttribute('data-caption')};});
   return {texts,elements,fontStatus:document.fonts.status,fonts:{serif:document.fonts.check('84px "DejaVu Serif"'),sans:document.fonts.check('56px "DejaVu Sans"')}};
  });
  captures.push(data);return task();
 });return page;
};
try{
 const serveUrl=await bundle({entryPoint:path.join(project,'src/index.tsx'),onProgress:()=>{}});
 const composition=await selectComposition({serveUrl,id:'Reel',puppeteerInstance:browser,logLevel:'error'});
 await renderFrames({serveUrl,composition,inputProps:{},frames,outputDir:path.join(project,'evidence/dom-frames'),imageFormat:'jpeg',jpegQuality:85,concurrency:1,puppeteerInstance:browser,logLevel:'error',onStart:()=>{},onFrameUpdate:(_n,frame)=>{captures[captures.length-1].frame=frame;}});
 const outOfBounds=[],clipping=[],overlaps=[];
 for(const c of captures){
  const safe=policy.video.essential_safe_area;
  for(const t of c.texts)if(t.x<safe.left-1||t.y<safe.top-1||t.x+t.width>safe.right+1||t.y+t.height>safe.bottom+1)outOfBounds.push({frame:c.frame,...t});
  for(const e of c.elements)if(['hidden','clip'].includes(e.overflow)&&(e.scrollHeight>e.clientHeight+1||e.scrollWidth>e.clientWidth+1))clipping.push({frame:c.frame,...e});
  for(let i=0;i<c.texts.length;i++)for(let j=i+1;j<c.texts.length;j++){const a=c.texts[i],b=c.texts[j];const w=Math.min(a.x+a.width,b.x+b.width)-Math.max(a.x,b.x),h=Math.min(a.y+a.height,b.y+b.height)-Math.max(a.y,b.y);if(a.nodeIndex!==b.nodeIndex&&w>3&&h>3)overlaps.push({frame:c.frame,a:a.text,b:b.text,w,h});}
 }
 const report={framesRequested:frames,framesInspected:captures.length,outOfBounds,clipping,textOverlaps:overlaps,captures,scope:'Actual production-render DOM at caption midpoints and state/transition extrema; encoded-frame inspection and AI full AV review remain separate.'};
 fs.writeFileSync(path.join(project,'evidence/dom-inspection.json'),JSON.stringify(report,null,2));
 if(captures.length!==frames.length)throw new Error('Incomplete actual DOM frame capture');
 const canonicalSha=crypto.createHash('sha256').update(planBytes).digest('hex');
 if(!fs.readFileSync(planPath).equals(planBytes))throw new Error('Canonical wording changed during inspection');
 fs.writeFileSync(path.join(project,policy.text_integrity.detected),JSON.stringify({canonical_sha256:canonicalSha,captures:captures.map(c=>({frame:c.frame,texts:c.texts}))},null,2));
 const comparison={...compareText(canonical,timeline,captures),canonical_sha256:canonicalSha};
 fs.writeFileSync(path.join(project,policy.text_integrity.comparison),JSON.stringify(comparison,null,2));
 console.log(JSON.stringify({frames:captures.length,outOfBounds:outOfBounds.length,clipping:clipping.length,textOverlaps:overlaps.length}));
}finally{await browser.close({silent:true});}
