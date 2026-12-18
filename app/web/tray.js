'use strict';
// 「CampusView 알림」(트레이 프로그램) 받기: 교직원이 처음 로그인하면 받을지 묻고, 홈 화면에는 받기 타일을 둡니다.
// Windows PC에서만 묻습니다(휴대폰·태블릿·맥에서는 쓸 수 없는 프로그램). 고른 답은 이 브라우저에 기억합니다.
(function () {
  const el = id => document.getElementById(id);
  const KEY = 'campusview-tray', JUST = 'campusview-just-signed-in';
  const windowsPc = /Windows NT/.test(navigator.userAgent) && !/Mobile|Phone|Tablet/i.test(navigator.userAgent);
  const info = { available: false, version: null, windowsPc };
  window.CampusTrayInfo = info;
  const answer = () => { try { return localStorage.getItem(KEY) || ''; } catch { return ''; } };
  const remember = v => { try { localStorage.setItem(KEY, v); } catch { } };

  document.body.insertAdjacentHTML('beforeend', `<dialog id="trayAsk" style="width:min(440px,94vw)">
    <div class="modal-title"><h2>알림 프로그램을 받을까요?</h2><button type="button" class="close" aria-label="닫기">✕</button></div>
    <p>선생님 PC에 「CampusView 알림」을 설치하면 기한이 다가올 때 화면 오른쪽 아래로 알려 줍니다. CampusView를 열어 두지 않아도 됩니다.</p>
    <p style="font-size:12px;color:var(--muted,#64748b)">받은 뒤에는 「기한 알림 › 내 PC에서 받기」에서 연결 번호를 받아 프로그램에 붙여 넣으면 끝납니다. 학교 서버에 새 버전이 올라오면 프로그램이 스스로 바꿉니다.</p>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:14px">
     <button type="button" class="primary" id="trayGet">받기</button>
     <button type="button" id="trayLater">나중에</button>
     <button type="button" id="trayNever">다시 묻지 않기</button>
    </div></dialog>`);
  const ask = el('trayAsk');
  ask.querySelector('.close').onclick = () => { remember('later'); ask.close(); };

  function download() {
    const a = document.createElement('a'); a.href = '/CampusTray.exe'; a.download = 'CampusTray.exe';
    document.body.append(a); a.click(); a.remove();
    remember('got');
    setTimeout(() => window.CampusReminders?.open('pc'), 400);   // 연결 번호 받는 곳
  }
  info.download = download;
  el('trayGet').onclick = () => { ask.close(); download(); };
  el('trayLater').onclick = () => { remember('later'); ask.close(); };
  el('trayNever').onclick = () => { remember('never'); ask.close(); };

  function maybeAsk() {
    if (!info.available || !windowsPc || ['got', 'never'].includes(answer()) || ask.open) return;
    if (document.querySelector('dialog[open]')) return setTimeout(maybeAsk, 1500);   // 다른 창이 먼저 열려 있으면 닫힌 뒤에
    ask.showModal();
  }
  let pending = false;
  try { pending = sessionStorage.getItem(JUST) === 'staff'; sessionStorage.removeItem(JUST); } catch { }
  window.addEventListener('campus-staff-login', () => { pending = true; if (info.available) setTimeout(maybeAsk, 600); });
  fetch('/api/version', { credentials: 'same-origin' }).then(r => r.json()).then(v => {
    info.available = !!v.tray; info.version = v.trayVersion || null;
    if (pending) setTimeout(maybeAsk, 1200);
  }).catch(() => {});
})();
