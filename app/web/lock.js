'use strict';
// 첫 화면 로그인 창. 교직원 로그인이 기본이고, 조회 비밀번호(잠금이 켜져 있을 때)와 관리자 로그인을 탭으로 고릅니다.
// 잠금이 꺼져 있으면 「로그인 없이 보기」로 넘어갈 수 있고, 이 브라우저는 그 선택을 기억합니다(학교 설정에서 이 창을 끌 수도 있음).
(function () {
  const el = id => document.getElementById(id);
  const GUEST = 'campusview_guest', JUST = 'campusview-just-signed-in';
  let pickedId = null;
  async function post(path, data) {
    const res = await fetch(path, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }).catch(() => { throw Error('서버에 연결할 수 없습니다. 잠시 뒤 다시 눌러 주세요.'); });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw Error(body.error || '확인하지 못했습니다.');
    return body;
  }
  const done = who => { try { sessionStorage.setItem(JUST, who); } catch { } location.replace('/'); };
  const fail = err => { el('error').textContent = err.message; };
  function tab(name) {
    for (const b of el('tabs').querySelectorAll('[data-tab]')) b.setAttribute('aria-selected', String(b.dataset.tab === name));
    el('staffForm').hidden = name !== 'staff'; el('viewForm').hidden = name !== 'view'; el('adminForm').hidden = name !== 'admin';
    el('error').textContent = '';
    el('lead').textContent = { staff: '교직원은 이름과 비밀번호로 로그인하세요.', view: '학교 관리자가 정한 조회 비밀번호를 넣으면 볼 수 있습니다.', admin: '학교 관리자 계정으로 로그인합니다.' }[name];
    ({ staff: el('staffName'), view: el('viewPassword'), admin: el('adminUser') })[name].focus();
  }
  el('tabs').onclick = e => { const b = e.target.closest('[data-tab]'); if (b) tab(b.dataset.tab); };

  el('staffName').oninput = () => { pickedId = null; el('staffPick').hidden = true; el('staffNew').hidden = true; el('staffSubmit').textContent = '로그인'; };
  el('staffForm').onsubmit = async e => {
    e.preventDefault(); el('error').textContent = '';
    const body = pickedId ? { staffId: pickedId } : { name: el('staffName').value.trim() };
    body.password = el('staffPass').value;
    if (!el('staffNew').hidden) {
      if (el('staffNew1').value !== el('staffNew2').value) return (el('error').textContent = '새 비밀번호 두 칸이 서로 다릅니다.');
      body.newPassword = el('staffNew1').value;
    }
    el('staffSubmit').disabled = true;
    try {
      const res = await post('/api/staff/login', body);
      if (res.choose) {
        el('staffPickList').innerHTML = '';
        for (const c of res.choose) {
          const b = document.createElement('button'); b.type = 'button'; b.dataset.id = c.id;
          b.textContent = [c.dept, c.subject].filter(Boolean).join(' · ') || '부서 미지정';
          el('staffPickList').append(b);
        }
        el('staffPick').hidden = false;
        return (el('error').textContent = '본인을 고른 뒤 다시 로그인을 누르세요.');
      }
      if (res.needNewPassword) { el('staffNew').hidden = false; el('staffSubmit').textContent = '등록하고 로그인'; el('staffNew1').focus(); return; }
      done('staff');
    } catch (err) { fail(err); } finally { el('staffSubmit').disabled = false; }
  };
  el('staffPickList').onclick = e => {
    const b = e.target.closest('[data-id]'); if (!b) return;
    pickedId = b.dataset.id;
    for (const x of el('staffPickList').children) x.classList.toggle('on', x === b);
    el('error').textContent = '';
  };
  el('viewForm').onsubmit = async e => { e.preventDefault(); el('error').textContent = ''; try { await post('/api/view-login', { password: el('viewPassword').value }); done('view'); } catch (err) { fail(err); } };
  el('adminForm').onsubmit = async e => {
    e.preventDefault(); el('error').textContent = '';
    try { await post('/api/login', { username: el('adminUser').value.trim(), password: el('adminPass').value }); done('admin'); } catch (err) { fail(err); }
  };
  el('guest').onclick = () => { document.cookie = `${GUEST}=1; Path=/; Max-Age=15552000; SameSite=Strict`; location.replace('/'); };

  fetch('/api/session', { credentials: 'same-origin' }).then(r => r.json()).then(s => {
    el('tabs').querySelector('[data-tab=view]').hidden = !s.viewLocked;
    el('guest').hidden = !!s.viewLocked;
  }).catch(() => {});
  fetch('/api/trial/state', { credentials: 'same-origin' }).then(r => r.json()).then(t => { el('intro').hidden = !t.available; }).catch(() => {});
  fetch('/api/version', { credentials: 'same-origin' }).then(r => r.json()).then(v => {
    if (v.version && el('version')) el('version').textContent = 'CampusView ' + v.version;
    // 서버에 프로그램이 있고 Windows PC일 때만 보입니다(tray.js와 같은 기준).
    el('tray').hidden = !(v.tray && /Windows NT/.test(navigator.userAgent) && !/Mobile|Phone|Tablet/i.test(navigator.userAgent));
  }).catch(() => {});
  fetch('/api/plans/branding', { credentials: 'same-origin' }).then(r => r.json()).then(b => {
    if (b.name) { el('school').textContent = b.name + ' 현황판'; document.title = b.name + ' 현황판'; }
    if (b.logo) { el('logo').src = b.logo.startsWith('/') ? b.logo : '/' + b.logo; el('logo').hidden = false; }
  }).catch(() => {});
  el('staffName').focus();
})();
