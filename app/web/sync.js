'use strict';
// 화면을 열 때 여러 칸이 같은 자료를 거의 동시에 부릅니다. 아직 답이 오지 않은 같은 조회는 답 하나를 나눠 씁니다.
// 무엇이든 저장하는 요청이 시작되거나 끝나면 나눠 쓰기를 끊어, 저장하기 전의 답을 새 자료로 착각하지 않게 합니다.
(function(){
 const CUT='서버에 연결할 수 없습니다. ';
 // 연결이 끊기면 브라우저는 영어로만 알려 줍니다. 어느 화면에서든 같은 우리말로, 무엇을 하면 되는지까지 적습니다.
 const raw=window.fetch.bind(window),send=(url,opt={})=>raw(url,opt).catch(e=>{if(e.name==='AbortError'||typeof url!=='string'||!url.startsWith('/api/'))throw e;
  throw Error(CUT+((opt.method||'GET').toUpperCase()==='GET'?'잠시 뒤 다시 열어 주세요.':'적은 내용은 그대로 있습니다. 잠시 뒤 다시 눌러 주세요.'))});
 // 학교를 새로 만들기(초기화) 전에 열린 화면은 저장하지 못합니다. 열 때 받은 표시를 저장할 때마다 함께 보내고, 거절되면 새로고침을 안내합니다.
 const epoch=typeof document!=='undefined'&&document.querySelector?.('meta[name="campus-epoch"]')?.content||'';
 const stale=text=>{if(document.getElementById('staleScreen'))return;const box=document.createElement('dialog');box.id='staleScreen';
  const p=document.createElement('p'),go=document.createElement('button');p.textContent=text;go.type='button';go.className='primary';go.textContent='새로고침';go.onclick=()=>location.reload();
  box.append(p,go);document.body.append(box);box.showModal()};
 const save=(url,opt)=>{
  const mine=epoch&&typeof url==='string'&&url.startsWith('/api/')?{...opt,headers:{...opt.headers,'X-Campus-Epoch':epoch}}:opt;
  return send(url,mine).then(r=>{if(r.status===409)r.clone().json().then(d=>{if(d.reload)stale(d.error)},()=>{});return r});
 };
 const live=new Map(),KEEP=10000;
 window.fetch=(url,opt={})=>{
  if((opt.method||'GET').toUpperCase()!=='GET'){live.clear();return save(url,opt).finally(()=>live.clear())}
  if(typeof url!=='string'||!url.startsWith('/api/'))return send(url,opt);
  const key=url+JSON.stringify(opt.headers||{}),{signal,...rest}=opt;
  let one=live.get(key);const first=!one||Date.now()-one.at>KEEP;
  if(first){one={at:Date.now(),answer:send(url,rest)};live.set(key,one);const drop=()=>{if(live.get(key)===one)live.delete(key)};one.answer.then(drop,drop)}
  // 파일 내려받기는 두 벌로 나누지 않습니다. 먼저 부른 쪽이 받고 나머지는 따로 받습니다.
  const mine=one.answer.then(r=>(r.headers.get('content-type')||'').startsWith('application/json')||r.status===204?r.clone():first?r:send(url,rest));
  if(!signal)return mine;
  return new Promise((ok,no)=>{const stop=()=>no(new DOMException('stopped','AbortError'));if(signal.aborted)return stop();signal.addEventListener('abort',stop,{once:true});mine.then(ok,no)});
 };
})();
// 서버는 때를 세계 표준시(+00:00)로 적습니다. 그대로 잘라 쓰면 9시간이 어긋나고 아침 9시 전에는 날짜도 하루 전이 됩니다.
// 이 컴퓨터의 시각으로 바꿔 'YYYY-MM-DD HH:MM:SS'에서 n글자를 돌려줍니다. 날짜만 있거나 표준시 표시가 없는 글자는 그대로 둡니다.
window.campusTime=(s,n=16)=>{
 s=String(s??'');const p=v=>String(v).padStart(2,'0'),d=/T.*(Z|[+-]\d\d:\d\d)$/.test(s)?new Date(s):null;
 return (d&&!isNaN(d)?`${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`:s.replace('T',' ')).slice(0,n);
};
window.CampusAPI={
 async request(path,options={}){
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),12000);
  try{
   const response=await fetch(path,{...options,credentials:'same-origin',cache:'no-store',signal:controller.signal,headers:{...(options.body?{'Content-Type':'application/json'}:{}),...options.headers}});
   if(response.status===204)return null;
   let data;try{data=await response.json()}catch{throw new Error('공동 저장 서버에 연결할 수 없습니다. 로컬 서버 실행 상태를 확인하세요.')}
   if(!response.ok){const error=new Error(data.error||'서버 요청에 실패했습니다.');error.status=response.status;throw error}return data;
  }catch(error){if(error.name==='AbortError')throw new Error('서버 응답이 지연되었습니다. 편집본을 보존했습니다.');throw error}finally{clearTimeout(timer)}
 },
 session(){return this.request('/api/session').then(s=>{if(typeof applyFloorLimits==='function')applyFloorLimits(s?.floorLimits);return s})},
 // camerasHidden: 이 창이 CCTV를 받지 못한 상태인지. 로그인하면 같은 버전이라도 서버가 다시 보내 줍니다.
 state(revision,camerasHidden){return this.request('/api/state'+(revision===undefined?'':'?since='+revision+(camerasHidden?'&cameras=hidden':'')))},
 auth(path,data,csrf){return this.request('/api/'+path,{method:'POST',headers:csrf?{'X-CSRF-Token':csrf}:{},body:JSON.stringify(data)})},
 save(state,revision,csrf,camerasHidden){return this.request('/api/state',{method:'PUT',headers:{'If-Match':String(revision),'X-CSRF-Token':csrf,'X-Campus-Cameras':camerasHidden?'hidden':'full'},body:JSON.stringify({schema:'campusview-v3',...state})})}
};
