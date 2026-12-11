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
    <p>켜 두면 교내망에서 현황판을 열 때 이 비밀번호를 입력해야 볼 수 있습니다(학생 와이파이 등에서 보이지 않게). 관리자 비밀번호와는 따로이며, 선생님들께 공유하는 비밀번호입니다.</p>
    <label style="display:flex;gap:8px;align-items:center"><input id="viewLockOn" type="checkbox" style="width:auto;margin:0"> 조회할 때 비밀번호 필요</label>
    <label>새 조회 비밀번호(8자 이상, 바꿀 때만 입력)<input id="viewLockPass" type="password" autocomplete="new-password" maxlength="128"></label>
    <button id="viewLockSave" type="button">조회 비밀번호 설정 저장</button>
    <p id="viewLockMsg" role="status"></p>
   </section>`);
  document.querySelector('.sidebar-bottom')?.insertAdjacentHTML('beforeend', '<button id="viewLogout" hidden>🔒 조회 끝내기(잠그기)</button>');

  async function refresh() {
    try {
      info = await window.CampusAPI.session();
      el('viewLockOn').checked = !!info.viewLocked;
      el('viewLogout').hidden = !info.viewer;
    } catch { /* 서버 연결 문제는 app.js가 표시합니다 */ }
  }
  el('viewLockSave').onclick = async () => {
    const enabled = el('viewLockOn').checked, password = el('viewLockPass').value;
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
  refresh();
})();
