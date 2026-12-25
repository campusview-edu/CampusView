'use strict';
// 특별실 예약: 하루 현황판, 예약 창, 홈의 「내 교실 예약」, 학교 설정.
// 교실 정보(rooms.js)의 빈 교시도 여기 있는 예약 창을 엽니다. 겹침은 서버가 다시 확인하고 마지막으로 정합니다.
window.CampusBookings = (function () {
  const { h, el, call } = window.CampusUI, body = document.body;
  const get = p => call('/api/bookings' + p), post = (p, d) => call('/api/bookings' + p, d);
  const pad = n => String(n).padStart(2, '0'), ymd = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`, today = () => ymd(new Date());
  const day = iso => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d); };
  const move = (iso, n) => { const d = day(iso); d.setDate(d.getDate() + n); return ymd(d); };
  const nice = iso => { const d = day(iso); return `${d.getMonth() + 1}월 ${d.getDate()}일(${'일월화수목금토'[d.getDay()]})`; };
  const on = () => window.CampusHome?.features?.().booking !== 'off', signed = () => body.matches('.has-staff,.is-admin');
  const usable = () => on() && signed();
  const tellAll = () => window.dispatchEvent(new CustomEvent('campus-bookings-changed'));

  body.insertAdjacentHTML('beforeend', `
  <dialog id="bkBoard" class="ui-modal" aria-labelledby="bbTitle"><div class="ui-head"><div><h1 id="bbTitle">특별실 예약</h1><p>빈 칸을 누르면 예약합니다. 수업은 승인된 교체까지 반영합니다.</p></div><button type="button" data-bb="close">닫기</button></div>
    <div class="ri-day"><h2 id="bbDay"></h2><button type="button" data-bb="-1" aria-label="앞날">‹</button><input type="date" id="bbDate" aria-label="날짜"><button type="button" data-bb="1" aria-label="다음 날">›</button></div>
    <p class="ui-status" id="bbSay" role="status"></p><div id="bbBody"></div></dialog>
  <dialog id="bkForm" class="ui-modal" aria-labelledby="bfTitle"><div class="ui-head"><div><h1 id="bfTitle"></h1><p id="bfDay"></p></div></div>
    <form class="ui-form" id="bfForm"><fieldset><legend>교시</legend><div class="bk-periods" id="bfPeriods"></div></fieldset>
      <label class="ui-field">어디에 쓰나요<input id="bfWhat" maxlength="60" required autocomplete="off" placeholder="예: 과학 동아리 실험"></label>
      <label class="ui-field">매주 반복하면 끝나는 날 <small>한 번만 쓰면 비워 두세요</small><input type="date" id="bfUntil"></label>
      <p class="ui-status" id="bfSay" role="status"></p>
      <div class="ui-actions"><button type="button" id="bfCancel">취소</button><button class="primary" id="bfSave">예약하기</button></div></form></dialog>`);

  // ---------------------------------------------------------------- 예약 창
  let F = null;
  // room: 현황판의 한 줄(id·name·cells), data: 그날(date·times·last·approval), period: 누른 교시
  function form(room, data, period) {
    F = { room, data };
    el('bfTitle').textContent = `${room.name} 예약`; el('bfDay').textContent = nice(data.date) + (data.approval === 'manager' ? ' · 관리 선생님이 있는 교실은 확인을 받습니다' : '');
    el('bfPeriods').innerHTML = room.cells.filter(c => !c.lessons.length && !c.booking).map(c => `<label><input type="checkbox" value="${c.p}" ${c.p === period ? 'checked' : ''}> ${h(c.label)}${c.time ? ` <small>${h(c.time)}</small>` : ''}</label>`).join('');
    el('bfWhat').value = ''; el('bfUntil').value = ''; el('bfUntil').min = move(data.date, 7); el('bfUntil').max = data.last; el('bfUntil').disabled = move(data.date, 7) > data.last;
    note('bfSay', ''); el('bkForm').showModal(); el('bfWhat').focus();
  }
  function note(id, text, bad) { el(id).textContent = text; el(id).classList.toggle('bad', !!bad); }
  const flash = text => (typeof toast === 'function' ? toast(text) : alert(text));
  el('bfCancel').onclick = () => el('bkForm').close();
  el('bfForm').onsubmit = async e => {
    e.preventDefault();
    const periods = [...el('bfPeriods').querySelectorAll('input:checked')].map(i => +i.value);
    if (!periods.length) return note('bfSay', '교시를 하나 이상 고르세요.', true);
    el('bfSave').disabled = true;
    try {
      const out = await post('/book', { room: F.room.id, date: F.data.date, periods, purpose: el('bfWhat').value, ...(el('bfUntil').value ? { until: el('bfUntil').value } : {}) });
      el('bkForm').close();
      const text = `${out.booked.length}건을 ${out.waiting ? '신청했습니다. 관리 선생님이 확인하면 알려 드립니다.' : '예약했습니다.'}`;
      if (out.skipped.length) alert(`${text}\n\n이미 차 있어 뺀 것 ${out.skipped.length}건\n${out.skipped.slice(0, 12).map(s => s.text).join('\n')}`); else flash(text);
      tellAll();
    } catch (err) { note('bfSay', err.message, true); }
    finally { el('bfSave').disabled = false; }
  };
  async function drop(b) {
    if (!b) return;
    const whole = b.series && confirm(`매주 반복하는 예약입니다.\n${nice(b.date)}부터 남은 것을 모두 취소할까요?\n\n[확인] 모두 취소, [취소] 이 날만 고르기`);
    if (!whole && !confirm(`${b.roomName} ${nice(b.date)} ${b.label} 예약을 취소할까요?${b.mine ? '' : `\n${b.name} 선생님께 알립니다.`}`)) return;
    try { const out = await post('/cancel', { id: b.id, series: whole }); flash(`${out.count}건을 취소했습니다.`); } catch (e) { alert(e.message); }
    tellAll();
  }

  // ---------------------------------------------------------------- 하루 현황판
  let B = null, date = '', turn = 0;
  async function draw() {
    const mine = ++turn; el('bbDay').textContent = nice(date); el('bbDate').value = date;
    let r; try { r = await get('/board?date=' + date); } catch (e) { if (mine === turn) { B = null; el('bbBody').innerHTML = ''; note('bbSay', e.message, true); } return; }
    if (mine !== turn) return; B = r;
    // 쉬는 날이라도 이미 잡힌 예약이 있으면 표를 보여 취소할 수 있게 합니다.
    const cols = r.rooms[0]?.cells || [], n = r.closed && !r.rooms.some(x => x.cells.some(c => c.booking)) ? 0 : cols.length;
    note('bbSay', !r.rooms.length ? '예약을 받는 교실이 없습니다. 관리자가 학교 설정의 「특별실 예약」에서 고를 수 있습니다.' : r.closed ? `예약을 받지 않는 날입니다(${r.closed}).` : !r.canBook ? (date < today() ? '지난 날짜입니다.' : `${nice(r.last)}까지 예약할 수 있습니다.`) : r.off ? `${r.off}(학사일정)에는 수업이 없습니다. 예약은 할 수 있습니다.` : '');
    el('bbBody').innerHTML = !n ? '' : `<div class="ui-scroll"><table class="bk-board"><thead><tr><th>교실</th>${cols.map(c => `<th>${h(c.label)}${c.time ? `<br><small>${h(c.time)}</small>` : ''}</th>`).join('')}</tr></thead><tbody>${r.rooms.map((room, i) => `<tr><th><button type="button" class="bk-room" data-room-id="${h(room.id)}" data-room-date="${h(date)}">${h(room.name)}</button></th>${room.cells.map(c => `<td>${cell(room, c, i, r.canBook)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  }
  function cell(room, c, i, can) {
    const b = c.booking, lesson = c.lessons.map(x => `${h(x.c)} ${h(x.s)}`).join('<br>');
    if (b) return `<button type="button" class="bk-on ${b.clash ? 'bad' : ''}" data-bk-cell="${i}:${c.p}" title="${h(b.purpose)}"${b.mine || b.runs ? '' : ' disabled'}><b>${h(b.name)}</b><small>${b.clash ? `수업과 겹침: ${lesson}` : b.waiting ? '확인 기다림' : h(b.purpose)}</small></button>`;
    if (c.lessons.length) return `<span class="bk-lesson">${lesson}</span>`;
    return can ? `<button type="button" class="bk-free" data-bk-cell="${i}:${c.p}" aria-label="${h(room.name)} ${h(c.label)} 예약">＋</button>` : '';
  }
  async function open(iso) { if (!usable()) return; date = iso || today(); if (!el('bkBoard').open) el('bkBoard').showModal(); await draw(); }
  el('bbDate').onchange = e => { if (e.target.value) { date = e.target.value; draw(); } };
  el('bkBoard').addEventListener('click', e => {
    const b = e.target.closest('[data-bb],[data-bk-cell]'); if (!b) return;
    if (b.dataset.bb === 'close') return el('bkBoard').close();
    if (b.dataset.bb) { date = move(date, +b.dataset.bb); return void draw(); }
    const [i, p] = b.dataset.bkCell.split(':').map(Number), room = B.rooms[i], c = room.cells.find(x => x.p === p);
    if (c.booking) drop(c.booking); else form(room, B, p);
  });

  // ---------------------------------------------------------------- 홈: 내 교실 예약
  const card = document.createElement('section'); card.className = 'hm-card'; card.id = 'hmRooms'; card.dataset.feature = 'booking'; card.hidden = true;
  el('hmToday').after(card);
  let my = { mine: [], waiting: [] };
  async function refresh() {
    if (!usable()) { card.hidden = true; return; }
    try { my = await get('/mine'); } catch { card.hidden = true; return; }
    card.hidden = !my.mine.length && !my.waiting.length; if (card.hidden) return;
    const line = (b, i, kind) => `<li><span>${nice(b.date).split('(')[0]}</span><span><b>${h(b.roomName)}</b> ${kind === 'ask' ? `${h(b.name)} · ` : ''}${h(b.purpose)}${b.clash ? ' <span class="ui-pill bad">수업과 겹침</span>' : b.waiting && kind !== 'ask' ? ' <span class="ui-pill warn">확인 기다림</span>' : ''}<small class="bk-when">${nice(b.date).match(/\((.)\)/)?.[1] || ''}요일 ${h(b.label)}</small></span><span class="ui-actions">${kind === 'ask' ? `<button type="button" data-bk-yes="${i}">확인</button>` : ''}<button type="button" data-bk-no="${kind}:${i}">${kind === 'ask' ? '거절' : '취소'}</button></span></li>`;
    card.innerHTML = `<h2>내 교실 예약${my.mine.length > 4 ? `<small>모두 ${my.mine.length}건</small>` : ''}<span class="ui-fill"></span><button type="button" class="ui-link" data-bk-open>현황·예약</button></h2>
      ${my.waiting.length ? `<p class="ui-note">내가 관리하는 교실의 예약 신청입니다.</p><ul class="hm-lessons">${my.waiting.slice(0, 5).map((b, i) => line(b, i, 'ask')).join('')}</ul>` : ''}
      ${my.mine.length ? `<ul class="hm-lessons">${my.mine.slice(0, 4).map((b, i) => line(b, i, 'mine')).join('')}</ul>` : ''}`;
  }
  card.onclick = async e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.bkYes) { const x = my.waiting[+b.dataset.bkYes]; try { const out = await post('/accept', { id: x.id, series: x.series }); flash(`${out.count}건을 확인했습니다.`); } catch (err) { alert(err.message); } tellAll(); }
    else if (b.dataset.bkNo) { const [kind, i] = b.dataset.bkNo.split(':'); drop((kind === 'ask' ? my.waiting : my.mine)[+i]); }
  };
  document.addEventListener('click', e => { if (e.target.closest('[data-bk-open]')) open(); });
  window.addEventListener('campus-bookings-changed', () => { refresh(); if (el('bkBoard').open) draw(); });
  let was = '';
  const watch = () => { const now = `${signed()}|${body.classList.contains('no-booking')}`; if (now !== was) { was = now; if (!signed()) { el('bkBoard').close(); el('bkForm').close(); } refresh(); } };
  new MutationObserver(watch).observe(body, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('campus-staff-session', refresh);
  setTimeout(watch, 1500); setInterval(() => { if (!document.hidden) refresh(); }, 10 * 60 * 1000);

  // ---------------------------------------------------------------- 학교 설정 › 특별실 예약
  el('setMenu').insertAdjacentHTML('beforeend', '<button type="button" data-sec="booking" data-feature="booking">특별실 예약</button>');
  el('settingsDialog').querySelector('.hm-set-body').insertAdjacentHTML('beforeend', `<section data-sec="booking" hidden><h3>특별실 예약</h3>
    <p class="hm-lead">선생님들이 빈 교시에 예약할 수 있는 교실과 규칙을 정합니다. 처음에는 교실 목록에서 종류가 「특별실」, 「체육·강당」인 곳이 모두 켜져 있습니다.</p><div id="bsBox"></div></section>`);
  el('setMenu').addEventListener('click', e => { if (e.target.closest('[data-sec=booking]')) settingsBox(); });
  async function settingsBox() {
    const box = el('bsBox'); let r; try { r = await get('/settings'); } catch (e) { box.textContent = e.message; return; }
    const s = r.settings;
    box.innerHTML = `<form class="ui-form"><fieldset><legend>예약을 받는 교실</legend>${r.rooms.length ? `<div class="bk-rooms">${r.rooms.map(x => `<label><input type="checkbox" value="${h(x.id)}" ${x.on ? 'checked' : ''}> ${h(x.name)}</label>`).join('')}</div>` : '<p class="ui-note">교실 목록이 비어 있습니다. 「학교 생활 안내」의 교실 현황에서 먼저 추가하세요.</p>'}</fieldset>
      <div class="ui-fields"><label class="ui-field">며칠 앞까지<input type="number" inputmode="numeric" name="ahead" min="1" max="200" value="${s.ahead}" required></label>
      <label class="ui-field">한 사람이 한 주에 몇 번 <small>0이면 제한 없음</small><input type="number" inputmode="numeric" name="weekly" min="0" max="50" value="${s.weekly}" required></label></div>
      <label class="ui-field">예약 확인<select name="approval"><option value="off">바로 예약됨</option><option value="manager" ${s.approval === 'manager' ? 'selected' : ''}>교실의 관리 선생님이 확인</option></select><small>관리 선생님이 없는 교실은 언제나 바로 예약됩니다.</small></label>
      <fieldset><legend>방과 후 시간</legend><div id="bsAfter"></div><button type="button" data-bs-add>시간 추가</button><p class="ui-note">시간표의 마지막 교시 뒤에 이 이름으로 나옵니다. 시작 시각은 비워 두어도 됩니다.</p></fieldset>
      <fieldset><legend>수업이 없는 날의 예약</legend><div class="bk-rooms">${[['saturday', '토요일'], ['vacation', '방학'], ['holiday', '공휴일·휴업일']].map(([k, t]) => `<label><input type="checkbox" name="${k}" ${s[k] ? 'checked' : ''}> ${t}</label>`).join('')}</div><p class="ui-note">방학과 공휴일은 학사일정에 넣은 날짜를 따릅니다. 일요일은 받지 않습니다.</p></fieldset>
      <p class="ui-status" role="status"></p><div class="ui-actions"><button class="primary">예약 설정 저장</button></div></form>`;
    const f = box.querySelector('form'), say = f.querySelector('.ui-status');
    const slot = a => el('bsAfter').insertAdjacentHTML('beforeend', `<div class="bk-slot" data-id="${a.id || ''}"><input name="an" maxlength="12" value="${h(a.name)}" aria-label="방과 후 시간 이름" required><input type="time" name="at" value="${h(a.time)}" aria-label="시작 시각"><button type="button" data-bs-del>빼기</button></div>`);
    s.after.forEach(slot);
    f.onclick = e => { if (e.target.closest('[data-bs-del]')) e.target.closest('.bk-slot').remove(); else if (e.target.closest('[data-bs-add]')) { if (el('bsAfter').children.length < 8) slot({ name: `방과 후 ${el('bsAfter').children.length + 1}`, time: '' }); } };
    f.onsubmit = async e => {
      e.preventDefault(); const picked = [...f.querySelectorAll('.bk-rooms input:checked')].map(i => i.value), before = r.rooms.filter(x => x.on).map(x => x.id);
      // 고른 교실이 그대로면 「종류로 정하기」를 유지해 나중에 추가한 특별실도 저절로 들어갑니다.
      const same = picked.length === before.length && picked.every(x => before.includes(x));
      try { r = { ...r, ...await post('/settings', { settings: { ahead: +f.ahead.value, weekly: +f.weekly.value, approval: f.approval.value, saturday: f.saturday.checked, vacation: f.vacation.checked, holiday: f.holiday.checked,
        after: [...el('bsAfter').children].map(x => ({ id: +x.dataset.id || 0, name: x.querySelector('[name=an]').value, time: x.querySelector('[name=at]').value })), ...(same ? {} : { rooms: picked }) } }), rooms: r.rooms.map(x => ({ ...x, on: picked.includes(x.id) })) }; await settingsBox(); box.querySelector('.ui-status').textContent = '저장했습니다.'; tellAll(); }
      catch (err) { say.classList.add('bad'); say.textContent = err.message; }
    };
  }
  return { open, form, drop, usable, board: (id, iso) => get(`/board?date=${iso}&room=${encodeURIComponent(id)}`) };
})();
