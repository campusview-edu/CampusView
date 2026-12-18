'use strict';
// 버전 표시와 처음 설정 안내(1.2.7).
// - 모든 화면 왼쪽 아래와 맨 아래 줄에 설치된 버전을 보여 줍니다(로그인 없이도).
// - 관리자가 아직 없으면 홈 맨 위에 「처음 설정」 카드로 관리자 계정 만들기를 안내합니다.
// - 관리자는 홈과 관리 화면에서 처음 설정 순서표를 보고, 끝낸 단계에 표시합니다(서버 settings의 setupSteps).
(function () {
  const el = id => document.getElementById(id);
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const auth = () => (typeof authState !== 'undefined' ? authState : {});
  const api = (path, body) => window.CampusAPI.request(path, body ? { method: 'POST', headers: { 'X-CSRF-Token': auth().csrfToken }, body: JSON.stringify(body) } : {});
  const featureOn = f => (window.CampusHome?.features?.()[f] ?? 'on') !== 'off';
  const settings = name => window.CampusHome?.openSettings?.(name);

  // ---------------------------------------------------------------- 버전
  document.head.insertAdjacentHTML('beforeend', `<style>
  .app-ver{margin:10px 0 0;font-size:12px;color:var(--muted)}.app-ver b{color:#334155;font-weight:600}
  #setupCard{border-color:#93c5fd;background:#f8fbff}#setupCard h2{display:flex;justify-content:space-between;align-items:center;gap:10px}
  #setupCard p{margin:0 0 12px;color:#334155;line-height:1.6}
  .su-list{list-style:none;margin:0;padding:0}
  .su-list li{display:grid;grid-template-columns:28px 1fr auto;gap:10px;align-items:center;padding:10px 0;border-top:1px solid #e2e8f0}
  .su-list li:first-child{border-top:0}.su-list li.done{color:var(--muted)}
  .su-mark{width:22px;height:22px;border-radius:50%;border:2px solid #94a3b8;display:grid;place-items:center;font-size:13px;font-weight:700}
  .su-list li.done .su-mark{background:#16a34a;border-color:#16a34a;color:white}
  .su-list small{display:block;color:var(--muted);margin-top:2px}.su-list .su-acts{display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end}
  .su-list .su-acts button{margin:0}
  </style>`);
  let version = null;
  async function loadVersion() {
    try {
      const v = await window.CampusAPI.request('/api/version');
      version = v.version || '개발용';
    } catch { version = null; }
    const text = version ? `CampusView ${version}` : 'CampusView';
    const side = document.querySelector('.sidebar-bottom');
    if (side) {
      if (!el('appVersion')) side.insertAdjacentHTML('beforeend', '<p class="app-ver" id="appVersion"></p>');
      el('appVersion').innerHTML = `버전 <b>${h(version || '확인 못 함')}</b>`;
    }
    const foot = document.querySelector('main>footer');
    if (foot && foot.firstChild && foot.firstChild.nodeType === 3) foot.firstChild.textContent = text + ' ';
    const admin = el('adminTitle');
    if (admin && !el('adminVersion')) admin.insertAdjacentHTML('afterend', '<small id="adminVersion" style="color:var(--muted);margin-left:8px"></small>');
    if (el('adminVersion')) el('adminVersion').textContent = version ? `CampusView ${version}` : '';
  }

  // ---------------------------------------------------------------- 처음 설정
  const STEPS = {
    admin: { t: '관리자 계정 만들기', d: '학교 설정과 편집은 관리자만 할 수 있습니다.' },
    brand: { t: '학교 이름·교표 정하기', d: '화면 왼쪽 위와 지도 아래에 보입니다.', go: () => settings('brand'), open: '학교 이름 열기' },
    features: { t: '사용할 기능 고르기', d: '우리 학교에서 쓰지 않는 기능은 꺼 두면 메뉴에서 빠집니다.', go: () => settings('features'), open: '사용할 기능 열기' },
    lock: { t: '조회 비밀번호 정하기', d: '켜 두면 비밀번호를 아는 선생님만 현황판을 볼 수 있습니다. 켜면 저절로 끝냄 표시가 됩니다.', go: () => settings('lock'), open: '조회 비밀번호 열기' },
    staff: { f: 'staff', t: '교직원 명단과 초기 비밀번호', d: '명단을 넣고 초기 비밀번호를 정하면 선생님들이 로그인할 수 있습니다.', go: () => window.CampusStaff?.open('admin'), open: '교직원 관리 열기' },
    timetable: { f: 'timetable', t: '시간표 가져오기', d: 'NEIS 엑셀을 올려 확정하면 선생님마다 내 시간표가 보입니다.', go: () => window.CampusTimetable?.open('manage'), open: '시간표 가져오기 열기' },
    lan: { t: '학교망 공유로 켜기', d: '' },
  };
  let info = null, busy = false;
  function lanText() {
    const port = info?.port || 8766;
    return info?.auto?.lan
      ? `지금 학교망 공유로 켜져 있습니다. 다른 PC에서는 http://이 컴퓨터의 IP:${port} 로 엽니다.`
      : `시작 메뉴 「현황판 시작 (학교망 공유)」로 켜면 다른 PC에서 http://이 컴퓨터의 IP:${port} 로 열 수 있습니다. 지금은 이 PC에서만 열립니다.`;
  }
  function stepsHtml() {
    const keys = info.steps.filter(k => !STEPS[k].f || featureOn(STEPS[k].f));
    const done = keys.filter(k => info.done[k]).length;
    const rows = keys.map(k => {
      const s = STEPS[k], ok = info.done[k], auto = info.auto[k];
      const desc = k === 'lan' ? lanText() : s.d;
      const acts = (s.go ? `<button type="button" data-su-go="${k}">${h(s.open)}</button>` : '')
        + (auto ? '' : `<button type="button" data-su-done="${k}" data-v="${ok ? 0 : 1}">${ok ? '되돌리기' : '끝냄 표시'}</button>`);
      return `<li class="${ok ? 'done' : ''}"><span class="su-mark" aria-label="${ok ? '끝냄' : '아직'}">${ok ? '✓' : ''}</span><span><b>${h(s.t)}</b><small>${h(desc)}</small></span><span class="su-acts">${acts}</span></li>`;
    }).join('');
    return { done, total: keys.length, rows };
  }
  function card(where) {
    let box = el(where === 'home' ? 'setupCard' : 'setupCardAdmin');
    if (!box) {
      const host = el(where === 'home' ? 'homeView' : 'adminView'); if (!host) return null;
      host.querySelector('.hm-hero')?.insertAdjacentHTML('afterend', `<section class="hm-card" id="${where === 'home' ? 'setupCard' : 'setupCardAdmin'}" hidden></section>`);
      box = el(where === 'home' ? 'setupCard' : 'setupCardAdmin');
      box.onclick = onClick;
    }
    return box;
  }
  function render() {
    const a = auth(), home = card('home'), adm = card('admin');
    if (!home) return;
    if (a.needsSetup) {
      home.hidden = false;
      home.innerHTML = a.canSetup
        ? `<h2>처음 설정을 시작하세요</h2><p>이 현황판에는 아직 관리자가 없습니다. 먼저 관리자 계정을 만들면 학교 이름, 사용할 기능, 조회 비밀번호를 차례로 정할 수 있는 순서표가 여기에 나옵니다.</p>
           <button type="button" class="primary" data-su-admin>관리자 계정 만들기</button>`
        : `<h2>아직 관리자가 없습니다</h2><p>관리자 계정은 현황판을 설치한 서버 컴퓨터에서만 만들 수 있습니다. 그 컴퓨터에서 브라우저로 http://localhost:8766/ 을 열고 「관리자 메뉴」를 누르세요.</p>`;
      if (adm) adm.hidden = true;
      return;
    }
    if (!a.authenticated || !info) { home.hidden = true; if (adm) adm.hidden = true; return; }
    const { done, total, rows } = stepsHtml(), all = done === total;
    const head = `<h2><span>처음 설정 순서 <small>${done}/${total} 끝냄</small></span>`;
    home.hidden = info.hidden || all;
    home.innerHTML = `${head}<button type="button" data-su-hide="1">순서표 숨기기</button></h2>
      <p>위에서부터 차례로 하면 됩니다. 순서표는 관리 화면에서도 볼 수 있습니다.</p><ul class="su-list">${rows}</ul>`;
    if (adm) {
      adm.hidden = false;
      adm.innerHTML = info.hidden && !all
        ? `${head}<button type="button" data-su-hide="0">홈에 다시 보이기</button></h2><ul class="su-list">${rows}</ul>`
        : `${head}</h2>${all ? '<p>처음 설정을 모두 끝냈습니다.</p>' : ''}<ul class="su-list">${rows}</ul>`;
    }
  }
  async function load() {
    if (!auth().authenticated) { info = null; render(); return; }
    try { info = await api('/api/setup-steps'); } catch { info = null; }
    render();
  }
  async function save(body) {
    if (busy) return; busy = true;
    try { info = await api('/api/setup-steps', body); } catch (e) { if (typeof toast === 'function') toast(e.message); }
    busy = false; render();
  }
  function onClick(e) {
    const b = e.target.closest('button'); if (!b) return;
    if (b.hasAttribute('data-su-admin')) return el('adminMenu')?.click();
    if (b.dataset.suGo) return STEPS[b.dataset.suGo].go();
    if (b.dataset.suDone) return save({ step: b.dataset.suDone, done: b.dataset.v === '1' });
    if (b.dataset.suHide) return save({ hidden: b.dataset.suHide === '1' });
  }

  // 로그인·로그아웃, 학교 설정 창을 닫을 때(조회 비밀번호를 켰을 수 있음) 다시 읽습니다.
  let was = null;
  new MutationObserver(() => { const now = document.body.classList.contains('is-admin'); if (now !== was) { was = now; load(); } })
    .observe(document.body, { attributes: true, attributeFilter: ['class'] });
  el('adminDialog')?.addEventListener('close', () => setTimeout(load, 300));
  el('settingsDialog')?.addEventListener('close', () => setTimeout(load, 300));
  // 관리자가 아직 없는 동안은 app.js가 받아 오는 authState를 보고 카드를 맞춥니다.
  setInterval(() => { if (auth().needsSetup || !info) render(); }, 3000);
  window.CampusSetup = { reload: load, version: () => version };
  loadVersion(); setTimeout(load, 500);
})();
