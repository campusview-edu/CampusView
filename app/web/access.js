'use strict';
// 조회 비밀번호(보기 잠금) 설정과 조회 세션 나가기. 원본 화면 파일은 건드리지 않습니다.
(function () {
  const el = id => document.getElementById(id);
  let info = { viewLocked: false, viewer: false };

  // 잠금 상태에서 세션이 끝나면(관리자 로그아웃·조회 시간 만료) 잠금 화면으로 돌아갑니다.
  const request = window.CampusAPI.request.bind(window.CampusAPI);
  window.CampusAPI.request = async (...args) => {
    try { return await request(...args); } catch (e) {
      if (e.status === 401 && /조회 비밀번호/.test(e.message)) location.replace('/');
      throw e;
    }
  };

  el('adminTools').insertAdjacentHTML('afterbegin', `
   <section id="viewLockBox" style="background:#f5f7fb;border:1px solid #e2e8f0;border-radius:8px;padding:10px 14px;margin-bottom:14px">
    <strong>조회 비밀번호</strong>
    <p id="viewLockState" role="status" style="font-weight:600;border-radius:6px;padding:8px 10px;margin:8px 0"></p>
    <p>켜 두면 교내망에서 현황판을 열 때 이 비밀번호를 넣어야 볼 수 있습니다(학생 와이파이 등에서 보이지 않게). 관리자 비밀번호와는 따로이며, 선생님들께 알려 주는 비밀번호입니다. 교직원은 이 비밀번호 없이 본인 계정으로 로그인해도 볼 수 있습니다.</p>
    <label>조회 비밀번호(8자 이상)<input id="viewLockPass" type="password" autocomplete="new-password" maxlength="128" placeholder="새로 정하거나 바꿀 때만 입력"></label>
    <label style="display:flex;gap:8px;align-items:center"><input id="viewLockOn" type="checkbox" style="width:auto;margin:0"> 조회할 때 비밀번호 필요(비밀번호를 넣으면 저절로 켜짐)</label>
    <button id="viewLockSave" type="button">조회 비밀번호 설정 저장</button>
    <p id="viewLockMsg" role="status"></p>
    <p style="font-size:12px;color:#64748b">이 브라우저처럼 관리자나 교직원으로 로그인한 브라우저에는 잠금 화면이 나오지 않습니다. 잠금이 잘 걸렸는지 보려면 로그인하지 않은 다른 브라우저나 시크릿 창에서 서버 주소를 여세요.</p>
    <hr>
    <strong>첫 화면 로그인 창</strong>
    <label style="display:flex;gap:8px;align-items:center"><input id="loginScreenOn" type="checkbox" style="width:auto;margin:0"> 처음 열 때 로그인 창 띄우기(교직원·조회 비밀번호·관리자)</label>
    <p style="font-size:12px;color:#64748b">잠금이 꺼져 있으면 로그인 창 아래에 「로그인 없이 보기」가 나오고, 그 브라우저는 다음부터 바로 현황판을 엽니다. 끄면 잠금이 꺼져 있을 때 누구나 바로 현황판을 봅니다.</p>
    <p id="loginScreenMsg" role="status"></p>
   </section>`);
  el('viewLockBox').insertAdjacentHTML('afterend', `
   <section id="updateBox" style="background:#f5f7fb;border:1px solid #e2e8f0;border-radius:8px;padding:10px 14px;margin-bottom:14px">
    <strong>새 버전 알림</strong>
    <p>관리자가 로그인해 있을 때 하루 한 번 GitHub에서 최신 버전을 확인해, 새 버전이 있으면 알려 줍니다. 학교 자료는 보내지 않으며, 누르기 전에는 설치하지 않습니다.</p>
    <label style="display:flex;gap:8px;align-items:center"><input id="updateOn" type="checkbox" style="width:auto;margin:0"> 새 버전 알림 받기</label>
    <p id="updateMsg" role="status"></p>
    <button id="updateNow" type="button">지금 확인</button>
    <button id="updateOpen" type="button" hidden>새 버전 내용 보기</button>
   </section>`);
  document.body.insertAdjacentHTML('beforeend', `<dialog id="updateDialog" aria-labelledby="updateTitle">
   <h2 id="updateTitle"></h2>
   <div id="updateOffer">
    <p id="updateSub"></p>
    <div id="updateNotes" tabindex="0" style="max-height:38vh;overflow:auto;border:1px solid #e2e8f0;border-radius:8px;padding:4px 14px;white-space:normal"></div>
    <p id="updateHow"></p>
   </div>
   <form id="updateConfirm" hidden>
    <p>업데이트하는 몇 분 동안은 아무도 접속할 수 없습니다. 선생님들이 편집 중이면 먼저 저장하게 해 주세요. 계속하려면 관리자 비밀번호를 한 번 더 입력하세요.</p>
    <label>관리자 비밀번호<input id="updatePass" type="password" autocomplete="current-password" maxlength="128" required></label>
    <p id="updatePassMsg" role="alert" style="color:#b91c1c"></p>
   </form>
   <div id="updateRun" hidden>
    <ol id="updateSteps" style="line-height:2;padding-left:22px"></ol>
    <p id="updateRunMsg" role="status" style="font-weight:600;overflow-wrap:anywhere"></p>
   </div>
   <div style="display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap;margin-top:14px">
    <a id="updateLink" target="_blank" rel="noopener noreferrer" style="margin-right:auto;align-self:center">내려받기 페이지</a>
    <button id="updateLater" type="button">다음에</button>
    <button id="updateStart" type="button" class="primary">지금 업데이트</button>
    <button id="updateSubmit" type="submit" form="updateConfirm" class="primary" hidden>업데이트 시작</button>
    <button id="updateReload" type="button" class="primary" hidden>화면 새로 고침</button>
   </div>
  </dialog>`);
  const DISMISS = 'campusview-update-dismissed', SEEN = 'campusview-update-result';
  const STEPS = [['backup', '지금 자료 백업'], ['download', '설치 파일 내려받기'], ['verify', '검사값(SHA-256) 확인'], ['install', '설치'], ['restart', '서버 다시 켜기']];
  const RUNNING = ['backup', 'download', 'verify', 'prepare', 'install'];
  const LOST = 25 * 60 * 1000;          // 이보다 오래 걸리면 서버 PC를 직접 봐야 합니다
  let latest = null, offered = false, watching = false;
  const localTime = iso => iso ? new Date(iso).toLocaleString('ko-KR', { dateStyle: 'short', timeStyle: 'short' }) : '';
  function view(name) {
    for (const [id, on] of [['updateOffer', 'offer'], ['updateConfirm', 'confirm'], ['updateRun', 'run']]) el(id).hidden = on !== name;
    el('updateStart').hidden = name !== 'offer' || !latest?.install?.possible;
    el('updateLink').hidden = name !== 'offer';
    el('updateSubmit').hidden = name !== 'confirm';
    el('updateReload').hidden = true;
    el('updateLater').textContent = name === 'offer' ? '다음에' : name === 'confirm' ? '취소' : '닫기';
  }
  function open() { if (!el('updateDialog').open) el('updateDialog').showModal(); }
  // 릴리스 설명(CHANGELOG)의 제목·목록만 알아보고, 나머지는 글자 그대로 보여 줍니다.
  function paintNotes(notes) {
    const box = el('updateNotes'); box.textContent = '';
    const add = (parent, tag, text) => { const node = document.createElement(tag); node.textContent = text.replace(/\*\*/g, ''); parent.append(node); return node; };
    for (const note of notes) {
      if (!note.text.startsWith('## ')) add(box, 'h3', note.version);      // CHANGELOG에서 뽑은 글은 버전 제목을 이미 갖고 있습니다
      let list = null;
      for (const line of note.text.split('\n').map(s => s.trim()).filter(Boolean)) {
        if (line.startsWith('- ') || line.startsWith('* ')) { list = list || box.appendChild(document.createElement('ul')); add(list, 'li', line.slice(2)); continue; }
        list = null;
        add(box, line.startsWith('## ') ? 'h3' : line.startsWith('#') ? 'h4' : 'p', line.replace(/^#+\s*/, ''));
      }
    }
    if (!notes.length) add(box, 'p', '바뀐 점을 받아 오지 못했습니다. 내려받기 페이지에서 확인하세요.');
  }
  function offer() {
    const u = latest;
    if (!u?.newer || watching) return;
    el('updateTitle').textContent = `새 버전 ${u.latest}이(가) 나왔습니다`;
    el('updateSub').textContent = `지금 버전 ${u.current}${u.published ? ` · 새 버전 공개일 ${u.published}` : ''}`;
    paintNotes(u.notes || []);
    el('updateHow').textContent = u.install.possible
      ? '[지금 업데이트]를 누르면 서버 PC가 자료를 백업하고, 설치 파일을 내려받아 검사한 뒤 설치하고, 같은 방식으로 다시 켭니다. 자료와 백업은 그대로입니다. 설치 파일에는 코드 서명이 없습니다(검사값은 내려받다 깨지거나 바뀐 파일을 걸러 냅니다).'
      : u.install.reason;
    el('updateLink').href = u.url;
    view('offer'); open();
  }
  function showUpdate(u) {
    latest = u;
    el('updateOn').checked = u.enabled;
    el('updateMsg').textContent = !u.current ? '개발용 실행이라 버전 확인을 하지 않습니다.' : !u.enabled ? `설치 버전 ${u.current} · 알림 꺼짐`
      : `설치 버전 ${u.current} · 최신 ${u.latest || '확인 전'}${u.checkedAt ? ` (${localTime(u.checkedAt)} 확인)` : ''}${u.error ? ' · ' + u.error : ''}`;
    el('updateOpen').hidden = !(u.newer && u.url);
    // 화면을 열 때 한 번만 저절로 띄웁니다. 방금 확인에 실패했으면(인터넷 없음) 띄우지 않습니다.
    if (u.newer && u.url && !u.error && !offered && !el('updateDialog').open && localStorage.getItem(DISMISS) !== u.latest) { offered = true; offer(); }
  }
  function paintSteps(current, state) {
    const at = STEPS.findIndex(s => s[0] === current), list = el('updateSteps');
    list.textContent = '';
    STEPS.forEach(([, label], i) => {
      const item = list.appendChild(document.createElement('li'));
      item.textContent = label + (state === 'done' || i < at ? ' — 마침' : i === at ? (state === 'failed' ? ' — 실패' : ' — 진행 중…') : '');
      if (i === at) item.style.fontWeight = '600';
    });
  }
  function finish(p) {
    localStorage.setItem(SEEN, p.id);
    offered = true;            // 결과를 본 화면에 「새 버전」 창이 바로 덮이지 않게
    const done = p.phase === 'done';
    view('run'); paintSteps(done ? 'restart' : '', done ? 'done' : 'failed');
    el('updateSteps').hidden = !done;
    el('updateTitle').textContent = done ? '업데이트했습니다' : '업데이트하지 못했습니다';
    el('updateRunMsg').textContent = done ? `${p.from} → ${p.to}. 새 화면을 보려면 새로 고침하세요.` : p.message;
    el('updateReload').hidden = !done && p.code !== 'restore';
    open();
  }
  async function watch() {
    if (watching) return;
    watching = true;
    const begun = Date.now();
    let step = 'backup';
    el('updateTitle').textContent = '업데이트하는 중';
    el('updateSteps').hidden = false;
    view('run'); paintSteps(step); el('updateRunMsg').textContent = '이 창을 닫아도 업데이트는 계속됩니다.'; open();
    while (Date.now() - begun < LOST) {
      await new Promise(r => setTimeout(r, 1000));
      try {
        const { progress: p } = await window.CampusAPI.request('/api/update-progress');
        if (!p) continue;      // 기록 파일을 바꾸는 순간에는 잠깐 비어 보일 수 있습니다
        if (!RUNNING.includes(p.phase)) { watching = false; return finish(p); }
        step = p.phase === 'prepare' ? 'verify' : step === 'restart' && p.phase === 'install' ? 'restart' : p.phase;   // 새 서버가 결과를 적기 직전
        paintSteps(step);
        el('updateRunMsg').textContent = step === 'install' ? '서버를 닫고 설치합니다. 잠시 접속이 끊깁니다.' : '이 창을 닫아도 업데이트는 계속됩니다.';
      } catch (e) {
        if (e.status === 401) { el('updateRunMsg').textContent = '로그인이 끝났습니다. 다시 로그인하면 결과를 볼 수 있습니다.'; watching = false; return; }
        if (['verify', 'install', 'restart'].includes(step)) { step = 'restart'; paintSteps(step); el('updateRunMsg').textContent = '설치하고 서버를 다시 켜는 중입니다. 몇 분 걸릴 수 있습니다. 이 화면을 그대로 두세요.'; }
        else el('updateRunMsg').textContent = '서버에 연결할 수 없습니다. 다시 연결을 기다립니다.';
      }
    }
    watching = false;
    el('updateRunMsg').textContent = '결과를 확인하지 못했습니다. 서버 PC의 시계 옆에 CampusView 아이콘이 켜져 있는지 확인하고, 꺼져 있으면 바탕화면 아이콘으로 다시 켜 주세요.';
    el('updateReload').hidden = false;
  }
  async function checkProgress() {
    if (watching) return;
    try {
      const { progress: p } = await window.CampusAPI.request('/api/update-progress');
      if (!p) return;
      if (RUNNING.includes(p.phase)) watch();
      else if (localStorage.getItem(SEEN) !== p.id && Date.now() / 1000 - p.at < 86400) finish(p);
    } catch { /* 체험 학교 등에서는 쓰지 않습니다 */ }
  }
  async function checkUpdate(force) {
    if (!info.authenticated) return;
    await checkProgress();
    try { showUpdate(await window.CampusAPI.request('/api/update' + (force ? '?force=1' : ''))); } catch { /* 업데이트 확인 실패는 조용히 넘어갑니다 */ }
  }
  el('updateLater').onclick = () => {
    if (!el('updateConfirm').hidden) { el('updatePass').value = ''; return offer(); }
    if (!el('updateOffer').hidden) localStorage.setItem(DISMISS, latest.latest);
    el('updateDialog').close();
  };
  el('updateDialog').addEventListener('cancel', e => { e.preventDefault(); el('updateLater').click(); });
  el('updateStart').onclick = () => { el('updatePassMsg').textContent = ''; view('confirm'); el('updatePass').focus(); };
  el('updateConfirm').onsubmit = async e => {
    e.preventDefault();
    el('updatePassMsg').textContent = ''; el('updateSubmit').disabled = true;
    try {
      await window.CampusAPI.request('/api/update-install', { method: 'POST', headers: { 'X-CSRF-Token': authState.csrfToken }, body: JSON.stringify({ password: el('updatePass').value }) });
      el('updatePass').value = '';
      watch();
    } catch (error) { el('updatePassMsg').textContent = error.message; }
    finally { el('updateSubmit').disabled = false; }
  };
  el('updateReload').onclick = () => location.reload();
  el('updateOpen').onclick = offer;
  el('updateNow').onclick = () => { el('updateMsg').textContent = '확인하는 중…'; checkUpdate(true); };
  el('updateOn').onchange = async () => {
    try {
      await window.CampusAPI.request('/api/update-settings', { method: 'POST', headers: { 'X-CSRF-Token': authState.csrfToken }, body: JSON.stringify({ enabled: el('updateOn').checked }) });
      checkUpdate(el('updateOn').checked);
    } catch (e) { el('updateMsg').textContent = e.message; el('updateOn').checked = !el('updateOn').checked; }
  };
  document.querySelector('.sidebar-bottom')?.insertAdjacentHTML('beforeend', '<button id="viewLogout" hidden>조회 끝내기(잠그기)</button>');

  async function refresh() {
    try {
      info = await window.CampusAPI.session();
      el('viewLockOn').checked = !!info.viewLocked;
      el('loginScreenOn').checked = info.loginScreen !== false;
      paintLock();
      el('viewLogout').hidden = !info.viewer;
      checkUpdate(false);
    } catch { /* 서버 연결 문제는 app.js가 표시합니다 */ }
  }
  function paintLock() {
    const on = !!info.viewLocked, box = el('viewLockState');
    box.textContent = on ? '지금 켜져 있습니다. 조회 비밀번호를 아는 사람과 로그인한 교직원만 볼 수 있습니다.'
      : '지금 꺼져 있습니다. 교내망의 누구나 현황판을 볼 수 있습니다.';
    box.style.background = on ? '#ecfdf5' : '#fff7ed'; box.style.color = on ? '#065f46' : '#9a3412';
  }
  el('viewLockPass').oninput = () => { if (el('viewLockPass').value) el('viewLockOn').checked = true; };
  el('loginScreenOn').onchange = async () => {
    el('loginScreenMsg').textContent = '';
    try {
      await window.CampusAPI.request('/api/login-screen', { method: 'POST', headers: { 'X-CSRF-Token': authState.csrfToken }, body: JSON.stringify({ show: el('loginScreenOn').checked }) });
      el('loginScreenMsg').textContent = el('loginScreenOn').checked ? '처음 열 때 로그인 창을 띄웁니다.' : '로그인 창을 띄우지 않습니다.';
      refresh();
    } catch (e) { el('loginScreenMsg').textContent = e.message; el('loginScreenOn').checked = !el('loginScreenOn').checked; }
  };
  el('viewLockSave').onclick = async () => {
    const password = el('viewLockPass').value, enabled = el('viewLockOn').checked || !!password;
    el('viewLockMsg').textContent = '';
    if (password && password.length < 8) return (el('viewLockMsg').textContent = '조회 비밀번호는 8자 이상으로 정하세요.');
    try {
      const body = { enabled }; if (password) body.password = password;
      await window.CampusAPI.request('/api/view-lock', { method: 'POST', headers: { 'X-CSRF-Token': authState.csrfToken }, body: JSON.stringify(body) });
      el('viewLockPass').value = '';
      el('viewLockMsg').textContent = enabled ? (password ? '저장했습니다. 이제 조회 비밀번호를 아는 사람만 볼 수 있습니다. 이미 접속한 사람도 다시 입력해야 합니다.' : '조회 잠금을 켰습니다.') : '조회 잠금을 껐습니다. 교내망의 누구나 볼 수 있습니다.';
      refresh();
    } catch (e) { el('viewLockMsg').textContent = e.message; el('viewLockOn').checked = info.viewLocked; }
  };
  el('viewLogout').onclick = async () => {
    await fetch('/api/view-logout', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: '{}' }).catch(() => {});
    location.replace('/');
  };
  el('adminMenu')?.addEventListener('click', refresh);
  el('adminDialog')?.addEventListener('close', refresh);  // 로그인·로그아웃 뒤 알림 다시 확인
  refresh();
})();
