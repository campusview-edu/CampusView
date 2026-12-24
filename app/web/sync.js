'use strict';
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
