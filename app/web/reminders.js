'use strict';
// 기한 알림: 선생님이 마감을 정하고 받을 선생님을 고르면, 정한 때가 올 때마다 받는 사람에게 알려 줍니다.
// 알림은 홈 화면, 왼쪽 메뉴의 숫자, 그리고 선생님 PC의 트레이 프로그램(app/tray)에 뜹니다.
(function () {
  const { h, el, call } = window.CampusUI;
  const LEADS = [['d7', '7일 전'], ['d3', '3일 전'], ['d1', '하루 전'], ['d0', '당일 아침'], ['m180', '3시간 전'], ['m60', '1시간 전'], ['m10', '10분 전']];
  let info = { signedIn: false, alerts: [], count: 0, items: [], people: [], devices: [] };
  let tab = 'todo', failed = '', code = null;

  const ui = window.CampusUI.addScreen('reminders', '기한 알림', '마감을 정하고 받을 선생님을 고르면, 다가올 때 알려 줍니다.', () => open());
  document.body.insertAdjacentHTML('beforeend', `<dialog id="rmEdit" class="ui-modal" aria-labelledby="rmEditTitle"></dialog>`);

  // ---------------------------------------------------------------- 자료
  const take = out => { info = { ...info, ...out }; failed = ''; paint(); return out; };
  const load = async () => take(await call('/api/reminders/me'));
  // 관리자로도 로그인한 브라우저에서는 공용 call()이 관리자 인증을 보내므로, 여기서는 늘 선생님 본인의 인증으로 보냅니다.
  async function post(action, body) {
    const res = await fetch('/api/reminders/' + action, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': info.csrfToken || '' }, body: JSON.stringify(body || {}) });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw Error(out.error || '요청을 처리하지 못했습니다.');
    return out;
  }
  const send = async (action, body) => take(await post(action, body));
  async function refresh() {
    try { await load(); } catch (e) { failed = e.message; paint(); }
  }
  const todo = () => info.items.filter(i => i.receiving && !i.done && !i.closed);
  const made = () => info.items.filter(i => i.own && !i.closed && !(i.receiving && i.total === 1));
  const finished = () => info.items.filter(i => i.closed || (i.receiving && i.done));
  const alertOf = i => info.alerts.find(a => a.id === i.id && !a.acked);

  // ---------------------------------------------------------------- 그리기
  function row(i, small) {
    const a = alertOf(i), past = i.done || i.closed;
    const from = i.own ? '내가 만듦' : `${i.owner} 선생님`;
    const wait = i.own && i.people ? i.people.filter(p => !p.done).map(p => p.name) : [];
    const progress = i.total > 1 ? `${i.doneCount}/${i.total}명 완료` : '';
    return `<li class="ui-row ${a ? 'new' : ''} ${past ? 'past' : ''}" data-id="${h(i.id)}">
      <span class="ui-pill ${past ? '' : i.over ? 'bad' : a ? 'accent' : ''}">${past ? '끝남' : h(i.when)}</span>
      <div><b${small ? ` title="${h(i.title)}"` : ''}>${h(i.title)}</b><small>${h([i.dateText, from, progress].filter(Boolean).join(' · '))}</small>
        ${!small && i.note ? `<p>${h(i.note)}</p>` : ''}
        ${!small && wait.length && wait.length < i.total ? `<small>아직: ${h(wait.slice(0, 12).join(', '))}${wait.length > 12 ? ` 외 ${wait.length - 12}명` : ''}</small>` : ''}</div>
      <div class="ui-row-actions">${i.receiving && !i.closed ? `<button type="button" data-rm="${i.done ? 'undone' : 'done'}">${i.done ? '완료 취소' : '완료'}</button>` : ''}
        ${!small && i.own ? `<button type="button" data-rm="edit">고치기</button><button type="button" data-rm="delete" class="ui-danger">지우기</button>` : ''}</div></li>`;
  }
  // 프로그램이 알려 주는 소식(시간표가 바뀜 등): 끝낼 일이 아니라 읽으면 그만입니다.
  const news = () => info.alerts.filter(a => a.news && !a.acked);
  // 홈에서는 제목과 첫 줄만 보이고 누르면 펼칩니다. 낼 자료, 당번 바꾸기 부탁, 답할 교체 요청은 홈의 다른 곳에 바로 나오므로 되풀이하지 않습니다.
  const homeNews = () => news().filter(a => { if (a.about in { hoask: 1, hogive: 1 } && sheets() || a.about in { swapask: 1, swapok: 1 } && window.CampusSwaps?.count()) return false; const box = el({ collect: 'hmCollect', dutyask: 'hmDuties' }[a.about]); return !box || box.matches('[hidden],.hm-off'); });
  const sheets = () => window.CampusHandover?.home() || '';     // 적거나 받을 인수인계 장
  const opened = new Set();
  const homeNewsRows = () => homeNews().length ? `<ul class="ui-rows">${homeNews().slice(0, 4).map(a => { const [first, ...more] = a.note.split('\n').filter(Boolean); return `<li class="ui-row new" data-id="${h(a.id)}"><span class="ui-pill">${h(a.dateText)}</span>
      <div>${more.length ? `<details ${opened.has(a.id) ? 'open' : ''}><summary><b>${h(a.title)}</b><small>${h(first)}</small></summary><p>${h(more.join('\n'))}</p></details>` : `<b>${h(a.title)}</b><small>${h(first || '')}</small>`}</div>
      <div class="ui-row-actions"><button type="button" data-rm="read">확인</button></div></li>`; }).join('')}</ul>` : '';
  const newsRows = small => news().length ? `<ul class="ui-rows">${news().slice(0, small ? 3 : 50).map(a => `<li class="ui-row new" data-id="${h(a.id)}"><span class="ui-pill accent">${h(a.when)}</span>
      <div><b>${h(a.title)}</b><small>${h(a.dateText)}</small><p style="white-space:pre-line">${h(a.note)}</p></div>
      <div class="ui-row-actions"><button type="button" data-rm="read">확인</button></div></li>`).join('')}</ul>` : '';
  const rows = (list, empty, small) => list.length ? `<ul class="ui-rows">${list.map(i => row(i, small)).join('')}</ul>` : `<p class="ui-empty">${empty}</p>`;

  function paintHome() {
    const box = el('hmDeadlines'); if (!box) return;
    const said = homeNews().length, n = said + info.alerts.filter(a => !a.news && !a.acked).length, list = todo(), fresh = list.filter(alertOf), shown = [...fresh, ...list.filter(i => !alertOf(i))].slice(0, 5);
    box.innerHTML = `<h2>할 일${n ? `<small>새 알림 ${n}건</small>` : ''}<span class="ui-fill"></span>
        ${n > 1 ? '<button type="button" data-rm="ackall">모두 확인</button>' : ''}${info.signedIn ? '<button type="button" data-rm="new">새 기한</button>' : ''}</h2>
      ${failed ? `<p class="ui-empty">${h(failed)}</p>` : !info.signedIn ? '<p class="ui-empty">교직원 로그인을 하면 받은 기한이 보이고, 새 기한도 만들 수 있습니다.</p><button type="button" data-hm-login>교직원 로그인</button>'
        : homeNewsRows() + sheets() + ((said || sheets()) && !shown.length ? '' : rows(shown, '지금 해야 할 기한이 없습니다.', true)) + (list.length > shown.length ? `<button type="button" class="ui-link" data-rm="all">모두 보기 (${list.length}개)</button>` : '')}`;
  }
  function paint() {
    const tip = info.count ? `확인할 기한 알림 ${info.count}건` : '';
    window.CampusUI.badge('remindersNav', info.count, tip);
    document.title = document.title.replace(/^\(\d+\) /, '').replace(/^/, info.count ? `(${info.count}) ` : '');
    paintHome();
    if (ui.isOpen()) draw();
  }
  function draw() {
    ui.actions.innerHTML = info.signedIn ? '<button type="button" class="primary" data-rm="new">새 기한 만들기</button>' : '';
    if (!info.signedIn && window.CampusUI.isAdmin()) {
      ui.body.innerHTML = '<section class="ui-section"><p class="ui-empty">기한 알림은 선생님 개인 기능이라 관리자 화면에서는 쓰지 않습니다.</p></section>';
      return;
    }
    if (!info.signedIn) {
      ui.body.innerHTML = `<section class="ui-section"><p class="ui-empty">${h(failed || '교직원 로그인을 하면 기한을 만들고 받을 수 있습니다.')}</p>
        <button type="button" class="primary" data-hm-login>교직원 로그인</button></section>`;
      return;
    }
    const lists = { todo: [todo(), '지금 해야 할 기한이 없습니다.'], made: [made(), '내가 만들어 둔 기한이 없습니다.'], done: [finished(), '끝난 기한이 없습니다.'] };
    ui.body.innerHTML = `<div class="ui-tabs" role="tablist">${[['todo', '해야 할 기한'], ['made', '내가 만든 기한'], ['done', '끝난 기한'], ['pc', '내 PC에서 받기']]
        .map(([k, t]) => `<button type="button" role="tab" aria-selected="${k === tab}" data-tab="${k}">${t}${lists[k]?.[0].length ? ` <small>${lists[k][0].length}</small>` : ''}</button>`).join('')}</div>
      ${tab === 'pc' ? pcBox() : `<section class="ui-section">${info.count && tab === 'todo' ? `<div class="ui-bar"><span>새 알림이 ${info.count}건 있습니다.</span><button type="button" data-rm="ackall">모두 확인</button></div>` : ''}${tab === 'todo' ? newsRows() : ''}${rows(...lists[tab])}</section>`}`;
  }
  // 선생님 PC 연결: 프로그램 내려받기 → 연결 번호 → 연결된 PC
  function pcBox() {
    const local = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
    return `<section class="ui-section"><h2>1. 프로그램 내려받기</h2>
        <p>기한이 다가오거나 내 시간표가 바뀌면 화면 오른쪽 아래에 알려 줍니다. CampusView를 열어 두지 않아도 됩니다.</p>
        <div class="ui-bar"><a class="ui-button" href="/CampusTray.exe" download>CampusTray.exe 내려받기</a></div>
        <p class="ui-note">Edge에서 내려받기 경고가 뜨면 경고 옆 <b>…</b> 메뉴에서 <b>[유지]</b>를 누르고, 처음 실행할 때 「Windows의 PC 보호」가 뜨면 <b>[추가 정보] › [실행]</b>을 누르세요(학교에서 만든 서명 없는 프로그램이라 나오는 안내입니다). 브라우저 버전마다 문구가 다를 수 있으며, 반드시 학교에서 알려 준 주소일 때만 진행하세요.</p>
        <p class="ui-note"><b>업무데스크 오르빗</b>(3.9.11 이상)을 쓰는 분은 내려받지 않아도 됩니다. 아래 연결 글자를 오르빗의 [설정] › [학교 서버]에 붙여 넣으세요. 둘 다 연결하면 알림이 두 번 옵니다.</p></section>
      <section class="ui-section"><h2>2. 연결 번호 넣기</h2>
        ${code ? `<p>프로그램의 주소 칸에 아래 글자를 그대로 붙여 넣으세요. 10분 안에 한 번만 쓸 수 있습니다.</p>
          <div class="ui-bar"><input class="ui-code" id="rmCode" readonly aria-label="연결 글자" value="${h(location.origin + '#' + code)}"><button type="button" class="primary" data-rm="copy">복사</button><button type="button" data-rm="code">번호 다시 받기</button></div>
          ${local ? '<p class="ui-note bad">지금 서버 PC에서 열어 주소가 이 PC 안에서만 통합니다. 다른 PC를 연결하려면 그 PC에서 CampusView를 열어 번호를 받으세요.</p>' : ''}`
          : '<p>번호를 받으면 프로그램에 붙여 넣을 글자가 나옵니다.</p><div class="ui-bar"><button type="button" class="primary" data-rm="code">연결 번호 받기</button></div>'}</section>
      <section class="ui-section"><h2>연결된 PC</h2>
        ${info.devices.length ? `<ul class="ui-rows">${info.devices.map(d => `<li class="ui-row wide"><div><b>${h(d.name)}</b><small>마지막 확인 ${h(new Date(d.seenAt).toLocaleString('ko-KR', { dateStyle: 'medium', timeStyle: 'short' }))}</small></div>
          <div class="ui-row-actions"><button type="button" class="ui-danger" data-device="${h(d.id)}">연결 끊기</button></div></li>`).join('')}</ul>` : '<p class="ui-empty">연결된 PC가 없습니다.</p>'}</section>${bellBox()}`;
  }
  // 수업 전 알림: 서버가 그 몇 분 동안만 알림을 내므로 프로그램을 새로 받을 필요가 없습니다.
  function bellBox() {
    const b = info.bell; if (!b) return '';
    return `<section class="ui-section"><h2>수업 전 알림</h2><p>내 수업이 시작하기 전에 연결된 PC에 알려 줍니다. 교체와 보강도 반영합니다.</p>
        ${b.ready ? `<label class="ui-field">언제 알릴까요<select id="rmBell">${b.choices.map(n => `<option value="${n}" ${n === b.minutes ? 'selected' : ''}>${n ? `${n}분 전` : '알리지 않기'}</option>`).join('')}</select></label>
        <p class="ui-note">방학·휴일과 시험 날에는 알리지 않습니다. 전체 화면으로 수업 자료를 띄운 동안에는 창이 뜨지 않습니다.</p>`
      : '<p class="ui-empty">시간표와 교시 시작 시각이 있어야 쓸 수 있습니다. 관리자나 시간표 담당 선생님이 시간표 설정에서 시각을 적으면 켤 수 있습니다.</p>'}</section>`;
  }

  // ---------------------------------------------------------------- 만들기·고치기
  function openEdit(item) {
    const d = el('rmEdit'), known = new Set(info.people.map(p => p.id)), was = item ? item.people : [];
    const chosen = new Set(was.filter(p => known.has(p.id)).map(p => p.id)), gone = was.filter(p => !known.has(p.id));   // 명렬에서 빠진 선생님은 저장할 때 빠집니다
    const ymd = t => `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`;
    const tomorrow = ymd(new Date(Date.now() + 864e5)), leads = new Set(item ? item.leads : ['d3', 'd1', 'd0']);
    const other = [...leads].filter(l => !LEADS.some(([k]) => k === l));       // 다른 화면에서 정한 때는 그대로 둡니다
    const depts = [...new Set(info.people.map(p => p.dept).filter(Boolean))];
    d.innerHTML = `<form class="ui-form"><div class="modal-title"><h2 id="rmEditTitle">${item ? '기한 고치기' : '새 기한 만들기'}</h2><button type="button" class="close" aria-label="닫기">✕</button></div>
      <label class="ui-field">제목<input name="title" maxlength="80" required value="${h(item?.title || '')}" placeholder="예: 2학기 수행평가 점수 제출"></label>
      <label class="ui-field">내용 <small>안 적어도 됩니다</small><textarea name="note" rows="2" maxlength="500">${h(item?.note || '')}</textarea></label>
      <div class="ui-fields"><label class="ui-field">기한 날짜<input type="date" name="date" required value="${h(item?.date || tomorrow)}"></label>
        <label class="ui-field">시각 <small>비우면 그날까지</small><input type="time" name="time" value="${h(item?.time || '')}"></label></div>
      <fieldset><legend>언제 알릴까요</legend><div class="ui-checks">${LEADS.map(([k, t]) => `<label><input type="checkbox" name="lead" value="${k}" ${leads.has(k) ? 'checked' : ''}>${t}</label>`).join('')}</div></fieldset>
      <fieldset><legend>누구에게 알릴까요</legend>
        <div class="ui-bar"><input type="search" id="rmFind" placeholder="이름으로 찾기" aria-label="이름으로 찾기"><select id="rmDept" aria-label="부서"><option value="">모든 부서</option>${depts.map(x => `<option>${h(x)}</option>`).join('')}</select>
          ${known.has(info.me) ? '<button type="button" data-only-me>나만</button>' : ''}<button type="button" data-all="1">보이는 사람 모두</button><button type="button" data-all="">모두 빼기</button></div>
        <div class="ui-people" id="rmPeople"></div><p class="ui-note" id="rmChosen" aria-live="polite"></p>
        ${gone.length ? `<p class="ui-note">교직원 명렬에서 빠진 선생님 ${gone.length}명은 저장하면 받는 사람에서도 빠집니다.</p>` : ''}</fieldset>
      <p class="ui-status" role="alert"></p>
      <div class="ui-bar end"><button type="button" data-cancel>취소</button><button type="submit" class="primary">${item ? '저장' : '만들기'}</button></div></form>`;
    const form = d.querySelector('form'), status = d.querySelector('.ui-status');
    const shown = () => info.people.filter(p => (!el('rmDept').value || p.dept === el('rmDept').value) && (p.name + p.dept + p.subject).includes(el('rmFind').value.trim())).sort((a, b) => (b.id === info.me) - (a.id === info.me));     // 본인을 맨 앞에
    const count = () => {
      const names = info.people.filter(p => chosen.has(p.id)).map(p => p.name);
      el('rmChosen').textContent = names.length ? `${names.length}명: ${names.slice(0, 15).join(', ')}${names.length > 15 ? ` 외 ${names.length - 15}명` : ''}` : '아직 고른 선생님이 없습니다.';
    };
    const people = () => {
      el('rmPeople').innerHTML = shown().map(p => `<label><input type="checkbox" value="${h(p.id)}" ${chosen.has(p.id) ? 'checked' : ''}><span>${h(p.name)}${p.id === info.me ? ' (나)' : ''}<small>${h([p.dept, p.subject].filter(Boolean).join(' · '))}</small></span></label>`).join('') || '<p class="ui-empty">찾는 선생님이 없습니다.</p>';
      count();
    };
    const times = () => form.querySelectorAll('[name=lead]').forEach(x => { if (x.value[0] === 'm') { x.disabled = !form.time.value; if (x.disabled) x.checked = false; } });
    people(); times();
    el('rmFind').oninput = el('rmDept').onchange = people;
    form.time.oninput = times;
    el('rmPeople').onchange = e => { if (e.target.checked) chosen.add(e.target.value); else chosen.delete(e.target.value); count(); };
    d.onclick = e => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.matches('.close,[data-cancel]')) d.close();
      else if (b.matches('[data-only-me]')) { chosen.clear(); chosen.add(info.me); people(); }
      else if (b.dataset.all !== undefined) { if (b.dataset.all) shown().forEach(p => chosen.add(p.id)); else chosen.clear(); people(); }
    };
    form.onsubmit = async e => {
      e.preventDefault(); const go = form.querySelector('[type=submit]'); go.disabled = true; status.textContent = '';
      try {
        await send('save', { ...(item ? { id: item.id } : {}), title: form.title.value, note: form.note.value, date: form.date.value, time: form.time.value,
          leads: [...form.querySelectorAll('[name=lead]:checked')].map(x => x.value).concat(other.filter(l => l[0] !== 'm' || form.time.value)), people: [...chosen] });
        d.close(); toast(item ? '기한을 고쳤습니다.' : chosen.size === 1 && chosen.has(info.me) ? '내 할 일에 넣었습니다.' : `${chosen.size}명에게 알리도록 기한을 만들었습니다.`);
      } catch (x) { status.textContent = x.message; status.classList.add('bad'); } finally { go.disabled = false; }
    };
    d.showModal(); form.title.focus();
  }

  // ---------------------------------------------------------------- 누르기
  const act = fn => (ui.isOpen() ? ui.act(fn) : fn().catch(e => toast(e.message)));
  function click(e) {
    const b = e.target.closest('button'); if (!b) return;
    const id = b.closest('[data-id]')?.dataset.id, item = info.items.find(i => i.id === id), what = b.dataset.rm;
    if (b.dataset.tab) { tab = b.dataset.tab; draw(); }
    else if (b.dataset.device) act(() => send('device-remove', { id: b.dataset.device }));
    else if (what === 'new') openEdit(null);
    else if (what === 'all') open();
    else if (what === 'edit') openEdit(item);
    else if (what === 'done' || what === 'undone') act(() => send('done', { id, done: what === 'done' }));
    else if (what === 'read') act(() => send('ack', { keys: [id] }));
    else if (what === 'ackall') act(() => send('ack', { keys: info.alerts.filter(a => !a.acked).map(a => a.key) }));
    else if (what === 'delete') { if (confirm(`「${item.title}」 기한을 지울까요?\n받은 선생님들의 목록에서도 사라지며 되돌릴 수 없습니다.`)) act(() => send('delete', { id })); }
    else if (what === 'code') act(async () => { code = (await post('code')).code; draw(); });
    else if (what === 'copy') { el('rmCode').select(); document.execCommand('copy'); toast('복사했습니다. 프로그램의 주소 칸에 붙여 넣으세요.'); }   // http 주소에서는 navigator.clipboard를 쓸 수 없습니다
  }
  ui.dialog.addEventListener('click', click);
  ui.dialog.addEventListener('change', e => {
    if (e.target.id !== 'rmBell') return;
    const n = +e.target.value;
    act(async () => { await send('bell', { minutes: n }); toast(n ? `수업 ${n}분 전에 알려 드립니다.` : '수업 전 알림을 껐습니다.'); });
  });
  el('hmDeadlines')?.addEventListener('click', click);
  el('hmDeadlines')?.addEventListener('toggle', e => { const id = e.target.closest('[data-id]')?.dataset.id; if (id) opened[e.target.open ? 'add' : 'delete'](id); }, true);

  async function open(which) {
    if (which) tab = which;
    ui.dialog.showModal(); draw();
    await ui.act(load);
  }
  window.addEventListener('campus-staff-session', refresh);
  window.addEventListener('campus-staff-logout', () => { code = null; info = { signedIn: false, alerts: [], count: 0, items: [], people: [], devices: [] }; paint(); });
  setInterval(() => { if (!document.hidden && info.signedIn) refresh(); }, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && info.signedIn) refresh(); });
  paint();

  window.CampusReminders = { repaint: paintHome, open, refresh, count: () => info.count, forgetCode: () => { code = null; paint(); } };
})();

// ================================================================ 연수 이수증 취합
// 서버가 새 파일 이름을 내려 주려면 server.py의 허용 목록이 필요해서, 지금은 이 파일에 함께 둡니다.
// 누가 무엇을 할 수 있는지는 server/training.py가 정합니다. 이수 시간을 더하거나 인정 여부를 판정하지 않습니다.
(function () {
  const { h, el, readFile, isAdmin } = window.CampusUI;
  let info = null, error = '', tab = 'mine', sel = '', filter = 'all';
  let status = null, files = [], admin = null, audit = null, names = {};
  const ticked = new Set();

  const ui = window.CampusUI.addScreen('training', '연수 이수증', '연수 이수증 PDF를 모으고 누가 냈는지 확인합니다.', () => open());
  document.body.insertAdjacentHTML('beforeend', '<dialog id="trEdit" class="ui-modal" aria-labelledby="trEditTitle"></dialog>');

  // 관리자로도 로그인한 브라우저가 있어, 선생님 요청과 관리자 요청의 인증을 따로 보냅니다.
  async function req(path, body, csrf) {
    const res = await fetch('/api/training/' + path, body === undefined ? { credentials: 'same-origin', cache: 'no-store' }
      : { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf || '' }, body: JSON.stringify(body) });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw Error(out.error || '요청을 처리하지 못했습니다.');
    return out;
  }
  const post = (action, body) => req(action, body, info?.csrfToken);
  const adminPost = (action, body) => req('admin/' + action, body, authState.csrfToken);

  const current = () => info?.collections.find(c => c.id === sel);
  const day = s => campusTime(s, 10);
  const when = s => campusTime(s);
  const size = n => (n / 1048576).toFixed(1) + 'MB';
  const link = f => `<a class="ui-button" href="/api/training/file?id=${h(f.fileId)}" download>내려받기</a>`;

  const adminOnly = () => !info && isAdmin();   // 관리자만 로그인: 선생님 본인이 필요한 두 탭은 보이지 않습니다
  async function load() {
    try { info = await req('me'); error = ''; } catch (e) { info = null; error = e.message; }
    if (adminOnly()) tab = 'admin';
    if (info && !current()) sel = info.collections[0]?.id || '';
    try { await loadTab(); } finally { draw(); }
  }
  async function loadTab() {
    status = null; files = [];
    const c = current();
    if (tab === 'collect' && c?.organizer) {
      const id = encodeURIComponent(c.id);
      const [s, f] = await Promise.all([req('status?id=' + id), req('files?id=' + id)]);
      status = s; files = f.files;
    }
    if (tab === 'admin' && isAdmin()) {
      const [s, data] = await Promise.all([req('admin/settings'), window.CampusAPI.request('/api/staff/data')]);
      admin = s; names = Object.fromEntries((data.staff || []).map(p => [p.id, p.name]));
    }
  }

  // ---------------------------------------------------------------- 그리기
  const picker = () => `<div class="ui-bar"><select id="trPick" aria-label="연수 취합">${info.collections.map(c => `<option value="${h(c.id)}" ${c.id === sel ? 'selected' : ''}>${h(c.title)} (${h(c.createdBy)} 선생님)${c.closed ? ' · 마감' : ''}</option>`).join('')}</select></div>`;
  const about = c => `${c.closed ? '<p><span class="ui-pill warn">마감</span> 마감된 취합이라 올리기·파일 지우기·연수 추가·알림 보내기·제목과 인정 기간 고치기를 할 수 없습니다.</p>' : ''}<p class="ui-note">인정 기간(이때 이수한 연수) ${h(c.start)} ~ ${h(c.end)}${c.target ? ` · 대상 ${h(c.target)}` : ''}${c.hours ? ` · 필수 ${c.hours}시간(안내용이며 시간 합산·인정 판정은 하지 않습니다)` : ''}</p>${c.note ? `<p style="white-space:pre-wrap">${h(c.note)}</p>` : ''}`;
  const check = c => `<label><input type="checkbox" name="course" value="${h(c.id)}" ${ticked.has(c.id) ? 'checked' : ''}>${h(c.name)}</label>`;

  function draw() {
    if (tab === 'admin' && !isAdmin()) tab = 'mine';
    ui.actions.innerHTML = tab === 'collect' && info && !info.blocked ? '<button type="button" class="primary" data-tr="new">새 취합 만들기</button>' : '';
    if (adminOnly()) tab = 'admin';
    const tabs = [...(adminOnly() ? [] : [['mine', '내 이수증 제출'], ['collect', '이수증 취합하기']]), ...(isAdmin() ? [['admin', '관리자 설정']] : [])];
    const bar = `<div class="ui-tabs" role="tablist">${tabs.map(([k, t]) => `<button type="button" role="tab" aria-selected="${k === tab}" data-tab="${k}">${t}</button>`).join('')}</div>`;
    const signIn = `<section class="ui-section"><p class="ui-empty">${h(error || '교직원 로그인을 하면 이수증을 내거나 모을 수 있습니다.')}</p><button type="button" class="primary" data-hm-login>교직원 로그인</button></section>`;
    ui.body.innerHTML = bar + (adminOnly() ? '<p class="ui-note">이수증 제출과 취합은 선생님 본인 로그인으로 합니다.</p>' : '') + (tab === 'admin' ? adminTab() : !info ? signIn : tab === 'mine' ? mineTab() : collectTab());
  }

  function mineTab() {
    const c = current();
    if (!c) return '<section class="ui-section"><p class="ui-empty">지금 제출을 받는 연수가 없습니다. 담당 선생님이 「이수증 취합하기」에서 취합을 만들면 여기에 나옵니다.</p></section>';
    return `<section class="ui-section">${picker()}${about(c)}</section>
      ${c.closed ? '' : `<section class="ui-section"><h2>이수증 올리기</h2><form class="ui-form" id="trUpload">
        <fieldset><legend>이수한 연수 <small>한 이수증에 여러 연수가 있으면 모두 체크</small></legend><div class="ui-checks" id="trCourses">${c.courses.map(check).join('')}</div></fieldset>
        ${info.blocked ? '' : '<div class="ui-bar"><input id="trCourseName" maxlength="80" placeholder="목록에 없는 연수 이름" aria-label="목록에 없는 연수 이름"><button type="button" data-tr="course">목록에 직접 추가</button></div>'}
        <label class="ui-field">이수증 파일 <small>PDF, ${Math.floor(info.maxBytes / 1048576)}MB까지. 체크한 연수에 전에 올린 파일이 있으면 새 파일로 바뀝니다.</small><div class="ui-drop" data-kind="PDF"><input type="file" name="pdf" accept="application/pdf,.pdf" required></div></label>
        <div class="ui-bar end"><button type="submit" class="primary">올리기</button></div></form></section>`}
      <section class="ui-section"><h2>내가 올린 파일</h2>${c.myFiles.length ? `<ul class="ui-rows">${c.myFiles.map(f => `<li class="ui-row wide"><div><b>${h(f.path.split('/').pop())}</b><small>${h(f.courses.map(x => x.name).join(', '))} · ${size(f.size)} · ${h(when(f.uploadedAt))}</small></div>
        <div class="ui-row-actions">${link(f)}${c.closed ? '' : `<button type="button" class="ui-danger" data-delete="${h(f.fileId)}">지우기</button>`}</div></li>`).join('')}</ul>` : '<p class="ui-empty">아직 올린 파일이 없습니다.</p>'}</section>`;
  }

  function collectTab() {
    if (info.blocked) return '<section class="ui-section"><p class="ui-empty">관리자가 이수증 취합 권한을 차단했습니다. 관리자에게 문의하세요.</p></section>';
    const c = current();
    if (!c) return '<section class="ui-section"><p class="ui-empty">아직 취합이 없습니다. 「새 취합 만들기」로 시작하세요.</p></section>';
    if (!c.organizer) return `<section class="ui-section">${picker()}${about(c)}<p>담당자가 되면 다른 선생님이 올린 이수증을 볼 수 있습니다. 참여와 내려받기는 기록됩니다.</p><button type="button" class="primary" data-tr="join">이 취합의 담당자로 참여</button></section>`;
    if (!status) return `<section class="ui-section">${picker()}<p class="ui-empty">현황을 아직 불러오지 못했습니다.</p></section>`;
    const id = encodeURIComponent(c.id), waiting = status.total - status.submitted;
    const shown = status.people.filter(p => filter === 'all' || (filter === 'done') === p.submitted);
    const local = n => { const d = new Date(Date.now() + n * 864e5); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
    return `<section class="ui-section">${picker()}${about(c)}<div class="ui-bar"><button type="button" data-tr="edit">취합 고치기</button><button type="button" data-tr="close">${c.closed ? '마감 해제' : '취합 마감'}</button>
          <a class="ui-button" href="/api/training/export.xlsx?id=${id}" download>이 취합 엑셀</a><a class="ui-button" href="/api/training/export.xlsx" download>내가 담당하는 취합 모두 엑셀</a></div></section>
      <section class="ui-section"><h2>제출 현황 <small>${status.total}명 중 ${status.submitted}명 제출, ${waiting}명 미제출</small></h2>
        <div class="ui-bar"><select id="trFilter" aria-label="제출 여부">${[['all', '모두 보기'], ['todo', '미제출만'], ['done', '제출만']].map(([k, t]) => `<option value="${k}" ${k === filter ? 'selected' : ''}>${t}</option>`).join('')}</select></div>
        <div class="ui-scroll"><table class="ui-table"><thead><tr><th>이름</th><th>부서</th><th>직위</th><th>제출</th><th>제출한 연수</th><th>최근 제출일</th></tr></thead><tbody>${shown.map(p => `<tr><td>${h(p.name)}</td><td>${h(p.dept)}</td><td>${h(p.position)}</td><td>${p.submitted ? 'O' : ''}</td><td>${h(p.courses.join(', '))}</td><td>${h(day(p.uploadedAt))}</td></tr>`).join('') || '<tr><td colspan="6">해당하는 사람이 없습니다.</td></tr>'}</tbody></table></div>
        ${c.closed ? '' : waiting ? `<form class="ui-bar" id="trNotify"><label>제출 기한 <input type="date" name="date" required value="${local(7)}" min="${local(0)}" max="${local(59)}"></label><button>미제출자 ${waiting}명에게 알림 보내기</button></form>` : '<p class="ui-note">모두 제출했습니다.</p>'}</section>
      <section class="ui-section"><h2>올라온 파일 <small>${files.length}개</small></h2>
        <p class="ui-note">폴더 구조(교사이름/연수명.pdf)로 한꺼번에 받으려면 PC의 「CampusView 알림」에서 「이수증 취합하기」를 쓰세요. 이 화면에서는 하나씩 받습니다.</p>
        ${files.length ? `<ul class="ui-rows">${files.map(f => `<li class="ui-row wide"><div><b>${h(f.path)}</b><small>${h(f.courses.map(x => x.name).join(', '))} · ${size(f.size)} · ${h(when(f.uploadedAt))}</small></div><div class="ui-row-actions">${link(f)}</div></li>`).join('')}</ul>` : '<p class="ui-empty">아직 올라온 파일이 없습니다.</p>'}</section>`;
  }

  function adminTab() {
    if (!admin) return '<section class="ui-section"><p class="ui-empty">관리자 설정을 아직 불러오지 못했습니다.</p></section>';
    const who = id => names[id] || id;
    const blocked = new Set(admin.blocked.map(b => b.staffId));
    const title = id => info?.collections.find(c => c.id === id)?.title || admin.organizers.find(o => o.collectionId === id)?.title || '';
    return `<section class="ui-section"><h2>저장 폴더</h2><p>새로 올라오는 파일을 서버 컴퓨터의 이 폴더에 저장합니다. 비우면 기본 폴더(${h(admin.defaultFolder)})를 씁니다. 이미 올라온 파일은 옮기지 않습니다.</p>
        <form class="ui-bar" id="trFolder"><input class="ui-code" name="path" maxlength="150" value="${h(admin.folder)}" placeholder="예: D:\\연수이수증" aria-label="저장 폴더 전체 경로"><button class="primary">폴더 저장</button></form></section>
      <section class="ui-section"><h2>담당자</h2><p>차단하면 그 선생님은 현황·파일을 볼 수 없고 취합을 만들거나 참여할 수 없습니다. 본인 이수증 제출은 할 수 있습니다.</p>
        ${admin.organizers.length ? `<ul class="ui-rows">${admin.organizers.map(o => `<li class="ui-row wide"><div><b>${h(o.name || o.staffId)}</b><small>${h(o.title)} · ${h(when(o.joinedAt))}${blocked.has(o.staffId) ? ' · 차단됨' : ''}</small></div></li>`).join('')}</ul>` : '<p class="ui-empty">아직 담당자가 없습니다.</p>'}
        <form class="ui-bar" id="trBlock"><select name="staffId" required aria-label="차단할 교직원"><option value="">교직원 고르기</option>${Object.entries(names).filter(([id]) => !blocked.has(id)).sort((a, b) => a[1].localeCompare(b[1], 'ko')).map(([id, n]) => `<option value="${h(id)}">${h(n)} (${h(id)})</option>`).join('')}</select><input name="reason" maxlength="200" placeholder="사유" aria-label="사유"><button>취합 차단</button></form>
        ${admin.blocked.length ? `<ul class="ui-rows">${admin.blocked.map(b => `<li class="ui-row wide"><div><b>${h(b.name || b.staffId)}</b><small>${h([b.reason, when(b.at)].filter(Boolean).join(' · '))}</small></div><div class="ui-row-actions"><button type="button" data-unblock="${h(b.staffId)}">차단 해제</button></div></li>`).join('')}</ul>` : ''}</section>
      <section class="ui-section"><h2>취합 삭제</h2><p>삭제하면 모든 선생님의 화면에서 사라지고 보낸 알림이 끝납니다. 올라온 PDF 파일은 저장 폴더에 그대로 남습니다. 되돌릴 수 없습니다.</p>
        ${admin.collections.length ? `<ul class="ui-rows">${admin.collections.map(c => `<li class="ui-row wide"><div><b>${h(c.title)}</b><small>${h(c.createdBy)} 선생님 · 파일 ${c.files}개${c.closed ? ' · 마감' : ''}</small></div><div class="ui-row-actions"><button type="button" class="ui-danger" data-drop="${h(c.id)}">삭제</button></div></li>`).join('')}</ul>` : '<p class="ui-empty">취합이 없습니다.</p>'}</section>
      <section class="ui-section"><h2>감사 기록 <small>담당자 지정, 다른 사람 파일 내려받기 등 · 최근 1000건</small></h2>
        ${!audit ? '<button type="button" data-tr="audit">감사 기록 보기</button>' : audit.length ? `<div class="ui-scroll"><table class="ui-table"><thead><tr><th>때</th><th>누가</th><th>한 일</th><th>취합</th><th>대상</th><th>내용</th><th>접속 주소</th></tr></thead><tbody>${audit.map(a => `<tr><td>${h(when(a.at))}</td><td>${h(who(a.who))}</td><td>${h(a.action)}</td><td>${h(title(a.collection_id))}</td><td>${h(who(a.target))}</td><td>${h(a.detail)}</td><td>${h(a.ip)}</td></tr>`).join('')}</tbody></table></div>` : '<p class="ui-empty">기록이 없습니다.</p>'}</section>`;
  }

  // ---------------------------------------------------------------- 취합 만들기·고치기
  function openEdit(c) {
    const d = el('trEdit');
    d.innerHTML = `<form class="ui-form"><div class="modal-title"><h2 id="trEditTitle">${c ? '취합 고치기' : '새 취합 만들기'}</h2><button type="button" class="close" aria-label="닫기">✕</button></div>
      ${c?.closed ? '<p class="ui-note">마감된 취합은 제목과 인정 기간을 고칠 수 없습니다. 고치려면 먼저 마감을 해제하세요.</p>' : ''}
      <label class="ui-field">제목<input name="title" maxlength="80" required value="${h(c?.title || '')}" ${c?.closed ? 'disabled' : ''}></label>
      <label class="ui-field">안내 문구<textarea name="note" rows="3" maxlength="500">${h(c?.note || '')}</textarea></label>
      <div class="ui-fields"><label class="ui-field">대상<input name="target" maxlength="200" value="${h(c?.target || '')}" placeholder="예: 전 교직원"></label>
        <label class="ui-field">필수 시간 <small>안내용 · 합산하지 않음</small><input type="number" inputmode="numeric" name="hours" min="0" max="1000" required value="${c ? c.hours : 0}"></label>
        <label class="ui-field">인정 기간 시작<input type="date" name="start" required value="${h(c?.start || '')}" ${c?.closed ? 'disabled' : ''}></label>
        <label class="ui-field">인정 기간 끝<input type="date" name="end" required value="${h(c?.end || '')}" ${c?.closed ? 'disabled' : ''}></label></div>
      ${c?.courses.length ? `<p class="ui-note">지금 목록: ${h(c.courses.map(x => x.name).join(', '))}<br>이미 넣은 연수는 지우거나 이름을 바꿀 수 없습니다.</p>` : ''}
      ${c?.closed ? '<p class="ui-note">마감된 취합에는 연수를 더할 수 없습니다.</p>' : `<label class="ui-field">${c ? '더할 인정 연수' : '인정 연수 목록'} <small>한 줄에 하나</small><textarea name="courses" rows="4"></textarea></label>`}
      <p class="ui-status" role="alert"></p><div class="ui-bar end"><button type="button" data-cancel>취소</button><button type="submit" class="primary">${c ? '저장' : '만들기'}</button></div></form>`;
    const form = d.querySelector('form'), say = d.querySelector('.ui-status');
    d.onclick = e => { if (e.target.closest('.close,[data-cancel]')) d.close(); };
    form.onsubmit = async e => {
      e.preventDefault(); const go = form.querySelector('[type=submit]'); go.disabled = true; say.textContent = '';
      const f = form.elements;
      try {
        const out = await post('save', { ...(c ? { id: c.id } : {}), title: f.title.value, note: f.note.value, target: f.target.value, hours: Number(f.hours.value),
          start: f.start.value, end: f.end.value, courses: (f.courses?.value || '').split('\n').map(x => x.trim()).filter(Boolean) });
        d.close(); sel = out.id;
        await ui.act(load); toast(c ? '취합을 고쳤습니다.' : '취합을 만들었습니다.');
      } catch (x) { say.textContent = x.message; say.classList.add('bad'); } finally { go.disabled = false; }
    };
    d.showModal(); form.elements.title.focus();
  }

  // ---------------------------------------------------------------- 누르기
  // 끝나면 다시 불러온 뒤에 결과를 알립니다.
  const change = (fn, message) => ui.act(async () => { const out = await fn(); await load(); ui.say(typeof message === 'function' ? message(out) : message); });
  ui.dialog.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    const d = b.dataset, c = current();
    if (d.tab) { tab = d.tab; audit = null; draw(); ui.act(async () => { try { await loadTab(); } finally { draw(); } }); }
    else if (d.tr === 'new') openEdit(null);
    else if (d.tr === 'edit') openEdit(c);
    else if (d.tr === 'close') { if (confirm(c.closed ? `「${c.title}」의 마감을 해제할까요?` : `「${c.title}」을(를) 마감할까요?\n더 이상 올리거나 지우거나 알림을 보낼 수 없고, 보낸 미제출 알림은 끝납니다. 마감은 해제할 수 있지만 끝난 알림은 되살아나지 않습니다.`)) change(() => post('close', { id: c.id, closed: !c.closed }), c.closed ? '마감을 해제했습니다.' : '마감했습니다.'); }
    else if (d.drop) { const t = admin.collections.find(x => x.id === d.drop); if (confirm(`「${t.title}」 취합을 삭제할까요?\n파일 ${t.files}개는 저장 폴더에 남지만 화면에서는 사라집니다. 되돌릴 수 없습니다.`)) change(() => adminPost('delete', { id: d.drop }), '삭제했습니다.'); }
    else if (d.tr === 'join') { if (confirm(`「${c.title}」의 담당자가 될까요?\n참여와 내려받기는 기록됩니다.`)) change(() => post('organize', { id: c.id }), '담당자가 되었습니다.'); }
    else if (d.tr === 'course') ui.act(async () => {
      const name = el('trCourseName').value.trim();
      if (!name) throw Error('추가할 연수 이름을 적어 주세요.');
      const out = await post('course', { id: c.id, name });
      // 고른 파일이 지워지지 않게 전체를 다시 그리지 않고 목록에만 더합니다.
      if (!c.courses.some(x => x.id === out.courseId)) { c.courses.push({ id: out.courseId, name: out.name }); el('trCourses').insertAdjacentHTML('beforeend', check(c.courses.at(-1))); }
      el('trCourses').querySelector(`input[value="${out.courseId}"]`).checked = true; ticked.add(out.courseId); el('trCourseName').value = '';
      ui.say(out.existed ? `이미 목록에 있는 연수라 그 항목을 체크했습니다: ${out.name}` : `목록에 추가하고 체크했습니다: ${out.name}`);
    });
    else if (d.delete) { if (confirm('올린 파일을 지울까요? 되돌릴 수 없습니다.')) change(() => post('delete', { fileId: d.delete }), '지웠습니다.'); }
    else if (d.unblock) change(() => adminPost('block', { staffId: d.unblock, blocked: false, reason: '' }), '차단을 해제했습니다.');
    else if (d.tr === 'audit') ui.act(async () => { audit = (await req('admin/audit')).audit; draw(); });
  });
  ui.dialog.addEventListener('change', e => {
    const t = e.target;
    if (t.id === 'trPick') { sel = t.value; ticked.clear(); ui.act(async () => { try { await loadTab(); } finally { draw(); } }); }
    else if (t.id === 'trFilter') { filter = t.value; draw(); }
    else if (t.name === 'course') { if (t.checked) ticked.add(t.value); else ticked.delete(t.value); }
  });
  ui.dialog.addEventListener('submit', e => {
    e.preventDefault(); const f = e.target, c = current();
    if (f.id === 'trUpload') {
      const file = f.elements.pdf.files[0], courses = [...f.querySelectorAll('[name=course]:checked')].map(x => x.value);
      if (!courses.length) return ui.say('이수한 연수를 하나 이상 체크해 주세요.', true);
      if (file.size > info.maxBytes) return ui.say(`파일은 ${Math.floor(info.maxBytes / 1048576)}MB까지 올릴 수 있습니다. 고른 파일은 ${size(file.size)}입니다.`, true);
      change(async () => { ui.say('올리는 중입니다…'); const out = await post('upload', { id: c.id, courses, file: await readFile(file) }); ticked.clear(); return out; }, out => '올렸습니다: ' + out.path);
    } else if (f.id === 'trNotify') {
      const date = f.elements.date.value;
      if (confirm(`아직 제출하지 않은 선생님들에게 기한 알림을 보낼까요?\n제출 기한: ${date}`)) change(() => post('notify', { id: c.id, date }), out => (out.sent ? `${out.sent}명에게 알림을 보냈습니다.` : '알릴 사람이 없습니다.'));
    } else if (f.id === 'trFolder') change(() => adminPost('folder', { path: f.elements.path.value }), '저장 폴더를 바꿨습니다.');
    else if (f.id === 'trBlock') change(() => adminPost('block', { staffId: f.elements.staffId.value, blocked: true, reason: f.elements.reason.value }), '차단했습니다.');
  });

  async function open(which) {
    if (which) tab = which;
    ui.dialog.showModal(); draw();
    await ui.act(load);
  }
  const forget = () => { info = status = admin = audit = null; files = []; names = {}; sel = ''; ticked.clear(); if (el('trEdit').open) el('trEdit').close(); };
  window.addEventListener('campus-staff-session', () => { if (ui.isOpen()) ui.act(load); });
  window.addEventListener('campus-staff-logout', () => { forget(); if (ui.isOpen()) ui.act(load); });

  window.CampusTraining = { open };
})();
