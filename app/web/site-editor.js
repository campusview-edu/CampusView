'use strict';
let facilityIndex=-1,siteTool='select',siteDrag=null;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v)),roundSite=v=>Math.round(v*10)/10;
function siteWorld(e){const p=new DOMPoint(e.clientX,e.clientY).matrixTransform($('scene').getScreenCTM().inverse()),v=viewSite(),q=zoom*siteScale();return{x:v.x+v.w/2+(p.x-500)/(7.3*q),y:v.y+v.d/2+(p.y-380)/(6.6*q)}}
function resizeSiteRect(base,dir,dx,dy,isSite){
 let l=base.x,t=base.y,r=l+base.w,b=t+base.d;
 const limit=isSite?{x:-100,y:-100,w:300,d:300}:SITE;
 const required=isSite?{l:Math.min(0,...[...FACILITIES,...BLDGS,...CONNS].map(f=>f.x)),t:Math.min(0,...[...FACILITIES,...BLDGS,...CONNS].map(f=>f.y)),r:Math.max(100,...[...FACILITIES,...BLDGS,...CONNS].map(f=>f.x+f.w)),b:Math.max(100,...[...FACILITIES,...BLDGS,...CONNS].map(f=>f.y+f.d))}:null;
 if(dir.includes('w'))l=clamp(roundSite(l+dx),limit.x,isSite?required.l:r-1);
 if(dir.includes('e'))r=clamp(roundSite(r+dx),isSite?required.r:l+1,limit.x+limit.w);
 if(dir.includes('n'))t=clamp(roundSite(t+dy),limit.y,isSite?required.t:b-1);
 if(dir.includes('s'))b=clamp(roundSite(b+dy),isSite?required.b:t+1,limit.y+limit.d);
 return {...base,x:l,y:t,w:roundSite(r-l),d:roundSite(b-t)};
}
function selectFacility(index){facilityIndex=index;const f=FACILITIES[index];$('facilityName').value=f?.name??'';if(f)$('facilityType').value=f.type;syncTerrainFields(true);syncSiteUI();draw()}
// 높은 땅(단)·비탈길에만 있는 값. 다른 시설에는 저장하지 않습니다.
const terrainValues=type=>type==='terrace'?{h:+$('facilityHeight').value||3.6}:type==='ramp'?{h:+$('facilityHeight').value||3.6,dir:$('facilityDir').value||'n'}:{};
function syncTerrainFields(load){
 const f=FACILITIES[facilityIndex],type=f?.type??$('facilityType').value,high=type==='terrace'||type==='ramp';
 $('facilityTerrain').hidden=!high;$('facilityDirField').hidden=type!=='ramp';
 if(load||!$('facilityHeight').options.length){$('facilityHeight').innerHTML=heightOptions(f?.h??3.6,false);$('facilityDir').value=f?.dir??'n'}
}
function applyTerrainFields(){
 const f=FACILITIES[facilityIndex];if(!f)return;delete f.h;delete f.dir;Object.assign(f,terrainValues(f.type));
}
function syncSiteUI(){
 $('sitePanel').hidden=!siteSession;$('scene').classList.toggle('site-editing',!!siteSession);$('scene').classList.toggle('site-drawing',!!siteSession&&siteTool==='draw');
 if(!siteSession)return;
 syncTerrainFields(false);
 $('siteSelect').classList.toggle('active',siteTool==='select');$('facilityAdd').classList.toggle('active',siteTool==='draw');
 $('facilityList').innerHTML='<option value="-1">부지 선택</option>'+FACILITIES.map((f,i)=>`<option value="${i}">${esc(f.name)} · ${esc(FACILITY_TYPES[f.type].name)}</option>`).join('');$('facilityList').value=facilityIndex;
 $('facilityName').disabled=facilityIndex<0;$('facilityDelete').disabled=facilityIndex<0;
 $('siteDimensions').textContent=`부지 ${SITE.w} × ${SITE.d} · 상대 좌표 단위`;
 $('hint').textContent=siteTool==='draw'?'빈 곳에서 드래그 → 시설 만들기':'시설 드래그: 이동 · 손잡이 드래그: 크기 · 부지 테두리 위 휠: 부지 확대/축소';
 $('building').disabled=true;$('add').disabled=true;
}
function drawSiteHandles(){
 if(mode!==2)return '';
 function handles(b,kind){const a=project(b.x,b.y),z=project(b.x+b.w,b.y+b.d),x=a[0],y=a[1],w=z[0]-x,h=z[1]-y;let svg=`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="none" stroke="${kind==='site'?'#2563eb':'#d97706'}" stroke-width="2" stroke-dasharray="7 4" pointer-events="none"/>`;
 const edges={n:[x,y,x+w,y],e:[x+w,y,x+w,y+h],s:[x,y+h,x+w,y+h],w:[x,y,x,y+h]};
 for(const [dir,p] of Object.entries(edges))svg+=`<line data-site-kind="${kind}" data-site-handle="${dir}" x1="${p[0]}" y1="${p[1]}" x2="${p[2]}" y2="${p[3]}" stroke="transparent" stroke-width="14" style="cursor:${dir==='n'||dir==='s'?'ns':'ew'}-resize"><title>${kind==='site'?'부지 경계 · 드래그 또는 휠':'시설 가장자리 · 드래그'}</title></line>`;
 for(const [dir,px,py] of [['nw',x,y],['n',x+w/2,y],['ne',x+w,y],['e',x+w,y+h/2],['se',x+w,y+h],['s',x+w/2,y+h],['sw',x,y+h],['w',x,y+h/2]])svg+=`<rect data-site-kind="${kind}" data-site-handle="${dir}" x="${px-6}" y="${py-6}" width="12" height="12" rx="2" fill="white" stroke="${kind==='site'?'#2563eb':'#d97706'}" stroke-width="2" style="cursor:${dir==='n'||dir==='s'?'ns':dir==='e'||dir==='w'?'ew':dir==='ne'||dir==='sw'?'nesw':'nwse'}-resize"/>`;
 return svg;
 }
 let out='';
 for(const [i,f] of [...FACILITIES.entries()].sort((a,b)=>(b[1].type==='terrace')-(a[1].type==='terrace'))){const a=project(f.x,f.y),z=project(f.x+f.w,f.y+f.d);out+=`<rect data-site-facility="${i}" x="${a[0]}" y="${a[1]}" width="${z[0]-a[0]}" height="${z[1]-a[1]}" fill="transparent" style="cursor:move"><title>${esc(f.name)} · 드래그하여 이동</title></rect>`;}
 out+=handles(SITE,'site');if(FACILITIES[facilityIndex])out+=handles(FACILITIES[facilityIndex],'facility');
 if(siteDrag?.kind==='draw'&&siteDrag.rect){const r=siteDrag.rect,a=project(r.x,r.y),z=project(r.x+r.w,r.y+r.d);out+=`<rect x="${a[0]}" y="${a[1]}" width="${z[0]-a[0]}" height="${z[1]-a[1]}" fill="#2563eb33" stroke="#2563eb" stroke-width="2" pointer-events="none"/>`;}
 return `<g data-site-overlay="true">${out}</g>`;
}
function sitePointerDown(e){
 if(!authState.authenticated||siteDrag)return;
 const p=siteWorld(e),handle=e.target.closest('[data-site-handle]'),facility=e.target.closest('[data-site-facility]');
 if(siteTool==='draw'){
  if(FACILITIES.length>=200){$('siteError').textContent='시설은 최대 200개입니다.';return}
  if(p.x<SITE.x||p.y<SITE.y||p.x>SITE.x+SITE.w||p.y>SITE.y+SITE.d){$('siteError').textContent='부지 안에서 드래그를 시작하세요.';return}
  siteDrag={kind:'draw',start:p};
 }else if(handle){const kind=handle.dataset.siteKind;siteDrag={kind,dir:handle.dataset.siteHandle,start:p,base:clone(kind==='site'?SITE:FACILITIES[facilityIndex])};}
 else if(facility){selectFacility(+facility.dataset.siteFacility);siteDrag={kind:'move',start:p,base:clone(FACILITIES[facilityIndex])};}
 else {selectFacility(-1);return}
 $('siteError').textContent='';$('scene').setPointerCapture(e.pointerId);e.preventDefault();
}
function sitePointerMove(e){
 if(!siteDrag)return;const p=siteWorld(e),g=siteDrag,dx=p.x-g.start.x,dy=p.y-g.start.y;
 if(g.kind==='draw'){const x=clamp(p.x,SITE.x,SITE.x+SITE.w),y=clamp(p.y,SITE.y,SITE.y+SITE.d);g.rect={x:roundSite(Math.min(x,g.start.x)),y:roundSite(Math.min(y,g.start.y)),w:roundSite(Math.abs(x-g.start.x)),d:roundSite(Math.abs(y-g.start.y))};}
 else if(g.kind==='site'){const next=resizeSiteRect(g.base,g.dir,dx,dy,true);if(validSite(next)&&validFacilities(FACILITIES,next))SITE=next;}
 else {const next=g.kind==='move'?{...g.base,x:roundSite(clamp(g.base.x+dx,SITE.x,SITE.x+SITE.w-g.base.w)),y:roundSite(clamp(g.base.y+dy,SITE.y,SITE.y+SITE.d-g.base.d))}:resizeSiteRect(g.base,g.dir,dx,dy,false);if(validFacilities([next],SITE))FACILITIES[facilityIndex]=next;}
 syncSiteUI();draw();
}
function sitePointerEnd(cancel){
 const g=siteDrag;if(!g)return;
 if(cancel){if(g.kind==='site')SITE=g.base;else if(g.kind!=='draw')FACILITIES[facilityIndex]=g.base;}
 else if(g.kind==='draw'){if(g.rect&&g.rect.w>=1&&g.rect.d>=1){const type=$('facilityType').value,f={...g.rect,id:'facility-'+makeId(),name:FACILITY_TYPES[type].name,type,...terrainValues(type)};if(!validFacilities([...FACILITIES,f],SITE))$('siteError').textContent=f.h?'높은 땅(단)과 비탈길은 합쳐서 30개까지입니다.':'시설은 200개까지입니다.';else{FACILITIES.push(f);facilityIndex=FACILITIES.length-1;$('facilityName').value=f.name;siteTool='select';}}else $('siteError').textContent='폭과 깊이가 1 이상이 되도록 조금 더 길게 드래그하세요.';}
 siteDrag=null;syncSiteUI();draw();
}
function siteWheel(e){
 if(siteDrag)return true;const h=e.target.closest('[data-site-handle]');if(!h||h.dataset.siteKind!=='site')return false;if(!authState.authenticated)return true;
 const dir=h.dataset.siteHandle,step=e.deltaY<0?2:-2,next=resizeSiteRect(SITE,dir,dir.includes('w')?-step:step,dir.includes('n')?-step:step,true);
 if(validSite(next)&&validFacilities(FACILITIES,next))SITE=next;syncSiteUI();draw();return true;
}
$('editSite').onclick=()=>{
 if(!requireEditor()||editBusy())return;
 siteSession={before:snapshot(),view:clone(SITE),markers:$('markers').checked};facilityIndex=-1;siteTool='select';siteDrag=null;floor='all';mode=2;zoom=.8;$('building').value='all';$('markers').checked=false;
 $('facilityType').innerHTML=Object.entries(FACILITY_TYPES).map(([k,v])=>`<option value="${k}">${v.name}</option>`).join('');$('facilityName').value='';$('siteError').textContent='';render();document.querySelector('.viewer').scrollIntoView({behavior:'smooth',block:'start'});
};
async function finishSite(save){
 if(!siteSession||save&&!requireEditor())return;
 if(save&&facilityIndex>=0&&!$('facilityName').value.trim()){$('siteError').textContent='시설 이름을 입력하세요.';return}
 if(siteDrag)sitePointerEnd(true);
 const session=siteSession,next=snapshot();siteSession=null;siteDrag=null;restoreSnapshot(session.before);$('building').disabled=false;$('markers').checked=session.markers;zoom=1;
 if(save)return commit(next.cameras,'부지와 외부 시설을 공동 저장했습니다.',next.structure,next.interiors);
 render();toast('부지·시설 편집을 취소했습니다.');
}
$('siteSave').onclick=()=>finishSite(true);$('siteCancel').onclick=()=>finishSite(false);
$('siteSelect').onclick=()=>{siteTool='select';syncSiteUI();draw()};
$('facilityAdd').onclick=()=>{siteTool='draw';facilityIndex=-1;$('facilityName').value='';$('siteError').textContent='지도에서 대각선으로 드래그하여 새 시설을 만드세요.';syncSiteUI();draw()};
$('facilityList').onchange=()=>{siteTool='select';selectFacility(+$('facilityList').value)};
$('facilityName').oninput=()=>{const name=$('facilityName').value.trim();if(facilityIndex>=0&&name){FACILITIES[facilityIndex].name=name;syncSiteUI();draw()}};
$('facilityType').onchange=()=>{if(facilityIndex>=0){const old=clone(FACILITIES[facilityIndex]);FACILITIES[facilityIndex].type=$('facilityType').value;applyTerrainFields();if(!validFacilities(FACILITIES,SITE)){FACILITIES[facilityIndex]=old;selectFacility(facilityIndex);$('siteError').textContent='높은 땅(단)과 비탈길은 합쳐서 30개까지입니다.';return}syncSiteUI();draw()}else syncTerrainFields(false)};
for(const id of ['facilityHeight','facilityDir'])$(id).onchange=()=>{if(facilityIndex>=0){applyTerrainFields();syncSiteUI();draw()}};
$('facilityDelete').onclick=()=>{if(facilityIndex<0)return;FACILITIES.splice(facilityIndex,1);selectFacility(-1)};
$('siteFit').onclick=()=>{if(siteDrag)return;siteSession.view=clone(SITE);zoom=.8;draw()};
