import React from 'react';
import {AbsoluteFill, Audio, Composition, Still, Sequence, registerRoot, staticFile, useCurrentFrame, interpolate} from 'remotion';
import data from './story.json';

const C={bg:'#10151D',ink:'#F5F1E8',muted:'#A7B2C3',mint:'#A8E8CE',orange:'#FF875E',line:'#445369',card:'#1D2938'};
const F='ReelDisplay, sans-serif';
const clamp=(v:number)=>Math.max(0,Math.min(1,v));
const ease=(v:number)=>1-Math.pow(1-clamp(v),3);
const mix=(a:number,b:number,p:number)=>a+(b-a)*p;
const easeAt=(f:number,a:number,b:number)=>ease((f-a)/(b-a));
function Fonts(){return <style>{`@font-face{font-family:ReelDisplay;src:url('${staticFile('display.ttf')}')}@font-face{font-family:ReelBody;src:url('${staticFile('body.ttf')}')}*{box-sizing:border-box}`}</style>}
function Label({x,y,text,size=30,color=C.ink,anchor='middle'}:any){return <text x={x} y={y} fill={color} fontFamily={F} fontWeight="800" fontSize={size} textAnchor={anchor}>{text}</text>}
function Server({x,y,label,color=C.mint,busy=0}:any){return <g transform={`translate(${x} ${y})`}>
  <path d="M-66-42L-44-58H65L44-42Z" fill={color} opacity=".7"/>
  <path d="M44-42L65-58V40L44 57Z" fill={color} opacity=".28"/>
  <rect x="-66" y="-42" width="110" height="99" rx="10" fill={C.card} stroke={color} strokeWidth="2"/>
  {[0,1,2].map(i=><g key={i}><path d={`M-48 ${-20+i*27}H15`} stroke={C.line} strokeWidth="5" strokeLinecap="round"/><circle cx="29" cy={-20+i*27} r="4" fill={busy>i/3?C.orange:color}/></g>)}
  <Label x="0" y="104" text={label} color={color} size={36}/>
  </g>}
function Client({x,y,color=C.ink}:any){return <g transform={`translate(${x} ${y})`}><rect x="-48" y="-38" width="96" height="66" rx="10" fill={C.card} stroke={color} strokeWidth="3"/><path d="M-60 42H60M0 30V40" stroke={color} strokeWidth="4" strokeLinecap="round"/><path d="M-29-18H10M-29-4H29M-29 10H18" stroke={color} strokeWidth="4" opacity=".5"/></g>}
function Token({x,y,color=C.mint,r=10}:any){return <g><circle cx={x} cy={y} r={r+7} fill={color} opacity=".1"/><circle cx={x} cy={y} r={r} fill={color}/></g>}
function Pathway({a,b,y,color=C.line}:any){return <path d={`M${a} ${y}H${b}`} stroke={color} strokeWidth="3" fill="none"/>}
function Network({f,mode}:any){const burst=['hook','burst','pressure'].includes(mode),merged=['coalesce','scope','fanout','tradeoff'].includes(mode),miss=burst||mode==='expiry',cycle=(f%90)/90;
 const clients=burst||merged?[-110,0,110]:[0];
 return <svg width="720" height="460" viewBox="0 0 720 460">
  {clients.map((dy:number,i:number)=><g key={i}><Client x={78} y={205+dy} color={C.muted}/><path d={`M135 ${205+dy}Q215 ${205+dy} 265 205`} fill="none" stroke={C.line} strokeWidth="3"/>
  {[0,1,2].slice(0,burst?3:1).map((_,j)=>{const p=((f+i*22+j*25)%90)/90;return <Token key={j} x={mix(140,265,p)} y={mix(205+dy,205,p)} color={miss?C.orange:C.mint}/>})}</g>)}
  <Server x={340} y={205} label="CACHE" color={miss?C.orange:C.mint}/>
  <Pathway a={405} b={570} y={205}/><Server x={637} y={205} label="DATABASE" color={C.orange} busy={burst?cycle:0}/>
  {miss&&mode!=='expiry'&&Array.from({length:burst?7:1},(_,i)=>{const p=((f+i*12)%84)/84;return <Token key={i} x={mix(410,565,p)} y={205+Math.sin(i*2)*14} color={C.orange}/>})}
  {merged&&<><Token x={mix(410,565,cycle)} y={205} color={C.mint} r={13}/><rect x="398" y="78" width="180" height="58" rx="29" fill={C.mint}/><Label x="488" y="116" text="ONE FETCH" size={30} color={C.bg}/></>}
  {mode==='hit'&&<><Token x={mix(262,140,cycle)} y={248} color={C.mint}/><Label x="360" y="64" text="VALUE ALREADY CACHED" size={34} color={C.mint}/></>}
  {mode==='expiry'&&<><circle cx="340" cy="205" r="87" stroke={C.orange} strokeWidth="5" fill="none" strokeDasharray={`${(1-clamp(f/95))*540} 540`} transform="rotate(-90 340 205)"/><Label x="360" y="62" text={f<95?'TIME TO LIVE':'EXPIRED'} size={40} color={C.orange}/></>}
  {mode==='coalesce'&&<><path d="M250 335H470" stroke={C.mint} strokeWidth="2"/>{[0,1,2,3,4].map(i=><Token key={i} x={265+i*42} y={335} color={C.mint} r={7}/>)}<Label x="360" y="398" text="WAITERS SHARE THE RESULT" size={29} color={C.muted}/></>}
  {mode==='fanout'&&<>{clients.map((dy:number,i:number)=><Token key={i} x={mix(265,140,cycle)} y={mix(205,205+dy,cycle)} color={C.mint} r={12}/>)}<Label x="360" y="398" text="REFRESH → CACHE → WAITERS" size={33} color={C.mint}/></>}
  {!['hit','expiry','coalesce','fanout'].includes(mode)&&<Label x="360" y="413" text={merged?'SAME KEY · SHARED WORK':'SAME KEY · DUPLICATED WORK'} size={30} color={miss?C.orange:C.mint}/>}
 </svg>}
function Pressure({f}:any){const load=clamp(f/100);return <svg width="720" height="470"><Server x={575} y={190} label="DATABASE" color={C.orange} busy={load}/>
  {Array.from({length:18},(_,i)=>{const p=clamp((f-i*4)/30);return <g key={i} opacity={p} transform={`translate(${(i%6)*62+90} ${Math.floor(i/6)*62+110+35*(1-p)})`}><rect width="44" height="44" rx="10" fill={C.orange} opacity={.4+p*.6}/></g>})}
  <Label x="265" y="340" text="DUPLICATE QUERIES" size={36} color={C.orange}/>
  <rect x="70" y="384" width="580" height="19" rx="9" fill={C.card}/><rect x="70" y="384" width={580*load} height="19" rx="9" fill={C.orange}/><Label x="360" y="451" text="FINITE CAPACITY. LONGER WAITS." size={30}/>
 </svg>}
function Timeout({f}:any){const stage=Math.min(2,Math.floor(f/70));return <svg width="720" height="460">
 <circle cx="163" cy="185" r="105" fill={C.card} stroke={C.orange} strokeWidth="3"/><path d={`M163 185L${163+Math.sin(f/22)*70} ${185-Math.cos(f/22)*70}`} stroke={C.orange} strokeWidth="7" strokeLinecap="round"/><circle cx="163" cy="185" r="8" fill={C.ink}/>
 {['BOUND THE WAIT','HANDLE FAILURE','ALLOW A RETRY'].map((t,i)=><g key={t} opacity={.25+.75*easeAt(f,i*50,i*50+18)}><rect x="320" y={70+i*100} width="345" height="75" rx="15" fill={i===stage?C.orange:C.card}/><Label x="490" y={118+i*100} text={t} size={34} color={i===stage?C.bg:C.ink}/></g>)}
 <Label x="360" y="428" text="COALESCING ADDS A WAIT, NOT A GUARANTEE" size={28} color={C.muted}/>
 </svg>}
function Hook({f,hideQuestion=false}:any){const before=f<65;return <svg width="720" height="470"><rect x="235" y="60" width="250" height="100" rx="20" fill={before?C.mint:C.orange}/><Label x="360" y="123" text={before?'ONE HOT KEY':'CACHE EXPIRED'} size={40} color={C.bg}/><path d="M360 160V225" stroke={C.line} strokeWidth="3"/>
 {Array.from({length:9},(_,i)=>{const p=easeAt(f,60+i*4,90+i*4),x=90+i*67;return <g key={i} opacity={p}><path d={`M360 225L${x} 300`} stroke={C.orange} strokeWidth="2"/><Token x={mix(360,x,((f+i*7)%60)/60)} y={mix(225,300,((f+i*7)%60)/60)} color={C.orange}/></g>})}
 {!hideQuestion&&<Label x="360" y="389" text="WHY THE FLOOD?" size={64} color={C.orange}/>}</svg>}
function Art({motion,f}:any){if(motion==='hook')return <Hook f={f}/>;if(motion==='pressure')return <Pressure f={f}/>;if(motion==='tradeoff')return <Timeout f={f}/>;return <Network f={f} mode={motion}/>}
function Captions({frame}:any){const cap=data.timeline.captions.find((c:any)=>frame>=c.start&&frame<c.end);if(!cap)return null;return <div style={{position:'absolute',left:180,top:1285,width:720,textAlign:'center',fontFamily:'ReelBody, sans-serif',fontSize:40,fontWeight:700,lineHeight:1.28}}><span style={{boxDecorationBreak:'clone',background:'#05090DEB',padding:'10px 16px',borderRadius:13,color:C.ink}}>{cap.words.map((w:any,i:number)=><React.Fragment key={i}><span style={{color:frame>=w.start&&frame<w.end?C.mint:C.ink}}>{w.text}</span>{i<cap.words.length-1?' ':''}</React.Fragment>)}</span></div>}
function Scene({scene,spec,index}:any){const f=useCurrentFrame(),enter=easeAt(f,0,12),exit=1-easeAt(f,spec.frames-9,spec.frames);return <AbsoluteFill style={{opacity:exit}}>
 <div style={{position:'absolute',left:180,top:440,width:720,opacity:enter,transform:`translateY(${28*(1-enter)}px)`,color:C.ink,fontFamily:F,fontSize:86,fontWeight:800,lineHeight:1.02,textTransform:'uppercase'}}>{scene.heading}</div>
 <div style={{position:'absolute',left:180,top:760,width:720,opacity:enter}}><Art motion={scene.motion} f={f}/></div>
 <div style={{position:'absolute',left:180,top:702,width:70+Math.min(f/spec.frames,1)*650,height:4,background:scene.motion==='pressure'?C.orange:C.mint,opacity:.8}}/>
 </AbsoluteFill>}
function Reel(){const f=useCurrentFrame();return <AbsoluteFill style={{background:C.bg}}><Fonts/>
 <svg width="1080" height="1920" style={{position:'absolute',inset:0}}><defs><radialGradient id="halo"><stop stopColor="#284038"/><stop offset="1" stopColor={C.bg}/></radialGradient></defs><ellipse cx="560" cy="1040" rx="640" ry="700" fill="url(#halo)" opacity=".6"/>{[0,1,2,3,4].map(i=><path key={i} d={`M0 ${360+i*310}H1080`} stroke={C.line} strokeWidth="1" opacity=".12"/>)}</svg>
 <Audio src={staticFile('narration.mp3')}/>{data.timeline.scenes.map((s:any,i:number)=><Sequence key={i} from={s.start} durationInFrames={s.frames}><Scene scene={data.plan.scenes[i]} spec={s} index={i}/></Sequence>)}<Captions frame={f}/>
 </AbsoluteFill>}
function Cover(){return <AbsoluteFill style={{background:C.bg,color:C.ink}}><Fonts/><div style={{position:'absolute',left:180,top:460,width:720,fontFamily:F,fontWeight:800,fontSize:100,lineHeight:1.02}}>{data.plan.cover[0]}<div style={{color:C.orange}}>{data.plan.cover[1]}</div></div><div style={{position:'absolute',left:180,top:880}}><Hook f={120} hideQuestion/></div></AbsoluteFill>}
registerRoot(()=><><Composition id="Reel" component={Reel} width={1080} height={1920} fps={30} durationInFrames={data.timeline.totalFrames}/><Still id="Cover" component={Cover} width={1080} height={1920}/></>);
