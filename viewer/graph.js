"use strict";
const $ = id => document.getElementById(id);
const projects = JSON.parse($("payload").textContent);
const colors = {entity:"#8c9aff",field:"#6ed9d3",source:"#ffbf78",decision:"#e798ed",objective:"#ff8f92",task:"#9ed580"};
const types = {entity:"지식",field:"속성",source:"출처",decision:"결정",objective:"목표",task:"업무"};
const icons = {
  play:"M6 4 20 12 6 20Z",pause:"M8 5V19M16 5V19",
  search:"M20 20l-5-5 M17 10A7 7 0 1 1 3 10a7 7 0 1 1 14 0",
  help:"M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 5 2c-1 1-2 1-2 3M12 17v.2",
  full:"M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6",
  panel:"M3 4h18v16H3z M14 4v16",down:"m6 9 6 6 6-6",right:"m9 6 6 6-6 6",
  back:"M20 12H4m7 7-7-7 7-7",close:"M5 5l14 14M19 5 5 19",
  plus:"M5 12h14m-7-7v14",minus:"M5 12h14",
  fit:"M3 8V4h5m8 0h5v4m0 8v4h-5m-8 0H3v-4M8 12a4 4 0 1 0 8 0 4 4 0 1 0-8 0",
  home:"M3 10a9 9 0 1 1 2 8M3 4v6h6",
  focus:"M2 12h4m12 0h4M12 2v4m0 12v4M4 12a8 8 0 1 1 16 0 8 8 0 1 1-16 0M12 11v2",
  impact:"M3 12h5m0 0C13 12 9 5 17 5h4m-4-4 4 4-4 4M8 12c5 0 1 7 9 7h4m-4 4 4-4-4-4"
};
function icon(k, size=17){
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  const path=document.createElementNS(svg.namespaceURI,"path");
  Object.entries({width:size,height:size,viewBox:"0 0 24 24",fill:"none",stroke:"currentColor",
    "stroke-width":1.65,"stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":true})
    .forEach(([key,value])=>svg.setAttribute(key,value));
  path.setAttribute("d",icons[k]); svg.append(path); return svg;
}
document.querySelectorAll("[data-i]").forEach(n=>n.append(icon(n.dataset.i)));
function el(tag,cls,text){
  const node=document.createElement(tag);
  if(cls) node.className=cls;
  if(text!=null) node.textContent=text;
  return node;
}
function dot(kind){
  const mark=el("span","dot");
  mark.style.setProperty("--c",colors[kind]);
  return mark;
}
function value(n){
  if(n.value===undefined) return "";
  const v=Array.isArray(n.value)?n.value.join(", "):typeof n.value==="boolean"?(n.value?"예":"아니요"):String(n.value);
  return n.unit?v+" "+n.unit:v;
}

const canvas=$("map"), ctx=canvas.getContext("2d"), mobile=matchMedia("(max-width:760px)");
let nodes,edges,index,project,selected,hover,historyIds,kindFilter,mode,coords=[];
let W=1,H=1,yaw=0,pitch=0,zoom=1,offsetX=0,offsetY=0,flat=false,frame=0;
let displayed=new Set(),affected=new Set(),neighbors=new Set();
const clamp=(x,lo,hi)=>Math.min(hi,Math.max(lo,x));
const radius={entity:13,field:5,source:8.5,objective:11,task:8,decision:9};

// Match screen distances to shortest paths. Nearby nodes form legible clusters
// before adding depth, without storing coordinates in the knowledge records.
function layout(){
  const n=nodes.length, at=new Map(nodes.map((p,i)=>[p,i]));
  const adjacency=nodes.map(()=>[]);
  for(const {a,b} of edges){adjacency[at.get(a)].push(at.get(b));adjacency[at.get(b)].push(at.get(a));}
  const dist=n<=160?nodes.map((p,i)=>{
    const row=new Uint16Array(n),queue=[i];
    for(const k of queue)for(const j of adjacency[k])if(j!==i&&!row[j]){
      row[j]=row[k]+1;queue.push(j);
    }
    return row;
  }):null;
  let best=Infinity,places;
  for(let trial=0;trial<(n<56?9:1);trial++){
    const pos=nodes.map((p,i)=>{
      const angle=i*(2.4+trial*.733);
      return {x:Math.cos(angle)*Math.sqrt(i+1)*69,y:Math.sin(angle)*Math.sqrt(i+1)*52};
    });
    if(!dist){places=pos;break;}
    let cost=0;
    for(let step=0;step<115;step++){
      cost=0;
      const rate=.15*(1-step/120);
      for(let i=0;i<n;i++)for(let j=0;j<i;j++){
        const a=pos[i],b=pos[j],x=a.x-b.x,y=a.y-b.y;
        const d=Math.hypot(x,y)||.01,hops=dist[i][j];
        const target=hops?94*Math.pow(hops,.82):Math.max(295,Math.sqrt(n)*82);
        const error=d-target, weight=hops?1/Math.pow(hops,2.25):.025;
        const f=rate*error*weight/d;
        a.x-=x*f;a.y-=y*f;b.x+=x*f;b.y+=y*f;
        cost+=error*error*weight+(d<53?(53-d)**2*28:0);
      }
    }
    if(cost<best){places=pos;best=cost;}
  }
  const cx=places.reduce((s,v)=>s+v.x,0)/(n||1),cy=places.reduce((s,v)=>s+v.y,0)/(n||1);
  let xx=0,yy=0,xy=0;
  for(const p of places){p.x-=cx;p.y-=cy;xx+=p.x*p.x;yy+=p.y*p.y;xy+=p.x*p.y;}
  const t=.5*Math.atan2(2*xy,xx-yy);
  nodes.forEach((p,i)=>{
    const {x,y}=places[i];
    p.x=x*Math.cos(t)+y*Math.sin(t);p.y=-x*Math.sin(t)+y*Math.cos(t);
    p.z=Math.sin(i*3.714+1)*113;
  });
}
function rotate(p){
  const x0=H>W*1.15?-p.y:p.x,y0=H>W*1.15?p.x:p.y;
  if(flat) return {x:x0,y:y0,z:0};
  const x=x0*Math.cos(yaw)+p.z*Math.sin(yaw), z=p.z*Math.cos(yaw)-x0*Math.sin(yaw);
  return {x,y:y0*Math.cos(pitch)-z*Math.sin(pitch),z:z*Math.cos(pitch)+y0*Math.sin(pitch)};
}
let scale=1,depth=1;
function projection(p){
  const q=rotate(p),f=1/(1-.38*q.z/depth);
  return {...q,x:q.x*f*scale*zoom+W/2+offsetX,y:q.y*f*scale*zoom+H/2+offsetY,
    r:(radius[p.kind]+(p===selected?2:0))*f*clamp(Math.sqrt(zoom),.72,1.7),f,p};
}
function fit(reset=false){
  if(reset){yaw=0;pitch=0;}
  zoom=1; offsetX=offsetY=0;
  const list=nodes.filter(n=>displayed.has(n.id));
  if(!list.length){draw();return;}
  let x0=Infinity,x1=-Infinity,y0=Infinity,y1=-Infinity;
  for(const a of list){
    const v=rotate(a),s=1/(1-.38*v.z/depth);
    x0=Math.min(x0,v.x*s);x1=Math.max(x1,v.x*s);y0=Math.min(y0,v.y*s);y1=Math.max(y1,v.y*s);
  }
  const top=$("bar").offsetHeight+65+(mode?45:0),bottom=mobile.matches?159:112;
  scale=clamp(Math.min((W-Math.min(174,W*.34))/Math.max(x1-x0,1),
    Math.max(80,H-top-bottom)/Math.max(y1-y0,1)),.01,4);
  offsetX=-(x0+x1)*scale/2;offsetY=-(y0+y1)*scale/2+(top-bottom)/2;
  draw();
}
function resize(){
  W=canvas.clientWidth; H=canvas.clientHeight;
  const dpr=Math.min(devicePixelRatio,2);
  canvas.width=Math.round(W*dpr);canvas.height=Math.round(H*dpr);ctx.setTransform(dpr,0,0,dpr,0,0);
  fit();
}
let spinning=false,lastTime=0;
function spin(active){
  spinning=active;
  $("spin").setAttribute("aria-pressed",active);
  $("spin").replaceChildren(icon(active?"pause":"play",15));
  $("spin").title=active?"회전 멈추기":"자동 회전";
  lastTime=performance.now();draw();
}
function draw(){if(!frame) frame=requestAnimationFrame(paint);}
function circle(x,y,r,fill,stroke){
  ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);
  if(fill){ctx.fillStyle=fill;ctx.fill();}
  if(stroke){ctx.strokeStyle=stroke;ctx.stroke();}
}
function paint(time){
  if(spinning){
    yaw+=Math.min(50,time-lastTime)*.00023;
    lastTime=time;
  }
  frame=0; if(spinning)draw(); ctx.clearRect(0,0,W,H);
  $("zoom").textContent=Math.round(zoom*100)+"%";
  coords=nodes.filter(n=>displayed.has(n.id)).map(projection).sort((a,b)=>a.z-b.z);
  const screen=new Map(coords.map(v=>[v.p,v])),focus=hover||selected;
  let count=0;
  for(const {a,b} of edges){
    const v=screen.get(a),w=screen.get(b);if(!v||!w) continue;
    count++;
    const lit=focus===a||focus===b;
    const x=w.x-v.x,y=w.y-v.y,len=Math.hypot(x,y)||1;
    const color=lit?"#adbaff":colors[b.kind];
    const grad=ctx.createLinearGradient(v.x,v.y,w.x,w.y);
    grad.addColorStop(0,lit?"#a5b4ffcc":colors[a.kind]+"58");grad.addColorStop(1,color+(lit?"ca":"67"));
    ctx.strokeStyle=grad;ctx.lineWidth=lit?1.65:1;
    ctx.beginPath();ctx.moveTo(v.x,v.y);ctx.lineTo(w.x,w.y);ctx.stroke();
    if(len>w.r+v.r+25){
      ctx.save();ctx.translate(w.x-(w.r+7)*x/len,w.y-(w.r+7)*y/len);
      ctx.rotate(Math.atan2(y,x));ctx.fillStyle=color+(lit?"e0":"95");
      ctx.beginPath();ctx.moveTo(0,0);ctx.lineTo(-6,2.6);ctx.lineTo(-6,-2.6);ctx.fill();ctx.restore();
    }
  }
  $("stats").textContent=coords.length+" 노드  ·  "+count+" 연결";
  ctx.lineWidth=1;
  for(const {x,y,p,r,f} of coords){
    const col=colors[p.kind],active=p===focus||p===selected;
    ctx.globalAlpha=clamp(f*.99,.66,1);
    const glow=ctx.createRadialGradient(x,y,0,x,y,r*3.2);
    glow.addColorStop(0,col+(active?"55":"33"));glow.addColorStop(1,col+"00");
    circle(x,y,r*3.2,glow);
    if(active){circle(x,y,r+6,col+"19",col);circle(x,y,r+10,null,col+"43");}
    const fill=ctx.createRadialGradient(x-r*.28,y-r*.4,0,x,y,r);
    fill.addColorStop(0,"#f6fdff");fill.addColorStop(.37,col);fill.addColorStop(.82,col+"eb");fill.addColorStop(1,col+"8c");
    circle(x,y,r,fill,col+"ca");
  }
  ctx.globalAlpha=1;
  const used=coords.map(({x,y,r})=>[x-r-3,y-r-3,x+r+3,y+r+3]);
  const priority=a=>(a.p===focus?50:a.p===selected?40:0)+radius[a.p.kind]+a.f;
  ctx.textAlign="center";ctx.textBaseline="middle";ctx.lineJoin="round";
  for(const v of [...coords].sort((a,b)=>priority(b)-priority(a))){
    const {x,y,r,p}=v;
    const hot=p===focus||p===selected,major=p.kind==="entity";
    const size=(major?14:p.kind==="field"?11.5:12.5)+(hot?1:0);
    const limit=mobile.matches?9:16;
    const label=p.short|| (p.title.length>limit?p.title.slice(0,limit)+"…":p.title);
    ctx.font=(major||hot?"600 ":"450 ")+size+"px Inter, 'Segoe UI', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif";
    const width=ctx.measureText(label).width+10,half=width/2;
    const dist=r+(hot?24:15);
    let position;
    for(let [cx,cy] of [[x,y+dist],[x,y-dist],[x+half+r+5,y],[x-half-r-5,y]]){
      cx=clamp(cx,half+4,W-half-4);
      const box=[cx-half,cy-10,cx+half,cy+10];
      if(!hot&&used.some(b=>b[2]>box[0]&&b[0]<box[2]&&b[3]>box[1]&&b[1]<box[3]))continue;
      position=[cx,cy];used.push(box);v.label=box;break;
    }
    if(!position||x<-r||x>W+r||y<-r||y>H+r)continue;
    ctx.strokeStyle="#0c101bfa";ctx.lineWidth=4;ctx.strokeText(label,...position);
    ctx.fillStyle=hot?"#ffffff":major?"#e4e8ff":p.kind==="field"?"#a9babf":"#d2d9e6";
    ctx.fillText(label,...position);
  }
  if(!flat&&!mobile.matches&&W>650){
    ctx.lineWidth=1.5;ctx.font="10px monospace";
    const cx=W-65,cy=H-63;
    for(const [x,y,z,c] of [[1,0,0,"#e68f9d"],[0,-1,0,"#64d6bd"],[0,0,1,"#869dff"]]){
      const v=rotate({x,y,z}),dx=cx+25*v.x,dy=cy+25*v.y;
      ctx.beginPath();ctx.moveTo(cx,cy);ctx.lineTo(dx,dy);ctx.strokeStyle=c;ctx.stroke();
      circle(dx,dy,2.5,c);ctx.fillStyle=c;ctx.fillText(x?"X":y?"Y":"Z",dx+7,dy-6);
    }
  }
}

function update(){
  const id=selected?.id;
  neighbors=new Set([id]);
  for(const {a,b} of edges){
    if(a.id===id)neighbors.add(b.id);
    if(b.id===id)neighbors.add(a.id);
  }
  affected=new Set([id]);
  if(selected?.kind==="entity"){
    for(const n of nodes)if(n.id.startsWith(id+"."))affected.add(n.id);
  }
  for(const ref of affected)for(const next of project.forward.get(ref)||[])affected.add(next);
  displayed=new Set(nodes.filter(n=>kindFilter.has(n.kind)&&(!mode||
    (mode==="impact"?affected:neighbors).has(n.id))).map(n=>n.id));
  for(const b of $("filters").children)b.setAttribute("aria-pressed",kindFilter.has(b.dataset.kind));
  $("note").hidden=!mode && nodes.length>0;
  $("note").textContent=nodes.length?(mode==="impact"?"변경 영향":"직접 연결")+" · "+selected?.title+"   ×":"등록된 노드가 없습니다";
  $("back").disabled=!historyIds.length;
  draw();
}
function detail(){
  const d=$("detail");d.replaceChildren();d.scrollTop=0;
  if(!selected){d.append(el("p","","표시할 노드가 없습니다."));return;}
  const p=selected,meta=el("div","meta");
  meta.style.setProperty("--c",colors[p.kind]);meta.append(dot(p.kind),types[p.kind],el("small","",p.id));
  d.append(meta,el("h2","",p.title));
  if(p.text)d.append(el("div","body "+p.kind,p.text));
  const dl=el("dl");
  function add(k,v){if(v)dl.append(el("dt","",k),el("dd","",v));}
  add("유형",p.type);add("기준일",p.date);add("기한",p.due);add("값",value(p));add("상태",p.state?(p.state==="closed"?"닫힘":"열림"):null);
  add("미등록 참조",p.missing?.join(", "));if(dl.children.length)d.append(dl);

  const actions=el("div","actions");d.append(actions);
  for(const [k,t,i] of [["local","직접 연결","focus"],["impact","변경 영향","impact"]]){
    const b=el("button"); b.append(icon(i,15),t);b.setAttribute("aria-pressed",mode===k);
    b.onclick=()=>setMode(k);actions.append(b);
  }
  function section(title,count){
    const box=el("section"),h=el("h3","",title);
    if(count!=null)h.append(el("small","",count));
    box.append(h);d.append(box);return box;
  }
  function row(box,other,reason){
    const b=el("button","row");
    b.title=other.title+" · "+other.id+" · "+reason;
    b.append(dot(other.kind),el("span","",other.title),el("small","",reason),icon("right",13));
    b.onclick=()=>choose(other,true);box.append(b);
  }
  const pairs=edges.filter(e=>e.a===p||e.b===p);
  const attrs=pairs.filter(e=>e.b.kind==="field"&&e.a===p);
  if(attrs.length){
    const box=section("속성",attrs.length);
    for(const e of attrs)row(box,e.b,value(e.b));
  }
  const other=pairs.filter(e=>!attrs.includes(e));
  if(other.length){
    const box=section("연결된 노드",other.length);
    for(const {a,b,label} of other){
      const next=a===p?b:a,button=el("button","relation");
      const endpoint=n=>el("span",n===p?"current":"neighbor",n.title);
      const path=el("span","path");
      path.append(endpoint(a),el("span","arrow","→"),endpoint(b));
      button.title=a.title+" → "+b.title+" · "+label+" · "+next.id+" 열기";
      button.setAttribute("aria-label",a.title+"에서 "+b.title+" 방향, "+label+". "+next.title+" 열기");
      button.append(path,el("small","",label));
      button.onclick=()=>choose(next,true);
      box.append(button);
    }
  }
  if(mode==="impact"){
    const tasks=nodes.filter(n=>n.kind==="task"&&affected.has(n.id)&&n!==p);
    const box=section("검토 후보 업무",tasks.length);
    for(const n of tasks)row(box,n,n.id);
    if(!tasks.length)box.append(el("p","",nodes.some(n=>n.kind==="task")?"연결된 열린 업무가 없습니다.":"이 스냅샷에는 업무가 없습니다."));
  }
  if(p.confidence)section("확신 근거").append(el("p","",p.confidence));
  if(project.sample)d.append(el("p","","예제 데이터 · 결정과 업무는 가상 기록입니다."));
  const m=$("mobile");m.hidden=false;m.replaceChildren(dot(p.kind),el("span","",p.title),icon("right"));
}
function showPanel(show){
  $("panel").hidden=!show;$("open").hidden=show;
}
function setMode(k){
  spin(false);mode=k===mode?null:k;
  if(mode)kindFilter=new Set(Object.keys(types));
  if(mobile.matches)showPanel(false);
  update(); detail(); fit();
}
function center(p){
  const v=projection(p);offsetX+=W/2-v.x;offsetY+=H/2-v.y;draw();
}
function choose(p,move=false,remember=true){
  if(!p)return;
  if(remember&&selected&&p!==selected)historyIds.push(selected.id);
  spin(false);selected=p;kindFilter.add(p.kind);hover=null;
  showPanel(true);update();detail();
  if(mode)fit();else if(move)center(p);
}
function reset(){
  spin(false);mode=null;kindFilter=new Set(Object.keys(types));hover=null;
  update();detail();fit(true);
}
function loadProject(n){
  project=projects[n];nodes=project.nodes;index=new Map(nodes.map(v=>[v.id,v]));
  edges=project.links.map(([a,b,label])=>({a:index.get(a),b:index.get(b),label}));
  project.forward=new Map();
  for(const [key,refs] of Object.entries(project.dependencies)){
    for(const ref of refs){
      if(!project.forward.has(ref))project.forward.set(ref,[]);
      project.forward.get(ref).push(key);
    }
  }
  for(const node of nodes)node.degree=0;
  for(const e of edges){e.a.degree++;e.b.degree++;}
  selected=nodes.filter(n=>n.kind==="entity").sort((a,b)=>b.degree-a.degree)[0]||nodes[0];
  historyIds=[];layout();depth=1;
  for(const p of nodes)depth=Math.max(depth,Math.hypot(p.x,p.y,p.z));
  const filters=$("filters");filters.replaceChildren();
  for(const [k,name] of Object.entries(types)){
    const count=nodes.filter(n=>n.kind===k).length;
    if(!count)continue;
    const b=el("button");b.dataset.kind=k;b.title=name+" 표시 전환";
    b.append(dot(k),name,el("small","",count));filters.append(b);
    b.onclick=()=>{
      const last=displayed.size&&nodes.every(n=>!displayed.has(n.id)||n.kind===k);
      if(kindFilter.has(k)){
        if(last){reset();return;}
        kindFilter.delete(k);
      }else kindFilter.add(k);
      update();fit();
    };
  }
  $("query").value="";$("hits").hidden=true;
  showPanel(!mobile.matches);reset();resize();
}
function setView(isFlat){
  spin(false);$("spin").disabled=isFlat;flat=isFlat;$("space").setAttribute("aria-pressed",!flat);$("flat").setAttribute("aria-pressed",flat);
  fit(true);
}
function magnify(f,x=W/2,y=H/2){
  const next=clamp(zoom*f,.18,5);
  offsetX=(offsetX+W/2-x)*next/zoom+x-W/2;
  offsetY=(offsetY+H/2-y)*next/zoom+y-H/2;
  zoom=next;draw();
}
function at(x,y){
  let closest, min=Infinity;
  for(const v of coords){
    const d=Math.hypot(x-v.x,y-v.y);
    if(d<Math.max(v.r+5,13)&&d<min){closest=v.p;min=d;}
  }
  return closest||coords.find(({label:b})=>b&&x>=b[0]&&y>=b[1]&&x<=b[2]&&y<=b[3])?.p;
}
const touches=new Map();
let dragged=false,origin;
canvas.onpointerdown=e=>{
  if(e.button>1)return;
  spin(false);canvas.setPointerCapture(e.pointerId);canvas.style.cursor="grabbing";hover=null;
  origin=[e.offsetX,e.offsetY];touches.set(e.pointerId,origin);dragged=touches.size>1;
};
canvas.onpointermove=e=>{
  const x=e.offsetX,y=e.offsetY,prev=touches.get(e.pointerId);
  if(!prev){
    hover=at(x,y);canvas.style.cursor=hover?"pointer":"grab";
    canvas.title=hover?hover.title+" · "+hover.id:"";draw();return;
  }
  if(!dragged&&Math.hypot(x-origin[0],y-origin[1])<4)return;
  dragged=true;
  const dx=x-prev[0],dy=y-prev[1];
  if(touches.size===2){
    const [u,v]=[...touches.values()].find(t=>t!==prev);
    const ratio=Math.hypot(x-u,y-v)/Math.max(1,Math.hypot(prev[0]-u,prev[1]-v));
    offsetX+=dx/2;offsetY+=dy/2;magnify(ratio,(x+u)/2,(y+v)/2);
  }else if(flat||e.shiftKey||e.buttons===4){
    offsetX+=dx;offsetY+=dy;
  }else{yaw+=dx*.007;pitch-=dy*.007;}
  touches.set(e.pointerId,[x,y]);draw();
};
canvas.onpointerup=e=>{
  if(!touches.delete(e.pointerId))return;
  canvas.style.cursor="grab";
  if(!dragged&&!touches.size){
    const p=at(e.offsetX,e.offsetY);if(p)choose(p);
  }
};
canvas.onpointercancel=e=>{touches.delete(e.pointerId);dragged=true;};
canvas.onpointerleave=()=>{hover=null;draw();};
canvas.ondblclick=e=>{const p=at(e.offsetX,e.offsetY);if(p){zoom=Math.max(1.3,zoom);center(p);}};
canvas.addEventListener("wheel",e=>{
  e.preventDefault();magnify(Math.exp(-clamp(e.deltaY*(e.deltaMode?18:1),-180,180)*.0016),e.offsetX,e.offsetY);
},{passive:false});

const query=$("query"),hits=$("hits");
let active=0;
function results(){
  const text=query.value.trim().toLocaleLowerCase();
  hits.replaceChildren();hits.hidden=false;active=0;
  const matches=nodes.filter(n=>[n.title,n.short,n.id,n.type,value(n)].join(" ").toLocaleLowerCase().includes(text));
  for(const p of matches){
    const b=el("button");b.append(dot(p.kind),el("span","",p.title),el("small","",p.id));
    b.onclick=()=>{query.value="";hits.hidden=true;query.blur();mode=null;choose(p,true);};hits.append(b);
  }
  hits.querySelector("button")?.classList.add("active");
  if(!matches.length)hits.append(el("p","","일치하는 노드가 없습니다."));
}
query.oninput=results; query.onfocus=results;
query.onkeydown=e=>{
  if(e.isComposing)return;
  const items=hits.querySelectorAll("button");if(!items.length)return;
  if(e.key==="Enter"){e.preventDefault();items[active].click();}
  if(["ArrowDown","ArrowUp"].includes(e.key)){
    e.preventDefault();items[active].classList.remove("active");
    active=(active+items.length+(e.key==="ArrowDown"?1:-1))%items.length;
    items[active].classList.add("active");items[active].scrollIntoView({block:"nearest"});
  }
};
document.addEventListener("pointerdown",e=>{if(!e.target.closest(".search"))hits.hidden=true;});
document.addEventListener("keydown",e=>{
  if($("manual").open||e.ctrlKey||e.altKey||e.metaKey)return;
  if(e.key==="Escape"){
    if(!hits.hidden){hits.hidden=true;query.blur();}
    else if(mode)setMode(null);
    else showPanel(false);
    return;
  }
  if(e.target===query||e.target===$("project"))return;
  if(e.key==="/"){e.preventDefault();query.focus();}
  if(e.key.toLowerCase()==="r")reset();
  if(e.key.toLowerCase()==="f")fit();
  if(["+","="].includes(e.key))magnify(1.2);
  if(e.key==="-")magnify(1/1.2);
  if(e.target===canvas&&e.key.startsWith("Arrow")){
    const dx=+(e.key==="ArrowRight")-+(e.key==="ArrowLeft");
    const dy=+(e.key==="ArrowDown")-+(e.key==="ArrowUp");
    if(flat){offsetX+=dx*20;offsetY+=dy*20;}else{yaw+=dx*.1;pitch-=dy*.1;}
    e.preventDefault();draw();
  }
});
$("help").onclick=()=>$("manual").showModal();
$("full").hidden=!document.fullscreenEnabled;
$("full").onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen();
$("spin").onclick=()=>spin(!spinning);
$("flat").onclick=()=>setView(true);$("space").onclick=()=>setView(false);
$("minus").onclick=()=>magnify(1/1.2);$("plus").onclick=()=>magnify(1.2);
$("fit").onclick=()=>fit();$("home").onclick=reset;$("zoom").onclick=()=>magnify(1/zoom);
$("close").onclick=()=>showPanel(false);
$("open").onclick=$("mobile").onclick=()=>showPanel(true);
$("back").onclick=()=>choose(index.get(historyIds.pop()),true,false);
$("note").onclick=()=>setMode(null);
projects.forEach((p,i)=>$("project").add(new Option(p.name+(p.sample?" · 예제":""),i)));
$("project").onchange=e=>loadProject(+e.target.value);
mobile.addEventListener("change",()=>showPanel(!mobile.matches));
loadProject(0);
new ResizeObserver(resize).observe(canvas);
