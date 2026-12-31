'use strict';
// 첫 화면(홈)·관리 화면·학교 설정.
// 다른 화면 파일은 고치지 않고, 이미 있는 단추와 설정 칸을 새 자리로 옮겨 씁니다.
// 학교마다 쓰는 기능이 달라서, 「사용할 기능」(서버 settings의 features)에 따라 메뉴·타일을 숨깁니다.
(function () {
  const el = id => document.getElementById(id);
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const body = document.body;
  const isAdmin = () => body.classList.contains('is-admin');
  const adminOnly = () => isAdmin() && !body.classList.contains('has-staff');   // 관리자만 로그인(교직원 로그인 없음)
  const say = msg => (typeof toast === 'function' ? toast(msg) : alert(msg));
  const later = fn => setTimeout(fn, 60);
  const camList = () => (typeof cameras !== 'undefined' && Array.isArray(cameras) ? cameras : []);
  const redraw = () => { try { if (typeof draw === 'function') draw(); } catch { /* 지도 다시 그리기 실패는 무시합니다 */ } };

  let features = { reminders: 'on', seats: 'on', staff: 'on', printers: 'on', assets: 'on', cctv: 'staff', minimum: 'off' };
  let staffData = null, printers = [], assets = [], seatRooms = {}, pcWaiting = 0;
  let view = 'home', today = null;

  // ---------------------------------------------------------------- styles
  document.head.insertAdjacentHTML('beforeend', `<style>
  body.view-home main>*:not(#homeView):not(dialog):not(#connectionNotice):not(#saveRecovery):not(footer),
  body.view-admin main>*:not(#adminView):not(dialog):not(#connectionNotice):not(#saveRecovery):not(footer){display:none!important}
  body:not(.view-home) #homeView,body:not(.view-admin) #adminView,body:not(.view-map) #mapSideTools{display:none}
  body:not(.edit-mode) .edit-tools{display:none!important}
  #editModeToggle[aria-pressed=true]{background:#fef3c7;border-color:#f59e0b;color:#92400e;font-weight:600}
  body.no-staff :is(#staffNav,#staffLoginButton,[data-feature=staff]),
  body.no-timetable :is(#timetableNav,#hoursNav,#minimumNav,#makerNav,[data-feature=timetable]),
  body.no-reminders :is(#remindersNav,[data-feature=reminders]),
  body.no-booking [data-feature=booking],
  body.no-faults [data-feature=faults],
  body:is(.no-loans,.no-assets) [data-feature=loans],
  body.no-proctor :is(#proctorNav,[data-feature=proctor]),
  body.no-minimum #minimumNav,
  body.no-duties :is(#dutiesNav,[data-feature=duties]),
  body.no-printers :is(#printerNav,[data-feature=printers]),
  body.no-assets :is(#assetNav,[data-feature=assets]),
  body.no-seats :is(.hm-seat,[data-feature=seats]),
  body.no-collect :is(#collectNav,[data-feature=collect]),
  body:not(.is-admin):not(.has-staff) :is(#trainingNav,#collectNav,#hoursNav,#minimumNav,#proctorNav,#dutiesNav),
  body.no-devlayer .hm-devlayer,
  body.no-cctv :is(#cameraNav,.stats,.list-section,#add,.hm-cctv,[data-feature=cctv],.viewer-footer>span:first-child){display:none!important}
  .hm-hero{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap;margin-bottom:18px}
  .hm-search{position:relative;margin-bottom:22px}
  .hm-search input{width:100%;box-sizing:border-box;font-size:16px;padding:15px 18px;border:1px solid #cbd5e1;border-radius:11px;background:white}
  #hmResults{position:absolute;z-index:20;left:0;right:0;top:calc(100% + 6px);background:white;border:1px solid var(--line);border-radius:11px;box-shadow:0 12px 40px #17365d22;max-height:420px;overflow:auto;padding:6px}
  #hmResults button{display:grid;grid-template-columns:86px 1fr;gap:10px;width:100%;border:0;text-align:left;padding:10px 12px;border-radius:8px}
  #hmResults button:hover,#hmResults button.on{background:#eff6ff}
  #hmResults small{color:var(--muted);display:block;margin-top:2px}.hm-kind{font-size:11px;color:#4e6c94;padding-top:2px}
  #hmResults p{margin:10px 12px;color:var(--muted)}
  .hm-card{background:white;border:1px solid var(--line);border-radius:11px;padding:18px 22px;margin-bottom:22px}
  .hm-card h2,.hm-h2{font-size:15px;margin:0 0 12px}.hm-card h2 small{color:var(--muted);font-weight:400;margin-left:6px}
  .hm-empty{color:var(--muted);margin:0;grid-column:1/-1;display:block!important}
  .layout{min-height:calc(100vh - 77px)}
  #hmTodo{border-color:#fcd34d;background:#fffbeb;color:#92400e}
  #settingsDialog{max-width:860px;width:92%}
  .hm-set{display:grid;grid-template-columns:212px 1fr;gap:22px;margin-top:16px;min-height:380px}
  #setMenu{display:flex;flex-direction:column;gap:4px;border-right:1px solid var(--line);padding-right:12px}
  #setMenu button{border:0;text-align:left;padding:10px 12px}#setMenu button.on{background:#e8f0ff;color:var(--accent);font-weight:600}
  .hm-set-body section>h3{margin:0 0 8px;font-size:16px}.hm-set-body section>p.hm-lead{color:var(--muted);margin:0 0 12px}
  .hm-feat{display:grid;grid-template-columns:1fr auto;align-items:center;gap:12px;padding:12px 0;border-top:1px solid #f1f5f9}
  .hm-feat:first-of-type{border-top:0}.hm-feat small{display:block;color:var(--muted);margin-top:3px}
  .hm-feat input[type=checkbox]{width:20px;height:20px;margin:0}.hm-feat select{margin:0}
  .hm-set-body section>*:is(button,select){margin:6px 6px 0 0}
  .hm-set-body #viewLockBox,.hm-set-body #updateBox{background:none!important;border:0!important;padding:0!important;margin:0!important}
  .hm-set-body #viewLockBox>strong:first-child,.hm-set-body #updateBox>strong{display:none}
  .hm-set-body #jsonFile{display:none!important}
  .hm-set-body section>strong{display:block;margin-top:18px}
  .hm-set-body label>input[type=checkbox]{display:inline-block;width:auto;margin:0 6px 0 0;vertical-align:middle}
  .hm-names{list-style:none;margin:0 0 12px;padding:0}.hm-names li{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:10px 0;border-top:1px solid #f1f5f9;overflow-wrap:anywhere}
  .hm-names small{display:block;color:var(--muted);margin-top:3px}.hm-how{padding-left:18px;line-height:1.7;font-size:13px;color:#475569}
  #setStatus:empty{display:none}#setStatus{background:#f8fafc;border-radius:7px;padding:8px 12px}
  @media(max-width:700px){.hm-set{grid-template-columns:1fr}#setMenu{flex-direction:row;flex-wrap:wrap;border-right:0;padding-right:0}}
  </style>`);

  // ---------------------------------------------------------------- sidebar: 메뉴 다시 배치
  const sidebar = document.querySelector('.sidebar');
  const navTitle = sidebar.querySelector('.nav-title');
  const mkNav = (id, text, attrs = '') => { navTitle.insertAdjacentHTML('afterend', `<button class="nav" id="${id}" ${attrs}>${text}</button>`); return el(id); };
  // 지도 전용 칸(공간 선택·표시 레이어)은 지도 화면에서만 보입니다.
  const mapTools = document.createElement('div'); mapTools.id = 'mapSideTools';
  const firstTool = sidebar.querySelector('.section-title');
  if (firstTool) {
    firstTool.before(mapTools);
    let n = mapTools.nextSibling;
    while (n && !(n.classList && n.classList.contains('sidebar-bottom'))) { const next = n.nextSibling; mapTools.append(n); n = next; }
  }
  // 휴대폰에서는 접어 두어 지도가 바로 보이게 합니다. 넓은 화면에서는 이 단추가 없습니다.
  mapTools.insertAdjacentHTML('afterbegin', '<button type="button" id="mapToolsAll" aria-expanded="false">건물·표시 고르기</button>');
  const spreadTools = on => { mapTools.classList.toggle('open', on); el('mapToolsAll').setAttribute('aria-expanded', String(on)); };
  const seatFind = () => el('seatSearch')?.focus();
  el('mapToolsAll').onclick = () => spreadTools(!mapTools.classList.contains('open'));
  ['markers', 'coverage', 'numbers'].forEach(id => el(id)?.closest('label')?.classList.add('hm-cctv'));
  ['seatLayerToggle', 'seatSearch'].forEach(id => el(id)?.closest('label')?.classList.add('hm-seat'));
  el('dvLayerToggle')?.closest('label')?.classList.add('hm-devlayer');
  el('sceneNav').textContent = '학교 지도';
  const homeNav = mkNav('homeNav', '홈');
  const order = ['homeNav', 'sceneNav', 'staffNav', 'printerNav', 'assetNav', 'cameraNav', 'planNav', 'sourceNav'].map(el).filter(Boolean);
  let after = navTitle; order.forEach(b => { after.after(b); after = b; });
  after.insertAdjacentHTML('afterend', `<div class="section-title" data-admin-only>관리</div>
    <button class="nav" id="adminNav" data-admin-only>관리 화면</button>
    <button class="nav" id="settingsNav" data-admin-only>학교 설정</button>`);

  // ---------------------------------------------------------------- main: 홈·관리 화면 자리
  const main = document.querySelector('main');
  main.insertAdjacentHTML('afterbegin', `
  <section id="homeView" aria-label="홈">
    <div class="hm-hero"><div><h1 id="hmDate"></h1><p id="hmNow"></p></div>
      <div class="hm-hero-acts"><button id="hmTodo" data-admin-only hidden>확인할 것 <b id="hmTodoCount">0</b>개</button><button type="button" class="ui-link" id="hmTidy" hidden>홈 정리</button><button type="button" class="ui-link" data-guide>화면 길라잡이</button></div></div>
    <section class="hm-card" id="hmToday" data-feature="timetable"></section>
    <div class="hm-search"><input id="hmSearch" type="search" autocomplete="off" aria-label="통합 검색" aria-controls="hmResults"
      placeholder="선생님, 내선, 교실, 프린터, 기기 찾기"><kbd aria-hidden="true" title="/ 키를 누르면 바로 찾을 수 있습니다">/</kbd><div id="hmResults" role="listbox" hidden></div></div>
    <nav class="hm-links" id="hmLinks" aria-label="바로 가기"></nav>
    <div class="hm-cols" id="hmCols">
      <div class="hm-main" id="hmMain"><section class="hm-card" id="hmDeadlines" data-feature="reminders"></section>
        <section class="hm-card hm-alerts" id="hmAlerts" hidden></section></div>
      <div class="hm-side" id="hmSide"><section class="hm-card" id="hmPlan" data-feature="staff"><h2>학교 일정<small id="hmEventsNote"></small></h2><ul id="hmEvents"></ul></section></div>
    </div>
  </section>
  <section id="adminView" aria-label="관리 화면">
    <div class="hm-hero"><div><h1>관리 화면</h1><p>지금 손볼 것과 자주 하는 편집을 모았습니다.</p></div>
      <button class="primary" id="adSettings">학교 설정</button></div>
    <section class="hm-card"><h2>확인할 것</h2><div id="adTodo"></div></section>
    <section class="hm-card"><h2>자주 하는 편집</h2><div class="ad-quick" id="adQuick"></div></section>
  </section>`);

  // 지도 화면 위 「편집 모드」 단추 하나로 관리자 편집 단추를 모읍니다.
  el('panView')?.insertAdjacentHTML('beforebegin', '<button data-admin-only id="editModeToggle" aria-pressed="false" title="관리자 편집 단추 보이기">편집 모드</button>');
  function setEdit(on) {
    on = !!on && isAdmin();
    body.classList.toggle('edit-mode', on);
    el('editModeToggle')?.setAttribute('aria-pressed', String(on));
  }
  el('editModeToggle').onclick = () => setEdit(!body.classList.contains('edit-mode'));

  // 「보기 설정」은 펼침 상자입니다. 바깥을 누르거나 Esc를 누르면 접습니다.
  const pop = el('bar3d');
  document.addEventListener('pointerdown', e => { if (pop?.open && !pop.contains(e.target)) pop.open = false; }, true);
  document.addEventListener('keydown', e => { if (e.key !== 'Escape' || !pop?.open) return; e.preventDefault(); e.stopPropagation(); pop.open = false; pop.querySelector('summary').focus(); }, true);

  // ---------------------------------------------------------------- 화면 전환 (#home · #map · #admin)
  const VIEWS = { home: 'homeNav', map: 'sceneNav', admin: 'adminNav' };
  // 「CCTV 목록」(#cctv)은 지도 화면 아래쪽 표입니다. 같은 화면이지만 메뉴와 주소는 따로 표시합니다.
  let atList = false;
  const listNode = document.querySelector('.list-section');
  const toList = () => later(() => Element.prototype.scrollIntoView.call(listNode, { block: 'start' }));
  function apply(v, stay) {
    const wasList = atList; atList = v === 'cctv' && on('cctv');
    if (v === 'cctv') { v = atList ? 'map' : 'home'; if (atList && !(stay && wasList)) toList(); }
    if (window.CampusUI.has(v)) { window.CampusUI.go(v); if (window.CampusUI.current() === v || VIEWS[v]) return; v = view; }
    window.CampusUI.leave();
    if (!VIEWS[v]) v = 'home';
    if (v === 'admin' && !isAdmin()) v = 'home';
    view = v;
    Object.keys(VIEWS).forEach(k => body.classList.toggle('view-' + k, k === v));
    mark();
    if (v === 'map') redraw();
    if (v === 'home') { renderHome(); refreshData(); }
    if (v === 'admin') { renderAdmin(); refreshData(); loadPcs(); if (Date.now() - (loadBackup.at || 0) > 60000) { loadBackup.at = Date.now(); loadBackup(); } }
  }
  const mark = () => {
    document.querySelectorAll('.sidebar .nav').forEach(b => b.classList.toggle('active', b.id === (atList && view === 'map' ? 'cameraNav' : VIEWS[view])));
    window.CampusUI?.reveal();
  };
  // 기능 화면(시간표·기한 알림 등)이 열려 있으면 그대로 두고, 아니면 지금 화면을 다시 그립니다.
  const refreshView = () => { if (window.CampusUI.current()) window.CampusUI.tidy(); else apply(view === 'home' && ['#admin', '#cctv'].includes(location.hash) ? location.hash.slice(1) : atList ? 'cctv' : view, true); };   // 새로 고친 화면은 로그인 확인이 늦게 끝나 홈에서 기다립니다
  function show(v) {
    if (('#' + v) !== location.hash) window.history.pushState(null, '', '#' + v);
    apply(v);
  }
  window.addEventListener('popstate', () => apply(location.hash.slice(1)));
  window.addEventListener('hashchange', () => apply(location.hash.slice(1)));
  // 다른 화면이 지도·목록으로 스크롤하면(자리 찾기·위치 보기 등) 먼저 지도 화면으로 바꿉니다.
  ['.viewer', '.list-section'].forEach(sel => {
    const node = document.querySelector(sel); if (!node) return;
    node.scrollIntoView = function (...a) { if (sel === '.list-section') return show('cctv'); if (view !== 'map' || atList || window.CampusUI.current()) show('map'); return Element.prototype.scrollIntoView.apply(this, a); };
  });
  homeNav.onclick = () => show('home');
  el('sceneNav').onclick = () => { show('map'); window.scrollTo({ top: 0, behavior: 'smooth' }); };
  el('cameraNav').onclick = () => show('cctv');
  el('adminNav').onclick = () => show('admin');
  el('settingsNav').onclick = () => openSettings();
  el('adSettings').onclick = () => openSettings();
  el('hmTodo').onclick = () => show('admin');

  // ---------------------------------------------------------------- 사용할 기능
  function applyFeatures() {
    const f = features;
    body.classList.toggle('no-staff', f.staff === 'off');
    body.classList.toggle('no-timetable', f.timetable === 'off');
    body.classList.toggle('no-reminders', f.reminders === 'off');
    body.classList.toggle('no-booking', f.booking === 'off');
    body.classList.toggle('no-faults', f.faults === 'off');
    body.classList.toggle('no-loans', f.loans === 'off');
    body.classList.toggle('no-proctor', f.proctor === 'off');
    body.classList.toggle('no-duties', f.duties === 'off');
    body.classList.toggle('no-minimum', f.minimum !== 'on');
    body.classList.toggle('no-collect', f.collect === 'off');
    body.classList.toggle('no-printers', f.printers === 'off');
    body.classList.toggle('no-assets', f.assets === 'off');
    body.classList.toggle('no-seats', f.seats === 'off');
    body.classList.toggle('no-devlayer', f.printers === 'off' && f.assets === 'off');
    const hideCctv = !on('cctv');
    if (hideCctv !== body.classList.contains('no-cctv')) {
      body.classList.toggle('no-cctv', hideCctv);
      ['markers', 'coverage', 'numbers'].forEach(id => { if (el(id)) el(id).checked = !hideCctv; });
      redraw();
    }
    [['seatLayerToggle', f.seats === 'off'], ['dvLayerToggle', f.printers === 'off' && f.assets === 'off']].forEach(([id, off]) => {
      const box = el(id); if (!box || box.dataset.hmOff === String(off)) return;
      box.dataset.hmOff = String(off);
      if (off && box.checked) { box.checked = false; box.dispatchEvent(new Event('change')); }
      else if (!off && !box.checked) { box.checked = true; box.dispatchEvent(new Event('change')); }
    });
  }
  // CCTV는 서버도 같은 기준으로 자료를 보냅니다(features.py may_see_cameras).
  const on = k => features[k] !== 'off' && !(k === 'cctv' && !isAdmin() && (features.cctv === 'admin' || (features.cctv === 'staff' && !body.classList.contains('has-staff')) || (features.cctv === 'picked' && !(seesCameras && body.classList.contains('has-staff')))));
  let seesCameras = false;                    // 「권한을 받은 사람만」일 때 이 로그인이 볼 수 있는지(서버의 답)
  async function loadFeatures() {
    try { const r = await window.CampusAPI.request('/api/features'); features = r.features; seesCameras = r.seesCameras; } catch { /* 기본값(모두 사용)으로 둡니다 */ }
    applyFeatures(); refreshView();
  }

  // ---------------------------------------------------------------- data
  let loading = null;
  function refreshData() {
    if (loading) return loading;
    const get = p => window.CampusAPI.request(p).catch(() => null);
    loading = Promise.all([get('/api/staff/data'), get('/api/devices/printers'), get('/api/devices/assets'), get('/api/devices/seats')])
      .then(([s, p, a, seat]) => {
        if (s) staffData = s; if (p) printers = p.printers || []; if (a) assets = a.assets || []; if (seat) seatRooms = seat.rooms || {};
        if (view === 'home') renderHome(); if (view === 'admin') renderAdmin();
      }).finally(() => { setTimeout(() => { loading = null; }, 4000); });
    return loading;
  }
  const placed = d => typeof d.x === 'number' && typeof d.y === 'number' && typeof d.f === 'number';
  const camPlaced = c => Number.isFinite(c.x) && Number.isFinite(c.y);

  // ---------------------------------------------------------------- home
  const DAY = ['일', '월', '화', '수', '목', '금', '토'];
  const ymd = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const md = s => { const d = new Date(s + 'T00:00:00'); return isNaN(d) ? s : `${d.getMonth() + 1}월 ${d.getDate()}일(${DAY[d.getDay()]})`; };
  // 바로 가기로 고를 수 있는 것. 홈 정리(homeset.js)에서 고르지 않았으면 앞에서부터 여섯 개를 보입니다.
  function links() {
    const nav = (id, k, t, f) => ({ k, t, f, ok: el(id) && getComputedStyle(el(id)).display !== 'none' && !(adminOnly() && id === 'remindersNav'), go: () => el(id).click() });
    return [
      { k: 'tray', t: '알림 프로그램 받기', f: 'reminders', ok: !adminOnly() && window.CampusTrayInfo?.available && window.CampusTrayInfo.windowsPc, go: () => window.CampusTrayInfo.open() },
      { k: 'booking', t: '교실 예약', ok: window.CampusBookings?.usable(), go: () => window.CampusBookings.open() },
      { k: 'fault', t: '고장 신고', ok: window.CampusFaults?.usable(), go: () => window.CampusFaults.report() },
      { k: 'loan', t: '기기 빌리기', ok: window.CampusLoans?.canBorrow(), go: () => window.CampusLoans.borrow() },
      { k: 'seat', t: '선생님 자리 찾기', f: 'seats', ok: true, go: () => { show('map'); later(seatFind); } },
      nav('printerNav', 'printer', '프린터 연결', 'printers'), nav('staffNav', 'guide', '학교 생활 안내', 'staff'), nav('sceneNav', 'map', '학교 지도'), nav('timetableNav', 'timetable', '시간표', 'timetable'),
      nav('remindersNav', 'reminders', '기한 알림', 'reminders'), nav('collectNav', 'collect', '자료 취합', 'collect'), nav('trainingNav', 'training', '연수 이수증'), nav('proctorNav', 'proctor', '시험 감독', 'proctor'), nav('dutiesNav', 'duties', '당번표', 'duties'),
      nav('hoursNav', 'hours', '시수 점검', 'timetable'), nav('minimumNav', 'minimum', '최성보', 'minimum'), nav('assetNav', 'assets', '정보화기기', 'assets'),
      { k: 'faults', t: '고장 접수 목록', ok: window.CampusFaults?.usable(), go: () => window.CampusFaults.open() },
      { k: 'loans', t: '대여 목록', ok: window.CampusLoans?.usable(), go: () => window.CampusLoans.open() },
    ].filter(x => x.ok && (!x.f || on(x.f)));
  }
  function renderLinks() {
    const all = links(), mine = window.CampusHomeSet?.links(), list = mine ? mine.map(k => all.find(x => x.k === k)).filter(Boolean) : all.slice(0, 6);
    const html = list.map(x => `<button type="button" data-link="${x.k}">${h(x.t)}</button>`).join('');
    if (el('hmLinks').dataset.was !== html) { el('hmLinks').dataset.was = html; el('hmLinks').innerHTML = html; }     // 5초마다 다시 그려도 누르던 단추가 사라지지 않게
    el('hmLinks').hidden = !list.length;
    el('hmLinks').onclick = e => { const b = e.target.closest('[data-link]'); if (b) links().find(x => x.k === b.dataset.link)?.go(); };
  }
  function renderHome() {
    el('hmDate').textContent = new Date().toLocaleDateString('ko-KR', { month: 'long', day: 'numeric', weekday: 'long' });
    renderLinks(); renderNow();
    // 일정: 학교 생활 안내의 학사 일정. 2주 안 일정을 먼저, 없으면 가장 가까운 다음 일정을 보여 줍니다.
    const today = ymd(new Date()), limit = ymd(new Date(Date.now() + 14 * 864e5));
    const ahead = (staffData?.events || []).filter(e => e.start && (e.end || e.start) >= today).sort((a, b) => a.start.localeCompare(b.start));
    const soon = ahead.filter(e => e.start <= limit), ev = (soon.length ? soon : ahead).slice(0, 5);
    el('hmEventsNote').textContent = soon.length ? '오늘부터 2주' : ev.length ? '2주 안에는 없어 다음 일정을 보여 드립니다' : '';
    el('hmEvents').innerHTML = ev.map(e => `<li><span>${h(md(e.start).split('(')[0])}</span><span>${h(e.title)}<small>${h([`${DAY[new Date(e.start + 'T00:00:00').getDay()]}요일`, e.end && e.end !== e.start && `${md(e.end)}까지`, e.category].filter(Boolean).join(' · '))}</small></span></li>`).join('')
      || `<li class="hm-empty">등록된 앞으로의 일정이 없습니다.${isAdmin() ? ' 일정은 「학교 생활 안내」의 학사 일정에서 넣을 수 있습니다.' : ''}</li>`;
    window.CampusHomeSet?.settle();
    renderToday();
    const n = todos().length;
    el('hmTodo').hidden = !isAdmin() || !n; el('hmTodoCount').textContent = n;
  }

  // 오늘 내 수업: 시간표에서 받아 5분마다 새로 봅니다.
  let todayAt = 0;
  function renderToday(force) {
    const box = el('hmToday');
    if (!on('timetable') || !window.CampusTimetable) return;
    if (force || Date.now() - todayAt > 300000) {
      todayAt = Date.now();
      window.CampusTimetable.today(force).then(t => { today = t; paintToday(); }).catch(() => { today = { state: 'error' }; todayAt = 0; paintToday(); });
    }
    if (!box.innerHTML) paintToday();
  }
  const clock = () => { const d = new Date(); return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; };
  // 제목 아래 한 줄: 학교 이름, 오늘 수업 수와 다음 수업, 답할 교체 요청.
  function renderNow() {
    const t = today, out = [h((el('sceneSchoolName')?.textContent || '학교').trim())], swaps = window.CampusSwaps?.count?.() || 0, ready = window.CampusStaff?.soon?.() || 0;
    if (on('timetable') && t?.state === 'ok' && t.schoolDay) {
      const next = t.rows.find(r => r.time && r.time > clock());
      out.push(t.rows.length ? `오늘 수업 ${t.rows.length}시간` : '오늘은 수업이 없습니다');
      if (over(t)) out[out.length - 1] += t.rows.length ? ' 마침' : '';
      if (next) out.push(`다음은 ${next.p}교시(${h(next.time)}) ${h(`${next.classes} ${next.subjects}`.trim())}`);
    }
    const html = out.join(' · ') + (swaps ? `<span class="hm-sep"> · </span><button type="button" class="ui-link" data-hm-swaps>답하거나 승인할 교체 요청 ${swaps}건</button>` : '')
      + (ready ? `<span class="hm-sep"> · </span><button type="button" class="ui-link" data-hm-ready>챙길 준비와 연수 ${ready}건</button>` : '');
    if (el('hmNow').dataset.was !== html) { el('hmNow').dataset.was = html; el('hmNow').innerHTML = html; }
    // 시간표 띠에서 지난 교시는 흐리게, 지금 교시는 굵은 줄로. 끝나는 시각은 모르므로 다음 교시가 시작할 때 넘어갑니다.
    const times = t?.times || [], at = times.filter(x => x && x <= clock()).length;
    document.querySelectorAll('#hmToday:not([data-ahead="1"]) .hm-day li').forEach(li => { const p = +li.dataset.p; li.classList.toggle('past', p < at); li.classList.toggle('now', p === at && (!!times[p] || clock() < plus(times[p - 1], 60))); });
  }
  const plus = (time, min) => { const [a, b] = time.split(':').map(Number), n = a * 60 + b + min; return `${String(Math.floor(n / 60)).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}`; };
  function dayStrip(t) {
    const last = Math.max(t.total || 0, ...t.rows.map(r => r.p), ...t.gone.map(g => g.p));
    return `<ol class="hm-day" style="--periods:${last}">${Array.from({ length: last }, (_, i) => i + 1).map(p => {
      const r = t.rows.find(x => x.p === p), g = t.gone.find(x => x.p === p), head = `<small>${p}교시${t.times?.[p - 1] ? ` ${h(t.times[p - 1])}` : ''}</small>`;
      return `<li data-p="${p}" class="${r ? 'own' : g ? 'gone' : 'free'}">${head}${r ? `<b>${h(r.classes || '전체')} ${h(r.subjects)}</b><span>${h(r.room)}${r.swapped ? `${r.room ? ' · ' : ''}<em>교체</em>` : ''}</span>`
        : g ? `<b>${h(g.c)} ${h(g.s)}</b><span>${h(g.to)} 선생님이 대신</span>` : ''}</li>`; }).join('')}</ol>`;
  }
  // 수업이 없는 요일이거나 오늘 마지막 수업이 끝났으면(시작하고 한 시간 뒤) 다음 수업일을 보여 줍니다.
  const over = t => { const last = t?.state === 'ok' && t.schoolDay ? t.rows.at(-1) : null; return t?.state === 'ok' && (!t.schoolDay || !!last?.time && clock() >= plus(last.time, 60)); };
  function paintToday() {
    const ahead = over(today) ? today.next : null;
    const t = today, box = el('hmToday'), note = text => `<p class="hm-empty">${text}</p>`, out = t && (t.state === 'signin' || t.state === 'hidden');
    // 로그인 전 안내는 「할 일」 칸이 이미 하고, 관리자 로그인에는 자기 수업이 없습니다.
    box.hidden = !!out && (adminOnly() || on('reminders'));
    const inside = !t ? note('불러오는 중…')
      : t.state === 'none' ? note(t.from ? `${t.from}부터 쓰는 시간표가 있습니다. 「시간표」에서 미리 볼 수 있습니다.` : '아직 확정된 시간표가 없습니다.')
      : out ? note('교직원 로그인을 하면 오늘 수업이 보입니다.') + '<button type="button" data-hm-login>교직원 로그인</button>'
      : t.state === 'nolessons' ? note('확정된 시간표에 선생님 수업이 없습니다.')
      : t.state === 'error' ? note('시간표를 불러오지 못했습니다. 잠시 뒤 다시 열어 주세요.')
      : ahead ? (t.off ? note(`오늘은 쉬는 날입니다(${h(t.off)}).`) : '') + dayStrip(ahead)
      : t.off ? note(`오늘은 쉬는 날입니다(${h(t.off)}).`)
      : !t.schoolDay ? note('오늘은 수업이 없는 요일입니다.')
      : t.rows.length || t.gone.length ? dayStrip(t) : note('오늘은 수업이 없습니다.');
    box.innerHTML = `<h2>${ahead ? h(`${+ahead.date.slice(5, 7)}월 ${+ahead.date.slice(8)}일 ${'일월화수목금토'[new Date(ahead.date + 'T00:00').getDay()]}요일 내 수업`) : '오늘 내 수업'}${t?.state === 'ok' ? `<small>${h(t.name)} 선생님${t.live ? '' : ' (이 PC에서 마지막으로 로그인)'}</small><span class="ui-fill"></span><button type="button" class="ui-link" data-hm-week>이번 주 시간표</button>` : ''}</h2>${inside}`;
    box.dataset.ahead = ahead ? '1' : '';
    renderNow(); window.CampusHomeSet?.settle();
  }
  el('homeView').addEventListener('click', e => {
    if (e.target.closest('[data-hm-week]')) window.CampusTimetable?.open();
    else if (e.target.closest('[data-hm-ready]')) window.CampusStaff.open('onboarding');
    else if (e.target.closest('[data-hm-swaps]')) window.CampusTimetable?.open('swap');
  });
  // 어디서든 /를 누르면 찾기로 갑니다. 글을 쓰는 중이거나 창이 열려 있으면 그대로 둡니다.
  document.addEventListener('keydown', e => {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || view !== 'home' || window.CampusUI.current() || document.querySelector('dialog:modal') || e.target.closest?.('input,textarea,select,[contenteditable]')) return;
    e.preventDefault(); el('hmSearch').focus();
  });
  window.addEventListener('campus-staff-marked', () => view === 'home' && renderNow());
  window.addEventListener('campus-staff-session', () => { if (view === 'home') renderHome(); renderToday(true); });
  window.addEventListener('campus-staff-logout', () => renderToday(true));

  document.addEventListener('click', e => { if (e.target.closest('[data-hm-login]')) el('staffLoginButton')?.click(); });

  // ---------------------------------------------------------------- 통합 검색
  function searchIndex() {
    const out = [];
    if (on('staff') && staffData) {
      staffData.staff.filter(s => s.active !== false).forEach(s => out.push({ k: '교직원', t: `${s.name} ${s.position || ''}`, d: [s.dept, s.extension && '내선 ' + s.extension, s.workplace].filter(Boolean).join(' · '),
        q: [s.name, s.dept, s.subject, s.extension, s.workplace, s.homeroom].join(' '), go: () => openStaff(s) }));
    }
    out.push(...window.CampusRooms.searchItems(on('staff') && staffData?.rooms || []));
    if (on('printers')) printers.forEach(p => out.push({ k: '프린터', t: p.name, d: [p.model, p.room, p.ip].filter(Boolean).join(' · '), q: [p.name, p.model, p.room, p.ip, p.note].join(' '), go: () => window.CampusPrinters?.open(p.id) }));
    if (on('assets')) assets.forEach(a => out.push({ k: '정보화기기', t: a.name, d: [a.kind, a.serial].filter(Boolean).join(' · '), q: [a.name, a.kind, a.serial, a.note].join(' '),
      go: () => (placed(a) && window.CampusDeviceMap ? window.CampusDeviceMap.locate(a) : el('assetNav')?.click()) }));
    if (on('cctv')) camList().forEach(c => out.push({ k: 'CCTV', t: `${c.number ?? ''}번 ${c.name || ''}`, d: [c.monitor, c.status].filter(Boolean).join(' · '), q: [c.number, c.name, c.monitor, c.note].join(' '), go: () => findCamera(c) }));
    if (on('timetable')) (window.CampusTimetable?.searchItems?.() || []).forEach(x => out.push(x));
    [['기한 알림', 'remindersNav', 'reminders'], ['연수 이수증', 'trainingNav'], ['자료 취합', 'collectNav', 'collect'], ['학교 지도', 'sceneNav'], ['학교 생활 안내', 'staffNav', 'staff'], ['시간표', 'timetableNav', 'timetable'], ['시수 점검', 'hoursNav', 'timetable'], ['최성보', 'minimumNav', 'minimum'], ['시험 감독', 'proctorNav', 'proctor'], ['당번표', 'dutiesNav', 'duties'], ['프린터', 'printerNav', 'printers'], ['정보화기기·보관', 'assetNav', 'assets'],
      ['CCTV 목록', 'cameraNav', 'cctv'], ['학교 도면 원본', 'planNav'], ['자료 기준 및 확인사항', 'sourceNav']]
      .filter(([, id, f]) => el(id) && (!f || on(f)) && getComputedStyle(el(id)).display !== 'none' && !(adminOnly() && id === 'remindersNav')).forEach(([t, id]) => out.push({ k: '메뉴', t, d: '', q: t, go: () => el(id).click() }));
    if (window.CampusBookings?.usable()) out.push({ k: '메뉴', t: '특별실 예약', d: '교실별 빈 교시와 내 예약', q: '특별실 예약 교실 빌리기 빈 교실', go: () => window.CampusBookings.open() });
    if (window.CampusFaults?.usable()) out.push({ k: '메뉴', t: '기기 고장 신고', d: '고장 신고하기', q: '기기 고장 신고 수리 접수 기사', go: () => window.CampusFaults.report() }, { k: '메뉴', t: '고장 접수 목록', d: '진행 중인 접수와 끝난 접수', q: '고장 접수 목록 수리 기사', go: () => window.CampusFaults.open() });
    if (window.CampusLoans?.usable()) out.push(...window.CampusLoans.searchItems());
    if (isAdmin()) [['학교 설정', () => openSettings()], ['관리 화면', () => show('admin')]].forEach(([t, go]) => out.push({ k: '메뉴', t, d: '', q: t + ' 설정 관리', go }));
    return out;
  }
  function openStaff(s) {
    const hasSeat = Object.values(seatRooms).some(list => list.some(x => x.staffId === s.id));
    if (on('seats') && hasSeat && window.CampusDeviceMap?.findStaffSeat) { show('map'); return later(() => window.CampusDeviceMap.findStaffSeat(s.id, s.name)); }
    window.CampusStaff?.open('staff');
  }
  function findCamera(c) {
    show('map');
    later(() => {
      const box = el('search'); if (box) { box.value = String(c.number ?? c.name ?? ''); box.dispatchEvent(new Event('input')); }
      document.querySelector('.list-section').scrollIntoView({ behavior: 'smooth' });
    });
  }
  let hits = [], pick = 0;
  function runSearch() {
    const words = el('hmSearch').value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const box = el('hmResults');
    if (!words.length) { box.hidden = true; return; }
    hits = searchIndex().filter(x => words.every(w => String(x.q).toLowerCase().includes(w))).slice(0, 14); pick = 0;
    box.innerHTML = hits.map((x, k) => `<button role="option" data-hit="${k}" class="${k ? '' : 'on'}"><span class="hm-kind">${h(x.k)}</span><span>${h(x.t)}${x.d ? `<small>${h(x.d)}</small>` : ''}</span></button>`).join('')
      || '<p>찾는 항목이 없습니다. 이름의 일부만 넣어 보세요.</p>';
    box.hidden = false;
  }
  function choose(k) { const x = hits[k]; if (!x) return; el('hmResults').hidden = true; x.go(); }
  el('hmSearch').addEventListener('focus', () => { refreshData(); });
  el('hmSearch').addEventListener('input', runSearch);
  el('hmSearch').addEventListener('keydown', e => {
    const box = el('hmResults'); if (box.hidden) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault(); if (!hits.length) return;
      pick = (pick + (e.key === 'ArrowDown' ? 1 : hits.length - 1)) % hits.length;
      box.querySelectorAll('[data-hit]').forEach(b => b.classList.toggle('on', +b.dataset.hit === pick));
    } else if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); choose(pick); } else if (e.key === 'Escape') box.hidden = true;
  });
  el('hmResults').onclick = e => { const b = e.target.closest('[data-hit]'); if (b) choose(+b.dataset.hit); };
  document.addEventListener('click', e => { if (!e.target.closest('.hm-search')) el('hmResults').hidden = true; });

  // ---------------------------------------------------------------- 관리 화면
  function editOn(buttonId) {
    show('map'); setEdit(true);
    if (buttonId) later(() => { const b = el(buttonId); if (b && !b.disabled) b.click(); else if (b && !(buttonId === 'editLayout' && ['layoutPanel', 'solidPanel'].some(id => !el(id).hidden))) say('지금은 이 편집을 시작할 수 없습니다. 진행 중인 편집을 먼저 저장하거나 취소하세요.'); });
  }
  function cameraFilter(field, value) {
    show('map'); setEdit(true);
    later(() => {
      const s = el(field); if (s) { s.value = value; s.dispatchEvent(new Event('change')); }
      document.querySelector('.list-section').scrollIntoView({ behavior: 'smooth' });
    });
  }
  function todos() {
    const out = [], cams = camList();
    if (backupInfo && !backupInfo.running && (backupInfo.last?.ok === false || backupInfo.last?.missingCount)) out.push({ t: backupInfo.last.ok === false ? '서버 백업이 실패했습니다' : `백업에 담지 못한 이수증·취합 파일 ${backupInfo.last.missingCount}개`,
      d: backupInfo.last.ok === false ? backupInfo.last.error : '저장 폴더에서 파일을 찾지 못했습니다. 폴더를 옮기거나 지웠는지 확인해 주세요.', go: () => openSettings('backup') });
    if (features.cctv === 'all') out.push({ t: 'CCTV 위치가 로그인 없이 보입니다', d: '학교 네트워크에 연결된 누구나 볼 수 있습니다. 교직원만 보게 바꿀 수 있습니다.', go: () => openSettings('features') });
    if (window.CampusTimetable?.isPublic?.()) out.push({ t: '선생님별 시간표가 로그인 없이 보입니다', d: '학교 설정의 「시간표」에서 교직원만 보게 바꿀 수 있습니다.', go: () => { openSettings(); el('setMenu').querySelector('[data-sec="timetable"]')?.click(); } });
    if (features.cctv !== 'off') {
      const un = cams.filter(c => !camPlaced(c)).length;
      if (un) out.push({ t: `위치를 정하지 않은 CCTV ${un}대`, d: '지도에 놓아야 위치가 보입니다.', go: () => cameraFilter('positionFilter', '미배치') });
      const chk = cams.filter(c => c.status === '점검 필요').length, bad = cams.filter(c => c.status === '미작동').length;
      if (chk) out.push({ t: `점검이 필요한 CCTV ${chk}대`, d: '작동 상태가 「점검 필요」입니다.', go: () => cameraFilter('statusFilter', '점검 필요') });
      if (bad) out.push({ t: `작동하지 않는 CCTV ${bad}대`, d: '작동 상태가 「미작동」입니다.', go: () => cameraFilter('statusFilter', '미작동') });
    }
    if (on('assets')) {
      if (pcWaiting) out.push({ t: `확인할 PC 등록 ${pcWaiting}대`, d: '선생님이 등록한 PC 가운데 관리대장과 바로 맞지 않은 것입니다.', go: () => el('assetNav')?.click() });
      const nowhere = assets.filter(a => !placed(a)).length;
      if (nowhere) out.push({ t: `위치가 없는 정보화기기 ${nowhere}대`, d: '보관 장소나 지도 위치를 정해 주세요.', go: () => el('assetNav')?.click() });
      const broken = assets.filter(a => a.status === '점검 필요' || a.status === '고장').length;
      if (broken) out.push({ t: `점검·수리할 정보화기기 ${broken}대`, d: '상태가 「점검 필요」 또는 「고장」입니다.', go: () => el('assetNav')?.click() });
    }
    if (on('printers')) {
      const broken = printers.filter(p => p.status === '점검 필요' || p.status === '고장').length;
      if (broken) out.push({ t: `점검·수리할 프린터 ${broken}대`, d: '상태가 「점검 필요」 또는 「고장」입니다.', go: () => el('printerNav')?.click() });
    }
    if (on('staff') && staffData) {
      const notYet = staffData.staff.filter(s => s.active !== false && s.registered === false).length;
      if (notYet) out.push({ t: `교직원 로그인을 아직 만들지 않은 선생님 ${notYet}명`, d: '첫 로그인 안내를 다시 전해 주세요.', go: () => window.CampusStaff?.open('admin') });
    }
    const first = window.CampusHandover?.first();
    if (on('staff') && first) out.push({ t: '이번 2월 인수인계 알림 날짜를 정하지 않았습니다', d: `그대로 두면 ${first}에 처음 알립니다.`, go: () => window.CampusStaff?.open('duties') });
    return out;
  }
  function renderAdmin() {
    if (!isAdmin()) return;
    const list = todos();
    el('adTodo').innerHTML = list.length ? `<ul class="ui-rows">${list.map((x, k) => `<li class="ui-row wide"><div><b>${h(x.t)}</b><small>${h(x.d)}</small></div><button type="button" data-todo="${k}" aria-label="${h(x.t)} 고치기">고치기</button></li>`).join('')}</ul>`
      : '<p class="hm-empty">지금 확인할 것이 없습니다.</p>';
    el('adTodo').onclick = e => { const b = e.target.closest('[data-todo]'); if (b) list[+b.dataset.todo].go(); };
    const quick = [
      { g: '지도·도면', f: 'cctv', t: 'CCTV 등록', d: '지도에서 새 CCTV를 놓습니다.', go: () => editOn('add') },
      { g: '지도·도면', t: '건물 구조 편집', d: '건물·연결통로의 위치와 크기', go: () => editOn('editLayout') },
      { g: '지도·도면', t: '실내 편집', d: '층별 교실·공간 배치', go: () => editOn('editInterior') },
      { g: '지도·도면', t: '부지·외부 시설', d: '운동장·주차장 등 바깥 시설', go: () => editOn('editSite') },
      { g: '지도·도면', t: '도면 올리기·AI 초안', d: '원본 구조도 파일과 AI 구조도 초안', go: () => el('planNav').click() },
      { g: '시간표', f: 'timetable', t: '시간표 자동 만들기', d: '시수표로 겹치지 않는 시간표 초안 만들기', go: () => el('makerNav')?.click() },
      { g: '시간표', f: 'timetable', t: '학기말 시수 점검', d: '학급·과목별 시수와 수업일수 확인', go: () => el('hoursNav')?.click() },
      { g: '시간표', f: 'timetable', t: '시간표 가져오기', d: 'NEIS 엑셀 올리기, 겹침 확인, 확정', go: () => window.CampusTimetable?.open('manage') },
      { g: '자료·설정', f: 'staff', t: '학교 생활 안내 자료', d: '교직원·업무분장·가이드·학사 일정 편집', go: () => window.CampusStaff?.open('admin') },
      { g: '자료·설정', t: '연수 이수증 설정', d: '저장 폴더, 담당자 차단·해제, 감사 기록', go: () => window.CampusTraining?.open('admin') },
      { g: '자료·설정', t: '학교 설정', d: '사용할 기능, 학교 이름·교표, 비밀번호, 백업', go: () => openSettings() },
    ].filter(x => !x.f || features[x.f] !== 'off');
    el('adQuick').innerHTML = ['지도·도면', '시간표', '자료·설정'].map(g => [g, quick.map((x, k) => x.g !== g ? '' : `<li><button type="button" class="ui-link" data-quick="${k}">${h(x.t)}</button><small>${h(x.d)}</small></li>`).join('')])
      .filter(x => x[1]).map(([g, li]) => `<div><h3>${g}</h3><ul>${li}</ul></div>`).join('');
    el('adQuick').onclick = e => { const b = e.target.closest('[data-quick]'); if (b) quick[+b.dataset.quick].go(); };
  }

  // ---------------------------------------------------------------- 학교 설정 (흩어진 설정을 한 곳으로 옮깁니다)
  const FEAT = [
    ['reminders', '기한 알림', '선생님이 마감을 정하고, 고른 선생님들에게 다가올 때 알립니다. 선생님 PC용 트레이 프로그램도 함께 씁니다.'],
    ['seats', '선생님 자리', '지도에 선생님 자리를 표시하고 이름으로 찾습니다.'],
    ['staff', '학교 생활 안내', '교직원 연락처, 업무분장, 업무 가이드, 학사 일정, 교직원 로그인'],
    ['timetable', '시간표', '학급·교사·교실 시간표, NEIS 엑셀 가져오기·내보내기'],
    ['booking', '특별실 예약', '선생님이 과학실·체육관 같은 교실의 빈 교시를 예약합니다.'],
    ['faults', '기기 고장 접수', '선생님이 고장을 신고하고, 담당 선생님이나 학교 밖의 기사님이 처리 내용을 적습니다.'],
    ['loans', '기기 대여', '선생님이 보관 중인 노트북·태블릿 등을 날짜를 정해 빌립니다. 「정보화기기·보관」을 함께 켜야 씁니다.'],
    ['proctor', '시험 감독', '시험 날짜와 고사실을 넣으면 감독을 고르게 배정하고, 확정하면 선생님마다 자기 감독 시간을 알립니다.'],
    ['duties', '당번표', '급식 지도·교문 지도·주번을 선생님 누구나 만들어 고르게 나누고, 맡은 분끼리 바꾸고, 전날 알립니다.'],
    ['minimum', '최성보', '고등학교 최소 성취수준 보장지도. 학급·과목마다 결석을 몇 시간까지 할 수 있는지 세고, 챙길 날을 담당 선생님께 알립니다. 학생 정보는 넣지 않습니다. 「시간표」를 함께 켜야 씁니다.'],
    ['collect', '자료 취합', '선생님이 전달사항 확인·의견·파일·엑셀 표를 걷고, 마감 뒤 정한 날에 저절로 지웁니다. 꺼도 지우는 일은 계속합니다.'],
    ['printers', '프린터', '프린터 위치와 드라이버 안내'],
    ['assets', '정보화기기·보관', '노트북·태블릿 등 기기 목록과 위치'],
  ];
  document.body.insertAdjacentHTML('beforeend', `
  <dialog id="settingsDialog" aria-label="학교 설정"><div class="modal-title"><h2>학교 설정</h2><button type="button" class="close" id="setClose" aria-label="닫기">✕</button></div>
   <div class="hm-set"><nav id="setMenu" aria-label="설정 메뉴">
     <button data-sec="features" class="on">사용할 기능</button><button data-sec="brand">학교 이름·교표</button>
     <button data-sec="lock">조회 비밀번호·로그인 창</button><button data-sec="update">새 버전 알림</button>
     <button data-sec="address">접속 주소(서버 이름)</button>
     <button data-sec="backup">백업·복원</button><button data-sec="password">관리자 비밀번호</button></nav>
    <div class="hm-set-body">
     <section data-sec="features"><h3>사용할 기능</h3>
      <p class="hm-lead">우리 학교에서 쓰는 기능만 켜 두세요. 끈 기능은 메뉴와 홈 화면에서 빠지고, 저장된 자료는 지워지지 않아 다시 켜면 그대로 보입니다.</p>
      ${FEAT.map(([k, t, d]) => `<label class="hm-feat"><span><b>${t}</b><small>${d}</small></span><input type="checkbox" id="feat-${k}"></label>`).join('')}
      <label class="hm-feat"><span><b>CCTV</b><small>볼 수 없는 사람에게는 서버가 CCTV 위치 자료를 보내지 않습니다. 「모두에게」로 두면 학교 네트워크에 연결된 누구나 로그인 없이 봅니다.</small></span>
       <select id="feat-cctv"><option value="staff">교직원 로그인한 사람만</option><option value="all">모두에게 보이기</option><option value="picked">권한을 받은 사람만(「권한」에서 고르기)</option><option value="admin">관리자만 보기</option><option value="off">쓰지 않음</option></select></label>
      <button class="primary" id="featSave" type="button">사용할 기능 저장</button><p id="featMsg" role="status"></p></section>
     <section data-sec="brand" hidden><h3>학교 이름·교표</h3><p class="hm-lead">화면 왼쪽 위와 지도 아래에 보이는 학교 이름과 교표입니다.</p></section>
     <section data-sec="lock" hidden><h3>조회 비밀번호·첫 화면 로그인 창</h3></section>
     <section data-sec="update" hidden><h3>새 버전 알림</h3></section>
     <section data-sec="address" hidden><h3>접속 주소(서버 이름)</h3>
      <p class="hm-lead">IP 주소 대신 <b>학교현황판.home.arpa</b> 같은 이름으로 열 수 있게 합니다. 교내망에서만 쓰는 기능이며 인터넷에 공개하지 않습니다.</p>
      <ul id="snList" class="hm-names"></ul>
      <form id="snForm"><label>새 서버 이름<input id="snName" maxlength="253" autocomplete="off" placeholder="예: 학교현황판.home.arpa"></label><button class="primary" id="snAdd">이름 등록</button></form>
      <p id="snMsg" role="status"></p>
      <ul class="hm-how">
       <li><b>여기에 등록하는 것만으로는 접속되지 않습니다.</b> 학교 네트워크 담당자가 그 이름을 서버 컴퓨터의 IP 주소에 연결해야 합니다(교내 DNS, 또는 접속할 각 PC의 hosts 파일). 한글 이름은 아래 목록의 <code>xn--</code> 표기를 적어야 합니다.</li>
       <li id="snPort"></li>
       <li>학교가 소유한 도메인이나 <b>.home.arpa</b>로 끝나는 내부 전용 이름을 쓰세요. 남이 가진 인터넷 도메인과 같은 이름(.com 등)을 쓰면, 교내 연결이 안 된 PC에서는 엉뚱한 사이트가 열려 거기에 비밀번호를 넣을 수 있습니다.</li>
       <li>알림 프로그램(1.2.10부터)은 CampusView 화면에서 [복사]한 연결 글자를 그대로 붙여 넣는 것이 가장 쉽습니다. 주소 칸에 한글 이름을 직접 적어도 되지만 <b>:포트 번호</b>까지 적어야 합니다.</li>
       <li>교내(사설) 주소를 쓰는 PC만 이름으로 접속됩니다. 최초 관리자 등록은 계속 서버 컴퓨터의 localhost에서만 합니다.</li>
      </ul>
      <div class="sn-guide" id="snGuideBox">
       <h4>교직원에게 보낼 접속 안내문</h4>
       <p class="hm-lead">접속 주소와 처음 열 때·알림 프로그램을 받을 때 뜨는 경고 대처 순서를 평문으로 복사해 메신저나 공지에 붙여 넣을 수 있습니다.</p>
       <label>안내문에 넣을 접속 주소<input id="snGuideUrl" maxlength="253" autocomplete="off" placeholder="예: http://192.168.0.20:8766 또는 http://학교현황판.home.arpa:8766"></label>
       <p id="snGuideWarn" class="ui-note bad" role="status" hidden></p>
       <textarea id="snGuideText" rows="11" readonly aria-label="교직원 접속 안내문"></textarea>
       <div class="ui-bar"><button type="button" class="primary" id="snGuideCopy">접속 안내문 복사</button><span id="snGuideStatus" class="ui-note" role="status"></span></div>
      </div></section>
     <section data-sec="backup" hidden><h3>백업·복원</h3><div id="bkBox"><h4>서버 전체 백업</h4>
      <p class="hm-lead">교직원·시간표·기기·연수 이수증 PDF·취합 파일까지 모두 담습니다. 서버가 켜져 있으면 하루에 한 번 저절로 만듭니다.</p>
      <p id="bkLast" role="status">확인하는 중…</p><button type="button" id="bkNow">지금 백업하기</button>
      <p class="hm-lead">서버 컴퓨터의 <code id="bkFolder"></code> 폴더에 있습니다. 이 컴퓨터가 고장 나도 쓸 수 있도록 폴더 전체를 가끔 USB나 다른 PC에 복사해 두세요. 되돌릴 때는 시계 옆 CampusView 아이콘에서 [끄기]로 서버를 끈 뒤 <b>05-Restore.cmd</b>를 실행합니다.</p></div>
      <h4>지도 편집 자료</h4><p class="hm-lead">건물·실내·CCTV만 파일로 내려받거나 다시 불러옵니다.</p></section>
     <section data-sec="password" hidden><h3>관리자 비밀번호</h3></section>
    </div></div><p id="setStatus" role="status"></p></dialog>`);
  const sec = name => el('settingsDialog').querySelector(`section[data-sec="${name}"]`);
  // 학교 이름·교표: 원본 구조도 창에서 옮겨옵니다(저장 단추와 동작은 그대로).
  const brandHead = [...el('plan').querySelectorAll('h3')].find(x => x.textContent.includes('학교 이름'));
  if (brandHead && el('brandSave')) {
    let n = brandHead.nextSibling; const stop = el('brandSave');
    while (n) { const next = n.nextSibling; sec('brand').append(n); if (n === stop) break; n = next; }
    const hr = brandHead.nextElementSibling; brandHead.remove(); if (hr && hr.tagName === 'HR') hr.remove();
  }
  if (el('viewLockBox')) sec('lock').append(el('viewLockBox'));
  if (el('updateBox')) sec('update').append(el('updateBox'));
  // 백업·복원: 머리글의 백업 단추, 왼쪽의 불러오기 단추, 관리자 메뉴의 저장 이력을 한 곳에 둡니다.
  const backup = sec('backup');
  ['export', 'import', 'jsonFile'].forEach(id => { const n = el(id); if (n) { n.removeAttribute('data-admin-only'); backup.append(n); } });
  // [백업 데이터 불러오기]도 끌어다 놓을 수 있게 같은 상자에 담습니다.
  if (el('import') && el('jsonFile')) { const z = document.createElement('div'); z.className = 'ui-drop'; z.dataset.kind = '백업 JSON'; el('jsonFile').accept = 'application/json,.json'; el('import').before(z); z.append(el('import'), el('jsonFile')); }
  const tools = el('adminTools');
  if (tools && el('adminLogout')) {
    let n = el('adminLogout').nextSibling;
    while (n) {
      const next = n.nextSibling;
      if (n.tagName === 'DETAILS') { n.open = true; sec('password').append(n); } else if (n.tagName === 'HR') n.remove(); else backup.append(n);
      n = next;
    }
    backup.querySelectorAll('p').forEach(p => { if (p.textContent.includes('왼쪽의')) p.textContent = '기존 화면에서 내려받은 JSON은 위의 「백업 데이터 불러오기」로 서버에 저장할 수 있습니다.'; });
    tools.insertAdjacentHTML('beforeend', '<p><button type="button" id="adminToSettings">학교 설정 열기</button> <button type="button" id="adminToLock">조회 비밀번호 설정</button> 사용할 기능, 학교 이름·교표, 조회 비밀번호, 백업은 학교 설정에 모았습니다.</p>');
    el('adminToSettings').onclick = () => { el('adminDialog').close(); openSettings(); };
    el('adminToLock').onclick = () => { el('adminDialog').close(); openSettings('lock'); };
  }
  // 옮긴 칸의 안내·오류는 원래 창에 쓰이므로, 설정 창 아래에도 같이 보여 줍니다.
  const mirror = src => { if (!src) return; new MutationObserver(() => { if (el('settingsDialog').open) el('setStatus').textContent = src.textContent; }).observe(src, { childList: true, characterData: true, subtree: true }); };
  mirror(el('adminError')); mirror(el('planStatus'));

  function openSection(name) {
    el('setMenu').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.sec === name));
    el('settingsDialog').querySelectorAll('.hm-set-body>section').forEach(s => { s.hidden = s.dataset.sec !== name; });
    el('setStatus').textContent = '';
  }
  // ---------------------------------------------------------------- 서버 전체 백업
  let backupInfo = null;
  const when = iso => { const d = new Date(iso); return `${d.getMonth() + 1}월 ${d.getDate()}일 ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; };
  function paintBackup() {
    const b = backupInfo; if (!b) return;
    const last = b.last || {}, newest = b.backups[0];
    el('bkFolder').textContent = b.folder;
    el('bkNow').disabled = b.running;
    el('bkLast').textContent = b.running ? '백업하는 중…'
      : last.ok === false ? `마지막 백업이 실패했습니다: ${last.error}`
      : !newest ? '아직 백업이 없습니다.'
      : `마지막 백업 ${when(newest.at)} · 보관 중 ${b.count}개${last.pdfs ? ` · 이수증·취합 파일 ${last.pdfs}개` : ''}${last.missingCount ? ` · 저장 폴더에서 찾지 못한 파일 ${last.missingCount}개(${last.missing.slice(0, 3).join(', ')}${last.missingCount > 3 ? ' 등' : ''})` : ''}`;
  }
  async function loadPcs() {          // 관리 화면을 열 때마다: 선생님이 등록했지만 확인이 필요한 PC(pcs.py)
    if (!isAdmin() || features.assets === 'off') return;
    try { pcWaiting = (await window.CampusAPI.request('/api/devices/pcs')).waiting.length; } catch { return; }
    if (view === 'admin') renderAdmin();
  }
  async function loadBackup() {
    if (!isAdmin()) return;
    try { backupInfo = await window.CampusAPI.request('/api/server-backup'); paintBackup(); } catch (e) { el('bkLast').textContent = e.message; }
    if (backupInfo?.running) setTimeout(loadBackup, 1000); else if (view === 'admin') renderAdmin();
  }
  el('bkNow').onclick = async () => {
    el('bkNow').disabled = true; el('bkLast').textContent = '백업하는 중…';
    try { await window.CampusAPI.request('/api/server-backup', { method: 'POST', headers: { 'X-CSRF-Token': authState.csrfToken }, body: '{}' }); setTimeout(loadBackup, 400); }
    catch (e) { el('bkLast').textContent = e.message; el('bkNow').disabled = false; }
  };

  // ---------------------------------------------------------------- 접속 주소(서버 이름)
  let names = null, guideTouched = false;
  const address = (name, info) => `${info.https ? 'https' : 'http'}://${name}${info.port === (info.https ? 443 : 80) ? '' : ':' + info.port}`;
  const isLocalHost = host => {
    const s = String(host || '').trim().toLowerCase().replace(/^\[|\]$/g, '').replace(/\.$/, '');
    return !s || s === 'localhost' || s.endsWith('.localhost') || s === '::1' || s === '0.0.0.0' || /^127(?:\.\d{1,3}){3}$/.test(s);
  };
  function parseGuideAddress(raw, info) {
    const typed = String(raw || '').trim();
    if (!typed) return { ok: false, local: true, url: '' };
    const scheme = info?.https ? 'https://' : 'http://';
    const candidate = /^[a-z][a-z0-9+.-]*:\/\//i.test(typed) ? typed : scheme + typed;
    let parsed;
    try { parsed = new URL(candidate); } catch { return { ok: false, local: false, url: '' }; }
    if (!/^https?:$/i.test(parsed.protocol)) return { ok: false, local: false, url: '' };
    if (isLocalHost(parsed.hostname)) return { ok: false, local: true, url: '' };
    const hostText = typed.replace(/^[a-z][a-z0-9+.-]*:\/\//i, '').split(/[/?#]/)[0];
    return { ok: true, local: false, url: `${parsed.protocol}//${hostText || parsed.host}` };
  }
  function defaultGuideUrl(info, loc = location) {
    if (info?.names?.length) {
      const currentHost = String(loc?.hostname || '').toLowerCase().replace(/\.$/, '');
      const matched = info.names.find(n => n.name === currentHost || n.label === currentHost);
      return address((matched || info.names[0]).label, info);
    }
    if (loc?.origin && !isLocalHost(loc.hostname)) return loc.origin;
    return '';
  }
  function buildAccessGuide(rawUrl, info, schoolName) {
    const check = parseGuideAddress(rawUrl, info);
    if (!check.ok) {
      return {
        ok: false,
        url: '',
        text: '',
        warning: check.local
          ? '지금 주소는 이 PC 전용(localhost·127.0.0.1)이거나 비어 있어 안내문에 넣지 않았습니다. 다른 PC에서 쓸 접속 주소(서버 IP 또는 위에서 등록한 서버 이름)를 먼저 정해 주세요.'
          : `접속 주소 형식을 확인해 주세요. 예: ${info?.https ? 'https' : 'http'}://192.168.0.20:8766`,
      };
    }
    const title = String(schoolName || '학교').trim() || '학교';
    const isHttps = !!info?.https || /^https:\/\//i.test(check.url);
    const steps = [
      '학교 PC의 브라우저(Edge 등) 주소창에 위 주소를 입력해 엽니다.',
      ...(isHttps
        ? [
            '학교 내부 인증서를 쓰는 경우 인증서 경고가 뜰 수 있습니다. 학교에서 알려 준 주소일 때만 [고급]→계속을 누릅니다.',
          ]
        : [
            '주소창에 「주의 요함」 또는 「안전하지 않음」이 보여도 학교 안 서버가 http 주소라서 나오는 표시입니다.',
            '「이 사이트는 보안 연결을 지원하지 않습니다」와 비슷한 화면이 나오면 [사이트 계속 방문] 같은 단추를 누릅니다.',
          ]),
      '「교직원」 탭에서 이름과 첫 비밀번호(따로 안내)를 넣고, 앞으로 쓸 내 비밀번호(8자 이상)를 정합니다.',
      '알림 프로그램(CampusTray.exe)을 내려받을 때 Edge 경고가 뜨면 경고 옆 … 메뉴에서 [유지]를 누릅니다.',
      '받은 파일을 처음 실행할 때 「Windows의 PC 보호」가 뜨면 [추가 정보] › [실행]을 누릅니다(학교에서 만든 서명 없는 프로그램이라 나오는 안내입니다).',
    ];
    return {
      ok: true,
      url: check.url,
      warning: '',
      text: [
        `[${title} 현황판 접속 안내]`,
        `접속 주소: ${check.url}`,
        '',
        ...steps.map((line, i) => `${i + 1}. ${line}`),
        '',
        '※ 브라우저 버전마다 단추나 문구가 조금 다를 수 있습니다.',
        '※ 반드시 학교에서 알려 준 주소일 때만 진행하세요.',
      ].join('\n'),
    };
  }
  function paintGuide() {
    const urlInput = el('snGuideUrl'), textEl = el('snGuideText'), warnEl = el('snGuideWarn'), copyBtn = el('snGuideCopy');
    if (!urlInput) return;
    const schoolName = (el('sceneSchoolName')?.textContent || document.title.replace(/ 현황판$/, '') || '학교').trim();
    const out = buildAccessGuide(urlInput.value, names, schoolName);
    warnEl.hidden = !out.warning;
    warnEl.textContent = out.warning;
    textEl.value = out.text;
    textEl.placeholder = out.ok ? '' : '다른 PC에서 쓸 접속 주소를 위 칸에 적으면 안내문이 채워집니다.';
    copyBtn.disabled = !out.ok;
    el('snGuideStatus').textContent = '';
  }
  el('snGuideUrl').oninput = () => { guideTouched = true; paintGuide(); };
  el('snGuideCopy').onclick = async () => {
    const schoolName = (el('sceneSchoolName')?.textContent || document.title.replace(/ 현황판$/, '') || '학교').trim();
    const out = buildAccessGuide(el('snGuideUrl').value, names, schoolName);
    if (!out.ok) { paintGuide(); return; }
    const ok = await window.CampusUI.copy(out.text);
    el('snGuideStatus').textContent = ok ? '접속 안내문을 복사했습니다. 메신저나 공지에 붙여 넣으세요.' : '자동 복사가 막혀 있습니다. 위 칸의 글을 직접 복사해 주세요.';
  };
  function paintNames(info) {
    names = info;
    el('snList').innerHTML = info.names.map(n => `<li><div><b>${h(address(n.label, info))}</b>${n.label === n.name ? '' : `<small>네트워크 담당자에게 알려 줄 표기: <code>${h(n.name)}</code></small>`}</div><button type="button" data-sn="${h(n.name)}" aria-label="${h(n.label)} 지우기">지우기</button></li>`).join('')
      || '<li class="hm-empty">등록한 이름이 없습니다. IP 주소와 localhost로는 지금도 접속됩니다.</li>';
    el('snPort').innerHTML = info.port === (info.https ? 443 : 80) ? '지금 포트에서는 주소 뒤에 번호를 붙이지 않아도 됩니다.'
      : `지금 서버는 ${h(info.port)}번 포트를 쓰므로 주소 뒤에 <b>:${h(info.port)}</b>를 꼭 붙여야 합니다.`;
    if (!info.lan) el('snMsg').textContent = '지금 서버는 이 컴퓨터에서만 접속되게 켜져 있습니다. 다른 PC에서 열려면 시계 옆 CampusView 아이콘 메뉴에서 [다른 PC에서 접속 허용]을 켜세요(한 번 켜면 다음부터도 기억합니다).';
    if (!guideTouched || !el('snGuideUrl').value.trim()) el('snGuideUrl').value = defaultGuideUrl(info);
    paintGuide();
  }
  async function changeNames(change) {
    el('snMsg').textContent = '';
    try {
      paintNames(await window.CampusAPI.request('/api/server-names', change && { method: 'POST', headers: { 'X-CSRF-Token': authState.csrfToken }, body: JSON.stringify(change) }));
      return true;
    } catch (e) { el('snMsg').textContent = e.message; return false; }
  }
  el('snForm').onsubmit = async e => {
    e.preventDefault();
    const typed = el('snName').value, name = typed.trim().toLowerCase().replace(/\.$/, '');
    // 내부 전용 끝말이 아니면 누군가 인터넷에서 가질 수 있는 이름일 수 있습니다. 막지는 않고 알리기만 합니다.
    if (name && !/\.(home\.arpa|internal|local|test)$/.test(name) && !confirm(`「${typed.trim()}」은 내부 전용 이름(.home.arpa, .internal 등으로 끝나는 이름)이 아닙니다.\n\n학교가 소유하지 않은 도메인이면 위험합니다. 교내 이름 연결이 안 된 PC에서는 남의 사이트가 열려 거기에 비밀번호를 넣을 수 있습니다.\n\n학교가 소유한 도메인이 맞으면 [확인]을 누르세요.`)) return;
    if (await changeNames({ add: typed })) { el('snName').value = ''; el('snMsg').textContent = '등록했습니다. 네트워크에 이름을 연결한 뒤 다른 PC에서 열어 확인하세요.'; }
  };
  el('snList').onclick = async e => {
    const name = e.target.closest('[data-sn]')?.dataset.sn; if (!name) return;
    const here = location.hostname.replace(/\.$/, '') === name;
    if (confirm(here ? '지금 이 이름으로 접속해 있습니다. 지우면 이 화면은 더 쓸 수 없고 IP 주소로 다시 들어와야 합니다. 지울까요?' : '이 이름을 지울까요? 이 이름으로는 더 접속할 수 없습니다.')) await changeNames({ remove: name });
  };

  el('setMenu').onclick = e => { const b = e.target.closest('[data-sec]'); if (b) openSection(b.dataset.sec); };
  el('setClose').onclick = () => el('settingsDialog').close();
  function fillFeatures() {
    FEAT.forEach(([k]) => { el('feat-' + k).checked = features[k] !== 'off'; });
    el('feat-cctv').value = features.cctv;
    el('featMsg').textContent = '';
  }
  async function openSettings(name) {
    if (!isAdmin()) return say('관리자로 로그인하면 학교 설정을 바꿀 수 있습니다.');
    guideTouched = false;
    fillFeatures(); openSection(name || 'features'); loadBackup();
    el('settingsDialog').showModal();
    el('snGuideUrl').value = defaultGuideUrl(names);
    paintGuide();
    changeNames();
    try { if (typeof loadServerBackups === 'function') loadServerBackups(); } catch { /* 저장 이력은 백업 칸에서 다시 불러옵니다 */ }
    try {
      const b = await window.CampusAPI.request('/api/plans/branding');
      if (el('brandName')) el('brandName').value = b.name || '';
      if (el('brandTextOnly')) el('brandTextOnly').checked = !b.logo;
    } catch { /* 학교 이름은 비워 둡니다 */ }
  }
  el('featSave').onclick = async () => {
    const next = Object.fromEntries(FEAT.map(([k]) => [k, el('feat-' + k).checked ? 'on' : 'off']));
    next.cctv = el('feat-cctv').value;
    el('featMsg').textContent = '저장하는 중…';
    try {
      const r = await window.CampusAPI.request('/api/features', { method: 'POST', headers: { 'X-CSRF-Token': authState.csrfToken }, body: JSON.stringify({ features: next }) });
      features = r.features; applyFeatures(); refreshView();
      el('featMsg').textContent = '저장했습니다. 다른 선생님 화면에는 새로 열 때 반영됩니다.';
    } catch (e) { el('featMsg').textContent = e.message; }
  };

  // ---------------------------------------------------------------- 로그인 상태가 바뀌면 다시 맞춥니다
  let wasAdmin = isAdmin(), wasStaff = body.classList.contains('has-staff');
  new MutationObserver(() => {
    const signed = body.classList.contains('has-staff');
    if (signed !== wasStaff) { wasStaff = signed; applyFeatures(); if (signed && features.cctv === 'picked') loadFeatures(); if (isAdmin() === wasAdmin) refreshView(); }
    const now = isAdmin(); if (now === wasAdmin) return; wasAdmin = now;
    if (!now) { setEdit(false); if (el('settingsDialog').open) el('settingsDialog').close(); }
    if (view === 'admin' && !now) window.history.replaceState(null, '', '#home');
    applyFeatures(); if (view === 'admin' && !now) view = 'home';
    refreshView(); if (today) paintToday();
  }).observe(body, { attributes: true, attributeFilter: ['class'] });
  setInterval(() => { if (view !== 'map' && !document.hidden && !window.CampusUI.current()) { if (view === 'home') renderHome(); else renderAdmin(); } }, 5000);

  window.CampusHome = { seatFind, editOn, show, mark, view: () => view, openSettings, reloadFeatures: loadFeatures, links, redraw: () => { if (view === 'home') renderHome(); else if (view === 'admin') renderAdmin(); }, on, adminOnly, features: () => ({ ...features }), isLocalHost, buildAccessGuide, defaultGuideUrl };
  apply(location.hash.slice(1) || 'home');
  loadFeatures(); refreshData();
})();
