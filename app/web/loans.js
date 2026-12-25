'use strict';
// 기기 대여: 빌리는 창(날짜 먼저, 그 기간에 남은 기기), 홈의 「빌린 기기」, 대여 목록(담당 선생님은 전체), 학교 설정.
// 남은 대수는 서버가 다시 세고 마지막으로 정합니다. 기기의 상태는 바꾸지 않습니다.
window.CampusLoans = (function () {
  const { h, el, call } = window.CampusUI, body = document.body;
  const get = p => call('/api/loans/' + p), post = (p, d) => call('/api/loans/' + p, d);
  const day = iso => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d); };
  const pad = n => String(n).padStart(2, '0'), move = (iso, n) => { const d = day(iso); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
  const nice = iso => { const d = day(iso); return `${d.getMonth() + 1}월 ${d.getDate()}일(${'일월화수목금토'[d.getDay()]})`; };
  const span = x => (x.from === x.to ? `${nice(x.from)} 하루` : `${nice(x.from)}부터 ${nice(x.to)}까지`);
  const signed = () => body.matches('.has-staff,.is-admin');
  const usable = () => { const f = window.CampusHome?.features?.(); return signed() && !!f && f.loans !== 'off' && f.assets !== 'off'; };
  const flash = text => (typeof toast === 'function' ? toast(text) : alert(text));
  function note(id, text, bad) { el(id).textContent = text || ''; el(id).classList.toggle('bad', !!bad); }
  const EMPTY = { loans: [], runs: false, canBorrow: false, items: 0 };
  let data = EMPTY, filter = 'open';

  body.insertAdjacentHTML('beforeend', `
  <dialog id="lnForm" class="ui-modal" aria-labelledby="lfTitle"><div class="ui-head"><div><h1 id="lfTitle">기기 빌리기</h1><p>내 이름으로 빌립니다. 학생 이름은 적지 마세요.</p></div></div>
    <form class="ui-form" id="lfForm"><div class="ui-fields"><label class="ui-field">빌리는 날<input type="date" id="lfFrom" required></label><label class="ui-field">돌려주는 날<input type="date" id="lfTo" required></label></div>
      <fieldset><legend>빌릴 기기</legend><input id="lfFind" autocomplete="off" aria-label="기기 찾기" placeholder="이름, 종류, 관리번호로 찾기"><div class="ln-items" id="lfItems"></div></fieldset>
      <label class="ui-field" id="lfQtyBox">몇 대<input type="number" inputmode="numeric" id="lfQty" min="1" step="1" required></label>
      <label class="ui-field">어디에 쓰나요<input id="lfWhat" maxlength="60" required autocomplete="off" placeholder="예: 2학년 과학 탐구 발표"></label>
      <p class="ui-status" id="lfSay" role="status"></p>
      <div class="ui-actions"><button type="button" id="lfCancel">취소</button><button class="primary" id="lfSave">빌리기</button></div></form></dialog>
  <dialog id="lnList" class="ui-modal" aria-labelledby="llTitle"><div class="ui-head"><div><h1 id="llTitle">기기 대여 목록</h1><p id="llLead"></p></div><button type="button" id="llClose">닫기</button></div>
    <p class="ui-status" id="llSay" role="status"></p><div id="llBody"></div></dialog>`);
  function got(next) { data = next; card(); if (el('lnList').open) draw(); }
  async function load() { got(await get('list')); }

  // ---------------------------------------------------------------- 빌리기
  let free = null, picked = '', turn = 0;
  async function borrow() {
    if (!usable()) return;
    try { await load(); } catch (e) { return alert(e.message); }
    if (!data.canBorrow) return alert('기기는 선생님 이름으로 빌립니다. 교직원으로 로그인해 주세요.');
    picked = ''; free = null; for (const i of ['lfFind', 'lfWhat']) el(i).value = ''; el('lfQty').value = 1; note('lfSay', '');
    el('lfFrom').min = el('lfFrom').value = el('lfTo').value = data.today; el('lfFrom').max = data.last;
    el('lnForm').showModal(); await look();
  }
  async function look() {
    const mine = ++turn, from = el('lfFrom').value;
    if (from) { el('lfTo').min = from; el('lfTo').max = move(from, data.days - 1); if (el('lfTo').value < from) el('lfTo').value = from; if (el('lfTo').value > el('lfTo').max) el('lfTo').value = el('lfTo').max; }
    free = null; note('lfSay', '');
    if (!from) return items();
    try { const r = await get(`free?from=${from}&to=${el('lfTo').value}`); if (mine === turn) free = r; } catch (e) { if (mine === turn) note('lfSay', e.message, true); }
    if (mine === turn) items();
  }
  function items() {
    const all = free?.items || [], q = el('lfFind').value.replace(/\s/g, '').toLowerCase();
    if (!all.some(x => x.id === picked && x.left)) picked = all.length === 1 && all[0].left ? all[0].id : '';      // 하나뿐이면 골라 둡니다
    const hits = all.filter(x => x.id === picked || [x.name, x.kind, x.model, x.mgmt, x.place].join(' ').replace(/\s/g, '').toLowerCase().includes(q));
    el('lfFind').hidden = all.length < 9;
    el('lfItems').innerHTML = hits.slice(0, 60).map(x => `<label><input type="radio" name="lfItem" value="${h(x.id)}" ${x.id === picked ? 'checked' : ''} ${x.left ? '' : 'disabled'}><span><b>${h(x.name)}</b><small>${h([x.kind !== x.name && x.kind, x.place, x.mgmt].filter(Boolean).join(' · '))}</small></span><span class="ui-pill ${x.left ? 'good' : x.problem ? 'warn' : ''}">${x.problem ? h(x.problem) : !x.left ? '모두 빌려 감' : x.qty > 1 ? `${x.left}대 남음` : '빌릴 수 있음'}</span></label>`).join('')
      + (hits.length > 60 ? `<p class="ui-note">외 ${hits.length - 60}건. 찾는 말을 더 적어 주세요.</p>` : '')
      || `<p class="ui-empty">${!free ? '날짜를 고르면 그때 빌릴 수 있는 기기가 나옵니다.' : all.length ? '찾는 기기가 없습니다.' : '빌려 주는 기기가 없습니다. 관리자가 기기 상태를 「보관」으로 바꾸거나 학교 설정의 「기기 대여」에서 고르면 나옵니다.'}</p>`;
    count();
  }
  function count() { const x = free?.items.find(i => i.id === picked), n = x?.left || 1; el('lfQtyBox').hidden = n < 2; el('lfQty').max = n; el('lfQty').value = Math.min(n, Math.max(1, +el('lfQty').value || 1)); }
  el('lfFrom').onchange = el('lfTo').onchange = look;
  el('lfFind').oninput = items;
  el('lfFind').onkeydown = e => { if (e.key === 'Enter') e.preventDefault(); };
  el('lfItems').onchange = e => { picked = e.target.value; count(); note('lfSay', ''); };
  el('lfCancel').onclick = () => el('lnForm').close();
  el('lfForm').onsubmit = async e => {
    e.preventDefault();
    if (!picked) return note('lfSay', '빌릴 기기를 고르세요.', true);
    el('lfSave').disabled = true;
    try {
      const to = el('lfTo').value; got(await post('borrow', { item: picked, qty: +el('lfQty').value, from: el('lfFrom').value, to, purpose: el('lfWhat').value }));
      el('lnForm').close(); flash(`빌렸습니다. ${nice(to)}까지 돌려주세요.`);
    } catch (err) { await look(); note('lfSay', err.message, true); }          // 그사이 다른 선생님이 빌렸으면 남은 대수를 다시 보여 줍니다
    finally { el('lfSave').disabled = false; }
  };
  async function back(id) {
    const x = data.loans.find(l => l.id === id); if (!x) return;
    const soon = x.state === 'soon', who = x.mine ? '' : `\n${x.who} 선생님께 알립니다.`;
    if (!confirm(soon ? `${x.name} ${x.qty}대, ${span(x)} 빌리기로 한 것을 취소할까요?${who}` : `${x.name} ${x.qty}대를 ${x.mine ? '모두 제자리에 돌려놓으셨나요?' : `모두 돌려받으셨나요?${who}`}`)) return;
    try { const out = await post('return', { id }); got(out); flash(out.cancelled ? '취소했습니다.' : '돌려준 것으로 적었습니다.'); } catch (e) { alert(e.message); load().catch(() => { }); }
  }

  // ---------------------------------------------------------------- 홈의 카드와 대여 목록
  const pill = x => `<span class="ui-pill ${{ late: 'bad', out: 'accent', back: 'good' }[x.state] || ''}">${{ late: `${x.late}일 늦음`, out: '빌림', soon: '예정', back: '돌려줌' }[x.state]}</span>`;
  const line = (x, all) => `<li>${pill(x)}<span><b>${h(x.name)}</b> ${x.qty}대${x.problem ? ` <span class="ui-pill warn">${h(x.problem)}</span>` : ''}<small class="bk-when">${all ? `${h(x.who)} · ` : ''}${span(x)}</small><small class="bk-when">${h(x.purpose)}${x.state === 'back' ? ` · ${nice(x.returned)} ${h(x.by)} 확인` : ''}</small></span>${x.state === 'back' ? '<span></span>' : `<button type="button" data-ln-back="${h(x.id)}">${x.state === 'soon' ? '취소' : '돌려줌'}</button>`}</li>`;
  const box = document.createElement('section'); box.className = 'hm-card'; box.id = 'hmLoans'; box.dataset.feature = 'loans'; box.hidden = true; el('hmFaults').after(box);
  function card() {
    const live = data.loans.filter(x => x.state !== 'back'), mine = live.filter(x => x.mine), late = live.filter(x => x.state === 'late' && !x.mine).length;
    box.hidden = !mine.length && !late && !(data.runs && live.length); if (box.hidden) return;
    box.innerHTML = `<h2>빌린 기기${mine.length > 4 ? `<small>모두 ${mine.length}건</small>` : ''}<span class="ui-fill"></span><button type="button" class="ui-link" data-ln-open>${data.runs ? '전체 목록' : '대여 목록'}</button></h2>${late ? `<p class="ui-status bad">다른 선생님이 빌린 기기 ${late}건이 늦어지고 있습니다.</p>` : ''}
      ${mine.length ? `<ul class="hm-lessons">${mine.slice(0, 4).map(x => line(x)).join('')}</ul>` : data.runs ? `<p class="hm-empty">학교에서 빌려 간 기기가 ${live.length}건 있습니다.</p>` : ''}`;
  }
  function draw() {
    const open = data.loans.filter(x => x.state !== 'back'), ended = data.loans.filter(x => x.state === 'back'), rows = filter === 'open' ? open : ended;
    el('llLead').textContent = data.runs ? '우리 학교의 대여를 모두 봅니다. 기기를 돌려받으면 [돌려줌]을 누르세요.' : '내가 빌린 기기입니다.';
    el('llBody').innerHTML = `<div class="ui-actions ri-go">${data.canBorrow && data.items ? '<button type="button" class="primary" data-ln-borrow>기기 빌리기</button>' : ''}${[['open', `빌림·예정 ${open.length}`], ['back', '돌려준 것']].map(([k, t]) => `<button type="button" data-ln-filter="${k}" aria-pressed="${filter === k}">${t}</button>`).join('')}</div>
      ${rows.length ? `<ul class="hm-lessons ln-list">${rows.map(x => line(x, data.runs)).join('')}</ul>` : `<p class="ui-empty">${filter === 'open' ? '빌려 간 기기가 없습니다.' : '돌려준 기록이 없습니다.'}</p>`}`;
  }
  async function open() { if (!usable()) return; filter = 'open'; note('llSay', ''); try { await load(); } catch (e) { return alert(e.message); } if (!el('lnList').open) el('lnList').showModal(); draw(); }
  el('llClose').onclick = () => el('lnList').close();
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-ln-borrow],[data-ln-open],[data-ln-back],[data-ln-filter]'); if (!b) return; const d = b.dataset;
    if ('lnBorrow' in d) borrow(); else if ('lnOpen' in d) open(); else if (d.lnBack) back(d.lnBack); else { filter = d.lnFilter; draw(); }
  });
  async function refresh() { if (!usable()) { box.hidden = true; return; } try { await load(); } catch { box.hidden = true; } }
  let was = '';
  const watch = () => { const now = `${signed()}|${body.classList.contains('is-admin')}|${usable()}`; if (now === was) return; was = now; if (!usable()) { data = EMPTY; el('lnList').close(); el('lnForm').close(); } refresh(); };
  new MutationObserver(watch).observe(body, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('campus-staff-session', refresh);
  setTimeout(watch, 1500); setInterval(() => { if (!document.hidden && !el('lnList').open) refresh(); }, 10 * 60 * 1000);
  const searchItems = () => [{ k: '메뉴', t: '기기 빌리기', d: '보관 중인 노트북·태블릿 등', q: '기기 빌리기 대여 노트북 태블릿 예약', go: borrow }, { k: '메뉴', t: '기기 대여 목록', d: '빌린 기기 돌려주기', q: '기기 대여 목록 빌린 기기 반납 돌려주기', go: open }];

  // ---------------------------------------------------------------- 학교 설정 › 기기 대여
  el('setMenu').insertAdjacentHTML('beforeend', '<button type="button" data-sec="loans" data-feature="loans">기기 대여</button>');
  el('settingsDialog').querySelector('.hm-set-body').insertAdjacentHTML('beforeend', `<section data-sec="loans" hidden><h3>기기 대여</h3>
    <p class="hm-lead">선생님들이 빌릴 수 있는 기기와 날짜를 정합니다. 승인 없이 바로 빌립니다. 돌려받은 것은 빌린 선생님, 관리자, 「권한」에서 「기기 고장 담당」을 받은 선생님이 적습니다.</p><div id="lsBox"></div></section>`);
  el('setMenu').addEventListener('click', e => { if (e.target.closest('[data-sec=loans]')) settingsBox(); });
  async function settingsBox(saved) {
    const root = el('lsBox'); let r = saved; try { r = r || await get('settings'); } catch (e) { root.textContent = e.message; return; }
    const s = r.settings, chosen = new Set(r.devices.filter(d => d.on).map(d => d.id));
    root.innerHTML = `<form class="ui-form"><div class="ui-fields"><label class="ui-field">한 번에 며칠까지<input type="number" inputmode="numeric" name="days" min="1" max="200" value="${s.days}" required></label><label class="ui-field">며칠 앞까지 <small>0이면 오늘만</small><input type="number" inputmode="numeric" name="ahead" min="0" max="200" value="${s.ahead}" required></label></div>
      <label class="ui-field">빌려 주는 기기<select name="how"><option value="auto">상태가 「보관」인 기기 모두</option><option value="pick" ${s.items ? 'selected' : ''}>직접 고르기</option></select><small>「점검 필요」, 「고장」, 「폐기 예정」인 기기는 어느 쪽이든 새로 빌릴 수 없습니다.</small></label>
      <fieldset id="lsPick"><legend></legend><input name="find" autocomplete="off" aria-label="기기 찾기" placeholder="이름, 종류, 위치, 관리번호로 찾기"><div class="ln-items"></div></fieldset>
      <p class="ui-status" role="status">${saved ? '저장했습니다.' : ''}</p><div class="ui-actions"><button class="primary">대여 설정 저장</button></div></form>`;
    const f = root.querySelector('form'), say = f.querySelector('.ui-status'), list = f.querySelector('.ln-items');
    const total = () => { el('lsPick').querySelector('legend').textContent = `고른 기기 ${chosen.size}건`; };
    function devices() {
      el('lsPick').hidden = f.how.value === 'auto'; total();
      const q = f.find.value.replace(/\s/g, '').toLowerCase(), hits = r.devices.filter(d => [d.name, d.kind, d.mgmt, d.place, d.status].join(' ').replace(/\s/g, '').toLowerCase().includes(q)).sort((a, b) => chosen.has(b.id) - chosen.has(a.id));
      list.innerHTML = hits.slice(0, 60).map(d => `<label><input type="checkbox" value="${h(d.id)}" ${chosen.has(d.id) ? 'checked' : ''}><span><b>${h(d.name)}</b>${d.qty > 1 ? ` ${d.qty}대` : ''}<small>${h([d.kind, d.place, d.mgmt].filter(Boolean).join(' · '))}</small></span><span class="ui-pill">${h(d.status)}</span></label>`).join('') + (hits.length > 60 ? `<p class="ui-note">외 ${hits.length - 60}건. 찾는 말을 적어 주세요.</p>` : '')
        || `<p class="ui-empty">${r.devices.length ? '찾는 기기가 없습니다.' : '등록한 정보화기기가 없습니다.'}</p>`;
    }
    f.how.onchange = f.find.oninput = devices; f.find.onkeydown = e => { if (e.key === 'Enter') e.preventDefault(); };
    list.onchange = e => { if (e.target.checked) chosen.add(e.target.value); else chosen.delete(e.target.value); total(); };
    devices();
    f.onsubmit = async e => {
      e.preventDefault();
      try { await settingsBox(await post('settings', { settings: { days: +f.days.value, ahead: +f.ahead.value, items: f.how.value === 'auto' ? null : [...chosen] } })); refresh(); }
      catch (err) { say.classList.add('bad'); say.textContent = err.message; }
    };
  }
  return { open, borrow, usable, canBorrow: () => usable() && !!data.canBorrow && !!data.items, searchItems };
})();
