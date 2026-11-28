// Pure intended-vs-detected text comparison. Rendering never supplies the plan.
export const normalizeText=(text)=>String(text).normalize('NFKC').replace(/[‘’]/g,"'").replace(/[“”]/g,'"').replace(/\s+/g,' ').trim().toLowerCase();
const word=(c)=>c&&/[\p{L}\p{N}_]/u.test(c);
const contains=(haystack,needle)=>{
 let start=0,index;
 while((index=haystack.indexOf(needle,start))>=0){
  if((!word(needle[0])||!word(haystack[index-1]))&&(!word(needle.at(-1))||!word(haystack[index+needle.length])))return true;
  start=index+1;
 }
 return false;
};
export function compareText(plan,timeline,captures){
 if(!plan||!Array.isArray(plan.scenes)||!plan.scenes.length||plan.scenes.length!==timeline.length)throw new Error('Canonical text plan and timeline must have matching scene counts');
 const missing=[],unexpected=[],scenes=[];
 if(new Set(plan.scenes.map(s=>s.id)).size!==plan.scenes.length)throw new Error('Duplicate canonical scene IDs');
 let end=0;
 for(const timing of timeline){if(timing.from!==end)throw new Error('Scene timing must cover the complete frame range without gaps');end=timing.from+timing.duration;}
 if(captures.some(c=>!Number.isInteger(c.frame)||c.frame<0||c.frame>=end))throw new Error('Captured frame falls outside intended scene timeline');
 for(let i=0;i<plan.scenes.length;i++){
  const scene=plan.scenes[i],timing=timeline[i];
  if(!scene.id||!Array.isArray(scene.texts)||!scene.texts.length||scene.texts.some(t=>typeof t!=='string'||!t.trim()))throw new Error('Canonical scene requires ID and exact text strings');
  if(timing.id!==scene.id||!Number.isInteger(timing.from)||!Number.isInteger(timing.duration)||timing.duration<=0)throw new Error('Canonical scene IDs or measured timeline differ');
  const frames=captures.filter(c=>c.frame>=timing.from&&c.frame<timing.from+timing.duration);
  const actual=frames.map(c=>{
   const seen=new Set(),texts=[];
   for(const t of c.texts||[]){if(t.caption)continue;const key=String(t.nodeIndex)+'/'+t.text;if(!seen.has(key)){seen.add(key);texts.push(t.text);}}
   return {frame:c.frame,texts,joined:normalizeText(texts.join(' '))};
  });
  if(!frames.length)missing.push({scene:scene.id,reason:'No actual sampled frames for scene'});
  for(const text of scene.texts)if(!actual.some(c=>contains(c.joined,normalizeText(text))))missing.push({scene:scene.id,text});
  const intended=normalizeText(scene.texts.join(' '));
  for(const frame of actual)for(const text of frame.texts)if(!contains(intended,normalizeText(text)))unexpected.push({scene:scene.id,frame:frame.frame,text});
  scenes.push({id:scene.id,frames:actual.length,expected:scene.texts,detected:[...new Set(actual.flatMap(f=>f.texts))]});
 }
 return {status:missing.length||unexpected.length?'REVISE':'PASS',missing,unexpected,scenes,scope:'Canonical non-caption text compared per scene to actual production-render DOM samples; encoded-frame/media review remains separate.'};
}
