'use strict';
// 홈 정리: 홈의 칸을 숨기거나 순서를 바꾸고, 바로 가기를 고릅니다. 로그인에 저장하므로(homes.py) 어느 PC에서나 같습니다.
// 칸의 내용은 각 화면 파일이 그리고, 여기서는 자리만 정합니다. 보일 것이 없는 칸은 스스로 숨습니다.
(function () {
  const { h, el } = window.CampusUI, Home = window.CampusHome, body = document.body;
  // [이름, 자리, 제목, 켜 둔 기능, 설명] 순서가 처음 순서입니다.
  const PARTS = [
    ['today', 'hmToday', '오늘 내 수업', 'timetable', '', 'top'],
    ['deadlines', 'hmDeadlines', '할 일', 'reminders', '새 소식과 다가오는 기한', 'main'],
    ['collect', 'hmCollect', '낼 자료', 'collect', '', 'main'],
    ['alerts', 'hmAlerts', '학사일정 알림', 'timetable', '시간표를 관리하는 분께만 나옵니다', 'main'],
    ['proctor', 'hmProctor', '내 시험 감독', 'proctor', '', 'side'],
    ['duties', 'hmDuties', '내 당번', 'duties', '', 'side'],
    ['rooms', 'hmRooms', '내 교실 예약', 'booking', '', 'side'],
    ['faults', 'hmFaults', '고장 신고', 'faults', '', 'side'],
    ['loans', 'hmLoans', '빌린 기기', 'loans', '', 'side'],
    ['events', 'hmPlan', '학교 일정', 'staff', '', 'side'],
  ].map(([key, id, title, feature, hint, place]) => ({ key, id, title, feature, hint, place }));
  const part = key => PARTS.find(p => p.key === key);
  let state = { signedIn: false, home: null, maxLinks: 8, csrfToken: '' };

  // 저장한 순서에 없는 칸(나중에 생긴 기능)은 처음 자리 순서대로 뒤에 붙습니다.
  const orderOf = home => { const kept = (home?.order || []).filter(part); return [...kept, ...PARTS.map(p => p.key).filter(k => !kept.includes(k))]; };
  // 관리자로만 로그인하면 개인 할 일이 없으므로, 처리할 고장 접수를 넓은 칸에 둡니다.
  const placeOf = p => (p.place === 'side' && Home.adminOnly() && p.key === 'faults' ? 'main' : p.place);

  function settle() {
    if (Home.view() !== 'home') return;
    const hidden = state.home?.hidden || [];
    PARTS.forEach(p => el(p.id)?.classList.toggle('hm-off', hidden.includes(p.key)));
    for (const [place, box] of [['main', el('hmMain')], ['side', el('hmSide')]]) {
      const want = orderOf(state.home).map(part).filter(p => placeOf(p) === place).map(p => el(p.id)).filter(Boolean);
      if (want.some((n, i) => box.children[i] !== n)) box.append(...want);
      const seen = [...box.children].filter(n => getComputedStyle(n).display !== 'none');
      [...box.children].forEach(n => n.classList.toggle('hm-first', n === seen[0]));
      box.classList.toggle('hm-none', !seen.length);
    }
    el('hmTidy').hidden = !state.signedIn;
  }

  async function load() {
    try { state = await window.CampusAPI.request('/api/home'); } catch { return; }
    Home.redraw(); settle();
  }

  // ---------------------------------------------------------------- 창
  body.insertAdjacentHTML('beforeend', `<dialog id="hmSet" class="ui-modal" aria-labelledby="hmSetTitle"><form class="ui-form" id="hmSetForm">
    <h2 id="hmSetTitle">홈 정리</h2><p class="ui-status" role="status"></p>
    <fieldset><legend>보일 칸과 순서</legend><small>보일 내용이 없는 칸은 저절로 숨습니다.</small><ul class="ui-rows hm-parts" id="hmParts"></ul></fieldset>
    <fieldset><legend>바로 가기</legend><small id="hmLinkNote"></small><div class="ui-checks" id="hmPick"></div></fieldset>
    <div class="ui-bar end"><button type="button" id="hmReset">처음대로</button><span class="ui-fill"></span><button type="button" id="hmCancel">취소</button><button class="primary" id="hmSave">저장</button></div></form></dialog>`);
  const dialog = el('hmSet'), form = el('hmSetForm');
  const say = text => { const s = form.querySelector('.ui-status'); s.textContent = text; s.classList.toggle('bad', !!text); };
  let draft = null;
  const usable = p => Home.on(p.feature) && !(Home.adminOnly() && ['today', 'deadlines', 'collect'].includes(p.key));
  // 넓은 칸과 옆 칸은 따로 움직입니다. 순서를 바꿀 짝은 같은 자리의 이웃입니다.
  const group = p => draft.order.map(part).filter(x => usable(x) && placeOf(x) === placeOf(p));

  function draw() {
    const names = { top: '맨 위', main: '넓은 칸', side: '옆 칸' };
    el('hmParts').innerHTML = ['top', 'main', 'side'].flatMap(place => draft.order.map(part).filter(p => usable(p) && placeOf(p) === place)).map(p => {
      const near = group(p), at = near.indexOf(p);
      return `<li class="ui-row"><span>${at ? '' : names[placeOf(p)]}</span><label><input type="checkbox" data-part="${p.key}" ${draft.hidden.includes(p.key) ? '' : 'checked'}><span>${h(p.title)}${p.hint ? `<small>${h(p.hint)}</small>` : ''}</span></label>
        <div class="ui-row-actions">${near.length > 1 ? `<button type="button" data-move="${p.key}:-1" aria-label="${h(p.title)} 위로" ${at ? '' : 'disabled'}>↑</button><button type="button" data-move="${p.key}:1" aria-label="${h(p.title)} 아래로" ${at < near.length - 1 ? '' : 'disabled'}>↓</button>` : ''}</div></li>`; }).join('');
    const full = draft.links.length >= state.maxLinks;
    el('hmLinkNote').textContent = `고른 순서대로 놓입니다. ${state.maxLinks}개까지 고를 수 있습니다.`;
    el('hmPick').innerHTML = Home.links().map(x => { const n = draft.links.indexOf(x.k); return `<label><input type="checkbox" data-pick="${x.k}" ${n < 0 ? full ? 'disabled' : '' : 'checked'}>${h(x.t)}</label>`; }).join('');
  }
  function open() {
    draft = { order: orderOf(state.home), hidden: [...(state.home?.hidden || [])], links: [...(state.home?.links || Home.links().slice(0, 6).map(x => x.k))] };
    say(''); draw(); dialog.showModal();
  }
  form.addEventListener('change', e => {
    const { part: key, pick } = e.target.dataset;
    if (key) draft.hidden = e.target.checked ? draft.hidden.filter(k => k !== key) : [...draft.hidden, key];
    if (pick) { draft.links = e.target.checked ? [...draft.links, pick] : draft.links.filter(k => k !== pick); draw(); form.querySelector(`[data-pick="${pick}"]`)?.focus(); }
  });
  form.addEventListener('click', e => {
    const b = e.target.closest('[data-move]'); if (!b) return;
    const [key, step] = b.dataset.move.split(':'), near = group(part(key)), other = near[near.indexOf(part(key)) + +step]; if (!other) return;
    const a = draft.order.indexOf(key), z = draft.order.indexOf(other.key);
    [draft.order[a], draft.order[z]] = [other.key, key];
    draw();
    (form.querySelector(`[data-move="${key}:${step}"]:not(:disabled)`) || form.querySelector(`[data-move="${key}:${-step}"]`))?.focus();
  });
  async function save(home) {
    try {
      state.home = (await window.CampusAPI.request('/api/home', { method: 'POST', headers: { 'X-CSRF-Token': state.csrfToken }, body: JSON.stringify({ home }) })).home;
      dialog.close(); Home.redraw(); settle(); window.CampusReminders?.repaint();
    } catch (e) { say(e.message); }
  }
  form.addEventListener('submit', e => { e.preventDefault(); save(draft); });
  el('hmReset').onclick = () => save(null);
  el('hmCancel').onclick = () => dialog.close();
  el('hmTidy').onclick = open;

  // 칸이 스스로 나타나거나 숨을 때, 로그인이 바뀔 때 자리를 다시 맞춥니다.
  window.CampusHomeSet = { settle, open, links: () => state.home?.links || null };
  new MutationObserver(settle).observe(el('hmCols'), { attributes: true, attributeFilter: ['hidden'], subtree: true });
  let was = '';
  const watch = () => { const now = body.matches('.has-staff') + '|' + body.matches('.is-admin'); if (now !== was) { was = now; if (dialog.open) dialog.close(); state = { ...state, signedIn: false, home: null }; load(); } };
  new MutationObserver(watch).observe(body, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('campus-staff-session', load);
  watch(); settle();
})();
