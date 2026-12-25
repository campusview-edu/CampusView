'use strict';
// 기한 알림을 받을 프로그램 안내: 「CampusView 알림」(트레이 프로그램)과 업무데스크 오르빗 가운데 하나를 고르고,
// 내려받기 → 연결 글자 복사 → 연결 확인을 한 창에서 끝냅니다. 오르빗도 트레이 프로그램과 같은 연결 글자와 /api/agent/*를 씁니다.
// 교직원이 로그인하면 Windows PC에서만 띄우고, 이미 연결된 PC가 있거나 「다시 묻지 않기」를 골랐으면 띄우지 않습니다.
// 홈 화면의 「알림 프로그램 받기」 타일과 「내 계정」 창의 「알림 프로그램 설치·연결」로는 언제든 같은 창을 엽니다.
(function () {
  const el = id => document.getElementById(id);
  const KEY = 'campusview-tray', APP = 'campusview-tray-app', JUST = 'campusview-just-signed-in';
  const windowsPc = /Windows NT/.test(navigator.userAgent) && !/Mobile|Phone|Tablet/i.test(navigator.userAgent);
  const info = { available: false, version: null, windowsPc };
  window.CampusTrayInfo = info;
  const answer = () => { try { return localStorage.getItem(KEY) || ''; } catch { return ''; } };
  const remember = v => { try { localStorage.setItem(KEY, v); } catch { } };
  const saved = () => { try { return localStorage.getItem(APP) === 'orbit' ? 'orbit' : 'tray'; } catch { return 'tray'; } };
  let app = saved();
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
  const POLL = 3000;

  document.body.insertAdjacentHTML('beforeend', `<dialog id="trayAsk" class="ui-modal tray-guide" aria-labelledby="trayTitle">
    <div class="modal-title"><h2 id="trayTitle">내 PC로 알림 받기</h2><button type="button" class="close" aria-label="닫기">✕</button></div>
    <p>기한이 다가오면 선생님 PC 화면 오른쪽 아래로 알려 줍니다. CampusView를 열어 두지 않아도 됩니다.</p>
    <fieldset class="tray-apps"><legend>어느 프로그램으로 받을까요?</legend>
     <label><input type="radio" name="trayApp" value="tray"><span><b>CampusView 알림 프로그램</b><small>가볍습니다. 기한 알림을 받고 만들고, 이수증을 내고 취합합니다.</small></span></label>
     <label><input type="radio" name="trayApp" value="orbit"><span><b>업무데스크 오르빗</b><small>업무·일정·시간표를 관리하는 프로그램입니다. 학교 기한이 내 할 일과 달력에 함께 나옵니다. 이수증 취합은 이 웹에서 합니다.</small></span></label>
    </fieldset>
    <p class="ui-note">하나만 고르세요. 둘 다 연결하면 같은 알림이 두 번 옵니다. 나중에 바꿀 때는 「연결한 PC 보기」에서 예전 연결을 끊으세요.</p>
    <ol class="tray-steps">
     <li><h3>프로그램 내려받기</h3><div id="trayGet"></div></li>
     <li><h3>연결 글자 복사</h3><div id="trayCode"></div></li>
     <li><h3>프로그램에 붙여 넣기</h3><div id="trayState" role="status"></div></li>
    </ol>
    <div class="ui-bar end" id="trayFoot"></div></dialog>`);
  const ask = el('trayAsk');

  // ---------------------------------------------------------------- 서버
  // 관리자로도 로그인한 브라우저가 있어, 선생님 본인의 인증(/api/reminders/me가 주는 것)으로 보냅니다.
  async function me() {
    const res = await fetch('/api/reminders/me', { credentials: 'same-origin', cache: 'no-store' });
    if (!res.ok) throw Error('교직원 정보를 불러오지 못했습니다.');
    return res.json();
  }
  async function newCode(csrf) {
    const res = await fetch('/api/reminders/code', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: '{}' });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw Error(out.error || '연결 번호를 받지 못했습니다.');
    return out;
  }

  // ---------------------------------------------------------------- 창
  let run = 0, poll = 0, tick = 0, known = null, csrf = '', reopen = false;
  const stop = () => { run++; clearTimeout(poll); clearInterval(tick); };
  const button = (act, text, primary) => `<button type="button" data-tray="${act}"${primary ? ' class="primary"' : ''}>${text}</button>`;
  const foot = done => {
    el('trayFoot').innerHTML = done ? button('pcs', '연결한 PC 보기') + button('close', '닫기', true) : button('later', '나중에') + button('never', '다시 묻지 않기');
  };
  const GET = {
    tray: `<div class="ui-bar"><a class="ui-button primary" href="/CampusTray.exe" download>CampusTray.exe 내려받기</a></div>
      <p class="ui-note">받은 파일을 실행할 때 「Windows의 PC 보호」가 뜨면 <b>[추가 정보] › [실행]</b>을 누르세요. 학교에서 만든 서명 없는 프로그램이라 나오는 안내입니다.</p>`,
    orbit: `<div class="ui-bar"><a class="ui-button primary" href="https://github.com/sced9120/work-dashboard/releases/latest" target="_blank" rel="noopener noreferrer">오르빗 내려받기 페이지 열기</a></div>
      <p class="ui-note">새 창에서 이름이 <b>WorkDashboard-Setup</b>으로 시작하는 파일을 받아 설치하세요(인터넷 필요). 이미 쓰고 있으면 3.9.11 이상인지 확인하고 다음 단계로 가세요.</p>` };
  const waiting = () => {
    ask.querySelector(`[name=trayApp][value=${app}]`).checked = true;
    el('trayGet').innerHTML = GET[app];
    el('trayState').innerHTML = app === 'orbit' ? '<p>오르빗의 <b>[설정] › [학교 서버]</b>를 열어 복사한 글자를 붙여 넣고 <b>[연결]</b>을 누르세요.</p><p class="ui-note">연결되면 여기에 바로 표시됩니다.</p>' : '<p>받은 <b>CampusTray.exe</b>를 실행하고, 「CampusView 주소」 칸에 복사한 글자를 붙여 넣은 뒤 <b>[연결]</b>을 누르세요.</p><p class="ui-note">연결되면 여기에 바로 표시됩니다.</p>';
  };
  function problem(text, act, label) {
    el('trayCode').innerHTML = `<p class="ui-note bad"></p><div class="ui-bar">${button(act, label, true)}</div>`;
    el('trayCode').querySelector('p').textContent = text;
  }

  async function issue() {
    const mine = run;
    clearInterval(tick);
    el('trayCode').innerHTML = '<p>연결 글자를 받는 중…</p>';
    try {
      const out = await newCode(csrf);
      if (mine !== run) return;
      window.CampusReminders?.forgetCode?.();      // 새 번호를 받으면 「기한 알림」에 떠 있던 번호는 못 씁니다
      el('trayCode').innerHTML = `<div class="ui-bar"><input class="ui-code" id="trayText" readonly aria-label="연결 글자">${button('copy', '복사', true)}</div>
        <p class="ui-note">${out.minutes}분 안에 한 번만 쓸 수 있습니다. 남은 시간 <b id="trayLeft"></b></p>
        ${local ? '<p class="ui-note bad">지금 서버 PC에서 열어 주소가 이 PC 안에서만 통합니다. 다른 PC를 연결하려면 그 PC에서 CampusView를 열어 번호를 받으세요.</p>' : ''}`;
      el('trayText').value = location.origin + '#' + out.code;
      const end = Date.now() + out.minutes * 60000;
      const left = () => {
        const s = Math.ceil((end - Date.now()) / 1000);
        if (s <= 0) { clearInterval(tick); return problem('연결 글자의 시간이 지났습니다. 다시 받아 주세요.', 'code', '번호 다시 받기'); }
        el('trayLeft').textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
      };
      left(); tick = setInterval(left, 1000);
    } catch (e) {
      if (mine === run) problem(e.message, 'retry', '다시 시도');
    }
  }

  // 열려 있는 동안만 연결된 PC 목록을 봅니다. 처음에 없던 PC가 생기면 연결된 것입니다.
  async function watch(mine) {
    let out = null;
    try { out = await me(); } catch { }
    if (mine !== run || !ask.open) return;
    const added = out?.signedIn && out.devices.find(d => !known.has(d.id));
    if (added) {
      clearInterval(tick);
      remember('got');
      el('trayCode').innerHTML = '<p class="ui-note">연결 글자를 사용했습니다.</p>';
      el('trayState').innerHTML = '<p class="tray-ok"><b>✓ 연결됐습니다</b></p><p id="trayPc"></p>';
      el('trayPc').textContent = `「${added.name}」에 알림이 옵니다. 이 창은 닫아도 됩니다.`;
      el('trayState').closest('li').classList.add('done');
      foot(true);
      window.CampusReminders?.refresh();
      return;
    }
    poll = setTimeout(() => watch(mine), POLL);
  }

  async function start(state) {
    stop();
    const mine = run;
    el('trayState').closest('li').classList.remove('done');
    waiting(); foot(false);
    el('trayCode').innerHTML = '<p>연결 글자를 받는 중…</p>';
    if (!ask.open) ask.showModal();
    try {
      const out = state || await me();
      if (mine !== run) return;
      if (!out.signedIn) return problem('연결 글자는 선생님 계정에 묶입니다. 교직원 로그인을 먼저 해 주세요.', 'login', '교직원 로그인');
      csrf = out.csrfToken;
      known = new Set(out.devices.map(d => d.id));
    } catch {
      if (mine === run) problem('서버에 연결할 수 없습니다.', 'retry', '다시 시도');
      return;
    }
    poll = setTimeout(() => watch(mine), POLL);
    issue();
  }
  info.open = () => start();

  // 연결 글자는 두 프로그램이 같이 쓰므로 번호를 다시 받지 않고 안내만 바꿉니다.
  ask.addEventListener('change', e => {
    if (e.target.name !== 'trayApp') return;
    app = e.target.value;
    try { localStorage.setItem(APP, app); } catch { }
    if (!el('trayState').closest('li').classList.contains('done')) waiting();
    else el('trayGet').innerHTML = GET[app];
  });
  ask.addEventListener('close', () => { if (!ask.open) stop(); });
  ask.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    const act = b.dataset.tray;
    if (b.matches('.close') || act === 'later') { if (!el('trayState').closest('li').classList.contains('done')) remember('later'); ask.close(); }
    else if (act === 'never') { remember('never'); ask.close(); }
    else if (act === 'close') ask.close();
    else if (act === 'pcs') { ask.close(); window.CampusReminders?.open('pc'); }   // 연결한 PC 확인·연결 끊기
    else if (act === 'code') issue();
    else if (act === 'retry') start();
    else if (act === 'login') { reopen = true; ask.close(); el('staffLoginButton')?.click(); }
    else if (act === 'copy') { el('trayText').select(); document.execCommand('copy'); b.textContent = '복사했습니다'; }   // http 주소에서는 navigator.clipboard를 쓸 수 없습니다
  });

  // ---------------------------------------------------------------- 로그인 직후 자동으로
  async function maybeAsk() {
    if (!info.available || !windowsPc || answer() === 'never' || ask.open) return;
    if (document.querySelector('dialog[open]:not(.ui-screen)')) return setTimeout(maybeAsk, 1500);   // 다른 창이 먼저 열려 있으면 닫힌 뒤에
    let out;
    try { out = await me(); } catch { return; }
    if (out.signedIn && !out.devices.length && !ask.open) start(out);
  }
  let pending = false;
  try { pending = sessionStorage.getItem(JUST) === 'staff'; sessionStorage.removeItem(JUST); } catch { }
  window.addEventListener('campus-staff-login', () => {
    if (reopen) { reopen = false; return start(); }
    pending = true; if (info.available) setTimeout(maybeAsk, 600);
  });
  window.addEventListener('campus-staff-logout', () => { reopen = false; if (ask.open) ask.close(); });
  fetch('/api/version', { credentials: 'same-origin' }).then(r => r.json()).then(v => {
    info.available = !!v.tray; info.version = v.trayVersion || null;
    if (pending) setTimeout(maybeAsk, 1200);
  }).catch(() => {});
})();
