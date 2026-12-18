'use strict';
// 조회 비밀번호 화면: 맞으면 서버가 조회용 쿠키를 주고, 새로 고치면 현황판이 열립니다.
(function () {
  const el = id => document.getElementById(id);
  async function post(path, data) {
    const res = await fetch(path, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw Error(body.error || '확인하지 못했습니다.');
  }
  async function submit(e, path, data) {
    e.preventDefault(); el('error').textContent = '';
    try { await post(path, data()); location.replace('/'); } catch (err) { el('error').textContent = err.message; }
  }
  el('viewForm').onsubmit = e => submit(e, '/api/view-login', () => ({ password: el('viewPassword').value }));
  el('adminForm').onsubmit = e => submit(e, '/api/login', () => ({ username: el('adminUser').value.trim(), password: el('adminPass').value }));
  el('toggle').onclick = () => {
    const admin = el('adminForm').hidden;
    el('adminForm').hidden = !admin; el('viewForm').hidden = admin; el('error').textContent = '';
    el('toggle').textContent = admin ? '조회 비밀번호로 보기' : '관리자로 로그인';
    (admin ? el('adminUser') : el('viewPassword')).focus();
  };
  fetch('/api/version', { credentials: 'same-origin' }).then(r => r.json()).then(v => {
    if (v.version && el('version')) el('version').textContent = 'CampusView ' + v.version;
  }).catch(() => {});
  fetch('/api/plans/branding', { credentials: 'same-origin' }).then(r => r.json()).then(b => {
    if (b.name) { el('school').textContent = b.name + ' 현황판'; document.title = b.name + ' 현황판'; }
    if (b.logo) { el('logo').src = b.logo.startsWith('/') ? b.logo : '/' + b.logo; el('logo').hidden = false; }
  }).catch(() => {});
})();
