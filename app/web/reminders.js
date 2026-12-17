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
    let res;
    try { res = await fetch('/api/reminders/' + action, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': info.csrfToken || '' }, body: JSON.stringify(body || {}) }); } catch { throw Error('서버에 연결할 수 없습니다.'); }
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
      <div><b>${h(i.title)}</b><small>${h([i.dateText, from, progress].filter(Boolean).join(' · '))}</small>
        ${!small && i.note ? `<p>${h(i.note)}</p>` : ''}
        ${!small && wait.length && wait.length < i.total ? `<small>아직: ${h(wait.slice(0, 12).join(', '))}${wait.length > 12 ? ` 외 ${wait.length - 12}명` : ''}</small>` : ''}</div>
      <div class="ui-row-actions">${i.receiving && !i.closed ? `<button type="button" data-rm="${i.done ? 'undone' : 'done'}">${i.done ? '완료 취소' : '완료'}</button>` : ''}
        ${!small && i.own ? `<button type="button" data-rm="edit">고치기</button><button type="button" data-rm="delete" class="ui-danger">지우기</button>` : ''}</div></li>`;
  }
  const rows = (list, empty, small) => list.length ? `<ul class="ui-rows">${list.map(i => row(i, small)).join('')}</ul>` : `<p class="ui-empty">${empty}</p>`;

  function paintHome() {
    const box = el('hmDeadlines'); if (!box) return;
    const n = info.count, list = todo(), fresh = list.filter(alertOf), shown = [...fresh, ...list.filter(i => !alertOf(i))].slice(0, 5);
    box.innerHTML = `<h2>다가오는 기한${n ? `<small>새 알림 ${n}건</small>` : ''}<span class="ui-fill"></span>
        ${n > 1 ? '<button type="button" data-rm="ackall">모두 확인</button>' : ''}${info.signedIn ? '<button type="button" data-rm="new" class="primary">새 기한</button>' : ''}</h2>
      ${failed ? `<p class="ui-empty">${h(failed)}</p>` : !info.signedIn ? '<p class="ui-empty">교직원 로그인을 하면 받은 기한이 보이고, 새 기한도 만들 수 있습니다.</p><button type="button" data-hm-login>교직원 로그인</button>'
        : rows(shown, '지금 해야 할 기한이 없습니다.', true) + (list.length > shown.length ? `<button type="button" class="ui-link" data-rm="all">모두 보기 (${list.length}개)</button>` : '')}`;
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
    if (!info.signedIn) {
      ui.body.innerHTML = `<section class="ui-section"><p class="ui-empty">${h(failed || '교직원 로그인을 하면 기한을 만들고 받을 수 있습니다.')}</p>
        <button type="button" class="primary" data-hm-login>교직원 로그인</button></section>`;
      return;
    }
    const lists = { todo: [todo(), '지금 해야 할 기한이 없습니다.'], made: [made(), '내가 만들어 둔 기한이 없습니다.'], done: [finished(), '끝난 기한이 없습니다.'] };
    ui.body.innerHTML = `<div class="ui-tabs" role="tablist">${[['todo', '해야 할 기한'], ['made', '내가 만든 기한'], ['done', '끝난 기한'], ['pc', '내 PC에서 받기']]
        .map(([k, t]) => `<button type="button" role="tab" aria-selected="${k === tab}" data-tab="${k}">${t}${lists[k]?.[0].length ? ` <small>${lists[k][0].length}</small>` : ''}</button>`).join('')}</div>
      ${tab === 'pc' ? pcBox() : `<section class="ui-section">${info.count && tab === 'todo' ? `<div class="ui-bar"><span>새로 다가온 기한이 ${info.count}건 있습니다.</span><button type="button" data-rm="ackall">모두 확인</button></div>` : ''}${rows(...lists[tab])}</section>`}`;
  }
  // 선생님 PC 연결: 프로그램 내려받기 → 연결 번호 → 연결된 PC
  function pcBox() {
    const local = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
    return `<section class="ui-section"><h2>1. 프로그램 내려받기</h2>
        <p>기한이 다가오면 화면 오른쪽 아래에 알려 줍니다. CampusView를 열어 두지 않아도 됩니다.</p>
        <div class="ui-bar"><a class="ui-button" href="/CampusTray.exe" download>CampusTray.exe 내려받기</a></div>
        <p class="ui-note">처음 실행할 때 「Windows의 PC 보호」가 뜨면 [추가 정보] › [실행]을 누르세요. 학교에서 만든 서명 없는 프로그램이라 나오는 안내입니다.</p></section>
      <section class="ui-section"><h2>2. 연결 번호 넣기</h2>
        ${code ? `<p>프로그램의 주소 칸에 아래 글자를 그대로 붙여 넣으세요. 10분 안에 한 번만 쓸 수 있습니다.</p>
          <div class="ui-bar"><input class="ui-code" id="rmCode" readonly aria-label="연결 글자" value="${h(location.origin + '#' + code)}"><button type="button" class="primary" data-rm="copy">복사</button><button type="button" data-rm="code">번호 다시 받기</button></div>
          ${local ? '<p class="ui-note bad">지금 서버 PC에서 열어 주소가 이 PC 안에서만 통합니다. 다른 PC를 연결하려면 그 PC에서 CampusView를 열어 번호를 받으세요.</p>' : ''}`
          : '<p>번호를 받으면 프로그램에 붙여 넣을 글자가 나옵니다.</p><div class="ui-bar"><button type="button" class="primary" data-rm="code">연결 번호 받기</button></div>'}</section>
      <section class="ui-section"><h2>연결된 PC</h2>
        ${info.devices.length ? `<ul class="ui-rows">${info.devices.map(d => `<li class="ui-row wide"><div><b>${h(d.name)}</b><small>마지막 확인 ${h(new Date(d.seenAt).toLocaleString('ko-KR', { dateStyle: 'medium', timeStyle: 'short' }))}</small></div>
          <div class="ui-row-actions"><button type="button" class="ui-danger" data-device="${h(d.id)}">연결 끊기</button></div></li>`).join('')}</ul>` : '<p class="ui-empty">연결된 PC가 없습니다.</p>'}</section>`;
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
          <button type="button" data-all="1">보이는 사람 모두</button><button type="button" data-all="">모두 빼기</button></div>
        <div class="ui-people" id="rmPeople"></div><p class="ui-note" id="rmChosen" aria-live="polite"></p>
        ${gone.length ? `<p class="ui-note">교직원 명렬에서 빠진 선생님 ${gone.length}명은 저장하면 받는 사람에서도 빠집니다.</p>` : ''}</fieldset>
      <p class="ui-status" role="alert"></p>
      <div class="ui-bar end"><button type="button" data-cancel>취소</button><button type="submit" class="primary">${item ? '저장' : '만들기'}</button></div></form>`;
    const form = d.querySelector('form'), status = d.querySelector('.ui-status');
    const shown = () => info.people.filter(p => (!el('rmDept').value || p.dept === el('rmDept').value) && (p.name + p.dept + p.subject).includes(el('rmFind').value.trim()));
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
      else if (b.dataset.all !== undefined) { if (b.dataset.all) shown().forEach(p => chosen.add(p.id)); else chosen.clear(); people(); }
    };
    form.onsubmit = async e => {
      e.preventDefault(); const go = form.querySelector('[type=submit]'); go.disabled = true; status.textContent = '';
      try {
        await send('save', { ...(item ? { id: item.id } : {}), title: form.title.value, note: form.note.value, date: form.date.value, time: form.time.value,
          leads: [...form.querySelectorAll('[name=lead]:checked')].map(x => x.value).concat(other.filter(l => l[0] !== 'm' || form.time.value)), people: [...chosen] });
        d.close(); toast(item ? '기한을 고쳤습니다.' : `${chosen.size}명에게 알리도록 기한을 만들었습니다.`);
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
    else if (what === 'ackall') act(() => send('ack', { keys: info.alerts.filter(a => !a.acked).map(a => a.key) }));
    else if (what === 'delete') { if (confirm(`「${item.title}」 기한을 지울까요?\n받은 선생님들의 목록에서도 사라지며 되돌릴 수 없습니다.`)) act(() => send('delete', { id })); }
    else if (what === 'code') act(async () => { code = (await post('code')).code; draw(); });
    else if (what === 'copy') { el('rmCode').select(); document.execCommand('copy'); toast('복사했습니다. 프로그램의 주소 칸에 붙여 넣으세요.'); }   // http 주소에서는 navigator.clipboard를 쓸 수 없습니다
  }
  ui.dialog.addEventListener('click', click);
  el('hmDeadlines')?.addEventListener('click', click);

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

  window.CampusReminders = { open, refresh, count: () => info.count };
})();
