'use strict';
// 학교 생활 안내(행정 온보딩): 교직원 명렬·내선번호·신발장·비상연락망·연수등록부, 업무분장, 업무 가이드,
// 공용 계정, 학교 기본정보·학생 수·교실 현황, 학사일정, 첫 주 체크리스트, 교직원 로그인.
// 모든 화면은 서버의 원본 표(교직원 마스터 등)에서 만들어집니다. 원본 화면 파일은 건드리지 않고 이 파일이 메뉴와 창을 직접 만듭니다.
(function () {
  const el = id => document.getElementById(id);
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ko = (a, b) => String(a || '').localeCompare(String(b || ''), 'ko');
  const isAdmin = () => typeof authState !== 'undefined' && !!authState.authenticated;
  let data = null, me = { tier: 'public', staff: null, done: [] }, priv = {}, tab = 'onboarding', view = 'list', sort = 'name', guideCat = '', editing = null, busy = false;
  const signedIn = () => !!me.staff || isAdmin();

  async function api(path, body, csrf) {
    const res = await fetch('/api/staff' + path, {
      method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: body === undefined ? {} : { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf || '' },
      body: body === undefined ? undefined : JSON.stringify(body)
    });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) { const e = Error(out.error || '서버 요청에 실패했습니다.'); e.status = res.status; throw e; }
    return out;
  }
  const adminApi = (path, body) => api('/admin' + path, body, authState.csrfToken);
  const staffApi = (path, body) => api(path, body, me.csrfToken);
  const say = (text, error) => { const s = el('stStatus'); if (!s) return; s.textContent = text || ''; s.classList.toggle('st-error', !!error); };
  async function act(fn) { if (busy) return; busy = true; el('staffDialog').classList.add('st-busy'); try { await fn(); } catch (e) { say(e.message, true); } finally { busy = false; el('staffDialog').classList.remove('st-busy'); } }

  // ---------------------------------------------------------------- markup
  document.head.insertAdjacentHTML('beforeend', `<style>
  #staffDialog{width:min(1150px,96vw);max-width:none;max-height:93vh}
  #staffDialog .st-tabs{display:flex;flex-wrap:wrap;gap:4px;margin:12px 0;border-bottom:1px solid var(--line)}
  #staffDialog .st-tabs button{border:0;border-bottom:3px solid transparent;border-radius:0;padding:9px 12px;background:transparent;color:var(--muted)}
  #staffDialog .st-tabs button.on{border-color:var(--accent);color:var(--accent);font-weight:600}
  #staffDialog .st-bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0}
  #staffDialog .st-bar input,#staffDialog .st-bar select{width:auto;display:inline-block;margin:0;padding:7px 9px}
  #staffDialog .st-scroll{max-height:56vh;overflow:auto;border:1px solid var(--line);border-radius:8px}
  #staffDialog table{font-size:13px}#staffDialog td,#staffDialog th{padding:8px 10px}#staffDialog td:first-child{font-weight:600}
  #staffDialog .st-muted,.st-muted{color:var(--muted);font-size:12px}
  #staffDialog .st-error,.st-error{color:#b33333}
  #staffDialog.st-busy{cursor:progress}#staffDialog.st-busy button{pointer-events:none;opacity:.6}
  .st-lock{font-size:12px;font-weight:400;color:#8a5a00;margin-left:4px}
  #staffDialog .st-card,.st-card{border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:8px 0;background:#fbfcfe}
  #staffDialog .st-check input{width:18px;height:18px;margin:0}
  #staffDialog .st-progress{height:8px;background:#eef2f7;border-radius:6px;overflow:hidden;margin:6px 0 12px}
  #staffDialog .st-progress i{display:block;height:100%;background:#22a06b}
  #staffDialog .st-chip{border-radius:16px;padding:5px 11px;font-size:12px}#staffDialog .st-chip.on{background:var(--accent);color:white;border-color:var(--accent)}
  #staffDialog fieldset{border:1px solid var(--line);border-radius:9px;margin:10px 0;padding:10px 14px}
  #staffDialog fieldset label{display:inline-grid;gap:4px;margin:4px 12px 4px 0;font-size:12px;vertical-align:top}
  #staffDialog fieldset .ui-bar label{margin:0}#staffDialog fieldset label.st-show{display:flex;align-items:center;gap:6px;min-height:36px}#staffDialog .st-show input{width:18px;height:18px;margin:0}
  #staffDialog fieldset .ui-checks label{display:flex;align-items:center;gap:8px;margin:0;font-size:14px}
  #stXlsxOut .ui-checks{max-height:32vh;overflow:auto}
  #staffDialog fieldset label.wide{display:grid;width:100%}
  #staffDialog fieldset textarea{min-height:120px}
  #staffDialog .st-month{margin:14px 0 4px;font-weight:700;color:#21344d}
  #staffLoginDialog{width:min(460px,94vw)}#staffLoginDialog .st-pick{max-height:220px;overflow:auto;border:1px solid var(--line);border-radius:8px;margin-top:6px}
  #staffLoginDialog .st-pick button{display:block;width:100%;text-align:left;border:0;border-bottom:1px solid var(--line);border-radius:0;padding:9px 12px}
  #staffLoginDialog .st-pick button.on{background:#e8f0ff;font-weight:600}
  #rpStaff .st-card{margin:10px 0 0}
  #staffLoginDialog .sl-tray{margin-top:16px;border-top:1px solid var(--line);padding-top:12px}
  .ro-page{margin:14px 0;border:1px solid var(--line);border-radius:10px;padding:12px;background:white}
  .ro-title{font-weight:700;margin-bottom:8px}
  .ro-blocks{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:12px;align-items:start}
  .ro-date{white-space:pre;margin-bottom:8px}
  .ro-school{display:inline-block;max-width:100%;border:1px solid #555;padding:4px 10px;margin-bottom:8px;font-size:12px;line-height:1.5}
  .ro-top{width:260px;max-width:100%;margin:0 auto}
  .ro-link{width:0;height:5mm;margin:0 auto;border-left:1.5px solid #555}
  .ro-grid{position:relative;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:2mm;align-items:start;margin-top:3mm}
  .ro-grid.bus{margin-top:0;padding-top:4mm}
  .ro-grid.bus>.ro-bar{position:absolute;top:0;height:0;border-top:1.5px solid #555}
  .ro-grid.bus>div{position:relative}
  .ro-grid.bus>div::before{content:'';position:absolute;left:50%;top:-4mm;height:4mm;border-left:1.5px solid #555}
  @media(max-width:900px){.ro-page .ro-grid{grid-template-columns:repeat(auto-fill,minmax(150px,1fr))}.ro-page .ro-grid.bus>.ro-bar,.ro-page .ro-grid.bus>div::before{display:none}}
  #staffDialog .ro-t,.ro-t{width:100%;min-width:0;border-collapse:collapse;table-layout:fixed}
  #staffDialog .ro-t :is(th,td),.ro-t :is(th,td){border:1px solid #b7c3d0;padding:5px 4px;text-align:center;vertical-align:middle;font-weight:400;color:#111;overflow-wrap:anywhere;position:static;white-space:normal;min-width:0;max-width:none}
  #staffDialog .ro-t :is(thead th,.ro-group td),.ro-t :is(thead th,.ro-group td){background:#dce6f2;font-weight:700}
  #staffDialog .ro-t tbody tr:not(.ro-group) td:first-child,.ro-t tbody tr:not(.ro-group) td:first-child{padding-inline:1px}
  #staffDialog .ro-groups{display:grid;gap:8px}
  #staffDialog fieldset .ro-set textarea{min-height:88px;min-width:min(220px,100%)}
  #staffDialog .ro-pins{list-style:none;margin:4px 0;padding:0;max-width:420px}
  #staffDialog .ro-pins li{display:flex;gap:6px;align-items:center;padding:3px 0;border-bottom:1px solid var(--line)}
  #staffDialog .ro-pins li span{flex:1}
  body dialog#roPreview{width:min(1200px,96vw);max-width:none;max-height:94vh;padding:12px}
  #roPreview .ro-tools{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;margin:8px 0}
  #roPreview .ro-tools label{display:flex;gap:4px;align-items:center;margin:0;width:auto}
  #roPreview .ro-tools input[type=number]{width:72px;margin:0}
  #roPreview .ro-paper{margin:12px 0}
  #roPreview .ro-paper>label{display:flex;gap:6px;align-items:center;margin:0 0 4px}
  #roPreview .ro-paper input{width:auto;margin:0}
  #roPreview .ro-frame{overflow:hidden;border:1px solid #8a97a8;box-sizing:content-box}
  #roPreview .ro-paper.off .ro-frame{opacity:.3}
  .ro-measure{position:absolute;left:0;top:0;visibility:hidden;pointer-events:none}
  /* 인쇄 용지 한 장. 미리보기와 인쇄가 같은 요소·같은 규칙을 씁니다. */
  .ro-sheet{position:relative;width:296mm;height:209mm;overflow:hidden;background:white;color:#111;font:10pt/1.15 'Segoe UI','Malgun Gothic','Apple SD Gothic Neo',sans-serif;letter-spacing:0;text-align:left;transform-origin:0 0;-webkit-print-color-adjust:exact;print-color-adjust:exact}
  .ro-sheet .ro-body{position:absolute;width:275mm;transform-origin:0 0}
  .ro-sheet .ro-title{height:8mm;margin:0;font-size:13pt;line-height:8mm;white-space:nowrap;overflow:hidden}
  .ro-sheet .ro-sub{font-size:9pt;font-weight:400;color:#566}
  .ro-sheet .ro-blocks{grid-template-columns:1fr 1fr;gap:7mm}
  .ro-sheet .ro-t :is(th,td){height:6.3mm;padding:0 1mm;font-size:10pt;line-height:1.15}
  .ro-sheet .ro-c{max-height:6mm;overflow:hidden;white-space:nowrap}
  .ro-sheet td[rowspan] .ro-c{max-height:none;white-space:normal}
  .ro-sheet .ro-c.s{font-size:7pt}
  .ro-sheet .ro-c.xs{font-size:6pt;white-space:normal}
  .ro-sheet .ro-date{height:6mm;margin:0;line-height:6mm;font-size:11pt}
  .ro-sheet.tall{width:209mm;height:296mm}
  .ro-sheet.tall .ro-body{width:189mm}
  .ro-sheet .ro-school{margin:0 0 2mm;padding:1mm 3mm;max-width:110mm;font-size:9pt;line-height:4.4mm}
  .ro-sheet .ro-top{width:70mm}
  .ro-sheet.tall .ro-t :is(th,td){height:5mm;padding:0 .5mm;font-size:9pt}
  .ro-sheet.tall .ro-c{max-height:none}                    /* 긴 이름은 줄을 바꿔 다 보이게 (자르지 않음) */
  .ro-sheet.tall .ro-c.s{font-size:7pt}
  .ro-sheet.tall .ro-c.xs{font-size:7pt}
  #rosterPrint{display:none}
  @media print{
   html,body.ro-printing{margin:0!important;padding:0!important;min-height:0!important;height:auto!important;background:white!important}
   body.ro-printing>*:not(#rosterPrint){display:none!important}
   body.ro-printing>#rosterPrint{display:block}
   #rosterPrint .ro-sheet{break-inside:avoid}
   #rosterPrint .ro-sheet+.ro-sheet{break-before:page}
  }
  </style>`);

  const nav = document.createElement('button');
  nav.className = 'nav'; nav.id = 'staffNav'; nav.textContent = '학교 생활 안내';
  el('sceneNav').after(nav);
  const loginBtn = document.createElement('button');
  loginBtn.id = 'staffLoginButton'; loginBtn.textContent = '교직원 로그인';
  el('adminMenu').before(loginBtn);

  // 관리자로 로그인했고 교직원 로그인이 없으면 교직원 로그인 권유와 선생님 개인 기능을 보이지 않습니다.
  document.head.insertAdjacentHTML('beforeend', `<style>body.is-admin:not(.has-staff) :is(#staffLoginButton,[data-hm-login],[data-tt-login],#remindersNav,#hmDeadlines){display:none!important}</style>`);

  document.body.insertAdjacentHTML('beforeend', `
  <dialog id="staffDialog"><div class="modal-title"><h2>학교 생활 안내</h2><button class="close" aria-label="닫기">✕</button></div>
   <p class="st-muted" id="stWho"></p>
   <div class="st-tabs" role="tablist"></div>
   <p id="stStatus" role="status"></p>
   <div id="stBody"></div>
  </dialog>
  <dialog id="staffLoginDialog"><div class="modal-title"><h2 id="slTitle">교직원 로그인</h2><button class="close" aria-label="닫기">✕</button></div>
   <div id="slLogin">
    <p>이름을 검색해 고른 뒤 비밀번호를 입력하세요. 처음이면 학교에서 안내받은 <b>초기 비밀번호</b>를 넣고, 이어서 본인 비밀번호를 정합니다.</p>
    <label>이름 검색<input id="slSearch" maxlength="40" autocomplete="off" placeholder="예: 김민준"></label>
    <div class="st-pick" id="slPick"></div>
    <form id="slForm"><label>비밀번호<input id="slPassword" type="password" autocomplete="current-password" maxlength="128" required></label>
     <div id="slNew" hidden><p>처음 등록입니다. 앞으로 쓸 본인 비밀번호(8자 이상)를 정하세요. 등록이 끝나면 이 계정에서는 초기 비밀번호를 다시 쓸 수 없습니다.</p>
      <label>새 비밀번호<input id="slNew1" type="password" autocomplete="new-password" minlength="8" maxlength="128"></label>
      <label>새 비밀번호 확인<input id="slNew2" data-same="slNew1" type="password" autocomplete="new-password" minlength="8" maxlength="128"></label></div>
     <button class="primary" id="slSubmit" type="submit" style="margin-top:12px">로그인</button></form>
    <div class="sl-tray" id="slTray" data-feature="reminders" hidden><a class="ui-button" href="/CampusTray.exe" download>알림 프로그램(CampusTray.exe) 내려받기</a>
     <p class="st-muted">Windows PC용입니다. 로그인하면 프로그램에 붙여 넣을 연결 글자를 드립니다.</p>
     <details class="warn-guide"><summary>처음 열거나 내려받을 때 경고가 뜬다면</summary>
      <ul>
       <li><b>주소창 「주의 요함」·「안전하지 않음」</b>: 학교 안 서버가 http 주소라서 나오는 표시입니다.</li>
       <li><b>「이 사이트는 보안 연결을 지원하지 않습니다」 등</b>: <b>[사이트 계속 방문]</b> 같은 단추를 누르세요.</li>
       <li><b>Edge 내려받기 경고</b>: 경고 옆 <b>…</b> 메뉴에서 <b>[유지]</b>를 누르세요.</li>
       <li><b>「Windows의 PC 보호」</b>: <b>[추가 정보] › [실행]</b>을 누르세요(학교에서 만든 서명 없는 프로그램이라 나오는 안내입니다).</li>
      </ul>
      <p>브라우저 버전마다 문구가 다를 수 있습니다. 반드시 <b>학교에서 알려 준 주소일 때만</b> 진행하세요.</p>
     </details></div>
   </div>
   <div id="slAccount" hidden>
    <p id="slMe"></p>
    <button id="slLogout">로그아웃</button>
    <button id="slTrayOpen" type="button" data-feature="reminders" hidden>알림 프로그램 설치·연결</button>
    <details style="margin-top:12px"><summary>비밀번호 변경</summary><form id="slPwForm">
     <label>현재 비밀번호<input id="slCur" type="password" autocomplete="current-password" maxlength="128" required></label>
     <label>새 비밀번호(8자 이상)<input id="slNext" type="password" autocomplete="new-password" minlength="8" maxlength="128" required></label>
     <button type="submit">비밀번호 변경</button></form></details>
   </div>
   <p id="slError" class="st-error" role="alert"></p>
  </dialog>`);
  for (const d of [el('staffDialog'), el('staffLoginDialog')]) d.querySelector('.close').onclick = () => d.close();
  el('staffDialog').addEventListener('close', () => { priv = {}; });

  // ---------------------------------------------------------------- loading
  async function loadSession() {
    try { me = await api('/session'); } catch { me = { tier: 'public', staff: null, done: [] }; }
    me.done = me.done || [];
    document.body.classList.toggle('has-staff', !!me.staff);   // 관리자만 로그인한 화면에서 교직원 안내를 숨기는 기준
    loginBtn.textContent = me.staff ? `${me.staff.name} 선생님` : '교직원 로그인';
    window.dispatchEvent(new CustomEvent('campus-staff-session', { detail: { staff: me.staff ? { id: me.staff.id, name: me.staff.name } : null } }));
  }
  async function load() { data = await api('/data'); }
  async function loadPrivate(part) {
    if (priv[part] || !signedIn()) return priv[part];
    try { priv[part] = (await api('/private?part=' + part))[part]; } catch (e) { say(e.message, true); }
    return priv[part];
  }
  const staffById = id => data?.staff.find(s => s.id === id);
  const staffLabel = s => s ? `${s.name}${s.dept || s.subject ? `(${[s.subject, s.dept].filter(Boolean)[0]})` : ''}` : '';
  const dupNames = () => { const c = {}; for (const s of data.staff) c[s.name] = (c[s.name] || 0) + 1; return c; };
  const activeStaff = () => data.staff.filter(s => s.active !== false);

  // ---------------------------------------------------------------- tabs
  const TABS = [['onboarding', '첫 주 체크리스트'], ['courses', '올해 연수'], ['staff', '교직원'], ['roster', '명렬 출력'], ['duties', '업무분장'], ['guides', '업무 가이드'],
    ['accounts', '공용 계정'], ['school', '학교 정보·교실'], ['calendar', '학사일정'], ['admin', '관리']];
  function renderTabs() {
    el('staffDialog').querySelector('.st-tabs').innerHTML = TABS.filter(([k]) => k !== 'admin' || isAdmin()).map(([k, t]) =>
      `<button role="tab" data-tab="${k}" class="${k === tab ? 'on' : ''}">${t}${(k === 'accounts' || k === 'roster') && !signedIn() ? '<span class="st-lock">로그인 필요</span>' : ''}</button>`).join('');
    el('stWho').textContent = isAdmin() ? `관리자(${authState.username})로 보고 있습니다. 항목마다 [수정]으로 고칠 수 있습니다.`
      : me.staff ? `${me.staff.name} 선생님으로 로그인했습니다. 비상연락망·공용 계정까지 볼 수 있습니다.`
        : '로그인하지 않아도 학교 정보·업무분장·업무 가이드를 볼 수 있습니다. 비상연락망과 공용 계정은 교직원 로그인 후에 보입니다.';
  }
  el('staffDialog').querySelector('.st-tabs').onclick = e => { const b = e.target.closest('[data-tab]'); if (b) { tab = b.dataset.tab; editing = null; render(); } };
  async function open(target) {
    await Promise.all([loadSession(), load()]).catch(e => say(e.message, true));
    if (!el('staffDialog').open) el('staffDialog').showModal();
    if (target) return go(target);
    render();
  }
  nav.onclick = () => open();

  function render() {
    if (!data) return;
    if (tab === 'admin' && !isAdmin()) tab = 'onboarding';
    renderTabs(); say('');
    const body = { onboarding: renderOnboarding, courses: renderCourses, staff: renderStaff, roster: renderRoster, duties: renderDuties, guides: renderGuides, accounts: renderAccounts, school: renderSchool, calendar: renderCalendar, admin: renderAdmin }[tab];
    return body().catch(e => say(e.message, true));
  }
  const addBtn = (kind, text) => isAdmin() ? `<button data-new="${kind}">${text}</button>` : '';
  const editBtn = (kind, id) => isAdmin() ? `<button data-edit="${kind}" data-id="${h(id)}">수정</button>` : '';
  const delBtn = id => isAdmin() ? `<button class="ui-danger" data-del="${h(id)}">삭제</button>` : '';
  function removeStaff(id) {
    const s = staffById(id);
    if (!s || !confirm(`「${s.name}」${s.dept ? `(${s.dept})` : ''} 선생님을 삭제할까요?\n\n쉬거나 떠난 분은 삭제하지 말고 [수정]의 「재직 상태」에서 바꾸는 것이 낫습니다.\n삭제하면 로그인, 연결한 알림 프로그램, 연락처 등 개인정보가 없어지며 되돌릴 수 없습니다. 시간표 담당·알림 받기 지정이 풀리고, 업무분장·담당 교실의 담당자는 비며, 진행 중인 교체 요청은 취소됩니다.`)) return;
    return act(async () => afterSave(await adminApi('/delete', { kind: 'staff', id }), `${s.name} 선생님을 삭제했습니다.`));
  }

  // ---------------------------------------------------------------- onboarding checklist
  function go(target) {
    const [t, sub] = String(target || '').split(':');
    if (t === 'seat') {
      el('staffDialog').close();
      if (me.staff && window.CampusDeviceMap?.findStaffSeat) return window.CampusDeviceMap.findStaffSeat(me.staff.id, me.staff.name);
      window.CampusHome?.seatFind(); return typeof toast === 'function' && toast('지도 위 「자리 찾기」에 이름을 넣고 Enter를 누르세요.');
    }
    if (t === 'printer') { el('staffDialog').close(); return el('printerNav')?.click(); }
    if (t === 'staff') { tab = 'staff'; view = sub || 'list'; }
    else if (t === 'guides') { tab = 'guides'; guideCat = sub || ''; }
    else if (t === 'rooms') { tab = 'school'; }
    else if (TABS.some(([k]) => k === t)) tab = t;
    editing = null; render();
  }
  // 안쪽은 newyear.js가 그립니다.
  const nyCtx = () => ({ data, me, admin: isAdmin(), person: me.staff && staffById(me.staff.id), addBtn, editBtn, adminApi, act, afterSave, openForm, render, say, mark });
  const mark = (itemId, done) => act(async () => { Object.assign(me, await staffApi('/progress', { itemId, done })); await render(); window.dispatchEvent(new Event('campus-staff-marked')); });
  async function renderOnboarding() { el('stBody').innerHTML = window.CampusNewyear.checklist(nyCtx()); }
  async function renderCourses() {
    const c = nyCtx();
    await window.CampusNewyear.loadBoard(c);
    if (tab === 'courses') el('stBody').innerHTML = window.CampusNewyear.courses(c);
  }

  // ---------------------------------------------------------------- staff master views
  const VIEWS = [['list', '명렬'], ['extension', '내선번호'], ['shoe', '신발장 배부'], ['contacts', '비상연락망', true], ['training', '연수등록부', true]];
  async function renderStaff() {
    const lockedView = VIEWS.find(v => v[0] === view)?.[2];
    if ((lockedView || sort === 'age') && !signedIn()) { if (lockedView) view = 'list'; sort = 'name'; say('비상연락망·연령순·연수등록부는 교직원 로그인 후 볼 수 있습니다.', true); }
    const contacts = signedIn() && (lockedView || sort === 'age') ? await loadPrivate('contacts') || {} : {};
    const q = (el('stSearch')?.value || '').trim().toLowerCase();
    const dup = dupNames();
    let list = (isAdmin() ? data.staff : activeStaff()).filter(s => !q || [s.name, s.dept, s.subject, s.position, s.homeroom, s.extension, s.workplace].join(' ').toLowerCase().includes(q));
    const age = s => contacts[s.id]?.birthDate || '9999';
    list.sort(sort === 'dept' ? (a, b) => ko(a.dept, b.dept) || ko(a.name, b.name) : sort === 'age' ? (a, b) => ko(age(a), age(b)) || ko(a.name, b.name) : (a, b) => ko(a.name, b.name));
    const nameCell = s => `${h(s.name)}${dup[s.name] > 1 ? ` <span class="st-muted">(${h(s.subject || s.dept)})</span>` : ''}${leftTag(s)}`;
    const cols = {
      list: [['이름', nameCell], ['부서', s => h(s.dept)], ['직위', s => h(s.position)], ['담당 과목', s => h(s.subject)], ['담임', s => h(s.homeroom)], ['내선', s => h(s.extension)], ['근무 장소', s => h(s.workplace)]],
      extension: [['이름', nameCell], ['내선번호', s => `<b>${h(s.extension)}</b>`], ['부서', s => h(s.dept)], ['근무 장소', s => h(s.workplace)]],
      shoe: [['신발장', s => h(s.shoe)], ['이름', nameCell], ['부서', s => h(s.dept)]],
      contacts: [['이름', nameCell], ['부서', s => h(s.dept)], ['휴대전화', s => h(contacts[s.id]?.mobile)], ['비상 연락 메모', s => h(contacts[s.id]?.emergency)], ['생년월일', s => h(contacts[s.id]?.birthDate)]],
      training: null
    };
    if (view === 'shoe') list.sort((a, b) => ko(a.shoe || '~', b.shoe || '~') || ko(a.name, b.name));
    let table;
    if (view === 'training') {
      const rows = list.flatMap(s => (contacts[s.id]?.training || []).map(t => ({ s, t })));
      table = `<table><thead><tr><th>이름</th><th>부서</th><th>연도</th><th>연수명</th><th>시간</th><th>비고</th></tr></thead><tbody>${rows.map(({ s, t }) => `<tr><td>${nameCell(s)}</td><td>${h(s.dept)}</td><td>${h(t.year)}</td><td>${h(t.title)}</td><td>${h(t.hours)}</td><td>${h(t.note)}</td></tr>`).join('') || '<tr><td colspan="6" class="st-muted">등록된 연수 기록이 없습니다.</td></tr>'}</tbody></table>`;
    } else {
      const c = cols[view];
      table = `<table><thead><tr>${c.map(x => `<th>${x[0]}</th>`).join('')}<th></th></tr></thead><tbody>${list.map(s => `<tr data-card="${h(s.id)}" style="cursor:pointer">${c.map(x => `<td>${x[1](s)}</td>`).join('')}<td style="white-space:nowrap">${editBtn('staff', s.id)} ${delBtn(s.id)}</td></tr>`).join('') || `<tr><td colspan="${c.length + 1}" class="st-muted">조건에 맞는 교직원이 없습니다.</td></tr>`}</tbody></table>`;
    }
    const focus = document.activeElement?.id === 'stSearch';
    el('stBody').innerHTML = `<div class="st-bar">
       ${VIEWS.map(([k, t, lock]) => `<button class="st-chip ${k === view ? 'on' : ''}" data-view="${k}">${t}${lock && !signedIn() ? '<span class="st-lock">로그인 필요</span>' : ''}</button>`).join('')}</div>
      <div class="st-bar"><input id="stSearch" type="search" placeholder="이름·부서·과목·내선 검색" value="${h(q)}">
       <label class="st-muted">정렬 <select id="stSort"><option value="name">가나다순</option><option value="dept">부서순</option><option value="age">연령순${isAdmin() ? '' : '(로그인)'}</option></select></label>
       <span class="st-muted">${list.length}명 · 줄을 누르면 업무분장·담당 교실이 함께 보입니다.</span><span style="flex:1"></span>${addBtn('staff', '교직원 추가')}</div>
      <div id="stCardBox"></div><div class="st-scroll">${table}</div>`;
    el('stSort').value = sort;
    if (focus) { const i = el('stSearch'); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }
  }
  function staffCard(s, contacts) {
    if (!s) return '';
    const duties = data.duties.filter(d => d.staffId === s.id), rooms = data.rooms.filter(r => r.managerId === s.id), c = contacts?.[s.id];
    const fields = [['부서', s.dept], ['직위', s.position], ['담당 과목', s.subject], ['담임', s.homeroom], ['내선', s.extension], ['근무 장소', s.workplace], ['신발장', s.shoe]].filter(x => x[1]);
    return `<div class="st-card"><b style="font-size:15px">${h(s.name)}</b> ${leftTag(s)}
      <div class="st-muted">${fields.map(([k, v]) => `${k} <b>${h(v)}</b>`).join(' · ')}</div>
      ${c && !c.unavailable && c.mobile ? `<div class="st-muted">휴대전화 <b>${h(c.mobile)}</b>${c.emergency ? ` · ${h(c.emergency)}` : ''}</div>` : ''}
      <div style="margin-top:6px;font-size:13px"><b>업무분장</b> ${duties.map(d => h(d.title) + (d.team ? `<span class="st-muted">(${h(d.team)})</span>` : '')).join(', ') || '<span class="st-muted">등록된 업무가 없습니다.</span>'}</div>
      ${rooms.length ? `<div style="font-size:13px"><b>담당 교실</b> ${rooms.map(r => h(r.name)).join(', ')}</div>` : ''}
      <div class="tt-mini" data-tt="teacher:${h(s.id)}" data-tt-name="${h(s.name)}"></div></div>`;
  }

  // ---------------------------------------------------------------- 명렬 출력 (부서별 · 이름순 · 연령순)
  // 순서와 쪽 나눔은 서버(roster.py)가 정합니다. 화면·인쇄·엑셀이 같은 배치를 씁니다. 생년월일은 받지 않고, 휴대전화는 비상연락망만 받습니다.
  const ROSTERS = [['dept', '부서별'], ['name', '이름순'], ['age', '연령순'], ['train', '연수용'], ['contacts', '비상연락망']];
  let meeting = { name: '', date: '' };           // 연수용 제목. 저장하지 않습니다.
  let rosterKind = 'dept', rosterSeq = 0, rosterData = null, rosterForm = null, rosterNames = { departments: [], positions: [] };
  async function rosterApi(path, body) {
    const res = await fetch('/api/roster' + path, {
      method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: body === undefined ? {} : { 'Content-Type': 'application/json', 'X-CSRF-Token': authState.csrfToken || '' },
      body: body === undefined ? undefined : JSON.stringify(body)
    });
    if (!res.ok) throw Error((await res.json().catch(() => ({}))).error || '서버 요청에 실패했습니다.');
    return path.startsWith('/export') ? res.blob() : res.json();
  }
  // 인쇄할 때 긴 글자는 작게 해 한 줄 높이를 지킵니다(쪽 나눔이 흔들리지 않게). room = 10pt로 한 줄에 들어가는 한글 수.
  function cell(text, room, attrs = '') {
    const units = [...String(text)].reduce((a, c) => a + (c.charCodeAt(0) > 0x2e80 ? 1 : .6), 0);
    return `<td${attrs}><div class="ro-c ${units <= room ? '' : units <= room * 1.4 ? 's' : 'xs'}">${h(text)}</div></td>`;
  }
  function rosterBlock(items, kind) {
    if (!items.length) return '<div></div>';
    const cols = kind === 'dept' || kind === 'train' ? [['부서', 30], ['성명', 40], [kind === 'train' ? '서명' : '확인', 30]] : [['연번', 16], ['성명', 27], ['과목/직책', 35], ['비고', 22]];
    const rows = items.map(i => {
      if (i.type === 'dept') return i.rows.map((p, n) => `<tr>${n ? '' : cell(i.count === null ? i.label : `${i.label}(${i.count}명)`, 10, ` rowspan="${i.rows.length}"`)}${cell(p.name, 14)}<td></td></tr>`).join('');
      if (i.type === 'group') return `<tr class="ro-group">${cell(`${i.label} (${i.count}명)${i.cont ? ' 계속' : ''}`, 36, ' colspan="4"')}</tr>`;
      return `<tr>${cell(i.no, 5)}${cell(i.name, 9)}${cell(i.subject, 12)}<td></td></tr>`;
    }).join('');
    return `<div><table class="ro-t"><colgroup>${cols.map(c => `<col style="width:${c[1]}%">`).join('')}</colgroup><thead><tr>${cols.map(c => `<th>${c[0]}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  // 연수용 제목: 이름 끝이 「연수」가 아니면 붙입니다. 날짜가 없으면 손으로 적을 빈칸. (엑셀은 서버가 같은 규칙으로 만듭니다)
  function trainHeading(year) {
    const name = meeting.name.trim(), [y, m, d] = meeting.date.split('-').map(Number);
    return [name.endsWith('연수') ? name : `${name} 연수`.trim(),
      meeting.date ? `${y}. ${String(m).padStart(2, '0')}. ${String(d).padStart(2, '0')}.(${'일월화수목금토'[new Date(y, m - 1, d).getDay()]})` : `${year}.    .    .(   )`];
  }
  const pageOf = (r, n) => r.pages.length > 1 ? ` · ${n + 1}/${r.pages.length}쪽` : '';
  function rosterTitle(r, n) {
    if (r.kind === 'train') { const [name, date] = trainHeading(r.date.slice(0, 4)); return `<div class="ro-title">${h(name)}</div><div class="ro-date">${h(date)}</div>`; }
    return `<div class="ro-title">${h([r.school, r.title].filter(Boolean).join(' '))} <span class="ro-sub">${h(r.date)} 기준${r.kind === 'contacts' ? '' : ` · 총 ${r.total}명`}${pageOf(r, n)}</span></div>`;
  }
  function contactBox(box) {
    return `<div><table class="ro-t"><colgroup><col style="width:44%"><col style="width:56%"></colgroup><thead><tr><th colspan="2">${h(box.label)}${box.cont ? ' 계속' : ''}</th></tr></thead>
      <tbody>${box.rows.map(p => `<tr>${cell(p.name, 6)}${cell(p.mobile, 8)}</tr>`).join('')}</tbody></table></div>`;
  }
  // 조직도. 선은 교장 → 교감 → 부서만 잇습니다.
  function contactsBody(r, n) {
    const rows = r.pages[n].rows;
    let out = rosterTitle(r, n);
    if (!n) {
      if (r.contact.length) out += `<div class="ro-school">${r.contact.map(([k, v]) => `<div>${h(k)} ${h(v)}</div>`).join('')}</div>`;
      out += r.top.map((box, i) => `${i ? '<div class="ro-link"></div>' : ''}<div class="ro-top">${contactBox(box)}</div>`).join('');
      if (r.top.length && rows.length) out += '<div class="ro-link"></div>';
    }
    return out + rows.map((row, i) => {
      const bus = !n && !i && r.top.length, k = row.length;
      // 첫 줄 위 가로선: 첫 칸 가운데부터 마지막 칸(또는 가운데 줄기)까지
      const end = k >= 3 ? `(100% - 6mm) / 4 * ${k - .5} + ${(k - 1) * 2}mm` : '50%';
      return `<div class="ro-grid ${bus ? 'bus' : ''}">${bus ? `<i class="ro-bar" style="left:calc((100% - 6mm) / 8);width:calc(${end} - (100% - 6mm) / 8)"></i>` : ''}${row.map(contactBox).join('')}</div>`;
    }).join('');
  }
  const rosterBody = (r, n) => r.kind === 'contacts' ? contactsBody(r, n) : `${rosterTitle(r, n)}<div class="ro-blocks">${r.pages[n].blocks.map(b => rosterBlock(b, r.kind)).join('')}</div>`;
  function rosterPages(r) {
    return `<div class="ro-pages">${r.pages.map((p, n) => `<section class="ro-page">${rosterBody(r, n)}</section>`).join('') || '<p class="st-muted">재직 중인 교직원이 없습니다.</p>'}</div>`;
  }
  async function renderRoster() {
    const seq = ++rosterSeq;
    rosterData = null;
    if (!signedIn()) {
      el('stBody').innerHTML = '<div class="st-card"><b>교직원 로그인 후 볼 수 있습니다.</b><p>명렬은 연령순 배열이 있어 로그인한 교직원과 관리자만 보고 내려받습니다.</p><button class="primary" id="stLoginHere">교직원 로그인</button></div>';
      return;
    }
    el('stBody').innerHTML = `<div class="st-bar">${ROSTERS.map(([k, t]) => `<button class="st-chip ${k === rosterKind ? 'on' : ''}" data-ro-kind="${k}">${t}</button>`).join('')}</div>
      <div id="roSettings"></div>${rosterKind === 'train' ? `<div class="st-bar"><label>연수·회의 이름 <input id="roName" maxlength="60" value="${h(meeting.name)}" autocomplete="off"></label><label>날짜(선택) <input id="roDate" type="date" min="2000-01-01" max="2099-12-31" value="${h(meeting.date)}"></label><span class="st-muted">제목은 저장하지 않습니다.</span></div>` : ''}<div id="roOut"><p class="st-muted">불러오는 중입니다.</p></div>`;
    const kind = rosterKind;
    const [r, view] = await Promise.all([rosterApi('/view?kind=' + kind).catch(e => e), isAdmin() ? rosterApi('/settings').catch(() => null) : null]);
    if (seq !== rosterSeq || tab !== 'roster') return;
    if (view) drawRosterSettings(view);
    if (r instanceof Error) { el('roOut').innerHTML = `<div class="st-card st-error">${h(r.message)}</div>`; return; }
    rosterData = r;
    el('roOut').innerHTML = `<div class="st-bar"><button class="primary" data-ro-print ${r.pages.length ? '' : 'disabled'}>인쇄 미리보기 (A4 ${paper(r).name})</button><button data-ro-xlsx>엑셀 내려받기</button>
      <span class="st-muted">${ROSTERS.find(x => x[0] === kind)[1]} · ${r.total}명 · ${r.pages.length}쪽</span></div>
      ${r.noBirthDate ? `<div class="st-card">생년월일이 없는 교직원 <b>${r.noBirthDate}명</b>은 각 구분의 맨 아래에 놓았습니다. 이 안내는 관리자에게만 보입니다.</div>` : ''}
      ${rosterPages(r)}`;
  }
  function drawRosterSettings(view, open = !!el('roSettings')?.querySelector('details[open]')) {
    rosterForm = view.settings; rosterNames = view;
    const lines = a => h(a.join('\n'));
    el('roSettings').innerHTML = `<details class="st-card" ${open ? 'open' : ''}><summary><b>명렬 설정</b> <span class="st-muted">관리자 · 부서 순서, 맨 위 직위, 직군</span></summary>
      <p class="st-muted">한 줄에 하나씩 적습니다. 사용 중인 부서: ${h(view.departments.join(', ')) || '없음'} / 직위: ${h(view.positions.join(', ')) || '없음'}</p>
      <fieldset><legend>순서</legend><div class="ro-set">
       <label>부서 순서 (부서별)<textarea id="roDept" rows="6">${lines(rosterForm.deptOrder)}</textarea></label>
      </div>
       <div><b>맨 위에 둘 직위 (이름순·연령순)</b>
        <ol class="ro-pins">${rosterForm.pinned.map((p, i) => `<li data-ro-pin="${h(p)}"><span>${i + 1}. ${h(p)}</span>
          <button type="button" data-ro-up="${i}" aria-label="${h(p)} 위로" ${i ? '' : 'disabled'}>▲</button>
          <button type="button" data-ro-down="${i}" aria-label="${h(p)} 아래로" ${i < rosterForm.pinned.length - 1 ? '' : 'disabled'}>▼</button>
          <button type="button" data-ro-pdel="${i}" aria-label="${h(p)} 빼기">빼기</button></li>`).join('') || '<li class="st-muted">맨 위에 두는 직위가 없습니다.</li>'}</ol>
        <div class="st-bar"><input id="roPinNew" list="roPositions" maxlength="40" placeholder="직위를 고르거나 적기" autocomplete="off"><button type="button" data-ro-padd>직위 넣기</button></div>
        <datalist id="roPositions">${view.positions.filter(p => !rosterForm.pinned.includes(p)).map(p => `<option value="${h(p)}">`).join('')}</datalist></div>
       <p class="st-muted">목록에 없는 부서는 뒤에 가나다순으로 놓습니다. 직위는 교직원 정보의 「직위」와 글자가 똑같아야 합니다. 부서별 명렬은 이 목록과 관계없이 교장, 교감이 항상 맨 위입니다. 부서 안에서는 교직원의 「명렬순서」 번호, 「부장」, 가나다순입니다.</p></fieldset>
      <fieldset><legend>직군 (이름순·연령순)</legend><div class="ro-groups">${rosterForm.groups.map((g, i) => `<div class="st-card ro-set" data-ro-group="${i}">
        <label>직군 이름<input data-g="name" maxlength="20" value="${h(g.name)}"></label><label>속하는 부서<textarea data-g="depts" rows="3">${lines(g.depts)}</textarea></label><label>속하는 직위<textarea data-g="positions" rows="3">${lines(g.positions)}</textarea></label>
        <label><span>나머지 모두</span><input type="radio" name="roFallback" ${g.name === rosterForm.fallback ? 'checked' : ''} style="width:auto"></label>
        <button type="button" data-ro-gdel="${i}">직군 삭제</button></div>`).join('')}</div>
       <p class="st-muted">직위 지정이 부서 지정보다 먼저입니다. 어디에도 해당하지 않으면 「나머지 모두」로 고른 직군에 들어갑니다.</p>
       <div class="st-bar"><button type="button" data-ro-gadd>직군 추가</button><span style="flex:1"></span><button type="button" class="primary" data-ro-save>설정 저장</button></div></fieldset></details>`;
  }
  function readRosterForm() {
    const split = v => v.split('\n').map(x => x.trim()).filter(Boolean);
    const rows = [...el('roSettings').querySelectorAll('[data-ro-group]')];
    const groups = rows.map(row => ({ name: row.querySelector('[data-g=name]').value.trim(), depts: split(row.querySelector('[data-g=depts]').value), positions: split(row.querySelector('[data-g=positions]').value) }));
    const at = rows.findIndex(row => row.querySelector('[name=roFallback]').checked);
    return { deptOrder: split(el('roDept').value), pinned: [...el('roSettings').querySelectorAll('[data-ro-pin]')].map(li => li.dataset.roPin), groups, fallback: groups[at]?.name || '' };
  }
  function rosterClick(t) {
    if (t.dataset.roKind) { rosterKind = t.dataset.roKind; return render(); }
    if (t.dataset.roPrint !== undefined) return openPreview();
    if (t.dataset.roXlsx !== undefined) return act(async () => {
      const extra = rosterKind === 'train' ? '&' + new URLSearchParams(meeting) : '';
      const url = URL.createObjectURL(await rosterApi('/export.xlsx?kind=' + rosterKind + extra));
      const a = document.createElement('a'); a.href = url; a.download = `교직원명렬_${ROSTERS.find(x => x[0] === rosterKind)[1]}.xlsx`;
      document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    if (t.dataset.roSave !== undefined) {
      if (el('roPinNew').value.trim()) return say('적어 둔 직위를 「직위 넣기」로 목록에 넣거나 칸을 비운 뒤 저장하세요.', true);
      return act(async () => { await rosterApi('/settings', { settings: readRosterForm() }); await renderRoster(); say('명렬 설정을 저장했습니다.'); });
    }
    const form = readRosterForm(), d = t.dataset, pins = form.pinned;
    let typed = el('roPinNew').value.trim();
    const swap = (i, j) => { [pins[i], pins[j]] = [pins[j], pins[i]]; };
    if (d.roPadd !== undefined) {
      if (!typed) return say('넣을 직위를 고르거나 적어 주세요.', true);
      if (pins.includes(typed)) return say(`「${typed}」은(는) 이미 목록에 있습니다.`, true);
      if (pins.length >= 20) return say('맨 위 직위는 20개까지 둘 수 있습니다.', true);
      pins.push(typed); typed = '';
    } else if (d.roUp !== undefined) swap(+d.roUp, +d.roUp - 1);
    else if (d.roDown !== undefined) swap(+d.roDown, +d.roDown + 1);
    else if (d.roPdel !== undefined) pins.splice(+d.roPdel, 1);
    else if (d.roGadd !== undefined) form.groups.push({ name: '', depts: [], positions: [] });
    else if (d.roGdel !== undefined) form.groups.splice(+d.roGdel, 1);
    say('');
    drawRosterSettings({ ...rosterNames, settings: form }, true);
    el('roPinNew').value = typed;
  }
  // ---- 인쇄 미리보기. 미리보기와 인쇄는 같은 용지 요소(.ro-sheet)를 만들어 쓰므로 모양이 같습니다.
  // 여백·배율은 이 브라우저에만 기억합니다. 엑셀 내려받기에는 적용되지 않습니다.
  const PRINT_KEY = 'campusview.rosterPrint', PRINT_DEFAULT = { top: 10, bottom: 10, left: 10, right: 10, scale: 100 };
  const PRINT_RANGE = { top: [5, 40], bottom: [5, 40], left: [5, 40], right: [5, 40], scale: [50, 130] };
  let skipped = new Set(), printMemory = null;  // 인쇄에서 뺀 쪽, 저장소가 막혀도 이 세션 동안 쓸 여백·배율
  function printValue(k, v) {
    const n = Math.round(Number(v)), [lo, hi] = PRINT_RANGE[k];
    return String(v ?? '').trim() === '' || !Number.isFinite(n) ? PRINT_DEFAULT[k] : Math.max(lo, Math.min(hi, n));
  }
  function printSettings(saved) {
    if (!saved) {
      saved = printMemory;
      if (!saved) { try { saved = JSON.parse(localStorage.getItem(PRINT_KEY)); } catch { } }
    }
    return Object.fromEntries(Object.keys(PRINT_DEFAULT).map(k => [k, printValue(k, saved?.[k])]));
  }
  function savePrintSettings(cfg) {
    printMemory = printSettings(cfg);
    try { localStorage.setItem(PRINT_KEY, JSON.stringify(printMemory)); } catch { }
    return printMemory;
  }
  function readPreviewSettings() {
    const raw = {};
    for (const i of preview.querySelectorAll('[data-pv]')) raw[i.dataset.pv] = i.value;
    return printSettings(raw);
  }
  // 용지: 비상연락망은 A4 세로, 나머지는 A4 가로. body = 100%일 때 내용 너비(mm).
  const paper = r => r.kind === 'contacts' ? { w: 210, h: 297, body: 189, name: '세로', css: 'portrait', cls: 'tall' } : { w: 297, h: 210, body: 275, name: '가로', css: 'landscape', cls: '' };
  // 넣을 수 있는 가장 큰 배율을 재어, 고른 배율이 용지를 넘으면 줄입니다(두 번째 용지로 넘어가지 않게).
  function printPlan(r, cfg) {
    document.body.insertAdjacentHTML('beforeend', `<div class="ro-measure">${r.pages.map((p, n) => `<div class="ro-sheet ${paper(r).cls}"><div class="ro-body">${rosterBody(r, n)}</div></div>`).join('')}</div>`);
    const size = paper(r);
    const host = document.body.lastElementChild, mm = 25.4 / 96;
    const tall = Math.max(1, ...[...host.querySelectorAll('.ro-body')].map(x => x.offsetHeight * mm));
    host.remove();
    const width = size.w - cfg.left - cfg.right, fit = Math.floor(Math.min(width / size.body, (size.h - cfg.top - cfg.bottom) / tall) * 100);
    const scale = Math.min(cfg.scale, fit);
    return { scale, fit, left: cfg.left + (width - size.body * scale / 100) / 2, top: cfg.top };
  }
  const sheetHtml = (r, n, plan) => `<div class="ro-sheet ${paper(r).cls}"><div class="ro-body" style="left:${plan.left.toFixed(2)}mm;top:${plan.top}mm;transform:scale(${plan.scale / 100})">${rosterBody(r, n)}</div></div>`;
  const pickedPages = r => r.pages.map((p, n) => n).filter(n => !skipped.has(n));

  document.body.insertAdjacentHTML('beforeend', `<dialog id="roPreview" aria-label="인쇄 미리보기">
    <div class="modal-title"><h2 id="roPreviewTitle">인쇄 미리보기</h2><button type="button" class="close" aria-label="닫기">✕</button></div>
    <div class="ro-tools">${[['top', '위'], ['bottom', '아래'], ['left', '왼쪽'], ['right', '오른쪽']].map(([k, t]) => `<label>${t} 여백<input type="number" inputmode="numeric" data-pv="${k}" min="5" max="40" step="1">mm</label>`).join('')}
      <label>배율<input type="number" inputmode="numeric" data-pv="scale" min="50" max="130" step="1">%</label>
      <button type="button" id="roDefaults">기본값으로</button><button type="button" class="primary" id="roPrintGo">인쇄</button></div>
    <p class="st-muted" id="roPrintInfo" role="status"></p>
    <p class="st-muted">브라우저 인쇄 창에서는 용지 A4, 여백 「기본」, 배율 100%를 그대로 두어야 아래 모양대로 나옵니다. 프린터에 따라 가장자리 몇 mm는 찍히지 않을 수 있습니다. 여기서 정한 쪽·여백·배율은 엑셀 내려받기에는 적용되지 않습니다.</p>
    <div id="roSheets"></div></dialog>`);
  const preview = el('roPreview');
  function zoomSheets() {
    const size = paper(rosterData), wide = el('roSheets').clientWidth - 2, k = Math.min(1, wide / (size.w * 96 / 25.4), size.w < size.h ? .8 : 1);
    for (const f of preview.querySelectorAll('.ro-frame')) {
      f.style.width = `${size.w * k}mm`; f.style.height = `${size.h * k}mm`;
      f.firstElementChild.style.transform = `scale(${k})`;
    }
  }
  function drawPreview() {
    const r = rosterData;
    if (!r) return;
    const cfg = printSettings(), plan = printPlan(r, cfg), count = pickedPages(r).length;
    el('roPreviewTitle').textContent = `인쇄 미리보기 (A4 ${paper(r).name})`;
    for (const i of preview.querySelectorAll('[data-pv]')) i.value = cfg[i.dataset.pv];
    el('roPrintInfo').innerHTML = `${r.pages.length}쪽 가운데 <b>${count}쪽</b> 인쇄 · 실제 배율 <b>${plan.scale}%</b>${plan.scale < cfg.scale ? ` <span class="st-error">${cfg.scale}%는 여백 안에 들어가지 않아 ${plan.scale}%로 줄였습니다.</span>` : ''}${count ? '' : ' <span class="st-error">인쇄할 쪽을 고르세요.</span>'}`;
    el('roPrintGo').disabled = !count;
    el('roSheets').innerHTML = r.pages.map((p, n) => `<div class="ro-paper ${skipped.has(n) ? 'off' : ''}"><label><input type="checkbox" data-page="${n}" ${skipped.has(n) ? '' : 'checked'}>${n + 1}쪽 인쇄</label><div class="ro-frame">${sheetHtml(r, n, plan)}</div></div>`).join('');
    zoomSheets();
  }
  function openPreview() {
    if (!rosterData?.pages.length) return;
    skipped = new Set();
    preview.showModal();
    drawPreview();
  }
  preview.querySelector('.close').onclick = () => preview.close();
  preview.addEventListener('close', () => { el('roSheets').innerHTML = ''; });
  preview.addEventListener('change', e => {
    const t = e.target;
    if (t.dataset.pv) savePrintSettings(readPreviewSettings());
    else if (t.dataset.page !== undefined) skipped[t.checked ? 'delete' : 'add'](+t.dataset.page);
    drawPreview();
  });
  el('roDefaults').onclick = () => {
    printMemory = { ...PRINT_DEFAULT };
    try { localStorage.removeItem(PRINT_KEY); } catch { }
    skipped = new Set();
    drawPreview();
  };
  el('roPrintGo').onclick = () => window.print();
  window.addEventListener('resize', () => { if (preview.open) zoomSheets(); });
  el('staffDialog').addEventListener('close', () => {
    preview.close();
    rosterData = null;                                        // 휴대전화가 든 화면을 남겨 두지 않습니다
    el('roOut')?.replaceChildren();
  });

  // 브라우저 메뉴의 인쇄(Ctrl+P)도 저장한 여백·배율을 씁니다. 미리보기를 닫은 상태면 모든 쪽입니다.
  function endPrint() { el('rosterPrint')?.remove(); el('roPageSize')?.remove(); document.body.classList.remove('ro-printing'); }
  window.addEventListener('beforeprint', () => {
    endPrint();
    const r = rosterData;
    if (!r?.pages.length || !el('staffDialog').open || tab !== 'roster') return;
    const cfg = preview.open ? savePrintSettings(readPreviewSettings()) : printSettings();
    const plan = printPlan(r, cfg), pages = preview.open ? pickedPages(r) : r.pages.map((p, n) => n);
    document.head.insertAdjacentHTML('beforeend', `<style id="roPageSize">@page{size:A4 ${paper(r).css};margin:0}</style>`);
    document.body.insertAdjacentHTML('beforeend', `<div id="rosterPrint">${pages.map(n => sheetHtml(r, n, plan)).join('') || '<p>인쇄할 쪽을 고르지 않았습니다.</p>'}</div>`);
    document.body.classList.add('ro-printing');
  });
  window.addEventListener('afterprint', endPrint);

  // ---------------------------------------------------------------- duties
  // 떠날 날을 적어 둔 분. 관리자에게만 옵니다.
  const leavesOn = s => (isAdmin() && s?.active !== false && me?.leaving?.[s?.id]) || '', dayText = d => `${+d.slice(5, 7)}월 ${+d.slice(8)}일`;
  const left = s => s?.active === false || !!leavesOn(s), awayWord = s => isAdmin() ? (me?.onLeave?.includes(s?.id) ? '휴직' : '퇴직·전출') : '재직 중 아님';
  const leftTag = s => left(s) ? ` <span class="st-lock">${leavesOn(s) ? `${dayText(leavesOn(s))} ${awayWord(s)} 예정` : awayWord(s)}</span>` : '';
  async function renderDuties() {
    const q = (el('stSearch')?.value || '').trim().toLowerCase(), focus = document.activeElement?.id === 'stSearch';
    const rows = data.duties.filter(d => !q || [d.title, d.team, staffById(d.staffId)?.name, d.note, left(staffById(d.staffId)) ? '퇴직·전출 휴직' : ''].join(' ').toLowerCase().includes(q));
    const teams = [...new Set(rows.map(d => d.team || '기타'))].sort(ko), open = isAdmin() ? data.duties.filter(d => left(staffById(d.staffId))).length : 0;
    el('stBody').innerHTML = `<div id="hoTop"></div><div class="st-bar"><input id="stSearch" type="search" placeholder="업무·부서·담당자 검색" value="${h(q)}"><span style="flex:1"></span>${addBtn('duty', '업무 추가')}</div>
     <p class="st-muted">담당자가 정해지지 않은 업무는 「미정」으로 표시됩니다. 담당자 이름을 누르면 그 선생님의 카드가 보입니다.</p>${open ? `<div class="ui-bar"><span><b>쉬거나 떠난 분, 곧 그럴 분이 맡고 있는 업무가 ${open}개 있습니다.</b> 새 담당자로 바꿔 주세요.</span><button type="button" id="stLeftDuty">${q === '퇴직·전출' ? '전체 보기' : '그 업무만 보기'}</button></div>` : ''}<div id="stCardBox"></div>
     <div class="st-scroll"><table><thead><tr><th>업무</th><th>담당자</th><th>내선</th><th>학년도</th><th>메모</th><th></th></tr></thead><tbody>
     ${teams.map(t => `<tr><td colspan="6" style="background:#f5f7fb">${h(t)}</td></tr>` + rows.filter(d => (d.team || '기타') === t).map(d => { const s = staffById(d.staffId); return `<tr><td>${h(d.title)}<span data-ho-duty="${h(d.id)}"></span></td><td>${s ? `<a href="#" data-card="${h(s.id)}">${h(staffLabel(s))}</a>${leftTag(s)}` : '<span class="st-muted">미정</span>'}</td><td>${h(s?.extension)}</td><td>${h(d.year)}</td><td>${h(d.note)}</td><td>${editBtn('duty', d.id)}</td></tr>`; }).join('')).join('') || '<tr><td colspan="6" class="st-muted">등록된 업무가 없습니다.</td></tr>'}
     </tbody></table></div>`;
    if (focus) el('stSearch').focus();
    window.CampusHandover?.fill();
  }

  // ---------------------------------------------------------------- guides
  async function renderGuides() {
    const q = (el('stSearch')?.value || '').trim().toLowerCase(), focus = document.activeElement?.id === 'stSearch';
    const rows = data.guides.filter(g => (!guideCat || g.category === guideCat) && (!q || [g.title, g.body, g.tags, g.category].join(' ').toLowerCase().includes(q)));
    el('stBody').innerHTML = `<div class="st-bar"><button class="st-chip ${guideCat ? '' : 'on'}" data-cat="">전체</button>${data.guideCategories.map(c => `<button class="st-chip ${c === guideCat ? 'on' : ''}" data-cat="${h(c)}">${h(c)}</button>`).join('')}</div>
     <div class="st-bar"><input id="stSearch" type="search" placeholder="예: 연가, 출장, 프린터, 들여쓰기" value="${h(q)}"><span class="st-muted">${rows.length}개</span><span style="flex:1"></span>${addBtn('guide', '가이드 추가')}</div>
     <div class="st-list">${rows.map(g => `<div class="st-item"><details ${rows.length <= 2 || q ? 'open' : ''}><summary>${h(g.title)} <span class="st-muted">${h(g.category)}</span></summary><pre>${h(g.body)}</pre></details>${editBtn('guide', g.id)}</div>`).join('') || '<p class="st-muted">조건에 맞는 가이드가 없습니다.</p>'}</div>${q ? '' : window.CampusNewyear.gaps(nyCtx(), guideCat)}`;
    if (focus) { const i = el('stSearch'); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }
  }

  // ---------------------------------------------------------------- shared accounts
  async function renderAccounts() {
    if (!signedIn()) {
      el('stBody').innerHTML = `<div class="st-card"><b>교직원 로그인 후 볼 수 있습니다.</b><p>물품 구매 사이트 등 학교 공용 아이디·비밀번호는 로그인한 교직원에게만 보이며, 열람할 때마다 누가 언제 봤는지 기록됩니다.</p><button class="primary" id="stLoginHere">교직원 로그인</button></div>`;
      return;
    }
    const list = await loadPrivate('accounts') || [];
    el('stBody').innerHTML = `<p class="st-muted">학교 공용 계정입니다. 학교 밖으로 옮기거나 개인 계정처럼 바꾸지 마세요. 이 화면을 연 기록이 남습니다.</p>
     <div class="st-bar"><span style="flex:1"></span>${addBtn('account', '계정 추가')}</div>
     <div class="st-scroll"><table><thead><tr><th>사이트</th><th>아이디</th><th>비밀번호</th><th>메모</th><th></th></tr></thead><tbody>
     ${list.map(a => `<tr><td>${h(a.site)}${a.url ? `<div class="st-muted">${h(a.url)}</div>` : ''}</td><td>${a.unavailable ? '<span class="st-error">열 수 없음</span>' : h(a.username)}</td><td><code>${h(a.password)}</code></td><td>${h(a.note)}</td><td>${editBtn('account', a.id)}</td></tr>`).join('') || '<tr><td colspan="5" class="st-muted">등록된 공용 계정이 없습니다.</td></tr>'}
     </tbody></table></div>`;
  }

  // ---------------------------------------------------------------- school info, students, rooms
  async function renderSchool() {
    const sc = data.school, grades = sc.grades || [];
    const sum = cs => cs.reduce((a, c) => a + (c.boys || 0) + (c.girls || 0), 0);
    const total = grades.reduce((a, g) => a + sum(g.classes), 0), maxC = Math.max(0, ...grades.map(g => g.classes.length));
    const kinds = [...new Set(data.rooms.map(r => r.kind || '기타'))];
    el('stBody').innerHTML = `<div class="st-bar"><span style="flex:1"></span>${isAdmin() ? '<button id="stSchoolEdit">학교 기본정보·학생 수 수정</button>' : ''}</div>
     <div class="st-card">${[['학교급', sc.level], ['주소', sc.address], ['전화', sc.phone], ['팩스', sc.fax]].filter(x => x[1]).map(([k, v]) => `${k} <b>${h(v)}</b>`).join(' · ') || '<span class="st-muted">학교 기본정보가 아직 없습니다.</span>'}
      ${sc.note ? `<pre style="white-space:pre-wrap;font:inherit;margin:8px 0 0">${h(sc.note)}</pre>` : ''}</div>
     <h3>학생 수 현황 <span class="st-muted">전체 ${total}명 · ${grades.length}개 학년</span></h3>
     <div class="st-scroll" style="max-height:none"><table><thead><tr><th>학년</th>${Array.from({ length: maxC }, (_, i) => `<th>${i + 1}반</th>`).join('')}<th>계</th></tr></thead><tbody>
      ${grades.map(g => `<tr><td>${g.grade}학년</td>${Array.from({ length: maxC }, (_, i) => { const c = g.classes.find(c => c.no === i + 1); return `<td>${c ? `${c.boys + c.girls}<span class="st-muted"> (${c.boys}/${c.girls})</span>` : ''}</td>`; }).join('')}<td><b>${sum(g.classes)}</b></td></tr>`).join('') || `<tr><td colspan="2" class="st-muted">학년·학급 정보가 없습니다.</td></tr>`}
     </tbody></table></div><p class="st-muted">괄호는 (남/여)입니다. 학년 수·학급 수는 학교마다 다르게 설정합니다.</p>
     <h3>교실 현황</h3><div class="st-bar"><span style="flex:1"></span>${addBtn('room', '교실 추가')}</div>
     <div class="st-scroll"><table><thead><tr><th>이름</th><th>종류</th><th>위치</th><th>용도</th><th>정원</th><th>관리 교사</th><th></th></tr></thead><tbody>
     ${kinds.map(k => data.rooms.filter(r => (r.kind || '기타') === k).map(r => `<tr><td>${h(r.name)}</td><td>${h(r.kind)}</td><td>${h([r.building, r.floor].filter(Boolean).join(' '))}</td><td>${h(r.use)}</td><td>${h(r.capacity ?? '')}</td><td>${h(staffLabel(staffById(r.managerId)))}${leftTag(staffById(r.managerId))}</td><td><button data-room-id="${h(r.id)}">교실 정보</button> ${editBtn('room', r.id)}</td></tr>`).join('')).join('') || '<tr><td colspan="7" class="st-muted">등록된 교실이 없습니다.</td></tr>'}
     </tbody></table></div>`;
  }

  // ---------------------------------------------------------------- calendar
  async function renderCalendar() {
    const today = campusTime(new Date().toISOString(), 10), rows = data.events.slice().sort((a, b) => ko(a.start, b.start));
    let month = '', out = '';
    for (const e of rows) {
      const m = e.start.slice(0, 7);
      if (m !== month) { out += `${month ? '</ul>' : ''}<div class="st-month">${+m.slice(0, 4)}년 ${+m.slice(5)}월</div><ul class="st-list">`; month = m; }
      out += `<li class="st-item st-day ${(e.end || e.start) < today ? 'st-past' : ''}"><time>${h(e.start.slice(5).replace('-', '.'))}${e.end && e.end !== e.start ? '~' + h(e.end.slice(5).replace('-', '.')) : ''}</time><div><b>${h(e.title)}</b>${e.category || e.note ? `<div class="st-muted">${h([e.category, e.note].filter(Boolean).join(' · '))}</div>` : ''}</div>${editBtn('event', e.id)}</li>`;
    }
    el('stBody').innerHTML = `<div class="st-bar"><span class="st-muted">지난 일정은 옅은 글자로 보입니다.</span><span style="flex:1"></span>${isAdmin() ? '<button type="button" id="stAlertSet">NEIS 가져오기·알림 규칙</button>' : ''}${addBtn('event', '일정 추가')}</div>${out && out + '</ul>' || '<p class="st-muted">등록된 학사일정이 없습니다.</p>'}`;
    el('stAlertSet')?.addEventListener('click', () => window.CampusAlerts?.openSettings());
  }

  // ---------------------------------------------------------------- admin
  async function renderAdmin() {
    const [reg, logs] = await Promise.all([adminApi('/registrations'), adminApi('/logs')]);
    const done = reg.registrations.filter(r => r.registeredAt).length;
    el('stBody').innerHTML = `
     ${me.vaultProblem ? `<div class="st-card st-error"><b>암호화 키 문제:</b> ${h(me.vaultProblem)}</div>` : ''}
     <fieldset><legend>공통 초기 비밀번호</legend>
      <p class="st-muted">모든 선생님께 같은 초기 비밀번호를 안내합니다. 선생님이 처음 로그인해 본인 비밀번호를 정하면 그 계정에서는 초기 비밀번호를 다시 쓸 수 없습니다. 현재: <b>${me.initialPasswordSet ? '설정됨' : '아직 없음'}</b></p>
      <div class="ui-bar" style="align-items:flex-end"><label>새 초기 비밀번호(8자 이상)<input id="stInitial" type="password" autocomplete="new-password" maxlength="128"></label><label class="st-show"><input id="stInitialShow" type="checkbox"> 친 글자 보기</label><button id="stInitialSave">초기 비밀번호 저장</button></div></fieldset>
     ${Object.keys(me.leaving || {}).length ? `<fieldset><legend>휴직·퇴직·전출 예정 <span class="st-muted">관리자에게만 보입니다</span></legend><p class="st-muted">적어 둔 날이 되면 목록과 로그인에서 저절로 빠집니다. 그 전날까지는 그대로 쓰실 수 있습니다.</p><ul class="ui-rows">${Object.entries(me.leaving).sort(([, a], [, b]) => ko(a, b)).map(([id, d]) => `<li class="ui-row"><div><b>${h(staffById(id)?.name || id)}</b><small>${dayText(d)}부터 ${awayWord({ id })}${staffById(id)?.dept ? ` · ${h(staffById(id).dept)}` : ''}</small></div><button type="button" data-stay="${h(id)}" aria-label="${h(staffById(id)?.name || id)} 예정 취소">예정 취소</button></li>`).join('')}</ul></fieldset>` : ''}
     <fieldset><legend>등록 현황 <span class="st-muted">${done} / ${reg.registrations.length}명 등록</span></legend>
      <p class="st-muted">평소에는 손댈 필요가 없습니다. 비밀번호를 잊었거나 다시 등록해야 하는 선생님만 [초기화]하세요. 초기화하면 그 선생님은 초기 비밀번호로 다시 등록합니다.</p>
      <div class="st-scroll" style="max-height:30vh"><table><thead><tr><th>이름</th><th>부서</th><th>등록</th><th></th></tr></thead><tbody>
      ${reg.registrations.sort((a, b) => ko(a.name, b.name)).map(r => `<tr><td>${h(r.name)}${leftTag(r)}</td><td>${h(r.dept)}</td><td>${r.registeredAt ? h(campusTime(r.registeredAt)) + (r.signedIn ? ' · 로그인 중' : '') : '<span class="st-muted">미등록</span>'}</td><td>${r.registeredAt ? `<button data-reset="${h(r.id)}">초기화</button>` : ''}</td></tr>`).join('')}
      </tbody></table></div></fieldset>
     <fieldset><legend>교직원 명렬 엑셀</legend>
      <div class="st-bar"><button id="stAddOne">한 명 추가</button><button id="stToList">교직원 명렬에서 수정·삭제</button></div>
      <p class="st-muted">처음 올릴 때는 [빈 양식 받기]로 받은 파일의 「명렬」 시트를 채워 올리세요. 작성 방법은 둘째 시트에 있습니다.</p>
      <p class="st-muted">[내려받기]는 가나다순·연령순·연수등록부 시트를 만듭니다(개인정보 포함, 내려받은 기록이 남습니다). 올릴 때는 첫 줄에 「교직원코드, 이름, 부서, 직위, 담당과목, 담임, 내선, 신발장, 근무장소, 휴대전화, 생년월일, 비상연락메모, 명렬순서」 중 필요한 열을 두세요. 교직원코드가 같거나, 코드가 없을 때 이름·부서가 같은 사람은 수정, 나머지는 새로 등록합니다.</p>
      <p class="st-muted"><b>3월 새 학년</b>에는 새 명렬을 그대로 올리세요. 부서가 바뀐 분, 새로 온 분, 파일에 없는 분(퇴직·전출)을 나눠 보여 주고, 고른 것만 바꿉니다.</p>
      <a class="ui-button" href="/api/staff/admin/template.xlsx" download>빈 양식 받기</a> <a href="/api/staff/admin/export.xlsx"><button type="button">명렬 내려받기</button></a> <div class="ui-drop" data-kind="엑셀(.xlsx)"><input id="stXlsx" type="file" accept=".xlsx" style="display:inline-block;width:auto"></div><div id="stXlsxOut"></div></fieldset>
     ${me.sampleCount ? `<fieldset><legend>샘플 자료</legend><p class="st-muted">설치할 때 들어 있던 가상의 샘플 학교 자료가 ${me.sampleCount}건 있습니다. 실제 자료를 넣기 전에 지우세요. 기본 체크리스트는 남습니다.</p><button id="stClearSample">샘플 자료 지우기</button></fieldset>` : ''}
     <fieldset><legend>열람 기록 <span class="st-muted">최근 300건</span></legend><div class="st-scroll" style="max-height:28vh"><table><thead><tr><th>시각</th><th>누가</th><th>무엇</th><th>내용</th><th>IP</th></tr></thead><tbody>
      ${logs.access.map(l => `<tr><td>${h(campusTime(l.at, 19))}</td><td>${h(staffById(l.who)?.name || l.who)}</td><td>${h(l.action)}</td><td>${h(l.detail)}</td><td>${h(l.ip)}</td></tr>`).join('') || '<tr><td colspan="5" class="st-muted">기록이 없습니다.</td></tr>'}</tbody></table></div></fieldset>
     <fieldset><legend>변경 이력 <span class="st-muted">최근 300건</span></legend><div class="st-scroll" style="max-height:28vh"><table><thead><tr><th>시각</th><th>누가</th><th>종류</th><th>작업</th><th>바뀐 항목</th></tr></thead><tbody>
      ${logs.changes.map(l => `<tr><td>${h(campusTime(l.at, 19))}</td><td>${h(l.by)}</td><td>${h(KIND[l.kind] || l.kind)}</td><td>${h(l.action)}</td><td>${h(Object.entries(l.changes).filter(([, v]) => !Array.isArray(v) || fmt(v[0]) !== fmt(v[1])).map(([k, v]) => `${LABEL[k] || k}${Array.isArray(v) ? `: ${fmt(v[0])} → ${fmt(v[1])}` : ' ' + v}`).join(', '))}</td></tr>`).join('') || '<tr><td colspan="5" class="st-muted">기록이 없습니다.</td></tr>'}</tbody></table></div></fieldset>`;
  }
  const fmt = v => v === null || v === undefined || v === '' ? '(빈칸)' : v === true ? '예' : v === false ? '아니요' : typeof v === 'object' ? JSON.stringify(v) : String(v);
  const KIND = { staff: '교직원', duty: '업무분장', guide: '업무 가이드', account: '공용 계정', event: '학사일정', room: '교실', onboarding: '체크리스트', course: '올해 연수', school: '학교 정보', setting: '설정', grants: '권한', sample: '샘플' };

  // ---------------------------------------------------------------- admin edit forms
  const LABEL = { id: '교직원코드', name: '이름', dept: '부서', position: '직위', subject: '담당 과목', homeroom: '담임 학급', extension: '내선번호', shoe: '신발장 번호', workplace: '근무 장소', active: '재직 중', mobile: '휴대전화', birthDate: '생년월일', emergency: '비상 연락 메모', training: '연수 기록', title: '제목', team: '부서·팀', staffId: '담당자', year: '학년도', note: '메모', order: '순서(작을수록 위)', category: '분류', body: '내용', tags: '검색어', site: '사이트', url: '주소', username: '아이디', password: '비밀번호', start: '시작일', end: '종료일', kind: '종류', rosterOrder: '명렬순서', deptOrder: '부서 순서', pinned: '맨 위 직위', groups: '직군', fallback: '기본 직군', building: '건물', floor: '층', use: '용도', capacity: '정원', managerId: '관리 교사', detail: '설명', target: '바로 가기', who: '받는 사람', date: '날짜', due: '기한', hours: '시간', place: '듣는 곳', collection: '이수증 취합' };
  const TARGET_LABEL = { staff: '교직원 명렬', 'staff:extension': '내선번호', 'staff:shoe': '신발장 배부', 'staff:contacts': '비상연락망', 'staff:training': '연수등록부', duties: '업무분장', guides: '업무 가이드', 'guides:사용법': '사용법', 'guides:결재라인': '결재라인', 'guides:공문 양식': '공문 양식', 'guides:학교 규정': '학교 규정', courses: '올해 연수', accounts: '공용 계정', school: '학교 정보', rooms: '교실 현황', calendar: '학사일정', seat: '내 자리(지도)', printer: '프린터 연결' };
  const FORMS = {
    staff: [['id', 'text', '비우면 자동'], ['name', 'text'], ['dept', 'text'], ['position', 'text'], ['subject', 'text'], ['homeroom', 'text', '예: 2-3'], ['extension', 'text'], ['shoe', 'text'], ['workplace', 'text', '예: 2층 교무실'], ['rosterOrder', 'number', '부서별 명렬에서 작은 번호가 위'], ['active', 'check'], ['mobile', 'secret'], ['birthDate', 'secretDate'], ['emergency', 'secret', '예: 배우자 010-0000-0000'], ['training', 'training']],
    duty: [['title', 'text'], ['team', 'text', '예: 교무기획부, 행정실'], ['staffId', 'staff'], ['year', 'text', '2026'], ['note', 'text'], ['order', 'number']],
    guide: [['category', 'cats'], ['title', 'text'], ['body', 'area'], ['tags', 'text', '검색에 쓸 낱말'], ['order', 'number']],
    account: [['site', 'text'], ['url', 'text'], ['username', 'secret'], ['password', 'secret', '비워 두면 기존 값 유지'], ['note', 'text'], ['order', 'number']],
    event: [['start', 'date'], ['end', 'date'], ['title', 'text'], ['category', 'eventCats', '예: 시험, 행사, 방학'], ['note', 'text']],
    room: [['name', 'text'], ['kind', 'roomKinds'], ['building', 'text'], ['floor', 'text'], ['use', 'text'], ['capacity', 'number'], ['managerId', 'staff'], ['note', 'text']],
    onboarding: [['title', 'text'], ['who', 'who'], ['date', 'date'], ['detail', 'text', '예: 오전 9시, 시청각실'], ['target', 'targets'], ['order', 'number']],
    course: [['title', 'text'], ['due', 'date'], ['hours', 'text', '예: 2시간'], ['place', 'text', '예: 연수원 이름이나 https:// 주소'], ['who', 'who'], ['collection', 'collections']]
  };
  async function openForm(kind, id, start) {
    let item = { ...start };
    if (id) {
      if (kind === 'staff') { item = { ...staffById(id) }; const c = (await loadPrivate('contacts') || {})[id] || {}; if (c.unavailable) return say('이 교직원의 개인정보를 열 수 없어 수정할 수 없습니다. 암호화 키를 확인하세요.', true); Object.assign(item, c); }
      else if (kind === 'account') item = { ...(await loadPrivate('accounts') || []).find(a => a.id === id) };
      else item = { ...data[{ duty: 'duties', guide: 'guides', event: 'events', room: 'rooms', onboarding: 'onboarding', course: 'courses' }[kind]].find(x => x.id === id) };
    }
    editing = { kind, id };
    const staffOpts = sel => `<option value="">(미정)</option>` + activeStaff().sort((a, b) => ko(a.name, b.name)).map(s => `<option value="${h(s.id)}" ${s.id === sel ? 'selected' : ''}>${h(staffLabel(s))}</option>`).join('');
    const opts = (list, sel, labels) => `<option value=""></option>` + list.map(v => `<option value="${h(v)}" ${v === sel ? 'selected' : ''}>${h(labels?.[v] || v)}</option>`).join('');
    const field = ([k, type, hint]) => {
      const v = item[k] ?? '', lab = LABEL[k] + (/secret|training/.test(type) ? ' <span class="st-lock">보호</span>' : '');
      if (type === 'check' && id) return '';          // 아래 「재직 상태」에서 바꿉니다
      if (type === 'check') return `<label><span>${lab}</span><input type="checkbox" data-f="${k}" ${item[k] === false ? '' : 'checked'} style="width:auto"></label>`;
      if (type === 'area') return `<label class="wide"><span>${lab}</span><textarea data-f="${k}" maxlength="8000">${h(v)}</textarea></label>`;
      if (type === 'training') return `<label class="wide"><span>${lab} <span class="st-muted">한 줄에 하나씩: 연도 | 연수명 | 시간 | 비고</span></span><textarea data-f="${k}" rows="4">${h((item.training || []).map(t => [t.year, t.title, t.hours, t.note].join(' | ')).join('\n'))}</textarea></label>`;
      if (type === 'staff') return `<label><span>${lab}</span><select data-f="${k}">${staffOpts(v)}</select></label>`;
      if (type === 'cats') return `<label><span>${lab}</span><select data-f="${k}">${opts(data.guideCategories, v)}</select></label>`;
      if (type === 'roomKinds') return `<label><span>${lab}</span><select data-f="${k}">${opts(data.roomKinds, v)}</select></label>`;
      // 학사일정 분류: 학사일정 알림 규칙이 찾는 낱말을 고르기 쉽게 목록을 붙입니다(직접 적어도 됩니다).
      if (type === 'eventCats') return `<label><span>${lab}</span><input data-f="${k}" list="stEventCats" maxlength="20" value="${h(v)}" placeholder="${h(hint || '')}"><datalist id="stEventCats">${['시험', '수능', '모의고사', '방학', '휴업일', '공휴일', '행사', '기타'].map(c => `<option value="${c}">`).join('')}</datalist></label>`;
      if (type === 'who') return `<label><span>${lab}</span><select data-f="${k}">${Object.entries(window.CampusNewyear.WHO).map(([x, t]) => `<option value="${x}" ${x === v ? 'selected' : ''}>${t}</option>`).join('')}</select></label>`;
      if (type === 'collections') return `<label><span>${lab}</span><select data-f="${k}"><option value="">직접 표시만 받기</option>${(me.collections || []).map(x => `<option value="${h(x.id)}" ${x.id === v ? 'selected' : ''}>${h(x.title)}</option>`).join('')}</select></label>`;
      if (type === 'targets') return `<label><span>${lab}</span><select data-f="${k}">${opts(data.targets, v, TARGET_LABEL)}</select></label>`;
      const t = { date: 'date', secretDate: 'date', number: 'number' }[type] || 'text';
      return `<label><span>${lab}</span><input data-f="${k}" type="${t}" ${k === 'extension' ? 'inputmode="tel"' : t === 'number' ? 'inputmode="numeric"' : ''} value="${h(k === 'password' ? '' : v)}" placeholder="${h(hint || '')}" ${k === 'id' && id ? 'disabled' : ''}></label>`;
    };
    el('stBody').insertAdjacentHTML('afterbegin', `<fieldset id="stForm"><legend>${KIND[kind]} ${id ? '수정' : '추가'}</legend>${FORMS[kind].map(field).join('')}
      <div class="st-bar"><button class="primary" id="stSave">저장</button><button id="stCancel">취소</button><span style="flex:1"></span>${id ? '<button id="stDelete" style="color:#b33333">삭제</button>' : ''}</div>
      ${kind === 'staff' ? '<p class="st-muted">「보호」 항목은 암호화해 저장하고, 로그인한 교직원에게만 보입니다. 쉬거나 떠나는 분은 삭제하지 말고 「재직 상태」에서 바꾸세요.</p>' : ''}${kind === 'staff' && id ? awayBox(item) : ''}</fieldset>`);
    el('stForm').scrollIntoView({ block: 'start' });
  }
  // 재직 상태: 날짜를 적으면 그 전날까지는 그대로 쓰고 그날 저절로 빠집니다.
  const awayBox = s => `<div class="ui-section"><b>재직 상태</b>: ${s.active === false ? awayWord(s) : leavesOn(s) ? `${dayText(leavesOn(s))}부터 ${awayWord(s)} 예정` : '재직 중'}
      ${s.active === false ? `<p class="st-muted">다시 재직으로 바꾸면 쓰던 비밀번호 그대로 로그인합니다. 넘긴 수업과 담당은 지금 맡은 분의 「맡은 일 넘기기」에서 되돌려 주세요.</p><div class="ui-bar"><button type="button" id="stBack">다시 재직으로</button><button type="button" id="stHandOpen">맡은 일 넘기기</button></div>`
      : `<p class="st-muted">적은 날부터 목록과 로그인에서 빠지고 자료는 남습니다. 이유와 예정은 관리자에게만 보입니다.</p><div class="ui-bar"><label class="ui-field">바꿀 상태<select id="stAwayWhat"><option value="1">휴직</option><option value="">퇴직·전출</option></select></label>
        <label class="ui-field">이날부터<input type="date" id="stAwayDay" min="${localDay()}" value="${leavesOn(s) || localDay()}"></label><button type="button" id="stAwaySave">상태 바꾸기</button>${leavesOn(s) ? `<button type="button" data-stay="${h(s.id)}">예정 취소</button>` : ''}<button type="button" id="stHandOpen">맡은 일 넘기기</button></div>`}</div>`;
  function away(back) {
    const s = staffById(editing.id), returns = !!el('stAwayWhat')?.value, day = el('stAwayDay')?.value || localDay(), what = returns ? '휴직' : '퇴직·전출', later = day > localDay();
    if (!confirm(back ? `${s.name} 선생님을 다시 재직으로 바꿀까요?` : `${s.name} 선생님을 ${later ? dayText(day) + '부터' : '지금'} ${what}으로 바꿀까요? ${later ? '그 전날까지는 그대로 로그인할 수 있습니다.' : '로그인과 목록에서 바로 빠집니다.'}\n\n이 화면에서 함께 고치던 다른 칸은 저장되지 않습니다.`)) return;
    return act(async () => {
      const r = await adminApi('/leave', back ? { staffId: s.id, back: true } : { staffId: s.id, returns, from: day });
      me.leaving = r.leaving; me.onLeave = r.onLeave;
      const { lessons, emptyGrants, leaving, onLeave, ...rest } = r;
      await afterSave(rest, back ? `${s.name} 선생님을 다시 재직으로 바꿨습니다.` : `${s.name} 선생님을 ${later ? dayText(day) + '부터 ' : ''}${what}으로 바꿨습니다.`);
      if (!back) await handOver(s.id, emptyGrants);
    });
  }
  // 맡은 일 넘기기: 떠날 날이 적혀 있으면 그날 저절로 바뀌고, 아니면 바로 바뀝니다. 수업은 시간표 초안을 거쳐야 해서 단추로 따로 엽니다.
  async function handOver(id, emptyGrants = []) {
    const s = staffById(id), r = await adminApi(`/handover?staffId=${encodeURIComponent(id)}`), rights = emptyGrants.length ? `<p>맡을 분이 없어지는 권한이 ${emptyGrants.length}개 있습니다. 「학교 설정 › 권한」에서 바꿔 주세요: ${h(emptyGrants.join(', '))}</p>` : '';
    el('stHandBox')?.remove();
    const who = (sel, room) => `<option value="">그대로 두기</option>${activeStaff().filter(p => p.id !== id && !(room && p.homeroom) && !(leavesOn(p) && leavesOn(p) <= (r.day || localDay()))).sort((a, b) => ko(a.name, b.name)).map(p => `<option value="${h(p.id)}" ${p.id === sel ? 'selected' : ''}>${h([p.name, [p.dept, p.subject].filter(Boolean).join(' · ')].filter(Boolean).join(' — '))}</option>`).join('')}`;
    const planned = x => r.plan.find(p => p.what === x.what && p.id === x.id)?.to;
    el('stBody').insertAdjacentHTML('afterbegin', `<fieldset id="stHandBox" data-who="${h(id)}"><legend>${h(s.name)} 선생님이 맡은 일</legend>
      ${r.parts.length || r.lessons || rights ? '' : '<p class="st-muted">넘길 일이 없습니다.</p>'}
      ${r.lessons ? `<div class="ui-bar"><span>시간표 수업 ${r.lessons}시간</span><button type="button" id="stHand" data-who="${h(id)}">수업 넘기기</button></div>` : ''}${rights}
      ${r.parts.length ? `<p class="st-muted">${r.day ? `저장해 두면 ${dayText(r.day)}에 저절로 바뀝니다. 그 전까지는 관리자에게만 보입니다.` : '저장하면 바로 바뀝니다.'} 이어받은 분께는 바뀔 때 알립니다.</p>
      ${r.parts.length > 1 ? `<label><span>한 분께 모두</span><select id="stHandAll">${who('').replace('그대로 두기', '일마다 따로 고르기')}</select></label>` : ''}
      ${r.parts.map((x, i) => `<label><span>${h(x.title)}</span><select data-hand="${i}" data-what="${x.what}" data-id="${h(x.id)}">${who(planned(x), x.what === 'homeroom')}</select></label>`).join('')}` : ''}
      <div class="st-bar">${r.parts.length ? `<button type="button" class="primary" id="stHandSave">${r.day ? `${dayText(r.day)}에 넘기기` : '지금 넘기기'}</button>` : ''}${r.parts.some(x => x.what === 'duty') ? `<button type="button" data-ho-ask="${h(id)}">인수인계 장 부탁하기</button>` : ''}<button type="button" id="stHandClose">닫기</button></div></fieldset>`);
    el('stHandBox').scrollIntoView({ block: 'nearest' });
  }
  function handSave() {
    const id = el('stHandBox').dataset.who, parts = [...el('stHandBox').querySelectorAll('[data-hand]')].filter(x => x.value).map(x => ({ what: x.dataset.what, id: x.dataset.id, to: x.value }));
    return act(async () => {
      const { moved, day, planned, ...rest } = await adminApi('/handover', { staffId: id, parts });
      await afterSave(rest, day ? (planned ? `${dayText(day)}에 ${planned}개가 바뀌도록 예약했습니다.` : '예약한 것이 없습니다. 담당은 그대로 둡니다.') : moved ? `${moved}개를 넘겼습니다.` : '이어받을 분을 고르지 않아 바뀐 것이 없습니다.');
      await handOver(id);
    });
  }
  function readForm() {
    const out = editing.id ? { id: editing.id, ...(editing.kind === 'staff' ? { active: staffById(editing.id)?.active !== false } : {}) } : {};
    for (const i of el('stForm').querySelectorAll('[data-f]')) {
      const k = i.dataset.f;
      if (k === 'id' && editing.id) continue;
      if (i.type === 'checkbox') out[k] = i.checked;
      else if (k === 'training') out[k] = i.value.split('\n').map(l => l.split('|').map(x => x.trim())).filter(p => p[1]).map(([year, title, hours, note]) => ({ year: year || '', title, hours: hours || '', note: note || '' }));
      else if (i.type === 'number') out[k] = i.value === '' ? null : +i.value;
      else if (k !== 'id' || i.value.trim()) out[k] = i.value.trim();
    }
    return out;
  }
  async function afterSave(res, text) {
    data = { ...data, ...res }; priv = {}; editing = null; const drawn = render(); say(text);
    window.dispatchEvent(new Event('campus-staff-changed'));
    await drawn;        // 「관리」 탭은 기록을 받아 온 뒤에 그려집니다
  }

  function schoolForm() {
    const sc = JSON.parse(JSON.stringify(data.school));
    const draw = () => {
      el('stSchoolForm').querySelector('#stGrades').innerHTML = sc.grades.map((g, gi) => `<div class="st-card"><b>${g.grade}학년</b> 학급 수 <input type="number" inputmode="numeric" min="0" max="40" value="${g.classes.length}" data-gclasses="${gi}" style="width:70px;display:inline-block">
        <button data-gdel="${gi}">학년 삭제</button><div>${g.classes.map((c, ci) => `<span style="display:inline-block;margin:4px 10px 4px 0">${c.no}반 남<input type="number" inputmode="numeric" min="0" max="99" value="${c.boys}" data-cb="${gi}:${ci}" style="width:56px;display:inline-block"> 여<input type="number" inputmode="numeric" min="0" max="99" value="${c.girls}" data-cg="${gi}:${ci}" style="width:56px;display:inline-block"></span>`).join('')}</div></div>`).join('');
    };
    el('stBody').insertAdjacentHTML('afterbegin', `<fieldset id="stSchoolForm"><legend>학교 기본정보·학생 수</legend>
      ${[['level', '학교급', '예: 고등학교'], ['address', '주소'], ['phone', '대표 전화'], ['fax', '팩스']].map(([k, t, p]) => `<label>${t}<input data-s="${k}" ${/phone|fax/.test(k) ? 'inputmode="tel"' : ''} value="${h(sc[k])}" placeholder="${h(p || '')}"></label>`).join('')}
      <label class="wide">기타 안내<textarea data-s="note" rows="3">${h(sc.note)}</textarea></label>
      <div id="stGrades"></div><div class="st-bar"><button id="stGradeAdd">학년 추가</button><span style="flex:1"></span><button class="primary" id="stSchoolSave">저장</button><button id="stSchoolCancel">취소</button></div></fieldset>`);
    draw();
    const f = el('stSchoolForm');
    f.oninput = e => {
      const t = e.target;
      if (t.dataset.s) sc[t.dataset.s] = t.value;
      if (t.dataset.cb) { const [g, c] = t.dataset.cb.split(':'); sc.grades[g].classes[c].boys = +t.value || 0; }
      if (t.dataset.cg) { const [g, c] = t.dataset.cg.split(':'); sc.grades[g].classes[c].girls = +t.value || 0; }
    };
    f.onchange = e => {
      const gi = e.target.dataset.gclasses; if (gi === undefined) return;
      const n = Math.max(0, Math.min(40, +e.target.value || 0)), cs = sc.grades[gi].classes;
      while (cs.length < n) cs.push({ no: cs.length + 1, boys: 0, girls: 0 }); cs.length = n; draw();
    };
    f.onclick = e => {
      if (e.target.id === 'stGradeAdd') { const next = Math.max(0, ...sc.grades.map(g => g.grade)) + 1; if (next <= 12) sc.grades.push({ grade: next, classes: [] }); draw(); }
      else if (e.target.dataset.gdel !== undefined) { sc.grades.splice(+e.target.dataset.gdel, 1); draw(); }
      else if (e.target.id === 'stSchoolCancel') render();
      else if (e.target.id === 'stSchoolSave') act(async () => afterSave(await adminApi('/school', { school: sc }), '학교 정보를 저장했습니다.'));
    };
  }

  // ---------------------------------------------------------------- events inside the dialog
  el('stBody').addEventListener('input', e => {
    if (e.target.id === 'stSearch') render();
    if (e.target.id === 'roName' || e.target.id === 'roDate') {
      meeting = { name: el('roName').value, date: el('roDate').value };
      const shown = el('stBody').querySelector('.ro-pages');
      if (rosterData && shown) shown.outerHTML = rosterPages(rosterData);
    }
  });
  el('stBody').addEventListener('change', e => {
    if (e.target.id === 'stHandAll') { for (const x of el('stHandBox').querySelectorAll('[data-hand]')) if (!e.target.value || [...x.options].some(o => o.value === e.target.value)) x.value = e.target.value; return; }
    if (e.target.id === 'stInitialShow') return void (el('stInitial').type = e.target.checked ? 'text' : 'password');
    if (e.target.id === 'stSort') { sort = e.target.value; render(); }
    if (e.target.dataset.done) return mark(e.target.dataset.done, e.target.checked);
    if (e.target.type === 'checkbox') window.CampusNewyear.change(e.target, nyCtx());
    if (e.target.id === 'stXlsx' && e.target.files[0]) importXlsx(e.target.files[0]);
  });
  el('stBody').addEventListener('click', e => {
    const t = e.target.closest('button,a,[data-card]'); if (!t) return;
    if (Object.keys(t.dataset).some(k => k.startsWith('ro'))) return rosterClick(t);
    if (t.dataset.ny) return window.CampusNewyear.click(t, nyCtx());
    if (t.dataset.view) { view = t.dataset.view; return render(); }
    if (t.dataset.cat !== undefined) { guideCat = t.dataset.cat; return render(); }
    if (t.dataset.go) return go(t.dataset.go);
    if (t.dataset.new) { e.preventDefault(); return openForm(t.dataset.new).catch(x => say(x.message, true)); }
    if (t.dataset.edit) { e.preventDefault(); e.stopPropagation(); return openForm(t.dataset.edit, t.dataset.id).catch(x => say(x.message, true)); }
    if (t.dataset.del) return removeStaff(t.dataset.del);
    if (t.id === 'stAddOne' || t.id === 'stToList') {
      tab = 'staff'; view = 'list'; sort = 'name'; editing = null; render();
      return t.id === 'stAddOne' ? openForm('staff').catch(x => say(x.message, true)) : undefined;
    }
    if (t.dataset.reset) return confirm('이 선생님의 등록을 초기화할까요? 초기 비밀번호로 다시 등록해야 합니다.') && act(async () => { await adminApi('/reset', { staffId: t.dataset.reset }); render(); say('등록을 초기화했습니다.'); });
    if (t.dataset.card) { e.preventDefault(); const box = el('stCardBox'); if (box) box.innerHTML = staffCard(staffById(t.dataset.card), priv.contacts); return; }
    if (t.id === 'stLoginHere') return showLogin();
    if (t.id === 'stSchoolEdit') return schoolForm();
    if (t.dataset.stay) return act(async () => { const r = await adminApi('/stay', { staffId: t.dataset.stay }); me.leaving = r.leaving; me.onLeave = r.onLeave; render(); say('예정을 취소했습니다. 예약해 둔 담당 넘기기도 함께 취소됩니다.'); });
    if (t.id === 'stAwaySave' || t.id === 'stBack') return away(t.id === 'stBack');
    if (t.id === 'stHand') { el('staffDialog')?.close?.(); return window.CampusTimetable.handover(t.dataset.who); }
    if (t.id === 'stHandOpen') { const id = editing.id; return act(async () => { editing = null; await render(); await handOver(id); }); }
    if (t.id === 'stHandSave') return handSave();
    if (t.id === 'stHandClose') return el('stHandBox').remove();
    if (t.id === 'stLeftDuty') { el('stSearch').value = el('stSearch').value === '퇴직·전출' ? '' : '퇴직·전출'; return renderDuties(); }
    if (t.id === 'stCancel') { editing = null; return render(); }
    if (t.id === 'stSave') return act(async () => { const item = readForm(), room = editing.kind === 'staff' && item.active !== false && item.homeroom; await afterSave(await adminApi('/save', { kind: editing.kind, item }), '저장했습니다.'); const also = room ? activeStaff().filter(s => s.homeroom === room && !leavesOn(s)).map(s => s.name) : []; if (also.length > 1) say(`저장했습니다. ${room} 담임이 ${also.length}명입니다(${also.join(', ')}). 지난 담임이면 그분의 담임 칸을 지워 주세요.`); });
    if (t.id === 'stDelete' && editing.kind === 'staff') return removeStaff(editing.id);
    if (t.id === 'stDelete') return confirm('이 항목을 삭제할까요?') && act(async () => afterSave(await adminApi('/delete', { kind: editing.kind, id: editing.id }), '삭제했습니다.'));
    if (t.id === 'stInitialSave') return act(async () => { me.initialPasswordSet = (await adminApi('/initial-password', { password: el('stInitial').value })).initialPasswordSet; render(); say('초기 비밀번호를 저장했습니다. 이미 등록한 선생님에게는 영향이 없습니다.'); });
    if (t.id === 'stClearSample') return confirm('가상의 샘플 학교 자료(교직원·업무분장·가이드·일정·교실·공용 계정)를 지울까요?') && act(async () => { data = await adminApi('/clear-sample', {}); me.sampleCount = 0; render(); say('샘플 자료를 지웠습니다.'); });
  });
  // 지난 담임이 남아 한 학급에 담임이 두 분 이상이면 알려 줍니다. 공동 담임일 수도 있어 막지는 않습니다.
  function sharedRooms() {
    const by = {}; for (const s of activeStaff()) if (s.homeroom && !leavesOn(s)) (by[s.homeroom] ||= []).push(s.name);
    const two = Object.entries(by).filter(([, names]) => names.length > 1).sort(([a], [b]) => ko(a, b));
    return two.length ? `<p>담임이 두 분 이상인 학급이 있습니다. 지난 담임이 남은 것이면 [수정]에서 지워 주세요. ${two.map(([c, names]) => `${h(c)} (${names.map(h).join(', ')})`).join(', ')}</p>` : '';
  }
  // 새 학기 앞의 방학에 올리면 새 학기 첫날(3월 1일, 9월 1일)을, 그 밖에는 오늘을 먼저 적어 둡니다.
  const localDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const leaveDay = (d = new Date()) => { const m = d.getMonth() + 1; return m === 12 ? `${d.getFullYear() + 1}-03-01` : m < 3 ? `${d.getFullYear()}-03-01` : m === 8 ? `${d.getFullYear()}-09-01` : localDay(d); };
  async function importXlsx(file) {
    const b64 = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1]); r.onerror = no; r.readAsDataURL(file); });
    act(async () => {
      const { preview, missing } = await adminApi('/import', { file: b64 });
      const ok = preview.filter(p => !p.error), moved = ok.filter(p => p.moved), rooms = ok.filter(p => p.homeroom), again = ok.filter(p => p.back), going = ok.filter(p => p.leaving), resting = ok.filter(p => p.away);
      if (!preview.length) return void (el('stXlsxOut').innerHTML = '<p class="st-error">올릴 교직원이 없습니다. 「명렬」 시트(첫 번째 시트)의 둘째 줄부터 이름을 적어 주세요.</p>');
      el('stXlsxOut').innerHTML = `<p>${ok.filter(p => p.update).length}명 수정 · ${ok.filter(p => !p.update).length}명 신규 · ${preview.length - ok.length}줄 오류</p>
        ${preview.filter(p => p.error).map(p => `<div class="st-error">${p.row}행 ${h(p.name)}: ${h(p.error)}</div>`).join('')}
        ${again.length ? `<p><b>다시 재직으로 바뀌는 분 ${again.length}명:</b> ${again.map(p => h(p.name)).join(', ')}. 퇴직·전출로 되어 있었습니다. 이름만 같은 다른 분이면 파일에 새 교직원코드를 적어 다시 올려 주세요.</p>` : ''}
        ${resting.length ? `<p><b>휴직 중인데 파일에 있는 분 ${resting.length}명:</b> ${resting.map(p => h(p.name)).join(', ')}. 휴직은 그대로 둡니다. 돌아오셨으면 [수정]의 「재직 상태」에서 바꿔 주세요.</p>` : ''}
        ${going.length ? `<p><b>휴직·퇴직·전출 예정인데 파일에 있는 분 ${going.length}명:</b> ${going.map(p => `${h(p.name)} (${dayText(p.leaving)})`).join(', ')}. 예정은 그대로 둡니다. 계속 근무하시면 관리 화면의 「휴직·퇴직·전출 예정」에서 취소해 주세요.</p>` : ''}
        ${moved.length ? `<div class="ui-section"><b>부서가 바뀐 분 ${moved.length}명</b><p class="st-muted">이름이 같아 같은 분으로 보고 부서만 바꿉니다. 그대로 두면 됩니다. 이름만 같고 새로 온 다른 분이 있을 때만 표시하세요. 표시한 분은 새로 등록합니다.</p><div class="ui-checks">${moved.map(p => `<label><input type="checkbox" data-sep="${p.row}"> ${h(p.name)} (${h(p.moved.from || '부서 없음')} → ${h(p.moved.to || '적지 않음')})</label>`).join('')}</div></div>` : ''}
        ${rooms.length ? `<div class="ui-section"><div class="ui-checks"><label><input type="checkbox" id="stNoRoom"> 파일에서 담임 칸이 빈 ${rooms.length}명의 담임 학급 지우기</label></div><p class="st-muted">${rooms.map(p => `${h(p.name)} ${h(p.homeroom)}`).join(', ')}. 표시하지 않으면 지금 담임이 그대로 남습니다.</p></div>` : ''}
        ${missing.length ? `<details class="ui-section"><summary>파일에 없는 재직 중인 분 ${missing.length}명</summary><p class="st-muted">퇴직·전출하는 분만 표시하세요. 적은 날부터 목록과 로그인에서 빠지고 자료는 남습니다. 몇 명만 고치려고 올린 파일이면 그냥 두세요.</p><label class="ui-field">이날부터 뺍니다<input type="date" id="stLeftOn" value="${leaveDay()}" min="${localDay()}"></label><div class="ui-checks"><label><input type="checkbox" id="stLeftAll"> <b>모두</b></label>${missing.map(p => `<label><input type="checkbox" data-left="${h(p.id)}"> ${h(p.name)}${p.dept ? ` (${h(p.dept)})` : ''}${p.leaving ? ` <span class="st-lock">${dayText(p.leaving)}부터 빠질 예정</span>` : ''}${p.borrowed.length ? ` <span class="st-lock">안 돌려준 기기: ${h(p.borrowed.join(', '))}</span>` : ''}</label>`).join('')}</div></details>` : ''}
        <button class="primary" id="stXlsxApply">반영하기</button>`;
      const box = el('stXlsxOut'), marked = k => [...box.querySelectorAll(`[data-${k}]:checked`)].map(i => i.dataset[k]);
      if (missing.length) el('stLeftAll').onchange = e => box.querySelectorAll('[data-left]').forEach(i => { i.checked = e.target.checked; });
      el('stXlsxApply').onclick = () => act(async () => { const left = marked('left'), day = el('stLeftOn')?.value || localDay(), later = day > localDay(); if (left.length && !confirm(later ? `${left.length}명을 ${dayText(day)}부터 퇴직·전출로 바꿀까요? 그 전날까지는 그대로 로그인할 수 있습니다. 관리 화면에서 취소할 수 있습니다.` : `${left.length}명을 지금 퇴직·전출로 바꿀까요? 로그인과 목록에서 바로 빠집니다. 자료는 남고, [수정]에서 되돌릴 수 있습니다.`)) return; const res = await adminApi('/import', { file: b64, apply: true, separate: marked('sep').map(Number), clearHomeroom: !!el('stNoRoom')?.checked, left, leftOn: day }); me.leaving = res.leaving; me.onLeave = res.onLeave; const text = `${res.applied}명을 반영했습니다.${res.left ? ` ${res.left}명은 ${later ? `${dayText(day)}부터 퇴직·전출로 바뀝니다.` : '퇴직·전출로 바꿨습니다.'} 업무분장과 담당 교실에 남은 이름을 바꿔 주세요.` : ''}`; await afterSave(res, text); el('stXlsxOut').innerHTML = `<p role="status"><b>${h(text)}</b></p>${sharedRooms()}${res.emptyGrants.length ? `<p><b>맡을 분이 없거나 곧 없어지는 권한이 있습니다.</b> ${h(res.emptyGrants.join(', '))}. 떠나셨거나 부서 이름이 바뀐 경우입니다. 아래에서 새로 정해 주세요.</p>` : ''}` + '<div class="ui-bar"><span>이제 시간표 만들기, CCTV 위치 보기 같은 일을 부장교사·부서·개인에게 맡길 수 있습니다.</span><button type="button" id="stGrants">권한 정하기</button></div>'; el('stGrants').onclick = () => window.CampusGrants.open(); });
    });
  }

  // ---------------------------------------------------------------- login
  let picked = null, roster = [];
  async function showLogin() {
    await loadSession();
    el('slError').textContent = '';
    el('slLogin').hidden = !!me.staff; el('slAccount').hidden = !me.staff;
    el('slTitle').textContent = me.staff ? '내 계정' : '교직원 로그인';
    // 서버에 프로그램이 있고 Windows PC일 때만 보입니다(tray.js가 확인). 「다시 묻지 않기」를 골랐어도 여기서는 열 수 있습니다.
    el('slTray').hidden = el('slTrayOpen').hidden = !(window.CampusTrayInfo?.available && window.CampusTrayInfo.windowsPc);
    if (me.staff) el('slMe').textContent = `${me.staff.name} 선생님(${me.staff.dept || '부서 미지정'})으로 로그인했습니다.`;
    else {
      if (!me.initialPasswordSet) el('slError').textContent = '아직 관리자가 초기 비밀번호를 정하지 않았습니다. 처음 등록은 그 뒤에 할 수 있습니다.';
      try { roster = (await api('/names')).staff; } catch (e) { el('slError').textContent = e.message; roster = []; }
      picked = null; el('slSearch').value = ''; el('slPassword').value = ''; el('slNew').hidden = true; drawPick();
    }
    el('staffLoginDialog').showModal(); (me.staff ? el('slLogout') : el('slSearch')).focus();
  }
  function drawPick() {
    const q = el('slSearch').value.trim(), dup = {};
    for (const s of roster) dup[s.name] = (dup[s.name] || 0) + 1;
    const hits = q ? roster.filter(s => s.name.includes(q)).sort((a, b) => ko(a.name, b.name)).slice(0, 30) : [];
    el('slPick').innerHTML = hits.map(s => `<button type="button" data-pick="${h(s.id)}" class="${picked?.id === s.id ? 'on' : ''}">${h(s.name)} <span class="st-muted">${h([s.subject, s.dept].filter(Boolean).join(' · '))}${dup[s.name] > 1 ? ' · 동명이인' : ''}</span></button>`).join('') || (q ? '<p class="st-muted" style="padding:8px 12px">찾는 이름이 없습니다. 관리자에게 명렬 등록을 요청하세요.</p>' : '');
  }
  el('slSearch').oninput = () => { picked = null; drawPick(); };
  el('slPick').onclick = e => { const b = e.target.closest('[data-pick]'); if (!b) return; picked = roster.find(s => s.id === b.dataset.pick); el('slNew').hidden = true; drawPick(); el('slPassword').focus(); };
  el('slForm').onsubmit = async e => {
    e.preventDefault(); el('slError').textContent = '';
    if (!picked) return el('slError').textContent = '먼저 이름을 검색해 본인을 고르세요.';
    const body = { staffId: picked.id, password: el('slPassword').value };
    if (!el('slNew').hidden) {
      if (el('slNew1').value !== el('slNew2').value) return el('slError').textContent = '새 비밀번호 두 칸이 서로 다릅니다.';
      body.newPassword = el('slNew1').value;
    }
    el('slSubmit').disabled = true;
    try {
      const res = await api('/login', body, '');
      if (res.needNewPassword) { el('slNew').hidden = false; el('slSubmit').textContent = '등록하고 로그인'; el('slNew1').focus(); return; }
      el('slNew1').value = el('slNew2').value = el('slPassword').value = ''; el('slSubmit').textContent = '로그인';
      await loadSession(); el('staffLoginDialog').close(); priv = {};
      window.dispatchEvent(new Event('campus-staff-login'));
      if (typeof toast === 'function') toast(`${me.staff.name} 선생님, 환영합니다.`);
      if (el('staffDialog').open) render();
    } catch (x) { el('slError').textContent = x.message; } finally { el('slSubmit').disabled = false; }
  };
  el('slLogout').onclick = async () => {
    try { await staffApi('/logout', {}); } catch { }
    window.dispatchEvent(new Event('campus-staff-logout'));
    await loadSession(); priv = {}; el('staffLoginDialog').close(); if (el('staffDialog').open) render();
    if (typeof toast === 'function') toast('로그아웃했습니다.');
  };
  el('slPwForm').onsubmit = async e => {
    e.preventDefault(); el('slError').textContent = '';
    try { await staffApi('/password', { currentPassword: el('slCur').value, newPassword: el('slNext').value }); el('slCur').value = el('slNext').value = ''; el('slError').textContent = '비밀번호를 바꿨습니다.'; }
    catch (x) { el('slError').textContent = x.message; }
  };
  el('slTrayOpen').onclick = () => { el('staffLoginDialog').close(); window.CampusTrayInfo.open(); };
  loginBtn.onclick = showLogin;

  // ---------------------------------------------------------------- seat card in the room plan (called by devices-map.js)
  async function seatPanel(dialog, seat, admin, markDirty) {
    let box = dialog.querySelector('#rpStaff');
    if (!box) { box = document.createElement('div'); box.id = 'rpStaff'; (dialog.querySelector('#rpSeatForm') || dialog.lastElementChild).after(box); }
    if (!seat) { box.innerHTML = ''; return; }
    if (!data) { try { await load(); } catch { return; } }
    let s = staffById(seat.staffId);
    const sameName = !s && seat.name ? activeStaff().filter(x => x.name === seat.name) : [];
    if (!s && sameName.length === 1) s = sameName[0];
    const contacts = signedIn() ? await loadPrivate('contacts') : null;
    box.innerHTML = (s ? staffCard(s, contacts) + (!seat.staffId && admin ? '<p class="st-muted">이름이 같아서 보여 주는 카드입니다. 아래에서 교직원을 연결하면 동명이인과 섞이지 않습니다.</p>' : '')
      : seat.name ? `<p class="st-muted">'${h(seat.name)}'과(와) 연결된 교직원 정보가 없습니다.</p>` : '') +
      (admin ? `<label>교직원 연결<select id="rpStaffPick"><option value="">(연결 안 함)</option>${activeStaff().sort((a, b) => ko(a.name, b.name)).map(x => `<option value="${h(x.id)}" ${x.id === seat.staffId ? 'selected' : ''}>${h(staffLabel(x))}</option>`).join('')}</select></label>` : '');
    const pick = box.querySelector('#rpStaffPick');
    if (pick) pick.onchange = () => { seat.staffId = pick.value || undefined; const x = staffById(pick.value); if (x) seat.name = x.name; markDirty(); };
  }

  window.CampusStaff = { open, seatPanel, reload: load, soon: () => (me.staff && me.soon) || 0, duty: id => data?.duties.find(d => d.id === id)?.title };
  loadSession();
  load().catch(() => {});
})();
