'use strict';
// LEGACY_KEY·LEGACY_SCHEMA: 예전 브라우저 저장·백업 파일을 알아보기 위한 값입니다. 지명이 아니며, 바꾸면 옛 백업을 못 읽으므로 값을 고치지 마세요.
const $=id=>document.getElementById(id), LEGACY_KEY='geoje-jungang-cctv-v2', ROOF=99, SCHEMA='campusview-v3', LEGACY_SCHEMA='geoje-jungang-v2', readSeed=()=>(window.CAMPUS_SEED||[]).map(c=>c&&c.f===5?{...c,f:99}:c), SEED=readSeed(), SCHOOL=Object.assign({name:'학교',shortName:'학교',sourceDate:'',floorCheck:[]},window.CAMPUS_SCHOOL||{});
function makeId(){const b=crypto.getRandomValues(new Uint8Array(16));b[6]=(b[6]&15)|64;b[8]=(b[8]&63)|128;return Array.from(b,v=>v.toString(16).padStart(2,'0')).join('')}
// 학교마다 다른 건물·통로 구조는 설정 데이터입니다. 서버가 학교 시드(schools/<학교>/seed.json)의 structure를 GET /api/state의
// defaultStructure로 내려 주고, 받기 전이거나 시드가 비어 있으면 최소 기본(건물 1개, 통로 0개)으로 동작합니다. 실제 구조는 서버 상태의 structure입니다.
const MINIMAL_STRUCTURE={buildings:[{id:'main',name:'본관',x:30,y:40,w:40,d:10,fs:[1],fill:'#E5EFFB'}],connections:[]};
// 이름(name)이 없는 예전 저장본(1.2.7 이전)을 보여 줄 때만 쓰는 표시 이름. 새 구조는 건물·통로의 name 필드를 씁니다.
const LEGACY_NAMES={A:'A동',B:'B동',C:'C동',D:'D동',hall:'강당동',BD:'B–D 연결통로',BC:'B–C 연결통로',BH:'B–강당 연결통로',HA:'강당–A 연결통로'};
// 옛 v2 자료는 지하가 이 두 동에만 한 층 있었습니다(upgradeState 전용).
const LEGACY_V2_BASEMENT_IDS=['B','D'];
const NAMES={outside:'실외',unknown:'미지정'};   // rebuildNames()가 건물·통로 name으로 채웁니다.
let BLDGS=JSON.parse(JSON.stringify(MINIMAL_STRUCTURE.buildings));
let CONNS=[];
rebuildNames();
const ROOMS={...SCHOOL.rooms};   // 관리자가 지도를 비웠으면(학교 설정 › 처음부터 다시 만들기) 비워서 school.js의 기본 실을 다시 그리지 않습니다.
const floorName=f=>f===null||f===undefined?'층 미확인':f<0?`지하${-f}층`:f===0?'지상·실외':f===ROOF?'옥상·출입구':f+'층';
// 층 번호: 지하 -1~-maxBasement, 지상 1~maxFloor, 옥상 99, 실외 0. 지하층 수는 건물마다 bf(0~maxBasement)로 정합니다.
// 상한은 서버(app/server/limits.py)가 정하고 GET /api/session의 floorLimits로 내려 줍니다. 받기 전 기본값은 서버 기본과 같습니다.
const DEFAULT_LIMITS={maxFloor:20,maxBasement:5,roof:99,outdoor:0,maxBuildings:100,maxConnections:300,maxInteriorKeys:1000};
let LIMITS={...DEFAULT_LIMITS};
const validFloor=f=>Number.isInteger(f)&&(f===0||f===ROOF||f>=-LIMITS.maxBasement&&f<=LIMITS.maxFloor);
const isFloorValue=v=>/^(0|-?[1-9]\d?)$/.test(String(v))&&validFloor(+v);
const floorRangeText=()=>`${LIMITS.maxBasement>0?`지하1층~지하${LIMITS.maxBasement}층, `:''}1층~${LIMITS.maxFloor}층`;
const bfOf=b=>Number.isInteger(b?.bf)?b.bf:0;
const basementList=b=>Array.from({length:bfOf(b)},(_,i)=>i-bfOf(b));
function basementsOf(id){return bfOf(BLDGS.find(b=>b.id===id))}
function partById(id){return [...BLDGS,...CONNS].find(b=>b.id===id)}
function levelZ(b,f){return f<0?f*21:f===ROOF?Math.max(...b.fs)*21:(f-1)*21}
// 엑셀·목록에서 쓰는 층 글자: 지하N층~지하1층, 1층~maxFloor층, 옥상, 실외.
const groundFloors=()=>Array.from({length:LIMITS.maxFloor},(_,i)=>i+1), basementFloors=()=>Array.from({length:LIMITS.maxBasement},(_,i)=>i-LIMITS.maxBasement);
const FLOOR_CHOICES=[...basementFloors(),...groundFloors(),ROOF,0];
const floorText=f=>f===null||f===undefined||f===''?'':f<0?`지하${-f}층`:f===0?'실외':f===ROOF?'옥상':f+'층';
const floorOptionsHtml=()=>FLOOR_CHOICES.map(f=>`<option value="${f}">${floorText(f)}</option>`).join('');
function applyFloorLimits(l){
 if(!l||typeof l!=='object')return;
 const n=(k,min,max)=>Number.isInteger(l[k])&&l[k]>=min&&l[k]<=max?l[k]:LIMITS[k];
 const next={...LIMITS,maxFloor:n('maxFloor',1,ROOF-1),maxBasement:n('maxBasement',0,20),maxBuildings:n('maxBuildings',1,1000),maxConnections:n('maxConnections',0,100000),maxInteriorKeys:n('maxInteriorKeys',1,100000)};
 if(Object.keys(next).every(k=>next[k]===LIMITS[k]))return;
 LIMITS=next;refreshFloorChoices();if(typeof render==='function'&&typeof BLDGS!=='undefined')try{render()}catch{}
}
function refreshFloorChoices(){
 FLOOR_CHOICES.length=0;FLOOR_CHOICES.push(...basementFloors(),...groundFloors(),ROOF,0);
 const fill=(id,html)=>{const el=document.getElementById(id);if(!el)return;const old=el.value;el.innerHTML=html;if([...el.options].some(o=>o.value===old))el.value=old};
 const nums=a=>a.map(n=>`<option value="${n}">${n}</option>`).join('');
 fill('layoutFirst',nums(groundFloors()));fill('layoutLast',nums(groundFloors()));
 fill('layoutBasement','<option value="0">없음</option>'+Array.from({length:LIMITS.maxBasement},(_,i)=>`<option value="${i+1}">지하 ${i+1}층까지</option>`).join(''));
 fill('recallFloor','<option value="">층 선택</option>'+[...basementFloors(),0,...groundFloors(),ROOF].map(f=>`<option value="${f}">${floorText(f)}</option>`).join(''));
 fill('cf','<option value="">층 미확인</option>'+[...basementFloors(),0,...groundFloors(),ROOF].map(f=>`<option value="${f}">${floorName(f)}</option>`).join(''));
 const lt=document.getElementById('floorLimitText');if(lt)lt.textContent=`지상 1~${LIMITS.maxFloor}층, 지하는 건물마다 0~${LIMITS.maxBasement}개 층까지`;
 for(const id of ['asF','dvF'])fill(id,'<option value="">-</option>'+floorOptionsHtml());
}
function floorFromText(v){const s=String(v??'').trim().toLowerCase().replace(/[\s*]/g,'');if(!s)return undefined;if(/^(옥상|rf|r|99)$/.test(s))return ROOF;if(/^(실외|외부|0)$/.test(s))return 0;if(s==='지하')return -1;let m=s.match(/^(?:지하|b)(\d{1,2})(?:층|f)?$/);if(m)return validFloor(-m[1])&&+m[1]>0?-m[1]:null;m=s.match(/^(-?\d{1,2})(?:층|f)?$/);return m&&validFloor(+m[1])?+m[1]:null}
function maxBasement(){return Math.max(0,...BLDGS.filter(b=>!b.deleted).map(bfOf))}
function upgradeState(d){if(!d||d.schema!==LEGACY_SCHEMA)return d;const o=JSON.parse(JSON.stringify(d));o.schema=SCHEMA;for(const c of Array.isArray(o.cameras)?o.cameras:[])if(c&&c.f===5)c.f=ROOF;for(const b of Array.isArray(o.structure?.buildings)?o.structure.buildings:[])if(b&&LEGACY_V2_BASEMENT_IDS.includes(b.id)&&b.bf===undefined)b.bf=1;if(o.interiors&&typeof o.interiors==='object')o.interiors=Object.fromEntries(Object.entries(o.interiors).map(([k,v])=>[k.replace(/:5$/,':'+ROOF),v]));return o}
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clone=v=>JSON.parse(JSON.stringify(v));
const DEFAULT_SITE={x:0,y:0,w:100,d:100};
const FACILITY_TYPES={field:{name:'운동장',color:'#FFE0AC'},stands:{name:'스탠드',color:'#C4D9F3'},stairs:{name:'외부계단',color:'#D8CCFF'},schoolpath:{name:'통학로',color:'#FFF0B3'},walk:{name:'산책로',color:'#F6E5CE'},road:{name:'도로',color:'#C7D2E0'},gate:{name:'학교 정문',color:'#8FC8FF'},green:{name:'녹지',color:'#CDE9B6'},terrace:{name:'높은 땅(단)',color:'#DDD6BE'},ramp:{name:'비탈길',color:'#E6C9A0'}};
const DEFAULT_FACILITIES=[{id:'hill',type:'green',name:'녹지',x:10,y:65,w:34,d:30}];
let siteSession=null;
let SITE={...DEFAULT_SITE},FACILITIES=JSON.parse(JSON.stringify(DEFAULT_FACILITIES));
function validSite(v){return !!v&&['x','y','w','d'].every(k=>Number.isFinite(v[k]))&&v.x>=-100&&v.y>=-100&&v.x<=0&&v.y<=0&&v.w>=100&&v.d>=100&&v.w<=300&&v.d<=300&&v.x+v.w>=100&&v.y+v.d>=100&&v.x+v.w<=200&&v.y+v.d<=200}
function validFacilities(arr,site){return Array.isArray(arr)&&arr.length<=200&&arr.filter(f=>f?.type==='terrace'||f?.type==='ramp').length<=30&&new Set(arr.map(f=>f?.id)).size===arr.length&&arr.every(f=>f&&typeof f.id==='string'&&f.id.length>0&&f.id.length<100&&typeof f.name==='string'&&f.name.trim().length>0&&f.name.length<=60&&Object.hasOwn(FACILITY_TYPES,f.type)&&(f.type!=='terrace'&&f.type!=='ramp'||Number.isFinite(f.h)&&f.h>0&&f.h<=36)&&(f.type!=='ramp'||['n','s','e','w'].includes(f.dir))&&['x','y','w','d'].every(k=>Number.isFinite(f[k]))&&f.w>=1&&f.d>=1&&f.x>=site.x&&f.y>=site.y&&f.x+f.w<=site.x+site.w&&f.y+f.d<=site.y+site.d)}
function viewSite(){return siteSession?.view??SITE}
function siteScale(){const v=viewSite();return Math.min(100/v.w,100/v.d)}
let DEFAULT_STRUCTURE=clone(MINIMAL_STRUCTURE);   // acceptServerState가 서버의 defaultStructure로 바꿉니다.
let layoutSession=null,layoutIndex=0,interiorSession=null,interiorSelection=null,INTERIORS={};
const ROOM_TYPES={door:{name:'출입문',color:'#338acb'},classroom:{name:'교실',color:'#FFF0B3'},stairs:{name:'계단',color:'#D8CCFF'},corridor:{name:'복도',color:'#C6E9FF'},restroom:{name:'화장실',color:'#FFD4E2'},office:{name:'교무·행정실',color:'#BEEDDA'},other:{name:'기타 공간',color:'#FFD9B5'}};
let viewPan={x:0,y:0},panTool=false;
function screenPoint(e){return new DOMPoint(e.clientX,e.clientY).matrixTransform($('scene').getScreenCTM().inverse())}
function viewingOffset(){return layoutSession||interiorSession||siteSession?{x:0,y:0}:viewPan}
function snapRect(rect,dir,others,bounds,tolerance){
 const r={...rect};
 for(const [pos,size,lo,hi] of [['x','w','w','e'],['y','d','n','s']]){
  const edges=[bounds[pos],bounds[pos]+bounds[size],...others.flatMap(o=>[o[pos],o[pos]+o[size]])];
  let best=null;
  for(const end of [false,true]){
   if(dir&&!dir.includes(end?hi:lo))continue;
   const value=r[pos]+(end?r[size]:0);
   for(const edge of edges){const delta=edge-value;if(Math.abs(delta)>tolerance||best&&Math.abs(delta)>=Math.abs(best.delta))continue;
    const nextPos=dir?(end?r[pos]:r[pos]+delta):r[pos]+delta,nextSize=dir?r[size]+(end?delta:-delta):r[size];
    if(nextSize<1||nextPos<bounds[pos]||nextPos+nextSize>bounds[pos]+bounds[size]+.001)continue;
    best={delta,nextPos,nextSize};
   }
  }
  if(best){r[pos]=best.nextPos;r[size]=best.nextSize;}
 }
 return r;
}
function attachedDoor(r){
 const wall=r.wall??[['n',r.y],['s',100-r.y-r.d],['w',r.x],['e',100-r.x-r.w]].sort((a,b)=>a[1]-b[1])[0][0],horizontal=['n','s'].includes(wall);
 const span=Math.max(1,Math.min(100,r.span??(horizontal?r.w:r.d))),offset=Math.max(span/2,Math.min(100-span/2,r.offset??(horizontal?r.x+r.w/2:r.y+r.d/2)));
 return {...r,type:'door',wall,span,offset,x:horizontal?offset-span/2:wall==='w'?0:99,y:horizontal?(wall==='n'?0:99):offset-span/2,w:horizontal?span:1,d:horizontal?1:span};
}
function validDoor(r){if(r.wall===undefined)return r.offset===undefined&&r.span===undefined;if(r.type!=='door'||!['n','s','e','w'].includes(r.wall)||!Number.isFinite(r.span)||!Number.isFinite(r.offset)||r.span<1||r.span>100||r.offset<r.span/2||r.offset>100-r.span/2)return false;const d=attachedDoor(r);return ['x','y','w','d'].every(k=>Math.abs(d[k]-r[k])<.001);}
function moveAttachedDoor(r,p,start,dir){const d=attachedDoor(r),horizontal=['n','s'].includes(d.wall),delta=horizontal?p.x-start.x:p.y-start.y;let l=d.offset-d.span/2,right=d.offset+d.span/2;if(dir==='start')l=Math.max(0,Math.min(right-1,l+delta));else if(dir==='end')right=Math.min(100,Math.max(l+1,right+delta));else return attachedDoor({...d,offset:d.offset+delta});return attachedDoor({...d,offset:(l+right)/2,span:right-l});}
let interiorTarget=null;
function interiorPartId(b){const i=CONNS.indexOf(b);return i<0?b.id:'conn-'+i}
function interiorPart(key){const m=/^conn-(0|[1-9]\d{0,5})$/.exec(key??'');return m?CONNS[+m[1]]:BLDGS.find(b=>b.id===key)}
function interiorPartName(b){const i=CONNS.indexOf(b);return (NAMES[b.id]??b.id)+(i<0?'':' · 구간 '+CONNS.slice(0,i+1).filter(c=>c.id===b.id).length)}
function currentInteriorId(){return interiorPartId(interiorBuilding())}
function wrapSpaceName(name,width,fontSize){
 const lines=[];let line='',used=0;
 for(const char of Array.from(name)){const advance=(/[\u0000-\u007f]/.test(char)?.62:1)*fontSize;
  if(char==='\n'){lines.push(line);line='';used=0;continue;}
  if(line&&used+advance>width){lines.push(line);line='';used=0;}
  line+=char;used+=advance;
 }
 if(line)lines.push(line);return lines;
}
function roomKey(b,f){return b+':'+f}
// 뚫린 면(선택 open): {면(n·s·w·e): 'posts'(기둥만)|'rail'(난간)}. 막힌 면은 적지 않습니다(서버 validate_state와 같은 규칙).
const OPEN_SIDES=['n','s','w','e'];
function validRoom(r){return r&&validDoor(r)&&(r.open===undefined||r.type!=='door'&&!!r.open&&typeof r.open==='object'&&!Array.isArray(r.open)&&Object.keys(r.open).length>0&&Object.entries(r.open).every(([k,v])=>['n','s','w','e'].includes(k)&&(v==='posts'||v==='rail')))&&typeof r.id==='string'&&r.id.length>0&&r.id.length<100&&typeof r.name==='string'&&r.name.trim().length>0&&r.name.length<=60&&Object.hasOwn(ROOM_TYPES,r.type)&&(r.tall===undefined||typeof r.tall==='boolean')&&(r.stand===undefined||['n','s','e','w'].includes(r.stand))&&(r.type!=='door'||!r.tall&&r.stand===undefined)&&['x','y','w','d'].every(k=>Number.isFinite(r[k]))&&r.x>=0&&r.y>=0&&r.w>=1&&r.d>=1&&r.x+r.w<=100.001&&r.y+r.d<=100.001}
const PART_ID_RE=/^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$/,RESERVED_IDS=['outside','unknown','all'];
const partIdOk=v=>typeof v==='string'&&PART_ID_RE.test(v)&&!RESERVED_IDS.includes(v)&&!/^conn-\d+$/.test(v);
// 실내 키: '<건물 id>:<층>' 또는 'conn-<통로 번호>:<층>'. 건물·통로는 구조(st)에 있어야 합니다(서버 interior_key_ok와 같은 규칙).
function validInteriorKey(k,st=structure()){const i=typeof k==='string'?k.lastIndexOf(':'):-1;if(i<0)return false;const id=k.slice(0,i),fl=k.slice(i+1);if(!/^(-[1-9]\d?|[1-9]\d?)$/.test(fl))return false;const f=+fl,c=/^conn-(0|[1-9]\d{0,5})$/.exec(id);if(c)return +c[1]<st.connections.length&&f>=1&&f<=LIMITS.maxFloor;return st.buildings.some(b=>b.id===id)&&validFloor(f)}
function validInteriors(v,st=structure()){return !!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length<=LIMITS.maxInteriorKeys&&Object.entries(v).every(([k,rs])=>validInteriorKey(k,st)?Array.isArray(rs)&&rs.length<=100&&rs.filter(r=>r?.tall).length<=8&&new Set(rs.map(r=>r?.id)).size===rs.length&&rs.every(validRoom):false)}
function defaultRooms(b,f){if(f===ROOF){const top=Math.max(0,...(BLDGS.find(x=>x.id===b)?.fs??[]));if(!top)return [];const stairs=defaultRooms(b,top).filter(r=>r.type==='stairs');return stairs.map((r,i)=>({...r,id:'roof-stairs-'+i,name:(stairs.length<=2?(i===0?'서편':'동편'):(i+1)+'번')+' 옥탑 계단실'}));}const names=ROOMS[b]?.[f];if(!names)return [];return [{id:'corridor',name:'복도',type:'corridor',x:0,y:67,w:100,d:33},...names.map((name,i)=>({id:'room-'+i,name,type:/계단/.test(name)?'stairs':/화장실/.test(name)?'restroom':/통로|현관/.test(name)?'corridor':/교무|교장|행정|숙직/.test(name)?'office':'classroom',x:100*i/names.length,y:0,w:100/names.length,d:67}))]}
function roomsFor(b,f){return INTERIORS[roomKey(b,f)]??defaultRooms(b,f)}
// ---------------------------------------------------------------- 건물 모양과 높이(선택 설정). 값이 없는 자료는 전과 똑같이 직사각형·한 층 높이입니다.
// 2D·3D 구조도와 입체 3D가 함께 씁니다.
// 두 층 높이 실(tall)은 놓인 층과 바로 위층을 함께 쓰며, 위층의 같은 자리에는 바닥이 없습니다. 지하1층의 위층은 1층입니다.
const upperFloor=f=>f===-1?1:f+1,lowerFloor=f=>f===1?-1:f-1,partFloors=b=>[...basementList(b),...b.fs];
function voidRooms(b,f){if(f===ROOF)return [];const fs=partFloors(b),low=lowerFloor(f);return fs.includes(f)&&fs.includes(low)?roomsFor(b.id,low).filter(r=>r.tall):[]}
// 건물 바닥을 이루는 사각형들(지도 좌표). 조각이 없으면 건물 사각형 하나입니다.
const footprint=b=>{if(!b.pieces)return [{x:b.x,y:b.y,w:b.w,d:b.d}];const round=v=>Math.round(v*1e4)/1e4;return b.pieces.map(p=>{const x=round(b.x+b.w*p.x/100),y=round(b.y+b.d*p.y/100);return {x,y,w:round(b.x+b.w*(p.x+p.w)/100)-x,d:round(b.y+b.d*(p.y+p.d)/100)-y}})};
// (x, y)를 담은 조각. side를 주면 그 방향 변이 가장 가까운 조각. 조각이 없으면 건물 그대로입니다.
function pieceAt(b,x,y,side){
 if(!b.pieces)return b;
 const rs=footprint(b),off=r=>Math.hypot(Math.max(r.x-x,0,x-r.x-r.w),Math.max(r.y-y,0,y-r.y-r.d)),edge=r=>side?Math.abs({w:r.x-x,e:r.x+r.w-x,n:r.y-y,s:r.y+r.d-y}[side]):0;
 return {...rs.sort((p,q)=>off(p)-off(q)||edge(p)-edge(q))[0],id:b.id};
}
// 이름표를 둘 자리: 가장 넓은 조각.
const coreRect=b=>b.pieces?footprint(b).sort((p,q)=>q.w*q.d-p.w*p.d)[0]:b;
// 출입문이 놓이는 벽의 자리(지도 좌표). 그 문 자리를 지나는 조각 가운데 그 방향으로 가장 바깥인 변입니다. 그런 조각이 없으면 null.
function doorEdge(b,door){
 const across=door.wall==='n'||door.wall==='s',at=across?b.x+b.w*door.offset/100:b.y+b.d*door.offset/100;
 const on=footprint(b).filter(r=>across?at>=r.x-.01&&at<=r.x+r.w+.01:at>=r.y-.01&&at<=r.y+r.d+.01);
 if(!on.length)return null;
 return door.wall==='n'?Math.min(...on.map(r=>r.y)):door.wall==='s'?Math.max(...on.map(r=>r.y+r.d)):door.wall==='w'?Math.min(...on.map(r=>r.x)):Math.max(...on.map(r=>r.x+r.w));
}
// 문을 실제 바깥벽 자리로 옮긴 사각형(건물 사각형 안의 %). 그리기와 선택 손잡이에 씁니다.
function doorRect(b,r){const d=attachedDoor(r),edge=b.pieces?doorEdge(b,d):null;if(edge===null)return d;return d.wall==='n'||d.wall==='s'?{...d,y:(edge-b.y)/b.d*100-(d.wall==='s'?d.d:0)}:{...d,x:(edge-b.x)/b.w*100-(d.wall==='e'?d.w:0)}}
// 모서리만 닿는 것은 이어진 것으로 보지 않습니다.
function rectsConnected(rs){
 const meet=(a,b)=>{const x=Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x),y=Math.min(a.y+a.d,b.y+b.d)-Math.max(a.y,b.y);return x>-.01&&y>-.01&&(x>.5||y>.5)};
 const seen=new Set([0]);for(const i of seen)rs.forEach((r,j)=>{if(meet(rs[i],r))seen.add(j)});
 return seen.size===rs.length;
}
// 겹치지 않는 사각형들 → 건물 자료. 사각형 하나가 되면 pieces를 두지 않습니다.
function shapeOf(rs){
 // 둘러싼 사각형은 바깥쪽으로 둘째 자리에 맞춥니다. 반올림하면 조각이 밖으로 나가 거절될 수 있습니다.
 const down=v=>Math.floor(v*100+1e-6)/100,up=v=>Math.ceil(v*100-1e-6)/100,fine=v=>Math.round(v*1e4)/1e4,x=down(Math.min(...rs.map(r=>r.x))),y=down(Math.min(...rs.map(r=>r.y))),w=Math.round((up(Math.max(...rs.map(r=>r.x+r.w)))-x)*100)/100,d=Math.round((up(Math.max(...rs.map(r=>r.y+r.d)))-y)*100)/100;
 return {x,y,w,d,...(rs.length>1?{pieces:rs.map(r=>({x:fine((r.x-x)/w*100),y:fine((r.y-y)/d*100),w:fine(r.w/w*100),d:fine(r.d/d*100)}))}:{})};
}
const rectIn=(b,r)=>({x:b.x+b.w*r.x/100,y:b.y+b.d*r.y/100,w:b.w*r.w/100,d:b.d*r.d/100});
// 사각형들에서 구멍들을 뺀 나머지(서로 겹치지 않는 사각형들).
function cutRects(rects,holes){let out=rects;for(const h of holes)out=out.flatMap(r=>{const x1=Math.max(r.x,h.x),x2=Math.min(r.x+r.w,h.x+h.w),y1=Math.max(r.y,h.y),y2=Math.min(r.y+r.d,h.y+h.d);if(x2-x1<=.001||y2-y1<=.001)return [r];return [{x:r.x,y:r.y,w:r.w,d:y1-r.y},{x:r.x,y:y2,w:r.w,d:r.y+r.d-y2},{x:r.x,y:y1,w:x1-r.x,d:y2-y1},{x:x2,y:y1,w:r.x+r.w-x2,d:y2-y1}].filter(p=>p.w>.001&&p.d>.001)});return out}
// 겹치지 않는 사각형들이 이루는 모양의 바깥선(구멍의 둘레 포함). 벽 선분 = 시작점 a, 끝점 b([x, y]), 바깥 법선 n.
function outlineOf(rects){
 const faces={s:[],e:[],n:[],w:[]};
 for(const r of rects)for(const [side,at,lo,hi] of [['s',r.y+r.d,r.x,r.x+r.w],['e',r.x+r.w,r.y,r.y+r.d],['n',r.y,r.x,r.x+r.w],['w',r.x,r.y,r.y+r.d]]){
  let left=[[lo,hi]];
  for(const o of rects){const meet={s:o.y,n:o.y+o.d,e:o.x,w:o.x+o.w}[side];if(o===r||Math.abs(meet-at)>.01)continue;const p=side==='s'||side==='n'?o.x:o.y,q=p+(side==='s'||side==='n'?o.w:o.d);left=left.flatMap(([u,v])=>[[u,Math.min(v,p)],[Math.max(u,q),v]]).filter(([u,v])=>v-u>.01)}
  for(const [u,v] of left)faces[side].push([at,u,v]);
 }
 const out=[];
 for(const [side,list] of Object.entries(faces)){
  const merged=[];for(const [at,u,v] of list.sort((p,q)=>p[0]-q[0]||p[1]-q[1])){const last=merged[merged.length-1];if(last&&Math.abs(last[0]-at)<.01&&u<=last[2]+.01)last[2]=Math.max(last[2],v);else merged.push([at,u,v])}
  const n={s:[0,1],e:[1,0],n:[0,-1],w:[-1,0]}[side];
  for(const [at,u,v] of merged){const [p,q]=side==='s'||side==='w'?[u,v]:[v,u],pt=k=>side==='s'||side==='n'?[k,at]:[at,k];out.push({side,a:pt(p),b:pt(q),n})}
 }
 return out;
}
// 땅 높이(m): 그 자리를 덮는 높은 땅(단)의 높이, 비탈길 위라면 비탈의 높이. 아무것도 없으면 0.
function groundAt(x,y,list=FACILITIES){
 const on=f=>!f.deleted&&x>=f.x&&x<=f.x+f.w&&y>=f.y&&y<=f.y+f.d,r=list.find(f=>f.type==='ramp'&&on(f));
 if(r)return r.h*{n:(r.y+r.d-y)/r.d,s:(y-r.y)/r.d,w:(r.x+r.w-x)/r.w,e:(x-r.x)/r.w}[r.dir];
 return Math.max(0,...list.filter(f=>f.type==='terrace'&&on(f)).map(f=>f.h));
}
const rectsOverlap=(a,b,m=.01)=>a.x<b.x+b.w-m&&b.x<a.x+a.w-m&&a.y<b.y+b.d-m&&b.y<a.y+a.d-m;
// 실 편집에서 둘 수 없는 자리인지. 이유 문장이나 ''를 돌려줍니다. b는 건물(통로는 해당 없음).
function tallConflict(b,f,r){
 if(r.type==='door'||!BLDGS.includes(b))return '';
 if(b.pieces&&cutRects([r],b.pieces).some(s=>s.w>.05&&s.d>.05))return '건물 모양 밖에는 공간을 둘 수 없습니다.';
 if(r.tall&&roomsFor(b.id,f).filter(o=>o.tall&&o.id!==r.id).length>=8)return '두 층 높이 실은 한 층에 8개까지입니다.';
 const hole=voidRooms(b,f).find(v=>rectsOverlap(v,r));
 if(hole)return `아래층의 두 층 높이 실 「${hole.name}」 위에는 바닥이 없어 공간을 둘 수 없습니다.`;
 if(!r.tall||f===ROOF||!partFloors(b).includes(upperFloor(f)))return '';
 const other=roomsFor(b.id,upperFloor(f)).find(o=>o.type!=='door'&&rectsOverlap(o,r));
 return other?`${floorName(upperFloor(f))}의 같은 자리에 「${other.name}」이(가) 있습니다. 두 층 높이로 하려면 그 공간을 먼저 옮기거나 지우세요.`:'';
}
function setInteriors(v){INTERIORS=Object.fromEntries(Object.entries(v).map(([k,rs])=>[k,rs.map(r=>({id:r.id,name:r.name,type:r.type,x:r.x,y:r.y,w:r.w,d:r.d,...(r.wall?{wall:r.wall,offset:r.offset,span:r.span}:{}),...(r.tall?{tall:true}:{}),...(r.stand?{stand:r.stand}:{}),...(r.open?{open:{...r.open}}:{})}))]))}

// 건물·통로 표시 이름: 자기 name → (이름 없는 예전 저장본) LEGACY_NAMES → 통로는 양 끝 건물 이름 → id.
function connName(id){const segs=CONNS.filter(c=>c.id===id),named=segs.find(c=>c.name);if(named)return named.name;if(LEGACY_NAMES[id])return LEGACY_NAMES[id];const e=segs.find(c=>c.from!==undefined);return e?`${NAMES[e.from]??e.from}–${NAMES[e.to]??e.to} 연결통로`:id}
// 평면도 통로 라벨: 삭제되지 않은 통로를 id당 한 번(첫 구간 중심)만. 제목은 from·to 건물 이름, 없으면 '연결통로'. 통로 0개면 빈 배열.
function connLabels(){const seen=new Set(),out=[];for(const c of CONNS){if(c.deleted||seen.has(c.id))continue;seen.add(c.id);const f=BLDGS.find(b=>b.id===c.from),t=BLDGS.find(b=>b.id===c.to);out.push({x:c.x+c.w/2,y:c.y+c.d/2,title:f&&t?`${f.name||NAMES[f.id]||f.id}–${t.name||NAMES[t.id]||t.id}`:'연결통로'})}return out}
function rebuildNames(){for(const k of Object.keys(NAMES))delete NAMES[k];for(const b of BLDGS)NAMES[b.id]=b.name||LEGACY_NAMES[b.id]||b.id;for(const id of new Set(CONNS.map(c=>c.id)))NAMES[id]=connName(id);NAMES.outside='실외';NAMES.unknown='미지정'}
// from·to가 없는 통로(예전 저장본)는 닿아 있는 건물로 양 끝을 한 번 채웁니다. 정확히 두 건물에 닿을 때만 채우고, 저장하면 자료에 남습니다.
// 통로가 이어 주는 두 건물의 모든 층을 덮는(맨 아래·맨 위가 양쪽 건물과 같거나 넘는) 통로는 건물처럼 옥상을 가진다. 양끝(from/to)이 없으면 옥상 없음.
function connHasRoof(c){const ends=[c.from,c.to].map(id=>BLDGS.find(b=>b.id===id&&!b.deleted));return ends.every(Boolean)&&c.fs.length>0&&ends.every(e=>Math.min(...c.fs)<=Math.min(...e.fs)&&Math.max(...c.fs)>=Math.max(...e.fs))}
function inferConnEnds(){const live=BLDGS.filter(b=>!b.deleted),touch=(c,b)=>c.x<=b.x+b.w+.01&&b.x<=c.x+c.w+.01&&c.y<=b.y+b.d+.01&&b.y<=c.y+c.d+.01;for(const id of new Set(CONNS.map(c=>c.id))){const segs=CONNS.filter(c=>c.id===id);if(segs.some(c=>c.from!==undefined))continue;const ends=live.filter(b=>segs.some(c=>!c.deleted&&touch(c,b)));if(ends.length===2)for(const c of segs){c.from=ends[0].id;c.to=ends[1].id}}}
function syncBuildingNames(){rebuildNames();for(const id of ['building','cb']){const el=$(id),old=el.value;el.innerHTML=(id==='building'?'<option value="all">전체 캠퍼스</option>':'')+Object.entries(NAMES).filter(([v])=>(![...BLDGS,...CONNS].some(b=>b.id===v)||[...BLDGS,...CONNS].some(b=>b.id===v&&!b.deleted))).map(([v,t])=>`<option value="${v}">${esc(t)}</option>`).join('');el.value=(Object.hasOwn(NAMES,old)&&(![...BLDGS,...CONNS].some(b=>b.id===old)||[...BLDGS,...CONNS].some(b=>b.id===old&&!b.deleted)))||old==='all'?old:id==='building'?'all':'unknown';}}
function structure(){return clone({buildings:BLDGS,connections:CONNS,site:SITE,facilities:FACILITIES})}
// 건물 조각(선택): 건물 사각형(x·y·w·d) 안의 %. 서로 겹치지 않는 1~64개(학교 전체 400개), 폭·깊이 0.5 이상.
function validPieces(p,w,d){return Array.isArray(p)&&p.length>0&&p.length<=64&&p.every(r=>!!r&&typeof r==='object'&&['x','y','w','d'].every(k=>Number.isFinite(r[k]))&&r.x>=0&&r.y>=0&&r.w*w/100>=.499&&r.d*d/100>=.499&&r.x+r.w<=100.001&&r.y+r.d<=100.001)&&p.every((r,i)=>p.slice(i+1).every(o=>Math.min(r.x+r.w,o.x+o.w)-Math.max(r.x,o.x)<.001||Math.min(r.y+r.d,o.y+o.d)-Math.max(r.y,o.y)<.001))}
function validPart(b,site,ids,isConn){return !!b&&typeof b==='object'&&(b.name===undefined||typeof b.name==='string'&&b.name.trim().length>0&&b.name.length<=60)&&(b.deleted===undefined||typeof b.deleted==='boolean')&&['x','y','w','d'].every(k=>Number.isFinite(b[k]))&&b.x>=site.x&&b.y>=site.y&&b.w>=1&&b.d>=1&&b.x+b.w<=site.x+site.w&&b.y+b.d<=site.y+site.d&&Array.isArray(b.fs)&&b.fs.length>0&&b.fs.length<=LIMITS.maxFloor&&b.fs.every((f,j)=>Number.isInteger(f)&&f>=1&&f<=LIMITS.maxFloor&&(j===0||f===b.fs[j-1]+1))&&(b.bf===undefined||!isConn&&Number.isInteger(b.bf)&&b.bf>=0&&b.bf<=LIMITS.maxBasement)&&(b.z===undefined||!isConn&&Number.isFinite(b.z)&&b.z>=0&&b.z<=36)&&(b.park===undefined||!isConn&&typeof b.park==='boolean')&&(b.pieces===undefined||!isConn&&validPieces(b.pieces,b.w,b.d))&&(!isConn||partIdOk(b.id)&&!ids.has(b.id)&&(b.from===undefined)===(b.to===undefined)&&(b.from===undefined||typeof b.from==='string'&&typeof b.to==='string'&&ids.has(b.from)&&ids.has(b.to)&&b.from!==b.to))}
// 구조 검증(서버 validate_structure와 같은 규칙): 건물 1개 이상(maxBuildings까지)·id 중복 없음, 통로 0개 이상(maxConnections까지)·양 끝은 있는 건물.
function validStructure(v){if(!v)return false;const site=v.site??DEFAULT_SITE,bs=v.buildings,cs=v.connections;if(Array.isArray(bs)&&bs.reduce((n,b)=>n+(Array.isArray(b?.pieces)?b.pieces.length:0),0)>400)return false;if(!validSite(site)||!validFacilities(v.facilities??DEFAULT_FACILITIES,site))return false;if(!Array.isArray(bs)||bs.length<1||bs.length>LIMITS.maxBuildings||!Array.isArray(cs)||cs.length>LIMITS.maxConnections)return false;if(!bs.every(b=>b&&typeof b==='object'&&partIdOk(b.id)))return false;const ids=new Set(bs.map(b=>b.id));return ids.size===bs.length&&bs.every(b=>validPart(b,site,ids,false))&&cs.every(c=>validPart(c,site,ids,true))}
function setStructure(v){SITE=clone(v.site??DEFAULT_SITE);FACILITIES=clone(v.facilities??DEFAULT_FACILITIES);const base=id=>DEFAULT_STRUCTURE.buildings.find(d=>d.id===id);BLDGS=v.buildings.map(b=>({id:b.id,...(b.deleted?{deleted:true}:{}),...(b.name?{name:b.name}:{}),fill:base(b.id)?.fill??'#E5EFFB',x:b.x,y:b.y,w:b.w,d:b.d,fs:[...b.fs],bf:bfOf(b),...(b.z?{z:b.z}:{}),...(b.park?{park:true}:{}),...(b.pieces?{pieces:b.pieces.map(p=>({x:p.x,y:p.y,w:p.w,d:p.d}))}:{})}));CONNS=v.connections.map(b=>({id:b.id,...(b.deleted?{deleted:true}:{}),...(b.name?{name:b.name}:{}),...(b.from!==undefined?{from:b.from,to:b.to}:{}),x:b.x,y:b.y,w:b.w,d:b.d,fs:[...b.fs]}));inferConnEnds();syncBuildingNames()}
function snapshot(){return {cameras:clone(cameras),structure:structure(),interiors:clone(INTERIORS)}}
function restoreSnapshot(v){cameras=clone(v.cameras);setStructure(v.structure);setInteriors(v.interiors??{})}
let draftOriginal=null;
function cameraColor(c,active=false){return c.installationType==='planned'?(active?'#1e40af':'#2563eb'):(active?'#991b1b':'#dc2626')}
function validPhoto(photo){return photo===undefined||photo===''||typeof photo==='string'&&photo.length<=160000&&/^data:image\/jpeg;base64,\/9j\/[A-Za-z0-9+/]*={0,2}$/.test(photo)}
// st(구조)를 주면 그 구조의 건물·통로 id로, 없으면 지금 화면의 구조(NAMES)로 CCTV의 b를 확인합니다. 서버 validate_state와 같은 규칙.
function partIdSet(st){return new Set([...st.buildings.map(b=>b.id),...st.connections.map(c=>c.id),'outside','unknown'])}
function valid(arr,st){const known=st?partIdSet(st):null;return Array.isArray(arr)&&arr.length<=2000&&arr.reduce((n,c)=>n+(typeof c?.photo==='string'?c.photo.length:0),0)<=24*1024*1024&&new Set(arr.map(c=>c?.id)).size===arr.length&&new Set(arr.map(c=>c?.number)).size===arr.length&&arr.every(c=>c&&validPhoto(c.photo)&&(c.installationType===undefined||['installed','planned'].includes(c.installationType))&&(c.mount===undefined||['ceiling','wall','corner','pole'].includes(c.mount))&&typeof c.id==='string'&&c.id.length<100&&Number.isInteger(c.number)&&c.number>0&&typeof c.name==='string'&&c.name.length>0&&c.name.length<=140&&(typeof c.b==='string'&&(known?known.has(c.b):Object.hasOwn(NAMES,c.b)))&&(c.f===null||validFloor(c.f))&&[c.x,c.y].every(n=>n===null||Number.isFinite(n)&&n>=-100&&n<=200)&&(c.angle===null||Number.isFinite(c.angle)&&c.angle>=0&&c.angle<360)&&(c.fov===undefined||Number.isFinite(c.fov)&&c.fov>=10&&c.fov<=170)&&(c.range===undefined||Number.isFinite(c.range)&&c.range>=1&&c.range<=25)&&['추정','미배치','사용자 확인'].includes(c.positionStatus)&&['미확인','정상','점검 필요','미작동'].includes(c.status)&&typeof c.monitor==='string'&&c.monitor.length<=40&&(c.channel===null||Number.isInteger(c.channel)&&c.channel>0&&c.channel<=999)&&typeof c.note==='string'&&c.note.length<=1000&&typeof c.checkedAt==='string'&&(!c.checkedAt||/^\d{4}-\d{2}-\d{2}$/.test(c.checkedAt))&&(c.positionStatus==='미배치'?(c.x===null&&c.y===null):(c.x!==null&&c.y!==null&&c.f!==null&&c.b!=='unknown')))}
let authState={authenticated:false,needsSetup:false,canSetup:false},serverRevision=0,camerasHidden=false,serverReady=false,saving=false,syncBusy=false,pendingSave=null,connectionMessage='공동 저장 서버에 연결 중…';
let cameras=clone(SEED),history=[],floor='all',mode=3,angle=-Math.PI/4,zoom=1,selected=null,draft=null,editKind='move',drag=null,clickBlocked=false,storageError=false;
function toast(text){$('toast').textContent=text;$('toast').style.display='block';clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').style.display='none',4200)}
function selectedBuilding(){return $('building').value}
function belongsToBuilding(id,selected){return selected==='all'||id===selected||CONNS.some(c=>c.id===id&&(c.from===selected||c.to===selected))}
function placementLabel(c){return Number.isFinite(c.x)&&Number.isFinite(c.y)?'배치':'미배치'}
function filtered(){const q=$('search').value.trim().toLowerCase();return cameras.filter(c=>belongsToBuilding(c.b,selectedBuilding())&&(floor==='all'||(floor==='unknown'?c.f===null:c.f===Number(floor)))&&($('monitorFilter').value==='all'||c.monitor===$('monitorFilter').value)&&($('positionFilter').value==='all'||placementLabel(c)===$('positionFilter').value)&&($('statusFilter').value==='all'||c.status===$('statusFilter').value)&&(!q||`${c.number} ${c.id} ${c.name} ${c.note} ${c.monitor}`.toLowerCase().includes(q)))}
function refreshMonitors(){const old=$('monitorFilter').value;const names=[...new Set(cameras.map(c=>c.monitor))].filter(Boolean).sort();$('monitorFilter').innerHTML='<option value="all">모든 모니터</option>'+names.map(s=>`<option>${esc(s)}</option>`).join('');$('monitorFilter').value=names.includes(old)?old:'all';$('monitors').innerHTML=names.map(s=>`<option value="${esc(s)}">`).join('')}
function layerList(){const nb=maxBasement(),top=Math.max(1,...[...BLDGS,...CONNS].filter(b=>!b.deleted).map(b=>Math.max(...b.fs)));return [['all','전체'],...Array.from({length:nb},(_,i)=>[String(i-nb),`지하${nb-i}층`]),...Array.from({length:top},(_,i)=>[String(i+1),(i+1)+'층']),[String(ROOF),'옥상'],['0','실외'],['unknown','층 미확인']]}
function selectFloor(value){
 if(draft||layoutSession&&mode!==4||interiorSession||siteSession)return toast('현재 편집을 먼저 저장하거나 취소해 주세요.');
 floor=value;
 if(+floor<0&&selectedBuilding()!=='all'&&basementsOf(selectedBuilding())< -floor){$('building').value='all';toast('이 지하층이 있는 건물을 모두 표시합니다.')}
 render();
}
// 3초마다 다시 그려도 내용이 같으면 DOM을 그대로 두어 포커스와 누르던 단추를 잃지 않게 합니다.
function setHtml(el,html){if(el._html===html)return;el._html=html;el.innerHTML=html}
// 취소·저장 실패·다른 사람의 저장으로 고른 층이 없어지면 전체를 봅니다(빈 화면 방지).
function clampFloor(){if(!draft&&!saving&&!layerList().some(([v])=>v===floor))floor='all'}
function floorButtons(){
 for(const id of ['floors','floorLayers']){
  setHtml($(id),layerList().map(([v,t])=>`<button data-floor="${v}" class="${floor===v?'active':''}" aria-pressed="${floor===v}" ${draft||layoutSession&&mode!==4||interiorSession||siteSession?'disabled':''}>${+v<0?`<small>B${-v}</small> `:''}${t}</button>`).join(''));
  $(id).querySelectorAll('button').forEach(b=>b.onclick=()=>selectFloor(b.dataset.floor));
 }
 const count=filtered().filter(c=>c.x!==null).length;
 const shown=BLDGS.filter(b=>!b.deleted&&(selectedBuilding()==='all'||b.id===selectedBuilding())&&(+floor<0?bfOf(b)>=-floor:floor==='all'||floor===String(ROOF)||b.fs.includes(+floor))).map(b=>NAMES[b.id]);
 const cctv=document.body.classList.contains('no-cctv')?'':`지도에 보이는 CCTV ${count}대`;
 $('layerSummary').textContent=floor==='all'?'':floor==='unknown'?'층을 모르는 기록은 지도 아래 목록에 있습니다.':+floor<0&&!shown.length?'고른 건물에는 이 지하층이 없습니다. 지하층 수는 구조 편집에서 건물마다 정합니다.':cctv;
}
function render(){clampFloor();if(window.Map3D){if(mode===4&&!(interiorSession||siteSession||draft))Map3D.open();else{if(mode===4)mode=3;Map3D.close()}}syncLayoutUI();refreshMonitors();floorButtons();$('total').textContent=cameras.length;$('placed').textContent=cameras.filter(c=>placementLabel(c)==='배치').length;$('unplaced').textContent=cameras.filter(c=>placementLabel(c)==='미배치').length;$('undo').disabled=!history.length||!!draft||!!layoutSession||!!interiorSession||!!siteSession;const arr=filtered();$('count').textContent=`${arr.length}개 · 지도 ${arr.filter(c=>c.x!==null).length}개`;$('viewLabel').textContent=(interiorSession?interiorPartName(interiorBuilding()):selectedBuilding()==='all'?'전체 캠퍼스':NAMES[selectedBuilding()])+' · '+(floor==='all'?'전체 층':floor==='unknown'?'층 미확인':floorName(+floor));$('rows').innerHTML=arr.map(c=>`<tr><td>${c.number}</td><td>${esc(c.name==='-'?'촬영범위 미기재':c.name)}${c.installationType==='planned'?'<small class="wish">설치 희망</small>':''}${c.name==='-'?'<small>원본 ‘-’ · 빈 채널 여부 미확인</small>':''}${SCHOOL.floorCheck.includes(c.number)?'<small>연결통로 층 확인 필요</small>':''}</td><td data-l="모니터">${esc(c.monitor)}<small>CH ${c.channel??'미기재'}</small></td><td data-l="위치">${esc(NAMES[c.b])}<small>${floorName(c.f)}</small></td><td data-l="지도"><span class="pill ${placementLabel(c)==='미배치'?'unknown':''}">${placementLabel(c)}</span></td><td data-l="작동">${c.status}</td><td><button data-detail="${esc(c.id)}">${authState.authenticated?'상세·편집':'상세'}</button></td></tr>`).join('')||'<tr><td colspan="7">'+(cameras.length?'조건에 맞는 기록이 없습니다. 필터를 초기화해 보세요.':camerasHidden?'CCTV는 볼 수 있는 권한이 있는 분에게만 보입니다.':'등록된 CCTV가 없습니다.')+'</td></tr>';$('rows').querySelectorAll('[data-detail]').forEach(b=>b.onclick=()=>edit(b.dataset.detail));$('view3').classList.toggle('selected',mode===3);$('view3d').classList.toggle('selected',mode===4);$('view2').classList.toggle('selected',mode===2);$('editBanner').hidden=!draft;document.querySelector('.viewer').classList.toggle('editing',!!draft);$('editText').textContent=draft?`${draft.number}번 · ${draft.name} / ${esc(NAMES[draft.b])} ${floorName(draft.f)} — ${editKind==='aim'?'둥근 손잡이를 끌거나 바라볼 지점을 클릭하세요.':'지도를 클릭하거나 번호를 드래그하세요. 둥근 손잡이로 방향·시야각·거리를 바꿉니다.'}`:'';$('aimControls').hidden=!draft;$('saveMove').textContent='위치·방향 저장';if(draft)syncAim();$('saveMove').disabled=!draft||draft.x===null;$('hint').textContent=draft?(editKind==='aim'?'방향 손잡이 드래그 → 방향 저장':'원하는 지점 클릭 / 선택 번호 드래그 → 위치 저장'):panTool?'드래그: 화면 이동 · 휠: 마우스 위치 중심 확대':mode===3?'드래그: 회전 · Shift+드래그: 화면 이동 · 휠: 마우스 위치 중심 확대':'번호 클릭: 상세 · 상세에서 「지도에서 위치 지정」';$('sceneNote').textContent=mode===2?'위 북 · 아래 남 · 번호는 엑셀 연번과 동일합니다.':floor==='all'?'지상층 CCTV를 함께 표시합니다. 지하는 지하 레이어에서 확인하세요.':'선택한 층은 선명하게, 다른 층 구조는 투명도 60%로 표시합니다.';if(mode!==4&&(BLDGS.some(b=>!b.deleted&&b.z)||FACILITIES.some(f=>f.type==='terrace'||f.type==='ramp')))$('sceneNote').textContent+=' 이 화면은 땅 높이 차이를 그리지 않습니다(입체 3D에서 확인).';syncLayoutUI();syncAccessUI();if(typeof syncSiteUI==='function')syncSiteUI();draw()}
// 확대 하한: 10층 이하는 0.5 그대로, 더 높은 건물은 층 수에 비례해 낮춰 20층도 화면 위가 잘리지 않게 합니다.
function minZoom(){const top=Math.max(10,...[...BLDGS,...CONNS].filter(b=>!b.deleted).map(b=>Math.max(...b.fs))),below=Math.max(0,maxBasement());return top<=10?.5:Math.max(.1,.5*10/(top+below*.5))}
function fitDefaultView(){
 angle=-Math.PI/4;zoom=1;viewPan={x:0,y:0};
 const points=[];
 for(const b of [...BLDGS,...CONNS].filter(b=>!b.deleted))for(const x of [b.x,b.x+b.w])for(const y of [b.y,b.y+b.d])for(const z of [-bfOf(b)*21,Math.max(...b.fs)*21+22])points.push(project(x,y,z));
 if(!points.length)return;
 // 10층을 넘는 건물은 꼭대기 위로 동 이름 라벨·안내 문구가 겹치지 않게 위쪽 여백을 따로 둡니다(10층 이하는 예전 그대로). 화면 단위 70을 비우고 그림을 그만큼 아래로 내립니다.
 const headroom=Math.max(...[...BLDGS,...CONNS].filter(b=>!b.deleted).map(b=>Math.max(...b.fs)))>10?70:0;
 const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]),left=Math.min(...xs),right=Math.max(...xs),top=Math.min(...ys),bottom=Math.max(...ys);
 zoom=Math.max(minZoom(),Math.min(2.5,920/Math.max(1,right-left),(620-headroom)/Math.max(1,bottom-top)));
 const cy=mode===2?380:400;viewPan={x:500-(500+((left+right)/2-500)*zoom),y:405+headroom/2-(cy+((top+bottom)/2-cy)*zoom)};
}
function project(x,y,z=0){if(mode===2&&interiorSession){const b=interiorBuilding();return[80+(x-b.x)/b.w*840,170+(y-b.y)/b.d*420]}const pan=viewingOffset(),view=viewSite(),cx=view.x+view.w/2,cy=view.y+view.d/2,q=zoom*siteScale();if(mode===2)return[500+pan.x+(x-cx)*7.3*q,380+pan.y+(y-cy)*6.6*q];const X=(x-cx)*7.0,Y=(y-cy)*6.0;return[500+pan.x+(X*Math.cos(angle)-Y*Math.sin(angle))*q,400+pan.y+(X*Math.sin(angle)+Y*Math.cos(angle))*.63*q-z*q]}
function elevation(c){if(c.f<0)return c.f*21+16;if(c.f===0||c.f===null)return 1;if(c.f===ROOF){const b=partById(c.b);return (b?Math.max(...b.fs):4)*21+3}return(c.f-1)*21+18}
// ---------------------------------------------------------------- CCTV 부채꼴 손잡이 (2D·3D 구조도와 입체 3D가 함께 씁니다)
const AIM_HANDLES={dir:['⟳','끌어서 촬영 방향 돌리기'],fovl:['◂','끌어서 시야각 넓히기·좁히기'],fovr:['▸','끌어서 시야각 넓히기·좁히기'],range:['↕','끌어서 감시 거리 바꾸기']};
// 손잡이의 화면 자리. o=CCTV, t·l·r=호의 가운데·왼쪽 끝·오른쪽 끝, k=화면 1px이 좌표 몇인지. 거리가 짧거나 시야각이 좁아도 서로 겹치지 않게 벌립니다.
function aimSpots(o,t,l,r,k=1){
 const far=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]),reach=(p,min)=>{const n=far(p,o);return n>=min*k?p:n<1e-6?[o[0],o[1]-min*k]:[o[0]+(p[0]-o[0])/n*min*k,o[1]+(p[1]-o[1])/n*min*k]};
 const range=reach(t,64),n=far(range,o),u=[(range[0]-o[0])/n,(range[1]-o[1])/n],side=[-u[1],u[0]];
 const wing=(p,sign)=>{const q=reach(p,52);if(far(q,range)>=42*k)return q;return [range[0]+side[0]*42*k*sign,range[1]+side[1]*42*k*sign]};
 return {range,dir:[range[0]+u[0]*42*k,range[1]+u[1]*42*k],fovl:wing(l,-1),fovr:wing(r,1)};
}
// 손잡이를 잡은 점(p0)에서 지금 점(p)까지 움직인 만큼만 바꿉니다. 손잡이가 비켜 서 있어도 잡는 순간 값이 튀지 않습니다. 바꿀 것이 없으면 null.
function aimDrag(handle,from,at,p0,p){
 const dx=p.x-at.x,dy=p.y-at.y,far=Math.hypot(dx,dy),bearing=(x,y)=>Math.atan2(x,-y)*180/Math.PI,limit=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));
 if(handle==='range')return {range:limit(Math.round((from.range+far-Math.hypot(p0.x-at.x,p0.y-at.y))*2)/2,1,25)};
 if(far<.2)return null;
 const turn=((bearing(dx,dy)-bearing(p0.x-at.x,p0.y-at.y))%360+540)%360-180;
 if(handle==='dir')return {angle:(Math.round(from.angle+turn)%360+360)%360};
 return {fov:limit(Math.round(from.fov+(handle==='fovr'?2:-2)*turn),10,170)};
}
function draw(){let out='',aimOut='',bodies=[],badges=[];const isolated=!['all','0','unknown'].includes(floor);
 const poly=(points,fill,stroke='#A8B8CE',opacity=1)=>`<polygon points="${points.map(p=>project(...p).map(n=>n.toFixed(2)).join(',')).join(' ')}" fill="${fill}" stroke="${stroke}" stroke-width=".75" opacity="${opacity}"/>`;
 function shade(fill,factor){return '#'+fill.slice(1).match(/../g).map(v=>Math.round(parseInt(v,16)*factor).toString(16).padStart(2,'0')).join('')}
 function box(x,y,w,d,z,h,fill){const p=[[x,y,z],[x+w,y,z],[x+w,y+d,z],[x,y+d,z]],top=p.map(v=>[v[0],v[1],z+h]);const sides=p.map((v,i)=>({pts:[v,p[(i+1)%4],top[(i+1)%4],top[i]],depth:(v[0]+p[(i+1)%4][0])*Math.sin(angle)+(v[1]+p[(i+1)%4][1])*Math.cos(angle)})).sort((a,b)=>a.depth-b.depth);return (mode===2?'':sides.map((s,i)=>poly(s.pts,shade(fill,i%2?.86:.93))).join(''))+poly(top,fill)}
 // 구멍(트임)이나 조각이 있는 층 바닥: 바깥선의 옆면 → 윗면 → 윗면의 선 순서. 직사각형은 box를 그대로 씁니다.
 function slab(b,holes,z,h,fill){
  const rects=footprint(b);if(!holes.length&&rects.length===1)return box(b.x,b.y,b.w,b.d,z,h,fill);
  const left=cutRects(rects,holes),edge=outlineOf(left),depth=p=>p[0]*Math.sin(angle)+p[1]*Math.cos(angle);
  const sides=mode===2?'':edge.slice().sort((p,q)=>depth(p.a)+depth(p.b)-depth(q.a)-depth(q.b)).map(s=>poly([[...s.a,z],[...s.b,z],[...s.b,z+h],[...s.a,z+h]],shade(fill,s.n[0]?.86:.93))).join('');
  return sides+left.map(r=>poly([[r.x,r.y,z+h],[r.x+r.w,r.y,z+h],[r.x+r.w,r.y+r.d,z+h],[r.x,r.y+r.d,z+h]],fill,fill)).join('')+edge.map(s=>{const p=project(...s.a,z+h),q=project(...s.b,z+h);return `<line x1="${p[0]}" y1="${p[1]}" x2="${q[0]}" y2="${q[1]}" stroke="#A8B8CE" stroke-width=".75"/>`}).join('');
 }
 // 바닥 모양의 테두리.
 function shapeLine(b,z,stroke){
  if(!b.pieces)return poly([[b.x,b.y,z],[b.x+b.w,b.y,z],[b.x+b.w,b.y+b.d,z],[b.x,b.y+b.d,z]],'none',stroke);
  return outlineOf(footprint(b)).map(s=>{const p=project(...s.a,z),q=project(...s.b,z);return `<line x1="${p[0]}" y1="${p[1]}" x2="${q[0]}" y2="${q[1]}" stroke="${stroke}"/>`}).join('');
 }
 function txt(x,y,z,text,size=10,fill='#243B5A',weight=400){const p=project(x,y,z);return`<text x="${p[0]}" y="${p[1]}" font-size="${size}" fill="${fill}" opacity=".62" text-anchor="middle" font-weight="${weight}" pointer-events="none">${esc(text)}</text>`}
 // 뚫린 면은 바탕색으로 실선을 지운 뒤 점선을 그립니다(난간은 긴 점선).
 function openMarks(room,x,y,w,d,z,under,wide,thin){
  const ends={n:[[x,y],[x+w,y]],s:[[x,y+d],[x+w,y+d]],w:[[x,y],[x,y+d]],e:[[x+w,y],[x+w,y+d]]};
  return Object.entries(room.open).map(([side,kind])=>{const [p,q]=ends[side].map(a=>project(...a,z)),line=(color,width,dash)=>`<line x1="${p[0]}" y1="${p[1]}" x2="${q[0]}" y2="${q[1]}" stroke="${color}" stroke-width="${width}"${dash?` stroke-dasharray="${dash}"`:''}/>`;return `<g data-open="${esc(side)}" data-open-kind="${esc(kind)}">${line(under,wide)}${line('#33465f',thin,kind==='rail'?'10 4':'4 4')}</g>`}).join('');
 }
 let spaceLabelIndex=0;
 function spaceLabel(x,y,w,d,z,name){
  const corners=[[x,y,z],[x+w,y,z],[x+w,y+d,z],[x,y+d,z]].map(p=>project(...p));
  const [a,b,,c]=corners,u=[b[0]-a[0],b[1]-a[1]],v=[c[0]-a[0],c[1]-a[1]],det=Math.abs(u[0]*v[1]-u[1]*v[0]);
  if(det<.01)return '';
  const bw=Math.abs(u[0])+Math.abs(v[0]),bh=Math.abs(u[1])+Math.abs(v[1]);
  const factor=Math.min(1,det/(Math.abs(v[1])*bw+Math.abs(v[0])*bh||1),det/(Math.abs(u[1])*bw+Math.abs(u[0])*bh||1));
  const width=Math.max(.1,bw*factor-2),height=Math.max(.1,bh*factor-2),cx=(a[0]+corners[2][0])/2,cy=(a[1]+corners[2][1])/2;
  let size=Math.min(interiorSession&&mode===2?13:10,width,height/1.2),lines=wrapSpaceName(name,width,size);
  while(size>.25&&lines.length*size*1.2>height){size*=.9;lines=wrapSpaceName(name,width,size);}
  const id='space-label-'+spaceLabelIndex++,lineHeight=size*1.2;
  return `<defs><clipPath id="${id}"><polygon points="${corners.map(p=>p.join(',')).join(' ')}"/></clipPath></defs><text data-space-label="true" clip-path="url(#${id})" font-size="${size}" fill="#243B5A" opacity=".62" text-anchor="middle" pointer-events="none">${lines.map((line,i)=>{const natural=Array.from(line).reduce((n,c)=>n+(/[\u0000-\u007f]/.test(c)?.62:1)*size,0);return `<tspan x="${cx}" y="${cy+(i-(lines.length-1)/2)*lineHeight+size*.34}" textLength="${Math.min(width,natural)}" lengthAdjust="spacingAndGlyphs">${esc(line)}</tspan>`}).join('')}</text>`;
 }
 const sx=SITE.x,sy=SITE.y,ex=sx+SITE.w,ey=sy+SITE.d;
 const cutaway=+floor<0,groundDepth=Math.max(1,maxBasement())*21+3;
 out+=`<g data-ground="0" opacity="${cutaway?.22:1}">${box(sx,sy,SITE.w,SITE.d,-groundDepth,groundDepth,'#F1F5F9')}</g>`;
 if(!cutaway){for(let i=Math.ceil(sx/10)*10;i<ex;i+=10)out+=poly([[i,sy,0],[i+.03,sy,0],[i+.03,ey,0],[i,ey,0]],'#E0E7EF','#E0E7EF');for(let i=Math.ceil(sy/10)*10;i<ey;i+=10)out+=poly([[sx,i,0],[ex,i,0],[ex,i+.03,0],[sx,i+.03,0]],'#E0E7EF','#E0E7EF');}
 if(!isolated){for(const f of [...FACILITIES].sort((a,b)=>(b.type==='terrace')-(a.type==='terrace'))){let shape=box(f.x,f.y,f.w,f.d,0,f.type==='gate'?8:f.type==='stands'?5:0,FACILITY_TYPES[f.type].color);
 if(['stairs','stands'].includes(f.type)){for(let i=1;i<7;i++)shape+=poly([[f.x,f.y+f.d*i/7,6],[f.x+f.w,f.y+f.d*i/7,6],[f.x+f.w,f.y+f.d*i/7+.1,6],[f.x,f.y+f.d*i/7+.1,6]],'#71839b');}
 if(f.type==='field')shape+=poly([[f.x+f.w*.08,f.y+f.d*.08,1],[f.x+f.w*.92,f.y+f.d*.08,1],[f.x+f.w*.92,f.y+f.d*.92,1],[f.x+f.w*.08,f.y+f.d*.92,1]],'none','white');
 if(f.type==='ramp'){const c=[f.x+f.w/2,f.y+f.d/2],u={n:[0,-1],s:[0,1],e:[1,0],w:[-1,0]}[f.dir],len=(u[0]?f.w:f.d)*.35,wide=(u[0]?f.d:f.w)*.25,tip=[c[0]+u[0]*len,c[1]+u[1]*len],back=[c[0]-u[0]*len,c[1]-u[1]*len];shape+=poly([[tip[0],tip[1],1],[back[0]-u[1]*wide,back[1]+u[0]*wide,1],[back[0]+u[1]*wide,back[1]-u[0]*wide,1]],'#a9793f','#8a6232')}
 if($('labels').checked)shape+=txt(f.x+f.w/2,f.y+f.d/2,10,f.type==='terrace'||f.type==='ramp'?`${f.name} (+${f.h}m)`:f.name,11,'#243B5A',600);out+=`<g data-facility="${esc(f.id)}"><title>${esc(FACILITY_TYPES[f.type].name+' · '+f.name)}</title>${shape}</g>`;
 }}
 const entries=[...BLDGS,...CONNS];const filteredB=selectedBuilding();
 for(const b of entries){if(b.deleted||interiorSession&&b!==interiorBuilding())continue;if(!belongsToBuilding(b.id,filteredB)&&(isolated||!['outside','unknown'].includes(filteredB)))continue;const isConn=!b.fill,activeFloors=floor==='all'?(mode===2?[b.fs[0]]:b.fs):floor==='unknown'||floor==='0'?[]:+floor<0?(!isConn&&bfOf(b)>=-floor?[+floor]:[]):floor===String(ROOF)?(!isConn||connHasRoof(b)?[ROOF]:[]):b.fs.includes(+floor)?[+floor]:[];
 const contextLayers=!['all','unknown'].includes(floor)&&!interiorSession;
 const fls=contextLayers?[...new Set([...b.fs,...(isConn?[]:basementList(b)),...(!isConn||connHasRoof(b)?[ROOF]:[])])]:activeFloors;
 if(!fls.length){if(isolated)continue;for(const r of footprint(b))out+=poly([[r.x,r.y,0],[r.x+r.w,r.y,0],[r.x+r.w,r.y+r.d,0],[r.x,r.y+r.d,0]],'#EAF0F7','#A8B8CE',.8);if($('labels').checked&&!isConn)out+=txt(b.x+b.w/2,b.y+b.d/2,1,NAMES[b.id]+' (윤곽)',10);continue}
 for(const f of fls){const ghost=!activeFloors.includes(f);const z=mode===2?0:levelZ(b,f),h=mode===2?0:f===ROOF?2:16;const holes=isConn?[]:voidRooms(b,f).map(r=>rectIn(b,r));let s=slab(b,holes,z,h,isConn?'#C6E9FF':f<0?'#E2E8F0':b.fill);if(!ghost&&mode===2&&floor!=='all'&&$('labels').checked)for(const o of holes)s+=txt(o.x+o.w/2,o.y+o.d/2,0,'트임(아래층)',10);{for(const rf of (!isConn&&floor==='all'&&f===(mode===2?b.fs[0]:Math.max(...b.fs))?[f,ROOF]:[f])){for(const room of [...roomsFor(interiorPartId(b),rf)].sort((a,b)=>(a.type==='door')-(b.type==='door'))){const at=room.type==='door'&&b.pieces?doorRect(b,room):room,x=b.x+b.w*at.x/100,y=b.y+b.d*at.y/100,w=b.w*at.w/100,d=b.d*at.d/100,rz=rf===ROOF?(mode===2?0:Math.max(...b.fs)*21+2.2):room.type==='door'?z+.2:z+h+.2;let rs;
if(room.type==='door'){
 const door=attachedDoor(room),horizontal=['n','s'].includes(door.wall),low=door.offset-door.span/2,high=door.offset+door.span/2;
 const edge=b.pieces?doorEdge(b,door):null,point=v=>edge===null?[b.x+b.w*(horizontal?v:door.wall==='w'?0:100)/100,b.y+b.d*(horizontal?(door.wall==='n'?0:100):v)/100]:horizontal?[b.x+b.w*v/100,edge]:[edge,b.y+b.d*v/100];
 const a=point(low),c=point(high),base=rf===ROOF?(mode===2?0:Math.max(...b.fs)*21+2):z,top=mode===2?0:base+h+.3;
 const inset=horizontal?[0,b.d*.012*(door.wall==='n'?1:-1)]:[b.w*.012*(door.wall==='w'?1:-1),0];
 rs=`<title>${esc(room.name)} · 벽에 부착된 출입문</title><g data-door-surface="true">`;
 const visible=door.wall==='n'?-Math.cos(angle):door.wall==='s'?Math.cos(angle):door.wall==='w'?-Math.sin(angle):Math.sin(angle);
 if(mode===3&&visible>0)rs+=poly([[...a,base+.2],[...c,base+.2],[...c,base+12],[...a,base+12]],'#338acb','#286da3');
 rs+=poly([[...a,top],[...c,top],[c[0]+inset[0],c[1]+inset[1],top],[a[0]+inset[0],a[1]+inset[1],top]],'#338acb','#286da3')+'</g>';
}else if(rf!==ROOF){rs=`<g data-room-surface="flat">${poly([[x,y,rz],[x+w,y,rz],[x+w,y+d,rz],[x,y+d,rz]],ROOM_TYPES[room.type].color,'#A8B8CE')}</g>`;}
else rs=box(x,y,w,d,rz,mode===2?0:16,ROOM_TYPES[room.type].color);
if(room.stand&&room.type!=='door'){const across=room.stand==='n'||room.stand==='s',deep=Math.min(4,(across?d:w)*.3),sz=rz+(rf===ROOF&&mode===3?16.2:.2);for(let i=0;i<3;i++){const t=deep*(i+.5)/3,q=across?{x,y:room.stand==='n'?y+t:y+d-t,w,d:deep/8}:{x:room.stand==='w'?x+t:x+w-t,y,w:deep/8,d};rs+=`<g data-stand="${room.stand}">${poly([[q.x,q.y,sz],[q.x+q.w,q.y,sz],[q.x+q.w,q.y+q.d,sz],[q.x,q.y+q.d,sz]],'#71839b','#71839b')}</g>`}}
if(room.open&&room.type!=='door')rs+=openMarks(room,x,y,w,d,rz+(rf===ROOF&&mode===3?16.2:.2),ROOM_TYPES[room.type].color,4,2.5);
if(!ghost&&$('labels').checked&&(floor!=='all'||rf===ROOF)){rs+=spaceLabel(x,y,w,d,room.type==='door'?(mode===2?1:(rf===ROOF?Math.max(...b.fs)*21+2:z)+h+2):rz+(rf===ROOF&&mode===3?17:1),room.name)}s+=`<g data-room="${esc(room.id)}" data-room-building="${interiorPartId(b)}" data-room-floor="${rf}" style="cursor:${interiorSession&&mode===2?'move':'inherit'}"><title>${esc(room.name)}</title>${rs}</g>`;}}}
 if(!ghost&&f<0&&mode===3){s+=`<g data-basement-reference="${b.id}">`;for(const [x,y] of [[b.x,b.y],[b.x+b.w,b.y],[b.x+b.w,b.y+b.d],[b.x,b.y+b.d]]){const a=project(x,y,0),p=project(x,y,z);s+=`<line x1="${a[0]}" y1="${a[1]}" x2="${p[0]}" y2="${p[1]}" stroke="#547495" stroke-dasharray="3 2"/>`;}s+=shapeLine(b,0,'#547495')+'</g>';}
 s=`<g data-part="${entries.indexOf(b)}" data-building="${b.id}" data-level="${f}" data-ghost="${ghost}" opacity="${ghost?.4:1}"${ghost?' pointer-events="none" aria-hidden="true"':''}>${s}</g>`;bodies.push({ghost,depth:b.x*Math.sin(angle)+b.y*Math.cos(angle)+f*.01,s});}
 if(activeFloors.length&&$('labels').checked&&!isConn){const z=mode===2?0:(floor==='all'?Math.max(...b.fs):floor===String(ROOF)?Math.max(...b.fs)+1:+floor)*21+5;const p=project(b.x+b.w/2,b.y-1,z);badges.push(`<g pointer-events="none"><rect x="${p[0]-28}" y="${p[1]-15}" width="56" height="23" rx="5" fill="white" opacity=".38"/><text x="${p[0]}" y="${p[1]}" text-anchor="middle" font-size="11" font-weight="600" fill="#243B5A" opacity=".72">${esc(NAMES[b.id])}${+floor<0?' B'+(-floor):''}</text></g>`)}
 }
 bodies.sort((a,b)=>Number(b.ghost)-Number(a.ghost)||a.depth-b.depth);out+=bodies.map(b=>b.s).join('');out+=badges.join('');
 if(mode===2&&$('labels').checked){if(!(+floor<0))for(const l of connLabels()){out+=txt(l.x,l.y,0,l.title,10);out+=txt(l.x,l.y+3,0,'연결통로',9);}out+=txt(SITE.x+SITE.w/2,SITE.y+2,0,'N · 북',12,'#243B5A',600);out+=txt(SITE.x+SITE.w/2,SITE.y+SITE.d-.5,0,'S · 남',12,'#243B5A',600)}
 if($('markers').checked||draft){let arr=filtered().filter(c=>c.x!==null&&(floor!=='all'||!(c.f<0)));if(draft)arr=arr.filter(c=>c.id!==draft.id);if(draft&&draft.x!==null)arr.push(draft);for(const c of arr){const z=mode===2?0:elevation(c),p=project(c.x,c.y,z),active=draft?.id===c.id,co=cameraColor(c,active);if(($('coverage').checked||active)&&c.angle!==null){const a=c.angle*Math.PI/180,half=(c.fov??70)*Math.PI/360,len=c.range??6,points=[[c.x,c.y,z]];for(let i=0;i<=32;i++){const t=a-half+2*half*i/32;points.push([c.x+len*Math.sin(t),c.y-len*Math.cos(t),z])}out+=`<g data-cone="${esc(c.id)}">${poly(points,co,co,.24)}</g>`;if(active){const tip=t=>project(c.x+len*Math.sin(t),c.y-len*Math.cos(t),z),k=1/($('scene').getScreenCTM?.()?.a||1),spots=aimSpots(p,tip(a),tip(a-half),tip(a+half),k);aimOut+=`<line x1="${p[0]}" y1="${p[1]}" x2="${spots.dir[0]}" y2="${spots.dir[1]}" stroke="${co}" stroke-width="${2*k}" stroke-dasharray="${4*k} ${3*k}" pointer-events="none"/>`+Object.entries(AIM_HANDLES).map(([key,[mark,title]])=>{const [x,y]=spots[key];return `<g data-aim-handle="${key}" style="cursor:grab"><title>${title}</title><circle cx="${x}" cy="${y}" r="${20*k}" fill="transparent"/><circle cx="${x}" cy="${y}" r="${12*k}" fill="white" stroke="${co}" stroke-width="${3*k}"/><text x="${x}" y="${y+5*k}" text-anchor="middle" font-size="${14*k}" font-weight="700" fill="${co}" pointer-events="none">${mark}</text></g>`}).join('')}}const r=active?12:($('numbers').checked?9:6);out+=`<g data-camera="${esc(c.id)}" tabindex="0" role="button" aria-label="${c.number}번 ${esc(c.name)} ${floorName(c.f)}" style="cursor:${draft?'move':'pointer'}"><title>${c.number}번 · ${esc(c.name)} · ${floorName(c.f)}</title><circle cx="${p[0]}" cy="${p[1]}" r="${r+3}" fill="white" opacity=".65"/><circle cx="${p[0]}" cy="${p[1]}" r="${r}" fill="${co}" stroke="white" stroke-width="1.5"/>${$('numbers').checked||active?`<text x="${p[0]}" y="${p[1]+3}" text-anchor="middle" fill="white" font-size="8" font-weight="600" pointer-events="none">${c.number}</text>`:''}</g>`}}
 if(interiorSession&&mode===2){const b=interiorBuilding();out+=shapeLine(b,0,roomDrawing==='door'?'#f59e0b':'#7c9bbb');}
 if(interiorSession&&interiorSelection){const b=interiorBuilding(),r=roomsFor(interiorPartId(b),+floor).find(r=>r.id===interiorSelection);if(r){const at=r.type==='door'&&b.pieces?doorRect(b,r):r,x=b.x+b.w*at.x/100,y=b.y+b.d*at.y/100,w=b.w*at.w/100,d=b.d*at.d/100,z=mode===2?0:(+floor<0?+floor*21+19:+floor===ROOF?Math.max(...b.fs)*21+18:(+floor-1)*21+18),h=project(x+w,y+d,z);out+=`<g class="layout-outline" pointer-events="none">${poly([[x,y,z],[x+w,y,z],[x+w,y+d,z],[x,y+d,z]],'none','#176bdf')}</g>`;if(r.open&&r.type!=='door')out+=`<g pointer-events="none">${openMarks(r,x,y,w,d,z,'#fff',8,4)}</g>`;if(mode===2&&r.type==='door'){const door=attachedDoor(r),horizontal=['n','s'].includes(door.wall);for(const [end,v] of [['start',door.offset-door.span/2],['end',door.offset+door.span/2]]){const edge=b.pieces?doorEdge(b,door):null,px=edge!==null&&!horizontal?edge:b.x+b.w*(horizontal?v:door.wall==='w'?0:100)/100,py=edge!==null&&horizontal?edge:b.y+b.d*(horizontal?(door.wall==='n'?0:100):v)/100,p=project(px,py);out+=`<rect data-room-resize="${end}" x="${p[0]-7}" y="${p[1]-7}" width="14" height="14" rx="3" fill="white" stroke="#2563eb" stroke-width="3" style="cursor:${horizontal?'ew':'ns'}-resize"><title>문 폭 조절</title></rect>`;}}else if(mode===2){const a=project(x,y),c=project(x+w,y+d),left=a[0],top=a[1],width=c[0]-left,height=c[1]-top;
for(const [dir,x1,y1,x2,y2] of [['n',left,top,left+width,top],['s',left,top+height,left+width,top+height],['w',left,top,left,top+height],['e',left+width,top,left+width,top+height]])out+=`<line data-room-resize="${dir}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="transparent" stroke-width="14" style="cursor:${dir==='n'||dir==='s'?'ns':'ew'}-resize"/>`;
for(const [dir,px,py] of [['nw',left,top],['n',left+width/2,top],['ne',left+width,top],['e',left+width,top+height/2],['se',left+width,top+height],['s',left+width/2,top+height],['sw',left,top+height],['w',left,top+height/2]])out+=`<rect data-room-resize="${dir}" x="${px-6}" y="${py-6}" width="12" height="12" rx="2" fill="white" stroke="#2563eb" stroke-width="2" style="cursor:${dir==='n'||dir==='s'?'ns':dir==='e'||dir==='w'?'ew':dir==='ne'||dir==='sw'?'nesw':'nwse'}-resize"><title>공간 크기 조절</title></rect>`;
};}}
 if(layoutSession){const b=[...BLDGS,...CONNS][layoutIndex],z=mode===2?0:Math.max(...b.fs)*21;out+=`<g class="layout-outline" pointer-events="none">${shapeLine(b,z,'#176bdf')}</g>`;if(mode===2)out+=layoutHandles(b);}
 if(siteSession&&typeof drawSiteHandles==='function')out+=drawSiteHandles();
 $('scene').innerHTML=out+aimOut;$('northArrow').style.transform=`rotate(${mode===2?0:Math.atan2(Math.sin(angle),Math.cos(angle)*.63)*180/Math.PI}deg)`;$('scene').querySelectorAll('[data-camera]').forEach(g=>{g.onclick=e=>{if(draft||layoutSession||interiorSession||siteSession||clickBlocked)return;e.stopPropagation();edit(g.dataset.camera)};g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();if(!layoutSession&&!interiorSession&&!siteSession)edit(g.dataset.camera)}}});
}
function getDraft(){const old=cameras.find(c=>c.id===$('cid').value);const n=old?.number??Math.max(0,...cameras.map(c=>c.number))+1;const f=$('cf').value===''?null:+$('cf').value;return {...(old||{id:'CCTV-'+makeId(),number:n,sourceLocation:'',sourceRow:null,sourceSheet:'사용자 추가'}),name:$('cname').value.trim(),monitor:$('cm').value.trim(),channel:$('cc').value===''?null:+$('cc').value,b:$('cb').value,f,x:$('cx').value===''?null:+$('cx').value,y:$('cy').value===''?null:+$('cy').value,angle:$('ca').value===''?null:+$('ca').value,fov:+$('cFov').value,range:+$('cRange').value,installationType:$('cInstallation').value,positionStatus:$('cp').value,status:$('cs').value,checkedAt:$('cd').value,note:$('cn').value,photo:editorPhoto,updatedAt:new Date().toISOString()}}
function validateForm(c,forMap=false){if(photoBusy){$('formError').textContent='사진을 처리하는 중입니다. 잠시 기다려 주세요.';return false;}if(!$('cameraForm').reportValidity())return false;if(c.f<0&&c.positionStatus!=='미배치'&&basementsOf(c.b)< -c.f){$('formError').textContent=`${NAMES[c.b]??'이 건물'}에는 ${floorName(c.f)}이 없습니다. 층을 고치거나 구조 편집에서 지하층 수를 늘리세요.`;return false}if(!c.name||!c.monitor){$('formError').textContent='이름과 모니터를 입력하세요.';return false}if(forMap&&(c.b==='unknown'||c.f===null)){$('formError').textContent='지도에 배치할 건물·구역과 층을 먼저 지정하세요.';return false}if(c.positionStatus==='미배치'){c.x=null;c.y=null}if(forMap){if(c.x===null||c.y===null){c.x=null;c.y=null;c.positionStatus='미배치'}}if(!valid([c])){$('formError').textContent='위치가 있는 기록에는 건물·층과 X/Y 좌표가 필요합니다. 위치를 모르면 미배치를 선택하세요.';return false}return true}
function edit(id){if(window.CampusPlace?.active||draft||layoutSession||interiorSession||siteSession)return toast('현재 편집을 저장하거나 취소해 주세요.');selected=id;const c=cameras.find(c=>c.id===id)||{id:'',number:Math.max(0,...cameras.map(c=>c.number))+1,name:'',monitor:cameras.at(-1)?.monitor||'',channel:null,b:'unknown',f:null,x:null,y:null,angle:null,positionStatus:'미배치',status:'미확인',checkedAt:'',note:''};photoGeneration++;photoBusy=false;editorPhoto=c.photo||'';$('photoFile').value='';$('photoStatus').textContent='';renderPhoto();$('cid').value=c.id;$('cameraRecall').hidden=!!c.id||!cameras.length;$('recallNumber').value='';syncRecallSelection();$('editTitle').textContent=c.id?`${c.number}번 · CCTV 상세${authState.authenticated?'':' (조회)'}`:'CCTV 등록';const source=SEED.find(s=>s.id===id);$('original').textContent=source?`원본: 전체목록 ${source.sourceRow}행 / 연번 ${source.number}\n${source.sourceLocation}\n모니터: ${source.monitor} · 채널: ${source.channel??'미기재'}`:'사용자가 추가하는 기록입니다.';$('original').hidden=!c.id;for(const [field,val]of Object.entries({cInstallation:c.installationType??'installed',cname:c.name,cm:c.monitor,cc:c.channel,cb:c.b,cf:c.f,cs:c.status,cp:placementLabel(c)==='배치'?'사용자 확인':'미배치',cx:c.x,cy:c.y,ca:c.angle,cFov:c.fov??70,cRange:c.range??6,cd:c.checkedAt,cn:c.note}))$(field).value=val??'';$('delete').hidden=!c.id;$('formError').textContent='';syncAccessUI();$('editor').showModal()}
function upsert(c){const next=clone(cameras),i=next.findIndex(v=>v.id===c.id);if(i>=0)next[i]=c;else next.push(c);return next}
function closeMove(){draft=null;draftOriginal=null;drag=null;$('building').disabled=false;['search','monitorFilter','positionFilter','statusFilter'].forEach(id=>$(id).disabled=false);if(solidReturn){solidReturn=false;if(mode===3)mode=4}render()}
function beginMove(c,kind='move',options={}){if(!requireEditor())return;draftOriginal=clone(options.original??c);editKind=kind;draft=clone(c);draft.angle??=0;draft.fov??=70;draft.range??=6;if(mode===4){mode=3;solidReturn=true}if(!options.keepView){floor=String(c.f);$('building').value='all';}$('markers').checked=true;$('building').disabled=true;['search','monitorFilter','positionFilter','statusFilter'].forEach(id=>$(id).disabled=true);$('editor').close();render();document.querySelector('.viewer').scrollIntoView({behavior:'smooth',block:'start'});toast('번호를 끌어 위치를, 둥근 손잡이를 끌어 방향(⟳)·시야각(◂▸)·거리(↕)를 조절하세요. 한 번에 저장합니다.')}
function syncRecallSelection(){
 const c=cameras.find(c=>c.number===Number($('recallNumber').value));
 $('recallInfo').textContent=c?`${c.number}번 · ${c.name} · 현재 ${NAMES[c.b]} ${floorName(c.f)}`:'목록의 CCTV 번호를 넣으세요.';
 const viewBuilding=selectedBuilding(),bid=viewBuilding!=='all'&&viewBuilding!=='unknown'?viewBuilding:c?.b??'unknown';
 $('recallBuilding').innerHTML=Object.entries(NAMES).filter(([id])=>id!=='unknown'&&(![...BLDGS,...CONNS].some(b=>b.id===id)||[...BLDGS,...CONNS].some(b=>b.id===id&&!b.deleted))).map(([id,name])=>`<option value="${id}">${esc(name)}</option>`).join('');
 $('recallBuilding').value=bid;const selectedFloor=!['all','unknown'].includes(floor)?Number(floor):c?.f;
 $('recallFloor').value=selectedFloor===null||selectedFloor===undefined?'':String(selectedFloor);
}
function recallCamera(){
 if(!requireEditor())return false;
 if(draft||layoutSession||interiorSession||siteSession)return toast('현재 편집을 저장하거나 취소한 후 불러오세요.');
 const c=cameras.find(c=>c.number===Number($('recallNumber').value));
 if(!c){$('recallInfo').textContent='해당 번호의 CCTV가 없습니다. 목록의 번호를 확인하세요.';return false;}
 const b=$('recallBuilding').value,f=$('recallFloor').value===''?null:Number($('recallFloor').value);
 if(!b||b==='unknown'||f===null||!validFloor(f)||f<0&&basementsOf(b)< -f){$('recallInfo').textContent='배치할 건물·구역과 층을 선택하세요. 지하는 그 지하층이 있는 건물만 가능합니다.';return false;}
 beginMove({...c,b,f,x:null,y:null,positionStatus:'미배치'},'move',{keepView:true,original:c});
 toast('현재 화면에서 설치 위치를 클릭하세요. 저장 전까지 기존 CCTV는 변경되지 않습니다.');return true;
}
$('recallNumber').oninput=syncRecallSelection;
$('cameraRecallForm').onsubmit=e=>{e.preventDefault();recallCamera()};
function syncAim(){$('cameraMoveMode').setAttribute('aria-pressed',String(editKind==='move'));$('cameraAimMode').setAttribute('aria-pressed',String(editKind==='aim'));for(const [id,key] of [['aimAngle','angle'],['aimFov','fov'],['aimRange','range']])$(id).value=draft[key];$('aimFovValue').textContent=draft.fov+'°';$('aimRangeValue').textContent=draft.range;}
function pointAim(e){const p=pointerWorld(e),dx=p.x-draft.x,dy=p.y-draft.y;if(Math.hypot(dx,dy)<.1)return;draft.angle=Math.round(((Math.atan2(dx,-dy)*180/Math.PI+360)%360)*100)/100;if(draft.angle>=360)draft.angle=0;syncAim();draw()}
function pointerWorld(e){const p=new DOMPoint(e.clientX,e.clientY).matrixTransform($('scene').getScreenCTM().inverse());if(interiorSession&&mode===2){const b=interiorBuilding();return{x:b.x+(p.x-80)/840*b.w,y:b.y+(p.y-170)/420*b.d}}const pan=viewingOffset(),q=zoom*siteScale();let x,y;
if(mode===3){const z=draft?elevation(draft):0,X=(p.x-500-pan.x)/q,Y=((p.y-400-pan.y)/q+z)/.63;x=SITE.x+SITE.w/2+(X*Math.cos(angle)+Y*Math.sin(angle))/7;y=SITE.y+SITE.d/2+(-X*Math.sin(angle)+Y*Math.cos(angle))/6;}
else{x=SITE.x+SITE.w/2+(p.x-500-pan.x)/(7.3*q);y=SITE.y+SITE.d/2+(p.y-380-pan.y)/(6.6*q);}
return{x:Math.round(Math.max(SITE.x,Math.min(SITE.x+SITE.w,x))*100)/100,y:Math.round(Math.max(SITE.y,Math.min(SITE.y+SITE.d,y))*100)/100}}

$('scene').onpointerdown=e=>{if(e.button!==0&&e.button!==1)return;if(!layoutSession&&!interiorSession&&!siteSession&&!e.target.closest('[data-camera]')&&(panTool||e.shiftKey||e.button===1||!draft&&mode===2)){const p=screenPoint(e);drag={kind:'pan',start:p,base:{...viewPan}};$('scene').setPointerCapture(e.pointerId);e.preventDefault();return}if(e.button!==0)return;if(siteSession){sitePointerDown(e);return}const target=e.target.closest('[data-camera]');if(interiorSession&&mode===2){startRoomDrag(e);return}if(layoutSession&&mode===2){const handle=e.target.closest('[data-layout-resize]'),part=e.target.closest('[data-part]');if(!part&&!handle)return;if(part)layoutIndex=+part.dataset.part;syncLayoutFields();drag={kind:'layout',dir:handle?.dataset.layoutResize,start:pointerWorld(e),base:snapshot(),box:clone([...BLDGS,...CONNS][layoutIndex])};draw();$('scene').setPointerCapture(e.pointerId);return}if(draft){if(target&&target.dataset.camera!==draft.id)return;const handle=e.target.closest('[data-aim-handle]')?.dataset.aimHandle,aiming=!!handle||editKind==='aim'&&!target;if(aiming&&draft.x===null)return;const from={angle:draft.angle??0,fov:draft.fov??70,range:draft.range??6};drag={kind:aiming?'aim':'place',oldX:draft.x,oldY:draft.y,old:from,handle,p0:handle&&pointerWorld(e)};if(handle);else if(aiming)pointAim(e);else{Object.assign(draft,pointerWorld(e));draw();}$('saveMove').disabled=false}else{if(target)return;drag={kind:'rotate',x:e.clientX,a:angle}}$('scene').setPointerCapture(e.pointerId)};
$('scene').onpointermove=e=>{if(siteSession){sitePointerMove(e);return}if(!drag)return;if(drag.kind==='pan'){const p=screenPoint(e);viewPan={x:drag.base.x+p.x-drag.start.x,y:drag.base.y+p.y-drag.start.y};draw();return}if(drag.kind==='room'||drag.kind==='roomResize'){moveRoomDrag(e);return}if(drag.kind==='layout'){const p=pointerWorld(e),b=drag.box;restoreSnapshot(drag.base);let next=layoutDragRect(b,drag.dir,p.x-drag.start.x,p.y-drag.start.y);if(!e.altKey)next=snapRect(next,drag.dir,[...BLDGS,...CONNS].filter((o,i)=>i!==layoutIndex&&!o.deleted),SITE,1/(zoom*siteScale()));const ok=applyLayout(next);const error=$('layoutError').textContent;syncLayoutFields();if(!ok){$('layoutError').textContent=error;draw();}return}if(drag.kind==='aim'){if(!drag.handle)pointAim(e);else{const v=aimDrag(drag.handle,drag.old,draft,drag.p0,pointerWorld(e));if(v){Object.assign(draft,v);syncAim();draw()}}}else if(drag.kind==='place'){Object.assign(draft,pointerWorld(e));draw()}else if(mode===3){angle=drag.a+(e.clientX-drag.x)*.005;draw()}};
$('scene').onpointerup=()=>{if(siteSession){sitePointerEnd(false);return}if(drag?.kind==='place'){clickBlocked=true;setTimeout(()=>clickBlocked=false,0)}drag=null};$('scene').onpointercancel=()=>{if(drag?.kind==='pan'){viewPan=drag.base;draw();}if(siteSession){sitePointerEnd(true);return}if(drag?.kind==='room'||drag?.kind==='roomResize'){INTERIORS=drag.base;syncRoomFields();draw()}if(drag?.kind==='layout'){restoreSnapshot(drag.base);syncLayoutFields();draw()}if(drag?.kind==='aim'){Object.assign(draft,drag.old);syncAim();draw()}if(drag?.kind==='place'){draft.x=drag.oldX;draft.y=drag.oldY;draw()}drag=null};
function scale(v){if(interiorSession&&mode===2)return toast('실내 편집 평면은 화면에 맞춰 확대되어 있습니다.');zoom=Math.max(minZoom(),Math.min(2.5,zoom*v));draw()}$('scene').onwheel=e=>{e.preventDefault();if(siteSession&&siteWheel(e))return;const p=screenPoint(e),old=zoom,canPan=!layoutSession&&!interiorSession&&!siteSession;scale(e.deltaY>0?.94:1.06);if(canPan){const ratio=zoom/old;viewPan={x:p.x-500-(p.x-500-viewPan.x)*ratio,y:p.y-(mode===3?400:380)-(p.y-(mode===3?400:380)-viewPan.y)*ratio};draw()}};
let editorPhoto='',photoBusy=false,photoGeneration=0;
function renderPhoto(){const img=$('photoPreview');img.hidden=!editorPhoto;if(editorPhoto)img.src=editorPhoto;else img.removeAttribute('src');$('photoEmpty').hidden=!!editorPhoto;}
$('photoRemove').onclick=()=>{if(!requireEditor())return;photoGeneration++;photoBusy=false;editorPhoto='';$('photoFile').value='';$('photoStatus').textContent='사진 삭제 예정 · 저장하면 반영됩니다.';renderPhoto()};
$('photoFile').onchange=async e=>{
 if(!requireEditor())return;const file=e.target.files[0];if(!file)return;
 const generation=++photoGeneration;photoBusy=true;$('photoStatus').textContent='사진을 축소하는 중…';
 let bitmap;
 try{
  if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>10*1024*1024)throw Error('JPG·PNG·WebP 형식의 10MB 이하 사진을 선택하세요.');
  bitmap=await createImageBitmap(file);if(bitmap.width*bitmap.height>40000000)throw Error('사진 해상도가 너무 큽니다. 4천만 화소 이하로 줄여 주세요.');
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');let scale=Math.min(1,960/Math.max(bitmap.width,bitmap.height)),result='';
  for(let i=0;i<8;i++){canvas.width=Math.max(1,Math.round(bitmap.width*scale));canvas.height=Math.max(1,Math.round(bitmap.height*scale));ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);result=canvas.toDataURL('image/jpeg',0.78);if(result.length<=160000)break;scale*=0.8;}
  if(!validPhoto(result))throw Error('사진 용량을 줄일 수 없습니다. 더 작은 사진을 선택하세요.');
  if(generation!==photoGeneration)return;editorPhoto=result;renderPhoto();$('photoStatus').textContent='첨부 준비 완료 · 저장하면 반영됩니다.';
 }catch(err){if(generation===photoGeneration)$('photoStatus').textContent=err.message||'사진을 읽을 수 없습니다.';}
 finally{bitmap?.close();if(generation===photoGeneration){photoBusy=false;e.target.value='';}}
};

$('cameraForm').onsubmit=e=>{e.preventDefault();if(!requireEditor())return;const c=getDraft();if(!validateForm(c))return;const was=cameras.find(o=>o.id===c.id);if(was&&(was.x!==c.x||was.y!==c.y||was.f!==c.f||was.b!==c.b))delete c.mount;$('editor').close();commit(upsert(c))};$('pick').onclick=()=>{const c=getDraft();if(validateForm(c,true))beginMove(c)};$('saveMove').onclick=()=>{if(!draft||draft.x===null||!requireEditor())return;const c={...draft,positionStatus:draft.x!==draftOriginal?.x||draft.y!==draftOriginal?.y?'사용자 확인':draft.positionStatus,updatedAt:new Date().toISOString()};if(draft.x!==draftOriginal?.x||draft.y!==draftOriginal?.y)delete c.mount;const next=upsert(c);closeMove();commit(next,'CCTV 위치와 촬영 방향을 함께 저장했습니다.')};$('cancelMove').onclick=()=>{closeMove();toast('편집을 취소했습니다.')};$('undo').onclick=()=>{if(!requireEditor()||!history.length||editBusy())return;const old=history[history.length-1];commit(old.cameras,'직전 편집을 서버에서 되돌렸습니다.',old.structure,old.interiors,{undo:true})};$('delete').onclick=()=>{if(!requireEditor())return;if(confirm('이 기록을 목록에서 삭제할까요? 편집 취소로 되돌릴 수 있습니다.')){const id=$('cid').value;$('editor').close();commit(cameras.filter(c=>c.id!==id),'기록을 삭제했습니다.')}};
$('add').onclick=()=>edit();document.querySelectorAll('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close());$('building').onchange=render;['monitorFilter','positionFilter','statusFilter'].forEach(id=>$(id).onchange=render);$('search').oninput=render;['markers','coverage','labels','numbers'].forEach(id=>$(id).onchange=draw);$('clearFilters').onclick=()=>{if(draft||layoutSession||interiorSession||siteSession)return toast('현재 편집을 먼저 저장하거나 취소하세요.');floor='all';$('building').value='all';$('search').value='';['monitorFilter','positionFilter','statusFilter'].forEach(id=>$(id).value='all');render()};
$('view3').onclick=()=>{if(siteSession)return toast('현재 편집을 먼저 저장하거나 취소하세요.');leaveSolidEdit(3);mode=3;render()};$('view2').onclick=()=>{leaveSolidEdit(2);mode=2;render()};$('view3d').onclick=()=>{if(siteSession||interiorSession||draft)return toast('현재 편집을 먼저 저장하거나 취소하세요.');window.Map3D?.picked();mode=4;render()};$('panView').onclick=()=>{panTool=!panTool;$('panView').setAttribute('aria-pressed',String(panTool));$('panView').classList.toggle('selected',panTool);render()};$('reset').onclick=()=>{if(layoutSession||interiorSession||siteSession){angle=-Math.PI/4;zoom=1;viewPan={x:0,y:0};}else fitDefaultView();if(mode===4)window.Map3D?.refit(true);draw()};$('plus').onclick=()=>scale(1.15);$('minus').onclick=()=>scale(1/1.15);$('sceneNav').onclick=()=>document.querySelector('.viewer').scrollIntoView({behavior:'smooth'});$('cameraNav').onclick=()=>document.querySelector('.list-section').scrollIntoView({behavior:'smooth'});$('planNav').onclick=()=>$('plan').showModal();$('sourceNav').onclick=()=>$('sources').showModal();
$('export').onclick=()=>{if(layoutSession||interiorSession||draft||siteSession)return toast('편집을 저장하거나 취소한 후 백업하세요.');const a=document.createElement('a'),url=URL.createObjectURL(new Blob([JSON.stringify({schema:SCHEMA,school:SCHOOL.name,sourceDate:SCHOOL.sourceDate,exportedAt:new Date().toISOString(),cameras,structure:structure(),interiors:clone(INTERIORS)},null,2)],{type:'application/json'}));a.href=url;a.download=SCHOOL.shortName+'_CCTV_편집백업.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};$('import').onclick=()=>{if(!requireEditor())return;if(draft||layoutSession||interiorSession||siteSession)return toast('편집을 저장하거나 취소한 후 불러오세요.');$('jsonFile').click()};$('jsonFile').onchange=async e=>{if(!requireEditor())return;const f=e.target.files[0];if(!f)return;if(draft||layoutSession||interiorSession||siteSession){e.target.value='';return toast('편집을 저장하거나 취소한 후 불러오세요.')}try{if(f.size>48*1024*1024)throw Error('size');const d=upgradeState(JSON.parse(await f.text()));const st=d.structure??structure();if(d.schema!==SCHEMA||(d.structure!==undefined&&!validStructure(d.structure))||!valid(d.cameras,st)||(d.interiors!==undefined&&!validInteriors(d.interiors,st)))throw Error('schema');if(confirm(`현재 목록을 백업의 ${d.cameras.length}개 기록으로 교체할까요? ${d.structure?'건물 구조도 함께 불러옵니다.':'구조 없는 이전 백업: 현재 건물 구조는 유지합니다.'}`))commit(d.cameras,'백업을 불러왔습니다.',d.structure??structure(),d.interiors??INTERIORS)}catch{toast('유효한 '+SCHOOL.shortName+' CCTV 백업 JSON이 아닙니다.')}e.target.value=''};
window.addEventListener('beforeunload',e=>{if(draft||layoutSession||interiorSession||siteSession||$('siteDialog').open||pendingSave||saving){e.preventDefault();e.returnValue=''}});
function deleteCorridorPreview(){
 if(!layoutSession||!requireEditor())return false;const index=layoutIndex-BLDGS.length,part=CONNS[index];if(!part||part.deleted)return false;
 const siblings=CONNS.filter(c=>c.id===part.id&&!c.deleted);
 const affected=new Set(cameras.filter(c=>{if(c.b!==part.id)return false;if(siblings.length===1)return true;if(c.x===null)return false;const inside=siblings.filter(b=>c.x>=b.x&&c.x<=b.x+b.w&&c.y>=b.y&&c.y<=b.y+b.d);return (inside.length?inside:siblings).slice().sort((a,b)=>Math.hypot(c.x-a.x-a.w/2,c.y-a.y-a.d/2)-Math.hypot(c.x-b.x-b.w/2,c.y-b.y-b.d/2))[0]===part;}).map(c=>c.id));
 const segment=CONNS.slice(0,index+1).filter(c=>c.id===part.id).length;
 if(!confirm(`${NAMES[part.id]} · 구간 ${segment}만 삭제할까요? 건물과 다른 구간은 유지합니다. 위치 기준으로 이 구간에 속하는 CCTV ${affected.size}개는 기록을 유지하고 미배치로 전환합니다.`))return false;
 part.deleted=true;cameras=cameras.map(c=>affected.has(c.id)?{...c,b:'unknown',f:null,x:null,y:null,positionStatus:'미배치',updatedAt:new Date().toISOString()}:c);
 layoutIndex=BLDGS.findIndex(b=>!b.deleted);syncBuildingNames();$('layoutPart').innerHTML=[...BLDGS,...CONNS].map((b,i)=>b.deleted?'':`<option value="${i}">${esc(NAMES[b.id])}${i>=BLDGS.length?' · 구간 '+CONNS.slice(0,i-BLDGS.length+1).filter(c=>c.id===b.id).length:''}</option>`).join('');syncLayoutFields();render();toast('통로 구간을 삭제했습니다. 구조 저장을 눌러 확정하세요.');return true;
}
function deleteBuildingPreview(){
 if(!layoutSession||!requireEditor())return false;const b=BLDGS[layoutIndex];if(!b||b.deleted)return false;
 if(BLDGS.filter(b=>!b.deleted).length<=1){toast('최소 한 개의 건물은 남겨 주세요.');return false;}
 const links=[...new Set(CONNS.filter(c=>c.from===b.id||c.to===b.id).map(c=>c.id))],ids=new Set([b.id,...links]),count=cameras.filter(c=>ids.has(c.b)).length;
 if(!confirm(`${NAMES[b.id]}을 삭제할까요? 연결통로 ${CONNS.filter(c=>!c.deleted&&links.includes(c.id)).length}개 구간도 삭제됩니다. 해당 CCTV ${count}개는 기록을 유지하고 미배치로 전환됩니다. 실내 배치는 보존됩니다. 구조 저장 전 취소하거나 저장 후 편집 취소로 복원할 수 있습니다.`))return false;
 b.deleted=true;for(const c of CONNS)if(links.includes(c.id))c.deleted=true;
 cameras=cameras.map(c=>ids.has(c.b)?{...c,b:'unknown',f:null,x:null,y:null,positionStatus:'미배치',updatedAt:new Date().toISOString()}:c);
 layoutIndex=BLDGS.findIndex(b=>!b.deleted);syncBuildingNames();$('layoutPart').innerHTML=[...BLDGS,...CONNS].map((b,i)=>b.deleted?'':`<option value="${i}">${esc(NAMES[b.id])}</option>`).join('');syncLayoutFields();render();toast('삭제를 미리보기에 반영했습니다. 구조 저장을 눌러 확정하세요.');return true;
}
function layoutDragRect(b,dir,dx,dy){let x=b.x,y=b.y,right=x+b.w,bottom=y+b.d;const clamp=(n,a,z)=>Math.max(a,Math.min(z,n));if(!dir){x=clamp(x+dx,SITE.x,SITE.x+SITE.w-b.w);y=clamp(y+dy,SITE.y,SITE.y+SITE.d-b.d);right=x+b.w;bottom=y+b.d;}else{if(dir.includes('w'))x=clamp(x+dx,SITE.x,right-1);if(dir.includes('e'))right=clamp(right+dx,x+1,SITE.x+SITE.w);if(dir.includes('n'))y=clamp(y+dy,SITE.y,bottom-1);if(dir.includes('s'))bottom=clamp(bottom+dy,y+1,SITE.y+SITE.d);}return {...b,x,y,w:right-x,d:bottom-y};}
function layoutHandles(b){const [x,y]=project(b.x,b.y),[r,t]=project(b.x+b.w,b.y+b.d),w=r-x,h=t-y;let out='';for(const [dir,a,c,d,e] of [['n',x,y,r,y],['s',x,t,r,t],['w',x,y,x,t],['e',r,y,r,t]])out+=`<line data-layout-resize="${dir}" x1="${a}" y1="${c}" x2="${d}" y2="${e}" stroke="transparent" stroke-width="14" style="cursor:${dir==='n'||dir==='s'?'ns':'ew'}-resize"/>`;for(const [dir,a,c] of [['nw',x,y],['n',x+w/2,y],['ne',r,y],['e',r,y+h/2],['se',r,t],['s',x+w/2,t],['sw',x,t],['w',x,y+h/2]])out+=`<rect data-layout-resize="${dir}" x="${a-6}" y="${c-6}" width="12" height="12" rx="2" fill="white" stroke="#2563eb" stroke-width="2" style="cursor:${dir==='n'||dir==='s'?'ns':dir==='e'||dir==='w'?'ew':dir==='ne'||dir==='sw'?'nesw':'nwse'}-resize"><title>건물 크기 조절</title></rect>`;return out;}
function syncLayoutUI(){
 syncInteriorUI();$('layoutPanel').hidden=!layoutSession||mode===4;syncSolidUI();$('editLayout').disabled=!!draft||!!layoutSession||!!interiorSession||!!siteSession;
 if(layoutSession){$('hint').textContent=mode===2?'건물 안쪽: 이동 · 테두리·모서리: 크기 조절':'드래그: 회전 · 입력값 변경: 구조 수정';$('building').disabled=true;}
 if(siteSession)$('building').disabled=true;
}
function syncLayoutFields(){const b=[...BLDGS,...CONNS][layoutIndex];$('layoutPart').value=layoutIndex;for(const k of ['x','y','w','d'])$('layout'+k).value=Math.round(b[k]*100)/100;$('layoutFirst').value=Math.min(...b.fs);$('layoutLast').value=Math.max(...b.fs);$('layoutFirst').disabled=$('layoutLast').disabled=false;$('layoutBasement').value=String(bfOf(b));$('layoutBasement').disabled=layoutIndex>=BLDGS.length;$('layoutHeight').innerHTML=heightOptions(b.z||0);$('layoutPark').checked=!!b.park;$('layoutHeight').disabled=$('layoutPark').disabled=$('layoutShape').disabled=layoutIndex>=BLDGS.length;$('layoutParkNote').textContent=b.park?parkNote(b):'';$('layoutFollow').disabled=layoutIndex>=BLDGS.length;$('buildingDelete').textContent=layoutIndex>=BLDGS.length?'선택 통로 구간 삭제':'선택 건물 삭제';$('buildingDelete').disabled=layoutIndex<BLDGS.length&&BLDGS.filter(b=>!b.deleted).length<=1;$('layoutError').textContent='';}
function transformCameras(records,old,b){return records.map(c=>{if(c.b!==old.id||c.x===null)return c;const x=b.x+(c.x-old.x)*b.w/old.w,y=b.y+(c.y-old.y)*b.d/old.d;return {...c,x:Math.round(x*100)/100,y:Math.round(y*100)/100,updatedAt:new Date().toISOString()}})}
function followCorridors(v,old,next){
 const moved=[];
 // 꺾인 통로: 같은 층에서 맞닿은 같은 id의 구간이 있으면 한 조각만 늘이거나 옮길 수 없으므로 통째로 그대로 둔다.
 const near=(p,q,a,s)=>p[a]<=q[a]+q[s]+.03&&q[a]<=p[a]+p[s]+.03,bent=v.connections.map(c=>v.connections.some(o=>o!==c&&o.id===c.id&&!o.deleted&&o.fs.some(f=>c.fs.includes(f))&&near(c,o,'x','w')&&near(c,o,'y','d')));
 for(let i=0;i<v.connections.length;i++){
  const c=v.connections[i];
  if(c.deleted||bent[i]||c.from===undefined||![c.from,c.to].includes(old.id))continue;
  let o=v.buildings.find(b=>b.id===(c.from===old.id?c.to:c.from));if(!o||o.deleted)continue;
  // 조각 건물은 통로가 맞닿은 조각끼리 계산합니다.
  const touch=p=>near(c,p,'x','w')&&near(c,p,'y','d');let was=old,now=next;
  if(old.pieces){const rs=footprint(old),k=Math.max(0,rs.findIndex(touch));was={...rs[k],id:old.id};now={...footprint(next)[k],id:old.id}}
  if(o.pieces){const rs=footprint(o);o={...(rs.find(touch)??rs[0]),id:o.id}}
  // 옮기기 전 두 건물의 위치로 통로 방향을 정한다: 동서로 겹치고 남북으로 떨어져 있으면 남북 통로, 반대면 동서 통로. 대각선이면 따라가지 않는다.
  const ox=Math.min(was.x+was.w,o.x+o.w)-Math.max(was.x,o.x),oy=Math.min(was.y+was.d,o.y+o.d)-Math.max(was.y,o.y);
  const ns=ox>=1&&oy<=0,ew=oy>=1&&ox<=0;if(!ns&&!ew)continue;
  const [A,AS,G,GS]=ns?['x','w','y','d']:['y','d','x','w'],pre=was[G]<o[G]?[was,o]:[o,was],firstId=pre[0].id;
  // 두 건물 사이를 곧게 잇는 구간만 따라간다(꺾인 통로의 조각은 그대로 둔다).
  if(c[G]>pre[0][G]+pre[0][GS]+.01||c[G]+c[GS]<pre[1][G]-.01)continue;
  const n=firstId===old.id?now:o,s=firstId===old.id?o:now;
  const left=Math.max(n[A],s[A]),right=Math.min(n[A]+n[AS],s[A]+s[AS]),g0=n[G]+n[GS],gap=s[G]-g0;
  const fs=[...c.fs];
  if(right-left<1||gap<1||!fs.length)throw Error(`${NAMES[n.id]}–${NAMES[s.id]} 통로가 연결될 공간이 부족합니다. 건물이 ${ns?'동서':'남북'}로 겹치는 구간과 ${ns?'남북':'동서'} 간격을 유지하세요.`);
  const size=Math.min(c[AS]*now[AS]/was[AS],right-left),center=now[A]+(c[A]+c[AS]/2-was[A])*now[AS]/was[AS];
  const updated={...c,[A]:Math.max(left,Math.min(right-size,center-size/2)),[G]:g0,[AS]:Math.max(1,size),[GS]:gap,fs};
  updated[A]=Math.max(left,Math.min(right-updated[AS],updated[A]));
  v.connections[i]=updated;moved.push({old:c,next:updated});
 }
 return moved;
}
function moveCorridorCameras(records,moved){return records.map(c=>{
 if(c.x===null)return c;
 const candidates=moved.filter(m=>m.old.id===c.b);if(!candidates.length)return c;
 const containing=candidates.filter(m=>c.x>=m.old.x&&c.x<=m.old.x+m.old.w&&c.y>=m.old.y&&c.y<=m.old.y+m.old.d);
 const best=(containing.length?containing:candidates).slice().sort((a,b)=>Math.hypot(c.x-a.old.x-a.old.w/2,c.y-a.old.y-a.old.d/2)-Math.hypot(c.x-b.old.x-b.old.w/2,c.y-b.old.y-b.old.d/2))[0];
 return transformCameras([c],best.old,best.next)[0];
})}
function applyLayout(b){if(b.pieces&&!validPieces(b.pieces,b.w,b.d)){$('layoutError').textContent='건물을 이만큼 줄이면 모양 조각이 0.5m보다 좁아집니다. 더 크게 하거나 모양을 먼저 다시 칠하세요.';return false}const entries=[...BLDGS,...CONNS],old=entries[layoutIndex],v=structure();const key=layoutIndex<BLDGS.length?'buildings':'connections',i=key==='buildings'?layoutIndex:layoutIndex-BLDGS.length;v[key][i]=b;
 let moved=[];
 const reshaped=['x','y','w','d'].some(k=>old[k]!==b[k]);
 if(key==='buildings'&&reshaped){try{moved=followCorridors(v,old,b)}catch(e){$('layoutError').textContent=e.message;return false}}

 if(!validStructure(v)){$('layoutError').textContent='건물과 통로는 현재 부지 안에 있어야 합니다. 크기는 1 이상, 시작층은 마지막층 이하여야 합니다.';return false}
 let next=key==='buildings'&&reshaped&&$('layoutFollow').checked?transformCameras(cameras,old,b):cameras;
 if(key==='buildings'&&$('layoutFollow').checked)next=moveCorridorCameras(next,moved);
 if(key==='buildings'&&bfOf(b)<bfOf(old)){const lost=next.filter(c=>c.b===b.id&&c.f<-bfOf(b)&&c.x!==null);if(lost.length&&!confirm(`지하층을 줄이면 없어지는 층의 CCTV ${lost.length}개가 미배치로 바뀝니다(기록은 남습니다). 계속할까요?`))return false;next=next.map(c=>lost.includes(c)?{...c,x:null,y:null,positionStatus:'미배치',updatedAt:new Date().toISOString()}:c)}
 if(!valid(next)){$('layoutError').textContent='함께 이동하는 CCTV가 지도 밖으로 나갑니다. 이동 폭을 줄이거나 CCTV 함께 이동을 해제하세요.';return false}
 cameras=next;setStructure(v);$('layoutError').textContent='';draw();return true;
}
function finishLayout(save){if(!layoutSession||save&&!requireEditor())return;const before=layoutSession,next=snapshot();layoutSession=null;drag=null;restoreSnapshot(before);$('building').disabled=false;if(save)return commit(next.cameras,'건물 구조와 CCTV 위치를 저장했습니다.',next.structure,next.interiors);else{render();toast('구조 편집을 취소했습니다.')} }
$('editLayout').onclick=()=>{if(!requireEditor())return;if(draft||layoutSession||interiorSession||siteSession)return;layoutSession=snapshot();layoutIndex=BLDGS.findIndex(b=>!b.deleted);floor='all';solidUndo=[];solidLink=null;$('solidError').textContent='';if(mode!==4)mode=2;zoom=1;$('building').value='all';$('layoutPart').innerHTML=[...BLDGS,...CONNS].map((b,i)=>b.deleted?'':`<option value="${i}">${esc(NAMES[b.id])}${i>=BLDGS.length?' · 구간 '+(CONNS.slice(0,i-BLDGS.length+1).filter(c=>c.id===b.id).length):''}</option>`).join('');render();syncLayoutFields();document.querySelector('.viewer').scrollIntoView({behavior:'smooth',block:'start'});};
$('buildingAdd').onclick=()=>{if(!requireEditor()||!layoutSession)return;if(BLDGS.length>=LIMITS.maxBuildings)return toast(`건물은 최대 ${LIMITS.maxBuildings}개입니다.`);const name=prompt('새 건물 이름을 입력하세요.');if(!name?.trim())return;if(name.trim().length>60)return toast('이름은 60자 이내로 입력하세요.');const b={id:'custom-'+makeId(),name:name.trim(),x:SITE.x+SITE.w/2-8,y:SITE.y+SITE.d/2-5,w:16,d:10,fs:[1],fill:'#E5EFFB'};BLDGS.push(b);syncBuildingNames();layoutIndex=BLDGS.length-1;$('layoutPart').innerHTML=[...BLDGS,...CONNS].map((b,i)=>b.deleted?'':`<option value="${i}">${esc(NAMES[b.id])}${i>=BLDGS.length?' · 통로':''}</option>`).join('');syncLayoutFields();render();toast('새 건물을 끌어 배치하고 테두리로 크기를 조절한 뒤 구조 저장을 누르세요.');};
$('buildingDelete').onclick=()=>layoutIndex>=BLDGS.length?deleteCorridorPreview():deleteBuildingPreview();
$('layoutPart').onchange=()=>{layoutIndex=+$('layoutPart').value;syncLayoutFields();draw()};
function applyLayoutInputs(){if(!$('layoutForm').reportValidity())return false;const old=[...BLDGS,...CONNS][layoutIndex],first=+$('layoutFirst').value,last=+$('layoutLast').value;if(first>last){$('layoutError').textContent='시작층은 마지막층 이하여야 합니다.';return}const b={...old,fs:Array.from({length:last-first+1},(_,i)=>first+i)};if(layoutIndex<BLDGS.length){b.bf=+$('layoutBasement').value;if(+$('layoutHeight').value)b.z=+$('layoutHeight').value;else delete b.z;if($('layoutPark').checked)b.park=true;else delete b.park}for(const k of ['x','y','w','d'])b[k]=+$('layout'+k).value;return applyLayout(b)}
$('layoutApply').onclick=()=>{if(applyLayoutInputs())toast('미리보기에 반영했습니다. 완료 후 구조 저장을 누르세요.')};
$('layoutCancel').onclick=()=>finishLayout(false);$('layoutSave').onclick=()=>{if(applyLayoutInputs())finishLayout(true)};
$('layoutReset').onclick=()=>{if(confirm('건물과 연결통로를 최초 구조로 복원할까요? CCTV 좌표는 유지되며, 구조 편집 취소로 되돌릴 수 있습니다.')){setStructure({...DEFAULT_STRUCTURE,buildings:[...DEFAULT_STRUCTURE.buildings,...BLDGS.filter(b=>!DEFAULT_STRUCTURE.buildings.some(d=>d.id===b.id))],site:SITE,facilities:FACILITIES});$('layoutPart').innerHTML=[...BLDGS,...CONNS].map((b,i)=>b.deleted?'':`<option value="${i}">${esc(NAMES[b.id])}</option>`).join('');syncLayoutFields();render();toast('최초 구조를 미리보기에 반영했습니다. 저장 전까지 취소할 수 있습니다.')}};
let interiorDirty=false,roomDrawing=false;
function interiorBuilding(){return interiorTarget?.startsWith('conn-')?interiorPart(interiorTarget):BLDGS.find(b=>b.id===$('building').value)}
function currentRooms(){const b=interiorBuilding();return b?roomsFor(interiorPartId(b),+floor):[]}
function syncInteriorUI(){
 $('interiorPanel').hidden=!interiorSession;$('editInterior').disabled=!!draft||!!layoutSession||!!interiorSession||!!siteSession;
 if(interiorSession){$('building').disabled=true;$('hint').textContent=mode===2?'공간 안쪽: 이동 · 테두리·모서리: 크기 조절':'3D 미리보기 · 이동·크기 조절은 2D에서';$('sceneNote').textContent=mode===2?'실내 편집용 확대 평면 · 위 북 / 아래 남 · 가로·세로 확대 비율이 다릅니다.':'층별 실내 구조 미리보기';}
}
function syncRoomFields(){
 const rs=currentRooms();if(!rs.some(r=>r.id===interiorSelection))interiorSelection=rs[0]?.id??null;
 $('roomSelect').innerHTML=rs.length?rs.map(r=>`<option value="${esc(r.id)}">${esc(r.name)} · ${ROOM_TYPES[r.type].name}</option>`).join(''):'<option value="">공간 없음 — 새 공간을 추가하세요</option>';
 $('roomSelect').value=interiorSelection??'';const r=rs.find(r=>r.id===interiorSelection);
 for(const id of ['roomName','roomType','roomx','roomy','roomw','roomd','roomApply','roomDelete'])$(id).disabled=!r;
 $('roomName').value=r?.name??'';$('roomType').value=r?.type??'classroom';syncRoomShape(r);syncRoomOpen(r);for(const k of ['x','y','w','d'])$('room'+k).value=r?Math.round(r[k]*100)/100:'';
 $('doorControls').hidden=r?.type!=='door';if(r?.type==='door'){const d=attachedDoor(r);$('doorWall').value=d.wall;$('doorSpan').value=d.span;$('doorSpanValue').textContent=Math.round(d.span*10)/10+'% (벽 길이 기준)';for(const k of ['x','y','w','d'])$('room'+k).disabled=true;}
 $('roomError').textContent='';interiorDirty=false;
}
// 「두 층 높이」·「스탠드」는 건물의 실에만 있습니다(통로·옥상·출입문 제외).
function syncRoomShape(r){
 const b=interiorBuilding(),show=!!r&&r.type!=='door'&&BLDGS.includes(b)&&+floor!==ROOF;
 $('roomShape').hidden=!show;$('roomTall').checked=!!r?.tall;$('roomStand').value=r?.stand??'';
 $('roomShapeNote').textContent=show&&r.tall?(partFloors(b).includes(upperFloor(+floor))?`${floorName(upperFloor(+floor))}의 같은 자리는 바닥 없이 트입니다.`:'위층이 없어 지금은 한 층 높이로 보입니다. 「구조 편집」에서 층을 올리세요.'):'';
}
// 「뚫린 면」은 출입문이 아닌 모든 공간(통로·옥상 포함)에 있습니다.
function syncRoomOpen(r){
 $('roomOpen').hidden=!r||r.type==='door';
 for(const s of OPEN_SIDES)$('roomOpen'+s.toUpperCase()).value=r?.open?.[s]??'';
}
function enterRoomFloor(bid,f){
 roomDrawing=false;
 const b=interiorPart(bid);if(!b||b.deleted)return;interiorTarget=bid;const fs=bid.startsWith('conn-')?b.fs:[...basementList(b),...b.fs,ROOF];
 const chosen=fs.includes(+f)?+f:b.fs[0];$('building').value=b.id;$('roomBuilding').value=bid;floor=String(chosen);
 $('roomFloor').innerHTML=fs.map(v=>`<option value="${v}">${floorName(v)}</option>`).join('');$('roomFloor').value=floor;interiorSelection=null;syncRoomFields();render();
}
function updateRoom(next){
 if(next.type==='door'){next=attachedDoor(next);delete next.tall;delete next.stand;delete next.open}else{delete next.wall;delete next.offset;delete next.span;}
 if(!validRoom(next)){$('roomError').textContent='공간 이름과 종류를 확인하세요. 크기는 1% 이상이어야 하며 건물 경계(0~100%)를 벗어날 수 없습니다.';return false}
 const rs=clone(currentRooms()),i=rs.findIndex(r=>r.id===next.id);if(i<0)return false;
 const why=tallConflict(interiorBuilding(),+floor,next);if(why){$('roomError').textContent=why;return false}
 rs[i]=next;
 INTERIORS[roomKey(currentInteriorId(),+floor)]=rs;for(const opt of Array.from($('roomSelect').options??[]))if(opt.value===next.id)opt.textContent=next.name+' · '+ROOM_TYPES[next.type].name;
 const overlap=next.type!=='door'&&rs.some(r=>r.id!==next.id&&Math.min(r.x+r.w,next.x+next.w)-Math.max(r.x,next.x)>.05&&Math.min(r.y+r.d,next.y+next.d)-Math.max(r.y,next.y)>.05);
 $('roomError').textContent=overlap?'다른 공간과 겹칩니다. 의도한 배치인지 확인하세요.':' ';interiorDirty=false;draw();return true;
}
function applyRoomInputs(){
 if(!interiorDirty)return true;if(!$('roomForm').reportValidity())return false;
 const old=currentRooms().find(r=>r.id===interiorSelection);if(!old)return true;
 const r={...old,name:$('roomName').value.trim(),type:$('roomType').value};if(!$('roomShape').hidden){if($('roomTall').checked)r.tall=true;else delete r.tall;if($('roomStand').value)r.stand=$('roomStand').value;else delete r.stand}if(!$('roomOpen').hidden){const open={};for(const s of OPEN_SIDES){const v=$('roomOpen'+s.toUpperCase()).value;if(v)open[s]=v}if(Object.keys(open).length)r.open=open;else delete r.open}if(r.type==='door')return updateRoom(attachedDoor({...r,...(old.type==='door'?{wall:$('doorWall').value,span:+$('doorSpan').value}:{})}));for(const k of ['x','y','w','d'])r[k]=+$('room'+k).value;return updateRoom(r);
}
function roomPoint(e){const b=interiorBuilding(),p=pointerWorld(e);return {x:(p.x-b.x)/b.w*100,y:(p.y-b.y)/b.d*100}}
// 누른 자리(%)에서 각 방향의 바깥벽까지 거리(%).
function pieceWalls(b,p){return ['w','e','n','s'].map(wall=>{const across=wall==='n'||wall==='s',edge=doorEdge(b,{wall,offset:across?p.x:p.y});return [wall,edge===null?Infinity:across?Math.abs(p.y-(edge-b.y)/b.d*100):Math.abs(p.x-(edge-b.x)/b.w*100)]})}
function startRoomDrag(e){
 if(!applyRoomInputs())return;
 if(roomDrawing==='door'){const p=roomPoint(e),part=interiorBuilding(),nearest=(part.pieces?pieceWalls(part,p):[['w',Math.abs(p.x)],['e',Math.abs(100-p.x)],['n',Math.abs(p.y)],['s',Math.abs(100-p.y)]]).sort((a,b)=>a[1]-b[1])[0];if(p.x< -5||p.y< -5||p.x>105||p.y>105||nearest[1]>5){toast('건물 외곽선을 클릭해 출입구를 부착하세요.');return;}const rs=clone(currentRooms()),r=attachedDoor({id:'door-'+makeId(),name:'출입구',type:'door',wall:nearest[0],offset:['n','s'].includes(nearest[0])?p.x:p.y,span:10});rs.push(r);INTERIORS[roomKey(currentInteriorId(),+floor)]=rs;interiorSelection=r.id;roomDrawing=false;syncRoomFields();draw();return;}
 if(roomDrawing){const p=roomPoint(e);if(p.x<0||p.y<0||p.x>99||p.y>99)return;const why=tallConflict(interiorBuilding(),+floor,{type:'other',x:p.x,y:p.y,w:1,d:1});if(why){$('roomError').textContent=why;return}const base=clone(INTERIORS),rs=clone(currentRooms()),type=$('roomAddType').value,r={id:'space-'+makeId(),name:ROOM_TYPES[type].name,type,x:p.x,y:p.y,w:1,d:1};rs.push(r);INTERIORS[roomKey(currentInteriorId(),+floor)]=rs;interiorSelection=r.id;roomDrawing=false;drag={kind:'roomResize',dir:'se',drawing:true,start:p,base,room:clone(r)};syncRoomFields();draw();$('scene').setPointerCapture(e.pointerId);return;}
const resize=e.target.closest('[data-room-resize]'),el=e.target.closest('[data-room]');if(!resize&&!el)return;
 if(el){interiorSelection=el.dataset.room;syncRoomFields();}
 const r=currentRooms().find(r=>r.id===interiorSelection);if(!r)return;
 drag={kind:resize?'roomResize':'room',dir:resize?.dataset.roomResize??'se',start:roomPoint(e),base:clone(INTERIORS),room:clone(r)};draw();$('scene').setPointerCapture(e.pointerId);
}
function moveRoomDrag(e){
 const p=roomPoint(e),r=drag.room,next={...r},round=v=>Math.round(v*100)/100;
 if(r.type==='door'){if(updateRoom(moveAttachedDoor(r,p,drag.start,drag.kind==='roomResize'?drag.dir:null)))syncRoomFields();return;}
 if(drag.kind==='room'){next.x=round(Math.max(0,Math.min(100-r.w,r.x+p.x-drag.start.x)));next.y=round(Math.max(0,Math.min(100-r.d,r.y+p.y-drag.start.y)))}
 else {const dx=p.x-drag.start.x,dy=p.y-drag.start.y,dir=drag.dir??'se';let l=r.x,t=r.y,right=r.x+r.w,bottom=r.y+r.d;
if(drag.drawing){l=Math.max(0,Math.min(r.x,p.x));t=Math.max(0,Math.min(r.y,p.y));right=Math.min(100,Math.max(r.x+1,p.x));bottom=Math.min(100,Math.max(r.y+1,p.y));}
else {if(dir.includes('w'))l=Math.max(0,Math.min(right-1,l+dx));if(dir.includes('e'))right=Math.min(100,Math.max(l+1,right+dx));if(dir.includes('n'))t=Math.max(0,Math.min(bottom-1,t+dy));if(dir.includes('s'))bottom=Math.min(100,Math.max(t+1,bottom+dy));}
Object.assign(next,{x:round(l),y:round(t),w:round(right-l),d:round(bottom-t)});}
 if(!e.altKey&&!drag.drawing)Object.assign(next,snapRect(next,drag.kind==='room'?null:drag.dir,[...currentRooms().filter(o=>o.id!==r.id&&o.type!=='door'),...(interiorBuilding().pieces??[])],{x:0,y:0,w:100,d:100},.8));if(updateRoom(next)){const warning=$('roomError').textContent;syncRoomFields();$('roomError').textContent=warning;}
}
function finishInterior(save){
 if(!interiorSession||save&&(!requireEditor()||!applyRoomInputs()))return;
 const before=interiorSession,next=snapshot();interiorSession=null;interiorTarget=null;interiorSelection=null;interiorDirty=false;roomDrawing=false;drag=null;
 restoreSnapshot(before);$('building').disabled=false;$('markers').checked=before.markerVisible;
 if(save)return commit(next.cameras,'층별 실내 구조를 저장했습니다.',next.structure,next.interiors);else{render();toast('실내 편집을 취소했습니다.')}
}
$('editInterior').onclick=()=>{if(!requireEditor())return;
 if(draft||layoutSession||interiorSession||siteSession)return;interiorSession={...snapshot(),markerVisible:$('markers').checked};mode=2;zoom=1;$('markers').checked=false;
 $('roomBuilding').innerHTML=[...BLDGS,...CONNS].filter(b=>!b.deleted).map(b=>`<option value="${interiorPartId(b)}">${esc(interiorPartName(b))}</option>`).join('');
 const opts=Object.entries(ROOM_TYPES).map(([k,t])=>`<option value="${k}">${t.name}</option>`).join('');$('roomType').innerHTML=opts;$('roomAddType').innerHTML=opts;
 $('roomLegend').innerHTML=Object.values(ROOM_TYPES).map(t=>`<span><i style="background:${t.color}"></i>${t.name}</span>`).join('');
 enterRoomFloor(interiorPartId([...BLDGS,...CONNS].find(b=>!b.deleted&&b.id===selectedBuilding())??BLDGS.find(b=>!b.deleted)),floor==='all'?1:floor);document.querySelector('.viewer').scrollIntoView({behavior:'smooth',block:'start'});
};
$('roomBuilding').onchange=()=>{const bid=$('roomBuilding').value;if(!applyRoomInputs()){$('roomBuilding').value=currentInteriorId();return}enterRoomFloor(bid,floor)};
$('roomFloor').onchange=()=>{const f=$('roomFloor').value;if(!applyRoomInputs()){$('roomFloor').value=floor;return}enterRoomFloor(currentInteriorId(),f)};
$('roomSelect').onchange=()=>{const id=$('roomSelect').value;if(!applyRoomInputs()){$('roomSelect').value=interiorSelection;return}interiorSelection=id;syncRoomFields();draw()};
for(const id of ['roomName','roomType','roomx','roomy','roomw','roomd'])$(id).oninput=()=>{interiorDirty=true};
for(const id of ['roomTall','roomStand'])$(id).onchange=()=>{interiorDirty=true;const done=applyRoomInputs(),why=$('roomError').textContent;syncRoomFields();if(!done)$('roomError').textContent=why};
// 뚫린 면은 적용에 실패하면 입력 중인 이름·크기를 그대로 둡니다.
for(const id of ['roomOpenN','roomOpenS','roomOpenW','roomOpenE'])$(id).onchange=()=>{interiorDirty=true;if(applyRoomInputs())syncRoomFields()};
$('roomApply').onclick=()=>{if(applyRoomInputs()){syncRoomFields();toast('실내 미리보기에 반영했습니다.')}};
$('roomAdd').onclick=()=>{if(!applyRoomInputs())return;if(currentRooms().length>=100)return toast('한 층에 최대 100개 공간을 추가할 수 있습니다.');roomDrawing=$('roomAddType').value==='door'?'door':true;mode=2;render();$('hint').textContent=roomDrawing==='door'?'출입구를 부착할 건물 외곽선을 클릭하세요.':'건물 안에서 대각선으로 드래그해 새 공간을 그리세요.';};
$('attachDoor').onclick=()=>{if(!interiorSession||!requireEditor()||!applyRoomInputs())return;if(currentRooms().length>=100)return toast('한 층에 최대 100개 공간을 추가할 수 있습니다.');roomDrawing='door';mode=2;render();$('hint').textContent='출입구를 부착할 건물 외곽선을 클릭하세요.';};
for(const id of ['doorWall','doorSpan'])$(id).oninput=()=>{interiorDirty=true;if(applyRoomInputs())syncRoomFields();};
$('roomMove').onclick=()=>{roomDrawing=false;render()};
$('roomDelete').onclick=()=>{if(!interiorSelection)return;INTERIORS[roomKey(currentInteriorId(),+floor)]=currentRooms().filter(r=>r.id!==interiorSelection);interiorSelection=null;syncRoomFields();draw();toast('선택 공간을 미리보기에서 삭제했습니다. 전체 취소로 복원할 수 있습니다.')};
$('roomReset').onclick=()=>{if(confirm('이 층의 공간을 안내도 기반 초기 배치로 되돌릴까요? 저장 전까지 실내 편집 취소로 되돌릴 수 있습니다.')){delete INTERIORS[roomKey(currentInteriorId(),+floor)];interiorSelection=null;syncRoomFields();draw()}};
$('roomCancel').onclick=()=>finishInterior(false);$('roomSave').onclick=()=>finishInterior(true);

function editBusy(){return !!(window.CampusPlace?.active||draft||layoutSession||interiorSession||siteSession||$('editor').open||$('siteDialog').open)}
function requireEditor(){if(!authState.authenticated){toast('관리자 메뉴에서 로그인한 후 수정할 수 있습니다.');return false}if(!serverReady||saving||pendingSave){toast('서버 연결과 미저장 편집 상태를 먼저 확인하세요.');return false}return true}
function syncAccessUI(){
 const admin=authState.authenticated;document.body.classList.toggle('is-admin',admin);
 $('accessBadge').textContent=admin?authState.username+' · 관리자':'일반 조회';
 $('adminLoginArea').hidden=admin;$('adminTools').hidden=!admin;
 $('adminTitle').textContent=admin?'관리자 메뉴':authState.canSetup?'최초 관리자 등록':'관리자 로그인';
 $('adminSubmit').textContent=authState.canSetup?'관리자 계정 만들기':'로그인';
 $('adminPassword').autocomplete=authState.canSetup?'new-password':'current-password';
 $('adminSetupNote').textContent=authState.needsSetup?(authState.canSetup?'이 서버의 첫 관리자 계정을 등록하세요. 아이디는 영문·숫자·._- 3~40자, 비밀번호는 12자 이상입니다.':'관리자가 아직 없습니다. 서버 컴퓨터에서 localhost로 접속해 최초 계정을 등록하세요.'):'일반 사용자는 로그인 없이 조회할 수 있습니다.';
 $('adminSubmit').disabled=!serverReady||authState.needsSetup&&!authState.canSetup;
 for(const el of document.querySelectorAll('#cameraForm input,#cameraForm select,#cameraForm textarea'))el.disabled=!admin||saving||!!pendingSave;
 for(const id of ['add','editLayout','editInterior','undo','import','migrateLegacy'])$(id).disabled=$(id).disabled||!admin||!serverReady||saving||!!pendingSave;
 for(const id of ['recallNumber','recallBuilding','recallFloor','recallCamera'])$(id).disabled=!admin||!serverReady||saving||!!pendingSave;
 $('editSite').disabled=!admin||!serverReady||saving||!!pendingSave||editBusy();
 $('add').disabled=!admin||!serverReady||saving||!!pendingSave;
 $('import').disabled=!admin||!serverReady||saving||!!pendingSave||editBusy();
 $('migrateLegacy').disabled=!admin||!serverReady||saving||!!pendingSave||editBusy();
 $('saveState').textContent=saving?'서버에 저장 중…':pendingSave?'미저장 편집본 보존 중':serverReady?'서버 공동 저장 · 버전 '+serverRevision:'서버 연결 확인 필요';
 $('connectionNotice').textContent=connectionMessage;
 $('connectionNotice').hidden=!connectionMessage;
 $('saveRecovery').hidden=!pendingSave;
 $('retrySave').disabled=saving||!admin||!serverReady;
 $('recoveryText').textContent=pendingSave?(pendingSave.error||'서버 저장이 완료되지 않았습니다.')+' 편집본을 백업하거나 다시 저장할 수 있습니다.':'';
 $('view2').textContent='2D 평면도';
}
function validServerState(s){return s&&Number.isInteger(s.revision)&&validStructure(s.structure)&&valid(s.cameras,s.structure)&&validInteriors(s.interiors,s.structure)}
function acceptServerState(s){if(!validServerState(s))throw new Error('서버 데이터 형식을 확인할 수 없습니다.');const firstLoad=serverRevision===0;if(s.defaultStructure&&validStructure(s.defaultStructure))DEFAULT_STRUCTURE=clone(s.defaultStructure);if(s.emptied!==undefined){for(const k of Object.keys(ROOMS))delete ROOMS[k];if(!s.emptied)Object.assign(ROOMS,SCHOOL.rooms)}restoreSnapshot(s);if(firstLoad&&!editBusy()){fitDefaultView();window.Map3D?.refit()}serverRevision=s.revision;camerasHidden=!!s.camerasHidden;if(!camerasHidden)loadSeed();serverReady=true;connectionMessage='';render()}
// 로그인 전에는 서버가 처음 자료(원본 CCTV 목록)를 비워 보냅니다. 볼 수 있게 되면 다시 받아 「원본」 설명에 씁니다.
let seedAsked=SEED.length>0;
function loadSeed(){if(seedAsked)return;seedAsked=true;const s=document.createElement('script');s.src='data.js?again';s.onload=()=>{if(!SEED.length)SEED.push(...readSeed())};document.head.append(s)}
async function persist(next,revision){return window.CampusAPI.save(next,revision,authState.csrfToken,camerasHidden)}
async function sendPending(){
 if(!pendingSave||saving)return false;
 if(!authState.authenticated){toast('다시 로그인한 후 저장을 재시도하세요.');return false}
 const attempt=pendingSave;saving=true;syncAccessUI();
 try{
  const saved=await persist(attempt.state,attempt.revision);
  if(!validServerState(saved))throw new Error('저장 응답을 확인할 수 없습니다.');
  if(attempt.undo)history.pop();else{history.push(attempt.before);if(history.length>20)history.shift()}
  pendingSave=null;acceptServerState(saved);toast(attempt.message||'서버에 저장했습니다. 다른 사용자에게도 반영됩니다.');return true;
 }catch(error){
  attempt.error=error.message;attempt.status=error.status;
  if(error.status===401){authState={...authState,authenticated:false,csrfToken:null};}
  if(error.status===409){connectionMessage='다른 창에서 저장된 새 버전이 있습니다. 편집본을 백업한 뒤 최신 자료와 비교하세요.';}
  else if(!error.status){serverReady=false;connectionMessage='서버에 연결할 수 없습니다. 현재 편집본은 이 화면에 보존되어 있습니다.';}
  toast(error.message);return false;
 }finally{saving=false;render()}
}
async function commit(next,message,nextStructure=structure(),nextInteriors=INTERIORS,options={}){
 if(!requireEditor())return false;
 if(camerasHidden){await pollShared(true);toast('CCTV 자료를 받는 중이었습니다. 다시 편집해 주세요.');return false}
 if(!validStructure(nextStructure)||!valid(next,nextStructure)||!validInteriors(nextInteriors,nextStructure))throw new Error('잘못된 기록 형식');
 pendingSave={state:clone({cameras:next,structure:nextStructure,interiors:nextInteriors}),before:snapshot(),revision:serverRevision,message,undo:!!options.undo};
 return sendPending();
}
function downloadJSON(data,name){const a=document.createElement('a'),url=URL.createObjectURL(new Blob([JSON.stringify({schema:SCHEMA,...data},null,2)],{type:'application/json'}));a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
async function pollShared(force=false){
 if(syncBusy||saving)return;syncBusy=true;const startedRevision=serverRevision,startedAuth=authState;
 try{
  const session=await window.CampusAPI.session();
  const s=await window.CampusAPI.state(force?undefined:startedRevision,camerasHidden);
  if(saving||serverRevision!==startedRevision||authState!==startedAuth)return;
  authState=session;serverReady=true;
  if(s){
   if(!validServerState(s))throw new Error('서버 데이터 형식이 올바르지 않습니다.');
   if(editBusy()||pendingSave){if(s.revision!==serverRevision)connectionMessage='새 서버 버전이 있습니다. 현재 편집은 유지되며, 저장 시 버전 충돌을 확인합니다.';}
   else {if(s.revision!==serverRevision||!!s.camerasHidden!==camerasHidden)history=[];acceptServerState(s);}
  }else if(!pendingSave){connectionMessage='';}
 }catch{if(saving||serverRevision!==startedRevision||authState!==startedAuth)return;serverReady=false;connectionMessage=serverRevision?'서버 연결이 끊겼습니다. 마지막으로 받은 자료를 표시합니다.':'공동 저장 서버에 연결할 수 없습니다. 현재 화면은 초기 참고 자료입니다.';}
 finally{syncBusy=false;render()}
}
async function loadServerBackups(){
 try{const data=await window.CampusAPI.request('/api/backups');$('serverBackupList').innerHTML=data.backups.map(b=>`<option value="${b.revision}">버전 ${b.revision} · ${esc(new Date(b.updated_at).toLocaleString())} · ${esc(b.updated_by)}</option>`).join('')||'<option value="">저장 이력 없음</option>';}catch(e){$('adminError').textContent=e.message;}
}
$('adminMenu').onclick=async()=>{await pollShared();syncAccessUI();$('adminError').textContent='';$('adminDialog').showModal();if(authState.authenticated)loadServerBackups()};
$('adminForm').onsubmit=async e=>{
 e.preventDefault();$('adminSubmit').disabled=true;$('adminError').textContent='';
 try{
  authState=await window.CampusAPI.auth(authState.canSetup?'setup':'login',{username:$('adminUsername').value.trim(),password:$('adminPassword').value});
  $('adminPassword').value='';await pollShared(true);render();loadServerBackups();toast('관리자로 로그인했습니다.');
 }catch(e){$('adminError').textContent=e.message;}finally{syncAccessUI()}
};
$('adminLogout').onclick=async()=>{
 if(editBusy()||pendingSave||saving){$('adminError').textContent='편집을 저장하거나 취소한 뒤 로그아웃하세요.';return}
 try{await window.CampusAPI.auth('logout',{},authState.csrfToken);authState={authenticated:false};history=[];render();$('adminDialog').close();toast('로그아웃했습니다. 일반 조회 모드입니다.');}catch(e){$('adminError').textContent=e.message;}
};
$('passwordForm').onsubmit=async e=>{
 e.preventDefault();$('passwordSubmit').disabled=true;
 try{authState=await window.CampusAPI.auth('password',{currentPassword:$('currentPassword').value,newPassword:$('newPassword').value},authState.csrfToken);$('currentPassword').value='';$('newPassword').value='';$('adminError').textContent='비밀번호를 변경했습니다. 다른 로그인 세션은 종료되었습니다.';syncAccessUI();}catch(e){$('adminError').textContent=e.message;}finally{$('passwordSubmit').disabled=false;}
};
$('migrateLegacy').onclick=()=>{
 if(!requireEditor())return;
 try{const old=upgradeState(JSON.parse(localStorage.getItem(LEGACY_KEY)||'null'));const st=old?.structure??structure();if(!old||old.schema!==SCHEMA||(old.structure&&!validStructure(old.structure))||!valid(old.cameras,st)||(old.interiors&&!validInteriors(old.interiors,st)))throw Error();
 if(confirm('이 주소에서 사용하던 브라우저 저장 데이터를 서버의 공용 데이터로 가져올까요? 서버의 현재 자료는 저장 이력으로 보관됩니다.')){commit(old.cameras,'이전 브라우저 데이터를 서버로 가져왔습니다.',old.structure??structure(),old.interiors??INTERIORS);$('adminDialog').close();}
 }catch{$('adminError').textContent='이 주소에 이전 브라우저 저장 데이터가 없습니다. 기존 화면에서 JSON을 백업한 뒤 「백업 데이터 불러오기」를 사용하세요.';}
};
$('downloadServerBackup').onclick=async()=>{const revision=$('serverBackupList').value;if(!revision)return;try{downloadJSON(await window.CampusAPI.request('/api/backups/'+revision),'서버백업_버전'+revision+'.json')}catch(e){$('adminError').textContent=e.message;}};
$('retrySave').onclick=()=>sendPending();
$('downloadPending').onclick=()=>{if(pendingSave)downloadJSON(pendingSave.state,'CCTV_미저장편집본.json')};
$('discardPending').onclick=async()=>{if(!pendingSave||saving)return;if(!confirm('보존 중인 미저장 편집본을 버리고 서버의 최신 자료를 불러올까요? 필요한 경우 먼저 편집본을 백업하세요.'))return;
 try{const s=await window.CampusAPI.state();if(!validServerState(s))throw Error('서버 데이터 오류');pendingSave=null;history=[];acceptServerState(s)}catch(e){toast(e.message)}
};
// ---------------------------------------------------------------- 입체 3D에서 구조 편집
// 2D 구조 편집과 같은 layoutSession을 씁니다. 저장·취소는 finishLayout, 층 변경은 applyLayout의 안전장치를 그대로 탑니다.
// 통로는 배열 번호('conn-<번호>')가 실내 자료와 이어지므로 빼거나 섞지 않습니다. 새 통로는 뒤에 붙이고 삭제는 deleted 표시입니다.
const OPPOSITE_SIDE={n:'s',s:'n',e:'w',w:'e'},SIDE_NAMES={n:'북쪽',s:'남쪽',e:'동쪽',w:'서쪽'},LINK_WIDTH=3;
// 편집 화면에서 고르는 높이. 저장된 값이 목록에 없으면 그 값도 보여 줍니다.
const HEIGHT_CHOICES=[[0,'땅과 같음'],[1.8,'반 층 (1.8m)'],[3.6,'한 층 (3.6m)'],[5.4,'한 층 반 (5.4m)'],[7.2,'두 층 (7.2m)']];
const heightOptions=(v,zero=true)=>(HEIGHT_CHOICES.some(([n])=>n===v)||!v?HEIGHT_CHOICES:[...HEIGHT_CHOICES,[v,v+'m']]).filter(([n])=>zero||n).map(([n,t])=>`<option value="${n}" ${n===v?'selected':''}>${t}</option>`).join('');
// 1층 바닥이 한 층 이상 높아야 지하1층이 밖으로 드러납니다.
const parkNote=b=>!bfOf(b)?'지하 층을 먼저 늘리세요.':(b.z||0)<3.6-.01?'1층 바닥 높이를 한 층(3.6m) 이상으로 해야 밖에서 보입니다.':'';
let solidUndo=[],solidLink=null,solidReturn=false;
// 두 벽 사이를 곧게 잇는 통로의 자리. at은 벽을 따라간 원하는 가운데 위치, others는 사이를 막으면 안 되는 다른 건물. 안 되면 이유를 던집니다.
function linkRect(a,sideA,b,sideB,at,others=[]){
 if(a.id===b.id)throw Error('같은 건물입니다. 다른 건물의 벽을 누르세요.');
 if(OPPOSITE_SIDE[sideA]!==sideB)throw Error(`두 벽이 마주 보지 않습니다. 첫 벽이 ${SIDE_NAMES[sideA]}이므로 상대 건물의 ${SIDE_NAMES[OPPOSITE_SIDE[sideA]]} 벽을 누르세요.`);
 const [G,GS,A,AS]=sideA==='e'||sideA==='w'?['x','w','y','d']:['y','d','x','w'],[near,far]=sideA==='e'||sideA==='s'?[a,b]:[b,a],start=near[G]+near[GS],gap=far[G]-start;
 if(gap<=-.01)throw Error(`두 벽이 마주 보지 않습니다. 상대 건물이 그 벽의 ${SIDE_NAMES[sideA]} 바깥에 있지 않습니다.`);
 if(gap<1)throw Error('두 벽이 붙어 있거나 1칸보다 가까워 통로를 놓을 자리가 없습니다.');
 const lo=Math.max(a[A],b[A]),hi=Math.min(a[A]+a[AS],b[A]+b[AS]);
 if(hi-lo<1)throw Error('두 벽이 겹치는 구간이 없어 곧게 이을 수 없습니다.');
 const size=Math.min(LINK_WIDTH,hi-lo),pos=Math.max(lo,Math.min(hi-size,(Number.isFinite(at)?at:(lo+hi)/2)-size/2)),round=v=>Math.round(v*100)/100;
 const rect={[G]:round(start),[GS]:round(gap),[A]:round(pos),[AS]:round(size)};
 const blocked=others.find(o=>rect.x<o.x+o.w-.01&&o.x<rect.x+rect.w-.01&&rect.y<o.y+o.d-.01&&o.y<rect.y+rect.d-.01);
 if(blocked)throw Error(`사이에 ${NAMES[blocked.id]??blocked.id} 건물이 있어 곧게 이을 수 없습니다.`);
 return rect;
}
function layoutPartOptions(){$('layoutPart').innerHTML=[...BLDGS,...CONNS].map((b,i)=>b.deleted?'':`<option value="${i}">${esc(NAMES[b.id])}${i>=BLDGS.length?' · 구간 '+CONNS.slice(0,i-BLDGS.length+1).filter(c=>c.id===b.id).length:''}</option>`).join('')}
function solidSelected(){return BLDGS[layoutIndex]&&!BLDGS[layoutIndex].deleted?BLDGS[layoutIndex]:BLDGS.find(b=>!b.deleted)}
function solidSelect(id){const i=BLDGS.findIndex(b=>b.id===id&&!b.deleted);if(i<0)return;layoutIndex=i;syncLayoutFields();$('solidError').textContent='';render()}
function solidError(text){$('solidError').textContent=text;return false}
// 바꾸기 전 모습을 되돌리기 목록에 담습니다. change가 false면 아무것도 담지 않습니다.
function solidChange(change){
 if(!layoutSession||!requireEditor())return false;
 const before=snapshot();$('solidError').textContent='';$('layoutError').textContent='';
 if(change()===false)return false;
 solidUndo.push(before);if(solidUndo.length>30)solidUndo.shift();
 layoutPartOptions();const part=[...BLDGS,...CONNS][layoutIndex];if(!part||part.deleted)layoutIndex=BLDGS.findIndex(b=>!b.deleted);
 syncLayoutFields();render();return true;
}
function solidFloors(kind,delta){
 const b=solidSelected();if(!b)return false;
 const next={...b,fs:[...b.fs],bf:bfOf(b)};
 if(kind==='up'){
  if(delta>0){const top=Math.max(...b.fs);if(top>=LIMITS.maxFloor)return false;next.fs.push(top+1)}
  else{if(b.fs.length<=1)return false;next.fs.pop()}
 }else{next.bf+=delta;if(next.bf<0||next.bf>LIMITS.maxBasement)return false}
 layoutIndex=BLDGS.indexOf(b);
 // 바뀐 것이 보이도록: 지하를 바꾸면 가장 아래 지하 단면, 지상을 바꾸면 전체 외관.
 const view=floor;floor=kind==='down'&&next.bf?String(-next.bf):'all';
 const done=solidChange(()=>applyLayout(next)||($('layoutError').textContent?solidError($('layoutError').textContent):false));
 if(!done){floor=view;render()}
 return done;
}
function solidShapeSet(key,value){
 const b=solidSelected();if(!b)return false;const next={...b,fs:[...b.fs]};
 if(value)next[key]=value;else delete next[key];
 layoutIndex=BLDGS.indexOf(b);
 return solidChange(()=>applyLayout(next)||($('layoutError').textContent?solidError($('layoutError').textContent):false));
}
function solidUndoLast(){const before=solidUndo.pop();if(!before)return;const chosen=solidSelected()?.id;restoreSnapshot(before);layoutIndex=BLDGS.findIndex(b=>b.id===chosen&&!b.deleted);if(layoutIndex<0)layoutIndex=Math.max(0,BLDGS.findIndex(b=>!b.deleted));layoutPartOptions();syncLayoutFields();solidLink=null;$('solidError').textContent='';if(!layerList().some(([v])=>v===floor))floor='all';render()}
const commonFloors=(a,b)=>a.fs.filter(f=>b.fs.includes(f));
function solidLinkBuildings(){return solidLink?.to?[solidLink.from,solidLink.to].map(end=>BLDGS.find(b=>b.id===end.id&&!b.deleted)):[]}
function solidLinkPlan(from,to){
 const a=BLDGS.find(b=>b.id===from.id&&!b.deleted),b=BLDGS.find(b=>b.id===to.id&&!b.deleted);if(!a||!b)throw Error('건물을 다시 골라 주세요.');
 const pa=a.pieces?pieceAt(a,from.x,from.z,from.side):a,pb=b.pieces?pieceAt(b,to.x,to.z,to.side):b;
 const along=from.side==='e'||from.side==='w'?'z':'x';
 const floors=commonFloors(a,b),f=solidLink?.floor??(floors.includes(2)?2:Math.max(...floors)),others=BLDGS.filter(o=>!o.deleted).flatMap(o=>o.pieces?footprint(o).map(r=>({...r,id:o.id})).filter(r=>!(o===a&&r.x===pa.x&&r.y===pa.y)&&!(o===b&&r.x===pb.x&&r.y===pb.y)):o===a||o===b?[]:[o]),at=s=>s.side==='e'||s.side==='w'?s.z:s.x;
 // 곧게 이을 수 있으면 곧게, 아니면 같은 층의 통로와 다른 건물을 피해 꺾어서 잇습니다.
 let rects;try{rects=[linkRect(pa,from.side,pb,to.side,(from[along]+to[along])/2,others)]}
 catch(e){if(a.id===b.id||!window.CampusAISchool)throw e;rects=window.CampusAISchool.linkRoute(pa,from.side,pb,to.side,{atA:at(from),atB:at(to),site:SITE,width:LINK_WIDTH,avoid:[...others,...CONNS.filter(c=>!c.deleted&&c.fs.includes(f))]}).map(({x,y,w,d})=>({x,y,w,d}))}
 return {a,b,floors,rects};
}
function solidPick(hit){
 if(!layoutSession)return;
 if(!solidLink)return solidSelect(hit.id);
 $('solidError').textContent='';
 if(!solidLink.from||solidLink.to){solidLink={from:hit};return render()}
 try{const p=solidLinkPlan(solidLink.from,hit);if(!p.floors.length)throw Error('두 건물에 함께 있는 층이 없습니다. 층수를 먼저 맞추세요.');
  solidLink={from:solidLink.from,to:hit,floor:p.floors.includes(2)?2:Math.max(...p.floors)};render();solidShow('solidLinkGuide')}
 catch(e){solidError(e.message)}
}
// 휴대폰에서는 편집 칸이 지도 아래에 있어, 다음에 누를 곳을 화면으로 데려옵니다.
const solidNarrow=()=>matchMedia('(max-width:760px)').matches;
function solidShow(id){if(solidNarrow())(id==='scene'?document.querySelector('.canvas-wrap'):$(id)).scrollIntoView({behavior:'smooth',block:'center'})}
function solidLinkFloor(delta){const [a,b]=solidLinkBuildings();if(!a||!b)return;const floors=commonFloors(a,b),i=floors.indexOf(solidLink.floor)+delta;if(i>=0&&i<floors.length){solidLink.floor=floors[i];render()}}
function solidAddLink(){
 if(!solidLink?.to)return false;
 return solidChange(()=>{
  let p;try{p=solidLinkPlan(solidLink.from,solidLink.to)}catch(e){return solidError(e.message)}
  const f=solidLink.floor;
  if(p.rects.some(r=>CONNS.some(c=>!c.deleted&&c.fs.includes(f)&&r.x<c.x+c.w-.01&&c.x<r.x+r.w-.01&&r.y<c.y+c.d-.01&&c.y<r.y+r.d-.01)))return solidError(`${f}층 그 자리에는 이미 통로가 있습니다.`);
  if(CONNS.length+p.rects.length>LIMITS.maxConnections)return solidError(`통로는 최대 ${LIMITS.maxConnections}구간입니다(삭제한 구간 포함).`);
  const next=structure();const id='link-'+makeId();for(const r of p.rects)next.connections.push({id,from:p.a.id,to:p.b.id,...r,fs:[f]});
  if(!validStructure(next))return solidError('통로를 만들 수 없습니다. 건물이 부지 안에 있는지 확인하세요.');
  setStructure(next);solidLink=null;toast('통로를 만들었습니다. 「저장」을 눌러 확정하세요.');
 });
}
function solidDeleteRoute(index){
 const id=CONNS[index]?.id,parts=CONNS.filter(c=>c.id===id&&!c.deleted),n=cameras.filter(c=>c.b===id).length;if(!parts.length)return false;
 if(!confirm(`${NAMES[id]} · 꺾인 통로 ${parts.length}구간을 모두 삭제할까요? 이 통로의 CCTV ${n}개는 기록을 유지하고 미배치로 전환합니다.`))return false;
 return solidChange(()=>{for(const c of parts)c.deleted=true;cameras=cameras.map(c=>c.b===id?{...c,b:'unknown',f:null,x:null,y:null,positionStatus:'미배치',updatedAt:new Date().toISOString()}:c);syncBuildingNames();toast('통로를 삭제했습니다. 「저장」을 눌러 확정하세요.')});
}
function solidDeleteLink(index){const at=layoutIndex;const done=solidChange(()=>{layoutIndex=BLDGS.length+index;const gone=deleteCorridorPreview();layoutIndex=at;return gone});return done}
function solidStepper(label,value,action,min,max){return `<span class="solid-step"><b>${label}</b><button type="button" data-solid="${action}" data-delta="-1" aria-label="${label} 줄이기" ${min?'disabled':''}>−</button><output>${value}</output><button type="button" data-solid="${action}" data-delta="1" aria-label="${label} 늘리기" ${max?'disabled':''}>＋</button></span>`}
function syncSolidUI(){
 const on=!!layoutSession&&mode===4;if($('solidPanel').hidden===on)window.Map3D?.refit?.();/* 편집 칸이 옆에 생기거나 없어져 지도 폭이 바뀝니다 */$('solidPanel').hidden=!on;
 if(!on){solidLink=null;window.Map3D?.setEditing(null,null);return}
 const sel=solidSelected(),live=BLDGS.filter(b=>!b.deleted),top=Math.max(...sel.fs);
 $('solidUndo').disabled=!solidUndo.length;
 setHtml($('solidBuildings'),live.map(b=>`<button type="button" data-solid="select" data-id="${esc(b.id)}" aria-pressed="${b===sel}" class="${b===sel?'active':''}">${esc(NAMES[b.id])}</button>`).join(''));
 const above=cameras.filter(c=>c.b===sel.id&&c.x!==null&&c.f>top&&c.f!==ROOF).length;
 setHtml($('solidFloors'),`<strong>${esc(NAMES[sel.id])}</strong>${solidStepper('지상 층',top,'up',sel.fs.length<=1,top>=LIMITS.maxFloor)}${solidStepper('지하 층',bfOf(sel),'down',bfOf(sel)<=0,bfOf(sel)>=LIMITS.maxBasement)}${above?`<small class="solid-warn">맨 위층보다 높은 층의 CCTV ${above}개가 있습니다. 상세에서 층을 고쳐 주세요.</small>`:''}`);
 setHtml($('solidShape'),`<label>1층 바닥 높이 <select data-solid-z>${heightOptions(sel.z||0)}</select></label><label class="check"><input type="checkbox" data-solid-park ${sel.park?'checked':''}> 지하층을 트인 주차장으로</label><small>${sel.park&&parkNote(sel)?parkNote(sel):'주변 땅도 높이려면 「부지·외부 시설」에서 「높은 땅(단)」을 그리세요.'}</small><button type="button" data-solid="shape">건물 모양 칠하기</button>`);
 // 층을 줄여 두 건물에 함께 있는 층이 없어지면 고른 벽을 풀고 알립니다.
 const ends=solidLinkBuildings();if(ends[0]&&ends[1]&&!commonFloors(...ends).length){solidLink={};solidError('두 건물에 함께 있는 층이 없어 벽 선택을 해제했습니다. 층수를 맞춘 뒤 다시 골라 주세요.')}
 const link=solidLink,[a,b]=solidLinkBuildings(),end=e=>`${esc(NAMES[e.id])} ${SIDE_NAMES[e.side]} 벽`;
 let guide='',plan=null;
 if(link&&a&&b&&!commonFloors(a,b).includes(link.floor))link.floor=Math.max(...commonFloors(a,b));
 if(link&&a&&b)try{plan=solidLinkPlan(link.from,link.to)}catch(e){$('solidError').textContent=e.message}
 if(link&&a&&b){const floors=commonFloors(a,b),i=floors.indexOf(link.floor);guide=`<span>${end(link.from)} ↔ ${end(link.to)}${plan?.rects.length>1?` · ${plan.rects.length-1}번 꺾임`:''}</span>${solidStepper('통로 층',link.floor+'층','linkFloor',i<=0,i>=floors.length-1)}<button type="button" class="primary" data-solid="linkAdd" ${plan?'':'disabled'}>통로 만들기</button>`}
 else if(link)guide=link.from?`<span>① ${end(link.from)} 선택 — ② 이을 다른 건물의 벽을 누르세요. 마주 보지 않으면 꺾어서 잇습니다.</span>`:'<span>① 첫 건물의 벽면을 누르세요. 안 보이는 벽은 화면을 돌리거나 지붕에서 그 벽 가까운 쪽을 누릅니다.</span>';
 $('solidLinkStart').textContent=link?'통로 잇기 그만두기':'통로 잇기';$('solidLinkStart').setAttribute('aria-pressed',String(!!link));
 setHtml($('solidLinkGuide'),guide);
 const links=CONNS.map((c,i)=>({c,i})).filter(x=>!x.c.deleted);
 setHtml($('solidLinks'),links.map(({c,i})=>{const parts=CONNS.filter(x=>x.id===c.id&&!x.deleted).length,ends=[c.from,c.to].map(id=>BLDGS.find(b=>b.id===id&&!b.deleted)),broken=ends.every(Boolean)&&!c.fs.every(f=>ends.every(e=>e.fs.includes(f)));return `<li><span>${esc(NAMES[c.id])} · ${Math.min(...c.fs)}${c.fs.length>1?'~'+Math.max(...c.fs):''}층 · 구간 ${CONNS.slice(0,i+1).filter(x=>x.id===c.id).length}${broken?' <em>건물에 없는 층을 잇고 있습니다</em>':''}${ends.every(Boolean)&&(ends[0].z||0)!==(ends[1].z||0)?' <em>두 건물의 1층 높이가 달라 한쪽과 어긋납니다</em>':''}</span><button type="button" data-solid="linkDelete" data-index="${i}">${parts>1?'이 구간만 삭제':'삭제'}</button>${parts>1&&CONNS.findIndex(x=>x.id===c.id&&!x.deleted)===i?`<button type="button" data-solid="routeDelete" data-index="${i}">통로 전체 삭제</button>`:''}</li>`}).join('')||'<li>통로가 없습니다.</li>');
 const preview=plan?plan.rects.map(r=>({...r,f:link.floor,z:plan.a.z||0})):null;
 window.Map3D?.setEditing(solidPick,{select:link?null:sel.id,walls:link?[link.from,link.to].filter(Boolean):[],preview});
}
$('solidPanel').onclick=e=>{
 const b=e.target.closest('[data-solid]');if(!b||b.disabled||!layoutSession)return;const act=b.dataset.solid,delta=+b.dataset.delta;
 if(act==='select'){solidLink=null;solidSelect(b.dataset.id)}
 else if(act==='up'||act==='down')solidFloors(act,delta);
 else if(act==='link'){solidLink=solidLink?null:{};if(solidLink)floor='all';$('solidError').textContent='';render();if(solidLink){solidShow('scene');if(solidNarrow())toast('첫 건물의 벽이나 그 벽 가까운 지붕을 누르세요.')}}
 else if(act==='linkFloor')solidLinkFloor(delta);
 else if(act==='linkAdd')solidAddLink();
 else if(act==='routeDelete')solidDeleteRoute(+b.dataset.index);
 else if(act==='linkDelete')solidDeleteLink(+b.dataset.index);
 else if(act==='undo')solidUndoLast();
 else if(act==='shape')openShape();
 else if(act==='cancel')finishLayout(false);
 else if(act==='save')finishLayout(true);
 else if(act==='plan'){leaveSolidEdit(2);mode=2;render()}
};
$('solidPanel').onchange=e=>{
 if(!layoutSession)return;const t=e.target;
 if(t.matches('[data-solid-z]'))solidShapeSet('z',+t.value);else if(t.matches('[data-solid-park]'))solidShapeSet('park',t.checked);
};
// ---- 건물 모양 칠하기: 격자 칸을 칠해 직사각형 여러 조각으로 된 건물(ㄱ자 등)을 만듭니다.
let shapeEdit=null;
const SHAPE_CELLS=4000,SHAPE_STEPS=[2,4,8,16,32];
// 칠한 모양(겹치지 않는 지도 좌표 사각형들)을 건물에 반영합니다. 실·출입구·CCTV는 지도 위 자리를 지킵니다. 못 하면 이유 문장을 돌려줍니다.
function reshapeBuilding(b,rects){
 if(!rects.length)return '한 칸 이상 칠해 주세요.';
 if(!rectsConnected(rects))return '모든 칸이 변끼리 이어지게 칠해 주세요. 떨어진 건물은 「건물 추가」로 만듭니다.';
 const shape=shapeOf(rects),next={...b,...shape};if(!shape.pieces)delete next.pieces;
 if(shape.pieces&&shape.pieces.length>64)return '모양이 너무 잘게 나뉘었습니다. 칸을 더 크게 고르거나 모양을 단순하게 해 주세요.';
 const floors=[...b.fs,...basementList(b),ROOF],lost=[],rooms={},round=v=>Math.round(v*1e4)/1e4,px=v=>round((v-next.x)/next.w*100),py=v=>round((v-next.y)/next.d*100);
 for(const f of floors){
  const list=roomsFor(b.id,f);if(!list.length)continue;
  rooms[roomKey(b.id,f)]=list.map(r=>{
   if(r.type==='door'){
    const door=attachedDoor(r),across=door.wall==='n'||door.wall==='s',at=across?b.x+b.w*door.offset/100:b.y+b.d*door.offset/100,span=(across?b.w:b.d)*door.span/100,offset=across?px(at):py(at);
    if(offset<0||offset>100||doorEdge(next,{wall:door.wall,offset})===null)lost.push(`${floorName(f)} ${r.name}`);
    return attachedDoor({...door,offset,span:round(span/(across?next.w:next.d)*100)});
   }
   const at=rectIn(b,r);
   if(cutRects([at],rects).some(s=>s.w>.1&&s.d>.1))lost.push(`${floorName(f)} ${r.name}`);
   const x=Math.max(0,px(at.x)),y=Math.max(0,py(at.y));
   return {...r,x,y,w:round(Math.min(100,px(at.x+at.w))-x),d:round(Math.min(100,py(at.y+at.d))-y)};
  });
 }
 if(lost.length)return `없애려는 칸에 공간이 있습니다: ${lost.slice(0,4).join(', ')}${lost.length>4?` 외 ${lost.length-4}개`:''}. 실내 편집에서 먼저 옮기거나 지우세요.`;
 if(shape.pieces&&!validPieces(shape.pieces,shape.w,shape.d))return '폭이 0.5m보다 좁은 조각이 생깁니다. 칸을 더 넓게 칠해 주세요.';
 if(BLDGS.reduce((n,o)=>n+(o.id===b.id?shape.pieces?.length??0:o.pieces?.length??0),0)>400)return '학교 전체의 건물 조각이 400개를 넘습니다. 모양을 단순하게 해 주세요.';
 const v=structure();v.buildings[v.buildings.findIndex(o=>o.id===b.id)]=next;
 const interiors={...INTERIORS,...rooms};
 if(!validStructure(v))return '건물이 부지 안에 있어야 합니다.';
 if(!validInteriors(interiors,v))return '모양이 너무 크게 바뀌어 작은 공간을 옮길 수 없습니다. 건물을 나눠 바꾸거나 작은 공간을 먼저 키우세요.';
 const inside=c=>rects.some(r=>c.x>=r.x-.05&&c.x<=r.x+r.w+.05&&c.y>=r.y-.05&&c.y<=r.y+r.d+.05),gone=cameras.filter(c=>c.b===b.id&&c.x!==null&&c.f!==0&&!inside(c));
 const near=(c,r)=>c.x<=r.x+r.w+.05&&r.x<=c.x+c.w+.05&&c.y<=r.y+r.d+.05&&r.y<=c.y+c.d+.05;
 const loose=CONNS.filter(c=>!c.deleted&&[c.from,c.to].includes(b.id)&&footprint(b).some(r=>near(c,r))&&!rects.some(r=>near(c,r))).length;
 if((gone.length||loose)&&!confirm(`${gone.length?`없어지는 칸의 CCTV ${gone.length}개가 미배치로 바뀝니다(기록은 남습니다). `:''}${loose?`연결통로 ${loose}개 구간이 건물에서 떨어집니다. 통로 목록에서 지우고 다시 이어 주세요. `:''}계속할까요?`))return '';
 cameras=cameras.map(c=>gone.includes(c)?{...c,x:null,y:null,positionStatus:'미배치',updatedAt:new Date().toISOString()}:c);
 setStructure(v);setInteriors(interiors);return true;
}
// 격자 선: 건물 왼쪽 위에서 step 간격 + 지금 조각의 경계. 둘레에 16m 여유를 둡니다.
function shapeGrid(b,step){
 const rs=footprint(b),lines=(o,size,lo,hi,edges)=>{const from=Math.max(lo,b[o]-16),to=Math.min(hi,b[o]+b[size]+16),out=[...edges],add=v=>{if(!edges.some(e=>Math.abs(e-v)<.5))out.push(v)};add(from);add(to);for(let v=b[o]-Math.floor((b[o]-from)/step)*step;v<to;v+=step)add(v);
  return out.map(v=>Math.round(v*1e4)/1e4).sort((p,q)=>p-q).filter((v,i,l)=>!i||v-l[i-1]>.05)};
 const xs=lines('x','w',SITE.x,SITE.x+SITE.w,rs.flatMap(r=>[r.x,r.x+r.w])),ys=lines('y','d',SITE.y,SITE.y+SITE.d,rs.flatMap(r=>[r.y,r.y+r.d]));
 // 칸이 너무 많으면 화면이 멈춥니다. 더 큰 칸 크기를 고르게 null을 돌려줍니다.
 if(step<SHAPE_STEPS.at(-1)&&(xs.length-1)*(ys.length-1)>SHAPE_CELLS)return null;
 const others=[...BLDGS.filter(o=>!o.deleted&&o.id!==b.id).flatMap(footprint),...CONNS.filter(c=>!c.deleted)];
 const used=[...b.fs,...basementList(b),ROOF].flatMap(f=>roomsFor(b.id,f).filter(r=>r.type!=='door').map(r=>rectIn(b,r)));
 const cells=[];
 for(let j=0;j+1<ys.length;j++)for(let i=0;i+1<xs.length;i++){
  const r={x:xs[i],y:ys[j],w:xs[i+1]-xs[i],d:ys[j+1]-ys[j]},cx=r.x+r.w/2,cy=r.y+r.d/2,on=rs.some(p=>cx>p.x&&cx<p.x+p.w&&cy>p.y&&cy<p.y+p.d);
  cells.push({...r,i,j,on,blocked:!on&&others.some(o=>rectsOverlap(o,r,.05)),used:used.some(o=>rectsOverlap(o,r,.05))});
 }
 return {xs,ys,cells};
}
// 칠한 칸들 → 직사각형 조각: 가로로 이어 붙인 뒤 폭이 같은 줄끼리 세로로 붙입니다.
function cellRects(cells){
 const rows=[];
 for(const c of cells.filter(c=>c.on).sort((p,q)=>p.j-q.j||p.i-q.i)){const last=rows[rows.length-1];if(last&&last.j===c.j&&last.end===c.i){last.w=c.x+c.w-last.x;last.end++}else rows.push({x:c.x,y:c.y,w:c.w,d:c.d,i:c.i,j:c.j,end:c.i+1})}
 const out=[];
 for(const r of rows){const up=out.find(o=>o.i===r.i&&o.end===r.end&&Math.abs(o.y+o.d-r.y)<.001);if(up)up.d=r.y+r.d-up.y;else out.push({...r})}
 return out.map(({x,y,w,d})=>({x,y,w,d}));
}
function openShape(){
 if(!layoutSession||!requireEditor())return;
 const b=mode===4?solidSelected():BLDGS[layoutIndex];if(!b||b.deleted)return toast('모양을 바꿀 건물을 먼저 고르세요(통로는 안 됩니다).');
 let step=4,grid=shapeGrid(b,step);while(!grid)grid=shapeGrid(b,step=SHAPE_STEPS[SHAPE_STEPS.indexOf(step)+1]);
 shapeEdit={id:b.id,step,...grid,paint:null};$('shapeStep').value=String(step);$('shapeTitle').textContent=`${NAMES[b.id]} 모양 칠하기`;$('shapeError').textContent='';drawShape();$('shapeDialog').showModal();
}
function drawShape(){
 const {xs,ys,cells}=shapeEdit,x=xs[0],y=ys[0],w=xs[xs.length-1]-x,d=ys[ys.length-1]-y;
 $('shapeGrid').setAttribute('viewBox',`${x} ${y} ${w} ${d}`);
 $('shapeGrid').innerHTML=cells.map((c,n)=>`<rect data-cell="${n}" x="${c.x}" y="${c.y}" width="${c.w}" height="${c.d}" class="${c.on?'on':c.blocked?'blocked':''}"><title>${c.blocked?'다른 건물·통로가 있는 칸':c.used?'공간(실)이 있는 칸':'칸'}</title></rect>`).join('')+cells.filter(c=>c.used).map(c=>`<circle cx="${c.x+c.w/2}" cy="${c.y+c.d/2}" r="${Math.min(.45,c.w/4,c.d/4)}"/>`).join('');
}
function paintShape(e,start){
 const n=document.elementFromPoint(e.clientX,e.clientY)?.dataset?.cell,c=shapeEdit?.cells[n];if(!c)return;
 if(start)shapeEdit.paint=!c.on;
 if(shapeEdit.paint===null||c.on===shapeEdit.paint||shapeEdit.paint&&c.blocked)return;
 // 끄는 동안에는 그 칸만 바꿉니다(격자 전체를 다시 만들지 않습니다).
 c.on=shapeEdit.paint;$('shapeGrid').children[n].setAttribute('class',c.on?'on':c.blocked?'blocked':'');
}
function applyShape(){
 const b=BLDGS.find(o=>o.id===shapeEdit?.id);if(!b)return;
 const before=snapshot(),result=reshapeBuilding(b,cellRects(shapeEdit.cells));
 if(result!==true){$('shapeError').textContent=result;return}
 solidUndo.push(before);if(solidUndo.length>30)solidUndo.shift();
 shapeEdit=null;$('shapeDialog').close();layoutPartOptions();syncLayoutFields();render();toast('모양을 바꿨습니다. 「저장」을 눌러 확정하세요.');
}
$('shapeGrid').onpointerdown=e=>{if(!shapeEdit)return;e.preventDefault();$('shapeGrid').setPointerCapture(e.pointerId);paintShape(e,true)};
$('shapeGrid').onpointermove=e=>{if(shapeEdit&&shapeEdit.paint!==null)paintShape(e)};
$('shapeGrid').onpointerup=$('shapeGrid').onpointercancel=()=>{if(shapeEdit)shapeEdit.paint=null};
// 칸 크기를 바꾸면 지금 칠한 모양을 새 격자로 옮깁니다.
$('shapeStep').onchange=()=>{const b=BLDGS.find(o=>o.id===shapeEdit?.id);if(!b)return;const painted=cellRects(shapeEdit.cells),next=shapeGrid(b,+$('shapeStep').value);if(!next){$('shapeStep').value=String(shapeEdit.step);$('shapeError').textContent='이 건물은 커서 그 칸 크기를 쓸 수 없습니다.';return}$('shapeError').textContent='';const over=(c,r)=>c.x+c.w/2>r.x&&c.x+c.w/2<r.x+r.w&&c.y+c.d/2>r.y&&c.y+c.d/2<r.y+r.d;for(const c of next.cells)c.on=!c.blocked&&painted.some(r=>over(c,r));Object.assign(shapeEdit,next,{step:+$('shapeStep').value});drawShape()};
$('shapeApply').onclick=applyShape;
$('shapeCancel').onclick=()=>{shapeEdit=null;$('shapeDialog').close()};
$('layoutShape').onclick=()=>{if(layoutSession&&layoutIndex<BLDGS.length&&!applyLayoutInputs())return;openShape()};
// 2D·3D 구조도에서만 되는 일(위치 지정)을 시작할 때 입체 3D에서 내려옵니다.
function useSvgMap(){if(mode===4){mode=3;render()}}
// 입체 3D 편집 칸에서 2D·3D 편집 화면으로 나갈 때만: 2D에서 고친 것까지 되돌려 버리지 않게 되돌리기 목록을 비웁니다.
// 2D 입력칸은 3D에서 바꿀 때마다 이미 맞춰 두므로 여기서 덮어쓰지 않습니다(「수치 적용」 전 입력값 유지).
function leaveSolidEdit(next){if(!layoutSession||mode!==4||next===4)return;floor='all';solidUndo=[]}

for(const form of ['layoutForm','roomForm'])$(form).onsubmit=e=>e.preventDefault();

$('building').innerHTML='<option value="all">전체 캠퍼스</option>'+Object.entries(NAMES).filter(([v])=>(![...BLDGS,...CONNS].some(b=>b.id===v)||[...BLDGS,...CONNS].some(b=>b.id===v&&!b.deleted))).map(([v,t])=>`<option value="${v}">${t}</option>`).join('');$('cb').innerHTML=Object.entries(NAMES).filter(([v])=>(![...BLDGS,...CONNS].some(b=>b.id===v)||[...BLDGS,...CONNS].some(b=>b.id===v&&!b.deleted))).map(([v,t])=>`<option value="${v}">${t}</option>`).join('');refreshFloorChoices();render();if(storageError)toast('저장 데이터 형식을 읽지 못해 원본 목록을 표시합니다. 기존 저장값은 아직 덮어쓰지 않았습니다.');

$('cameraMoveMode').onclick=()=>{if(draft){editKind='move';render()}};
$('cameraAimMode').onclick=()=>{if(draft){editKind='aim';render()}};

for(const [id,key,min,max] of [['aimAngle','angle',0,359.99],['aimFov','fov',10,170],['aimRange','range',1,25]])$(id).oninput=()=>{const n=Number($(id).value);if(!draft||$(id).value===''||!Number.isFinite(n)||n<min||n>max)return;draft[key]=n;if(key==='fov')$('aimFovValue').textContent=n+'°';if(key==='range')$('aimRangeValue').textContent=n;draw()};

fitDefaultView();draw();syncRecallSelection();pollShared(true);
// 가려진 창은 30초마다만 묻고, 다시 보이면 바로 확인합니다. 하루 종일 열어 두는 창이 많아서입니다.
let pollTurn=0;setInterval(()=>{if(!document.hidden||++pollTurn%10===0)pollShared()},3000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)pollShared()});window.addEventListener('focus',()=>pollShared());
