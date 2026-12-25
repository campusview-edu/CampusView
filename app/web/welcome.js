'use strict';
// 소개 화면: 체험 학교로 들어가거나, 관리자 계정을 만들어 우리 학교를 시작합니다.
(function () {
  const el = id => document.getElementById(id);
  const error = e => { el('wcError').textContent = e.message; el('wcError').scrollIntoView({ block: 'center' }); };
  async function post(path, data) {
    const r = await fetch(path, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }).catch(() => { throw Error('서버에 연결할 수 없습니다. 잠시 뒤 다시 눌러 주세요.'); });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(body.error || '서버에 연결하지 못했습니다.');
    return body;
  }
  const forget = () => { try { localStorage.removeItem('campusTimetableMe'); sessionStorage.clear(); } catch { } };
  // 이 화면은 주소가 '/'일 때도 나오므로 #만 바꾸지 않고 새로 엽니다.
  const go = to => { history.replaceState(null, '', to); location.reload(); };
  let trialOn = false;
  el('wcTrial').onclick = async e => {
    const b = e.target.closest('[data-role]'); if (!b) return;
    el('wcTrial').querySelectorAll('button').forEach(x => { x.disabled = true; });
    try { await post('/api/trial/enter', { role: b.dataset.role }); forget(); go('/#home'); }
    catch (err) { error(err); el('wcTrial').querySelectorAll('button').forEach(x => { x.disabled = false; }); }
  };
  // 체험 중에 이 화면을 열어 「우리 학교」를 고르면 체험부터 끝냅니다.
  const outOfTrial = async () => { if (trialOn) { await post('/api/trial/leave', {}); forget(); trialOn = false; } };
  el('wcGo').onclick = async e => { e.preventDefault(); try { await outOfTrial(); go('/'); } catch (err) { error(err); } };
  el('wcForm').onsubmit = async e => {
    e.preventDefault(); el('wcError').textContent = '';
    try { await outOfTrial(); await post('/api/setup', { username: el('wcUser').value.trim(), password: el('wcPass').value }); go('/#start'); } catch (err) { error(err); }
  };
  fetch('/api/trial/state', { credentials: 'same-origin' }).then(r => r.json()).then(s => {
    trialOn = s.on;
    el('wcTrial').hidden = !s.available;
    el('wcForm').hidden = !s.canSetup;
    el('wcGo').hidden = s.needsSetup;
    el('wcStartText').textContent = !s.needsSetup ? '이 서버는 이미 우리 학교에서 쓰고 있습니다. 선생님은 이름과 비밀번호로 로그인합니다.'
      : s.canSetup ? '관리자 계정을 만들면 빈 학교에서 시작합니다. 이어지는 순서에 따라 학교 이름, 명렬, 지도, 시간표를 하나씩 넣습니다. 체험 자료는 따라오지 않습니다.'
        : '아직 관리자가 없습니다. 관리자 계정은 이 프로그램을 설치한 서버 컴퓨터에서만 만들 수 있습니다. 그 컴퓨터에서 브라우저로 http://localhost:' + (location.port || '80') + '/ 을 열어 주세요.';
  }).catch(() => error(Error('서버에 연결하지 못했습니다. 잠시 뒤 새로고침해 주세요.')));
  fetch('/api/version', { credentials: 'same-origin' }).then(r => r.json()).then(v => { if (v.version) el('wcVersion').textContent = 'CampusView ' + v.version; }).catch(() => { });
})();
