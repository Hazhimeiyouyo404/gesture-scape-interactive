const canvas = document.querySelector('#stage');
const ctx = canvas.getContext('2d');
const statusEl = document.querySelector('#status');
const video = document.querySelector('#camera');
const intro = document.querySelector('#intro');
const cameraWrap = document.querySelector('#cameraWrap');
const soundButton = document.querySelector('#soundButton');
const W = 1280, H = 720, PX = H / (2 * 4.05 * Math.tan(42 * Math.PI / 360));
const BONES = [[0,1],[1,2],[2,3],[3,4],[0,5],[5,6],[6,7],[7,8],[5,9],[9,10],[10,11],[11,12],[9,13],[13,14],[14,15],[15,16],[13,17],[17,18],[18,19],[19,20],[0,17]];
const clamp = (v,a,b) => Math.max(a, Math.min(b,v));
const smooth = (dt,tau) => 1-Math.exp(-dt/tau);
const rand = (a,b) => a+Math.random()*(b-a);
const dist = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);
const screen = (x,y) => [W/2+x*PX,H/2-(y-0.05)*PX];
const world = (x,y) => [(x/W-0.5)*W/PX,(0.5-y/H)*H/PX+0.05];
const images = {};
let config, groups, clouds, birds, fragments = [], hands = [], mode = 'idle';
let recognizer, audioContext, tracks = {}, muted = false, last = performance.now(), lastVideoTime = -1;
let palmHistory = new Map(), windPeak = 0, birdPeak = 0, birdPhase = 'idle', birdTimer = 0;
let mouse = {down:false,x:0,y:0,previous:null,gesture:'Pointing_Up',openAt:0};

function setStatus(s){statusEl.textContent=s;}
function image(name){return images[name];}
async function loadImage(name){
  const im = new Image(); im.src = `./assets/${name}`;
  await im.decode(); images[name] = im;
}
function memberSize(key,i,height){
  if(key==='sq') {const [w,h]=config.leafImageSizes[config.leafAssets[i]-1]; return [height*w/h,height];}
  const [w,h]=config.crowdImageSizes[config.crowdAssets[i]-1]; return [height*w/h,height];
}
function makeGroups(){
  groups={};
  for(const key of ['sq','ba']){
    const spec=config.groups[key], home=spec.home;
    groups[key]={pos:[...home],target:[...home],vel:[0,0],gain:.28,motion:0,audioMotion:0,
      gather:0,spread:key==='sq'?1.25:1,active:false,anchor:null,lastTip:null,
      members:spec.circles.map(([x,y])=>[home[0]+x*(key==='sq'?1.25:1),home[1]+y*(key==='sq'?1.25:1)]),
      wander:spec.circles.map(()=>({offset:0,target:0,time:rand(.2,1.2),walking:false}))};
  }
}
function makeCloud(i,x){
  const width=rand(.85,1.15), [iw,ih]=config.cloudImageSizes[i];
  return {x,y:rand(.70,1.18),width,height:width*ih/iw,asset:i+1,speed:rand(7.3/18,7.3/12)};
}
function makeSky(){
  clouds=Array.from({length:4},(_,i)=>makeCloud(i,-3.65+1.1+i*1.75));
  const home=config.groups.tr.home;
  birds=config.groups.tr.circles.map(([x,y],i)=>({home:[home[0]+x,home[1]+y],pos:[home[0]+x,home[1]+y],hop:[0,0],goal:[0,0],pause:rand(.3,1.8),velocity:[0,0],i}));
}
function drawSprite(name,x,y,w,h,alpha=1){
  const im=image(name); if(!im||alpha<=0)return;
  const [sx,sy]=screen(x,y);
  ctx.globalAlpha=alpha; ctx.drawImage(im,sx-w*PX/2,sy-h*PX/2,w*PX,h*PX); ctx.globalAlpha=1;
}
function render(){
  if(image('background_paper_grass_trunk_raised.png'))ctx.drawImage(image('background_paper_grass_trunk_raised.png'),0,0,W,H);
  else {ctx.fillStyle='#eee9da';ctx.fillRect(0,0,W,H);}
  clouds.forEach(c=>{if(c)drawSprite(`cloud_${String(c.asset).padStart(2,'0')}.png`,c.x,c.y,c.width,c.height);});
  for(const f of fragments){
    const [iw,ih]=config.cloudImageSizes[f.asset-1];
    drawSprite(`cloud_${String(f.asset).padStart(2,'0')}.png`,f.x,f.y,f.width,f.width*ih/iw,f.life/.5);
  }
  const leaf=groups.sq;
  leaf.members.forEach(([x,y],i)=>{
    const n=config.leafAssets[i],height=config.groups.sq.circles[i][2], [w,h]=memberSize('sq',i,height);
    drawSprite(`leaf_${String(n).padStart(2,'0')}.png`,x,y,w,h);
  });
  const crowd=groups.ba;
  crowd.members.forEach(([x,y],i)=>{
    const n=config.crowdAssets[i],height=config.groups.ba.circles[i][2], [w,h]=memberSize('ba',i,height);
    drawSprite(`crowd_person_${String(n).padStart(2,'0')}.png`,x,y,w,h);
  });
  const birdAlpha=birdPhase==='hidden'?0:birdPhase==='fade'?(() => {const p=clamp(birdTimer/2,0,1);return p*p*(3-2*p);})():1;
  birds.forEach((b,i)=>{
    const w=config.birdWidths[i], [iw,ih]=config.birdImageSizes[i];
    drawSprite(`bird_${String(i+1).padStart(2,'0')}.png`,b.pos[0],b.pos[1],w,w*ih/iw,birdAlpha);
  });
  drawHands();
}
function drawHands(){
  ctx.lineWidth=2; ctx.strokeStyle='rgba(80,64,38,.78)'; ctx.fillStyle='rgba(97,76,45,.9)';
  for(const h of hands){
    const points=h.world.map(([x,y])=>screen(x,y));
    for(const [a,b] of BONES){ctx.beginPath();ctx.moveTo(...points[a]);ctx.lineTo(...points[b]);ctx.stroke();}
    for(let i=0;i<points.length;i++){ctx.beginPath();ctx.arc(...points[i],i===8?4:2.5,0,Math.PI*2);ctx.fill();}
  }
  if(mode==='mouse'){
    ctx.beginPath();ctx.arc(mouse.x,mouse.y,mouse.down?12:7,0,Math.PI*2);
    ctx.strokeStyle='#745f39';ctx.lineWidth=2;ctx.stroke();
  }
}
function selectGroup(tip){
  let best=null,bestD=Infinity;
  for(const key of ['sq','ba']){
    const g=groups[key],spec=config.groups[key];
    g.members.forEach((p,i)=>{
      const [w,h]=memberSize(key,i,spec.circles[i][2]);
      const dx=Math.abs(tip[0]-p[0]),dy=Math.abs(tip[1]-p[1]);
      const score=Math.hypot(dx/(w/2+.17),dy/(h/2+.17));
      if(dx<=w/2+.17&&dy<=h/2+.17&&score<bestD){best=key;bestD=score;}
    });
  }
  return best;
}
function updateGroups(dt){
  const pointing=hands.find(h=>h.label==='Pointing_Up'||h.pointer);
  const tip=pointing?.world[8];
  let active=Object.keys(groups).find(k=>groups[k].active);
  if(!pointing){for(const g of Object.values(groups))g.active=false;active=null;}
  if(pointing&&!active){active=selectGroup(tip);if(active){
    const g=groups[active];g.active=true;g.anchor={tip:[...tip],pos:[...g.pos]};g.lastTip=[...tip];
  }}
  for(const key of ['sq','ba']){
    const g=groups[key],spec=config.groups[key], moving=active===key&&tip;
    if(moving){
      if(key==='ba'){
        const [left,right,bottom,top]=config.crowdBounds;
        const ext=spec.circles.map(([cx,cy,h],i)=>{const [w,hh]=memberSize(key,i,h);return [cx*.9-w/2,cx*.9+w/2,cy*.9-hh/2,cy*.9+hh/2];});
        g.target=[clamp(tip[0],left-Math.min(...ext.map(v=>v[0])),right-Math.max(...ext.map(v=>v[1]))),clamp(tip[1],bottom-Math.min(...ext.map(v=>v[2])),top-Math.max(...ext.map(v=>v[3])))];
      } else {
        const ext=spec.circles.map(([cx,cy,h],i)=>{const [w,hh]=memberSize(key,i,h);return [cx-w/2,cx+w/2,cy-hh/2,cy+hh/2];});
        g.target=[clamp(g.anchor.pos[0]+(tip[0]-g.anchor.tip[0])*1.025,-2.18-Math.min(...ext.map(v=>v[0])),2.18-Math.max(...ext.map(v=>v[1]))),clamp(g.anchor.pos[1]+(tip[1]-g.anchor.tip[1])*1.025,-1.42-Math.min(...ext.map(v=>v[2])),1.42-Math.max(...ext.map(v=>v[3])))];
      }
      const speed=dist(tip,g.lastTip)/dt;
      g.motion=clamp((speed-.08)/.65,0,1);
      g.audioMotion=Math.sqrt(clamp((speed-.08)/.32,0,1));
      g.lastTip=[...tip];
    } else g.target=[...spec.home];
    g.spread+=( (moving?1:1.25)-g.spread)*smooth(dt,.42);
    g.gather+=((moving&&key==='ba'?1:0)-g.gather)*smooth(dt,.42);
    const old=[...g.pos], a=smooth(dt,moving?(key==='ba'?.45:.068):.30);
    g.pos[0]+=(g.target[0]-g.pos[0])*a;g.pos[1]+=(g.target[1]-g.pos[1])*a;
    g.vel=[(g.pos[0]-old[0])/dt,(g.pos[1]-old[1])/dt];
    spec.circles.forEach(([cx,cy,height],i)=>{
      const wander=g.wander[i];
      if(key==='ba'&&!moving){
        wander.time-=dt;
        if(wander.time<=0){
          wander.walking=!wander.walking;
          if(wander.walking){wander.target=clamp(wander.offset+(Math.random()<.5?-1:1)*rand(.06,.15),-.15,.15);wander.time=rand(2,4);}
          else {wander.time=rand(1,3);}
        }
        wander.offset+=(wander.target-wander.offset)*smooth(dt,.9);
      }
      const scale=key==='sq'?g.spread:1-.1*g.gather;
      const center=moving?g.pos:spec.home;
      let bx=center[0]+cx*scale+(key==='ba'&&!moving?wander.offset:0), by=center[1]+cy*scale;
      const lag=moving?(0.06+(i%5)*.035):0;
      const tx=bx-g.vel[0]*lag*g.motion,ty=by-g.vel[1]*lag*g.motion;
      let tau=.38;
      if(moving&&key==='ba'){
        const ds=g.members.map(p=>dist(p,tip)), lo=Math.min(...ds),hi=Math.max(...ds);
        tau=.28*(1+(ds[i]-lo)/Math.max(1e-6,hi-lo));
      }else if(moving&&g.motion>.02)tau=.10+(i%5)*.045;
      const p=g.members[i], f=smooth(dt,tau);
      p[0]+=(tx-p[0])*f;p[1]+=(ty-p[1])*f;
      const offset=dist(p,[bx,by]);
      if(moving&&g.motion>.02&&offset>.75){p[0]=bx+(p[0]-bx)*.75/offset;p[1]=by+(p[1]-by)*.75/offset;}
      const [w,h]=memberSize(key,i,height);
      const bounds=key==='ba'?config.crowdBounds:[-2.18,2.18,-1.42,1.42];
      p[0]=clamp(p[0],bounds[0]+w/2,bounds[1]-w/2);
      p[1]=clamp(p[1],bounds[2]+h/2,bounds[3]-h/2);
    });
    const goal=moving?.28*(1+1.5*g.audioMotion):.28;
    g.gain+=(goal-g.gain)*smooth(dt,goal>g.gain?.08:.23);
  }
}
function scatterBirds(palmX){
  birdPhase='out';birdTimer=0;birdPeak=.65;
  birds.forEach((b,i)=>{const d=b.pos[0]-palmX;b.velocity=[(d<0?-1:1)*(1.2+i*.22),.55+(i%3)*.26];});
}
function burstCloud(i,c){
  for(let j=0;j<4;j++){
    const angle=rand(0,Math.PI*2),speed=rand(.35,1.1);
    fragments.push({x:c.x,y:c.y,vx:Math.cos(angle)*speed,vy:Math.sin(angle)*speed,width:c.width*rand(.18,.30),asset:c.asset,life:.5});
  }
  clouds[i]=null;windPeak=.45;
}
function updateSky(dt){
  clouds.forEach((c,i)=>{if(!c)return;c.x-=c.speed*dt;if(c.x+c.width/2 < -3.65)clouds[i]=makeCloud(i,3.65+c.width);});
  for(const h of hands){
    const palm=[0,5,9,13,17].reduce((p,i)=>[p[0]+h.world[i][0]/5,p[1]+h.world[i][1]/5],[0,0]);
    const prior=palmHistory.get(h.slot);
    if(h.label==='Closed_Fist'&&prior&&prior.openAge<.45&&!prior.latched){
      clouds.forEach((c,i)=>{if(c&&dist(palm,[c.x,c.y])<=.68)burstCloud(i,c);});
      prior.latched=true;
    }
    if(h.label==='Open_Palm'&&prior&&prior.label==='Open_Palm'&&birdPhase==='idle'){
      const vx=(palm[0]-prior.palm[0])/dt;
      const home=config.groups.tr.home;
      if(Math.abs(vx)>=1.15&&Math.abs((palm[0]+prior.palm[0])/2-home[0])<=.72&&Math.abs(palm[1]-home[1])<=.72)scatterBirds(palm[0]);
    }
    if(h.label==='Open_Palm')palmHistory.set(h.slot,{label:h.label,palm,openAge:0,latched:false});
    else palmHistory.set(h.slot,{label:h.label,palm,openAge:(prior?.openAge??1)+dt,latched:prior?.latched??false});
  }
  for(const slot of [...palmHistory.keys()])if(!hands.some(h=>h.slot===slot))palmHistory.delete(slot);
  fragments.forEach(f=>{f.x+=f.vx*dt;f.y+=f.vy*dt;f.life-=dt;});
  fragments=fragments.filter(f=>f.life>0);
  clouds.forEach((c,i)=>{if(!c&&!fragments.some(f=>f.asset===i+1))clouds[i]=makeCloud(i,3.65+rand(.3,1));});
  if(birdPhase==='out'){
    for(const b of birds){b.pos[0]=clamp(b.pos[0]+b.velocity[0]*dt,-4.1,4.1);b.pos[1]=Math.min(2,b.pos[1]+b.velocity[1]*dt);}
    if(birds.every(b=>Math.abs(b.pos[0])>=4.1)){birdPhase='hidden';birdTimer=0;}
  } else if(birdPhase==='hidden'){
    birdTimer+=dt;if(birdTimer>=7){birdPhase='fade';birdTimer=0;for(const b of birds){b.pos=[...b.home];b.hop=[0,0];b.goal=[0,0];}}
  } else if(birdPhase==='fade'){
    birdTimer+=dt;if(birdTimer>=2)birdPhase='idle';
  } else for(const b of birds){
    b.pause-=dt;if(b.pause<=0){b.goal=[rand(-.11,.11),rand(0,.11)];b.pause=rand(.7,2.4);}
    b.hop[0]+=(b.goal[0]-b.hop[0])*smooth(dt,.22);b.hop[1]+=(b.goal[1]-b.hop[1])*smooth(dt,.22);
    b.pos=[b.home[0]+b.hop[0],b.home[1]+b.hop[1]];
  }
  windPeak=Math.max(0,windPeak-dt);birdPeak=Math.max(0,birdPeak-dt);
}
function mockHand(x,y,label){
  const p=world(x,y), points=Array.from({length:21},()=>[p[0],p[1],0]);
  points[8]=[...p,0];return {slot:0,label,world:points,pointer:label==='Pointing_Up'};
}
function detect(){
  if(mode!=='camera'||!recognizer||video.readyState<2||video.currentTime===lastVideoTime)return;
  lastVideoTime=video.currentTime;
  const result=recognizer.recognizeForVideo(video,performance.now());
  hands=(result.landmarks||[]).map((landmarks,i)=>({
    slot:i,label:result.gestures?.[i]?.[0]?.categoryName||'None',
    world:landmarks.map(p=>[(.5-p.x)*4.65,(.5-p.y)*2.63,-p.z*1.7])
  }));
  setStatus(hands.length?`检测到 ${hands.length} 只手`:'等待手势');
}
function frame(now){
  const dt=clamp((now-last)/1000,1/240,.1);last=now;
  try{
    if(mode==='camera')detect();
    if(mode==='mouse')hands=mouse.down?[mockHand(mouse.x,mouse.y,mouse.gesture)]:[];
    updateGroups(dt);updateSky(dt);updateAudio(dt);render();
  }catch(e){setStatus(`运行错误：${e.message}`);console.error(e);}
  requestAnimationFrame(frame);
}
async function initAudio(){
  if(audioContext){await audioContext.resume();return;}
  audioContext=new AudioContext();
  const master=audioContext.createGain();master.gain.value=.78;master.connect(audioContext.destination);
  for(const [key,file] of Object.entries({sq:'leaves.mp3',ci:'wind.mp3',tr:'birds.mp3',ba:'crowd.mp3'})){
    const el=new Audio(`./assets/${file}`);el.loop=true;el.preload='auto';
    const source=audioContext.createMediaElementSource(el),gain=audioContext.createGain();gain.gain.value=key==='ci'?0:.28;
    source.connect(gain).connect(master);tracks[key]={el,gain,level:gain.gain.value};
    await el.play().catch(e=>console.warn(file,e));
  }
}
function updateAudio(dt){
  if(!audioContext)return;
  const goals={sq:groups.sq.gain,ba:groups.ba.gain,ci:windPeak>0?.70:0,tr:birdPeak>0?.70:.28};
  for(const [key,t] of Object.entries(tracks)){
    const target=muted?0:goals[key];
    t.level+=(target-t.level)*smooth(dt,target>t.level?.06:key==='ci'?1.35:1.2);
    t.gain.gain.setTargetAtTime(t.level,audioContext.currentTime,.03);
  }
}
function canvasPoint(event){const rect=canvas.getBoundingClientRect();return [(event.clientX-rect.left)*W/rect.width,(event.clientY-rect.top)*H/rect.height];}
canvas.addEventListener('pointerdown',e=>{if(mode!=='mouse')return;canvas.setPointerCapture(e.pointerId);[mouse.x,mouse.y]=canvasPoint(e);mouse.down=true;mouse.gesture=e.shiftKey?'Open_Palm':'Pointing_Up';});
canvas.addEventListener('pointermove',e=>{if(mode!=='mouse')return;[mouse.x,mouse.y]=canvasPoint(e);mouse.gesture=e.shiftKey?'Open_Palm':'Pointing_Up';});
canvas.addEventListener('pointerup',e=>{if(mode!=='mouse')return;mouse.down=false;});
canvas.addEventListener('pointercancel',()=>{mouse.down=false;});
window.addEventListener('keydown',e=>{if(mode!=='mouse')return;if(e.key==='Shift')mouse.gesture='Open_Palm';if(e.key.toLowerCase()==='f'&&mouse.down)mouse.gesture='Closed_Fist';});
window.addEventListener('keyup',e=>{if(mode!=='mouse')return;if(e.key==='Shift'||e.key.toLowerCase()==='f')mouse.gesture='Pointing_Up';});
soundButton.addEventListener('click',async()=>{muted=!muted;soundButton.classList.toggle('muted',muted);soundButton.setAttribute('aria-label',muted?'开启声音':'静音');if(!muted)await initAudio();});
document.querySelector('#demoButton').addEventListener('click',async()=>{mode='mouse';intro.hidden=true;setStatus('鼠标模式 · 按住拖动，Shift 挥手，F 握拳');await initAudio();});
document.querySelector('#startButton').addEventListener('click',async()=>{
  const button=document.querySelector('#startButton');button.disabled=true;setStatus('正在启动摄像头与手势识别…');
  try{
    if(!navigator.mediaDevices?.getUserMedia)throw new Error('需要 HTTPS 或 localhost 才能访问摄像头');
    const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'user',width:{ideal:640},height:{ideal:480}},audio:false});
    video.srcObject=stream;await video.play();cameraWrap.hidden=false;
    const {FilesetResolver,GestureRecognizer}=await import('./vendor/vision_bundle.js');
    const vision=await FilesetResolver.forVisionTasks('./vendor/wasm');
    recognizer=await GestureRecognizer.createFromOptions(vision,{baseOptions:{modelAssetPath:'./assets/gesture_recognizer.task',delegate:'CPU'},runningMode:'VIDEO',numHands:2});
    await initAudio();mode='camera';intro.hidden=true;setStatus('摄像头已开启 · 等待手势');
  }catch(e){setStatus(`启动失败：${e.message}`);console.error(e);button.disabled=false;}
});
async function boot(){
  try{
    config=await (await fetch('./config.json')).json();
    const names=['background_paper_grass_trunk_raised.png'];
    for(const [prefix,n] of [['leaf',5],['crowd_person',9],['bird',4],['cloud',4]])for(let i=1;i<=n;i++)names.push(`${prefix}_${String(i).padStart(2,'0')}.png`);
    await Promise.all(names.map(loadImage));makeGroups();makeSky();
    window.__gestureDebug={snapshot:()=>({leaf:groups.sq.members[0].slice(),crowd:groups.ba.members[0].slice(),
      tracks:Object.fromEntries(Object.entries(tracks).map(([key,track])=>[key,track.el.paused]))}),
      leafScreen:()=>screen(...groups.sq.members[0])};
    setStatus('准备就绪');requestAnimationFrame(frame);
  }catch(e){setStatus(`素材载入失败：${e.message}`);console.error(e);}
}
boot();
