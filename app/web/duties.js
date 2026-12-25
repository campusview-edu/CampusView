'use strict';
// 당번표: 급식 지도·교문 지도·자습 감독·주번을 고르게 나눕니다. 누가 언제 맡을 수 있는지는 서버(server/duties.py)가 정합니다.
// 만든 선생님은 「정하기」와 당번표를 고치고, 다른 선생님은 공개한 표를 보고 자기 당번을 바꿔 달라고 부탁합니다.
window.CampusDuties = (function () {
  const { h, el, call } = window.CampusUI, body = document.body;
  const get = p => call('/api/duties/' + p), post = (p, d) => call('/api/duties/' + p, d);
  const pad = n => String(n).padStart(2, '0'), ymd = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const day = iso => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d); };
  const DOW = '월화수목금토일', nice = iso => { const d = day(iso); return `${d.getMonth() + 1}월 ${d.getDate()}일(${'일월화수목금토'[d.getDay()]})`; };
  const signed = () => body.matches('.has-staff,.is-admin'), usable = () => signed() && window.CampusHome?.features?.().duties !== 'off';
  const TABS = [['plan', '정하기'], ['board', '당번표'], ['people', '선생님별']];
  let list = null, x = null, plan = null, dirty = false, tab = 'board', seat = null, past = false, find = '';

  const ui = window.CampusUI.addScreen('duties', '당번표', '', () => open());
  body.insertAdjacentHTML('beforeend', `
  <dialog id="duNew" class="ui-modal" aria-labelledby="dnTitle"><div class="ui-head"><div><h1 id="dnTitle">새 당번표</h1><p>모두 만든 뒤에도 바꿀 수 있습니다. 공개하기 전에는 나와 관리자만 봅니다.</p></div></div>
    <form class="ui-form" id="dnForm"><label class="ui-field">이름<input id="dnName" maxlength="30" required autocomplete="off" placeholder="예: 급식 지도, 교문 지도, 자습 감독"></label>
      <div class="ui-fields"><label class="ui-field">첫날<input type="date" id="dnFirst" required></label><label class="ui-field">마지막 날<input type="date" id="dnLast" required></label>
        <label class="ui-field">맡는 방식<select id="dnUnit"><option value="day">하루씩</option><option value="week">한 주씩(주번)</option></select></label>
        <label class="ui-field" id="dnFromBox">지난 당번표<select id="dnFrom"></select></label></div>
      <p class="ui-note" id="dnNote" hidden>맡을 곳, 선생님, 못 하는 때를 가져오고, 지난 표에서 덜 맡은 분부터 채웁니다.</p>
      <p class="ui-status bad" id="dnSay" role="status"></p><div class="ui-actions"><button type="button" id="dnCancel">취소</button><button class="primary">만들기</button></div></form></dialog>
  <dialog id="duSeat" class="ui-modal" aria-labelledby="dsTitle"><div class="ui-head"><div><h1 id="dsTitle"></h1><p id="dsNow"></p></div><button type="button" id="dsClose">닫기</button></div>
    <div class="ui-bar" id="dsBar"></div><p class="ui-status" id="dsSay" role="status"></p><input type="search" id="dsFind" placeholder="이름이나 부서로 찾기" aria-label="선생님 찾기"><div class="px-people" id="dsList"></div></dialog>
  <dialog id="duAsk" class="ui-modal" aria-labelledby="daTitle"><form class="ui-form" id="daForm"><div class="ui-head"><div><h1 id="daTitle">당번 바꿔 달라고 하기</h1><p id="daNow"></p></div></div>
    <label class="ui-field">부탁할 선생님<select id="daWho" required></select></label><label class="ui-field">대신 내가 맡을 날<select id="daBack"></select></label>
    <p class="ui-note">그 선생님이 받아들이면 바로 바뀌고, 당번표를 만든 분에게도 알림이 갑니다.</p><p class="ui-status bad" id="daSay" role="status"></p>
    <div class="ui-actions"><button type="button" id="daCancel">취소</button><button class="primary">부탁하기</button></div></form></dialog>`);

  // ---------------------------------------------------------------- 불러오기와 저장
  const take = out => { x = out; plan = out.canManage ? structuredClone(out.plan) : null; dirty = false; };
  const run = fn => ui.act(async () => {
    try { await fn(); } catch (e) {
      if (e.status === 409 && x) { try { take(await get('table?id=' + x.id)); } catch { x = null; } }
      if (e.status === 404) { x = null; list = await get('list'); }
      draw(); throw e;
    }
    draw();
  });
  async function store() {
    if (!dirty) return;
    const out = await post('save', { id: x.id, rev: x.rev, name: x.name, plan });
    take(out); told(out.dropped ? `저장했습니다. 맡을 수 없게 된 당번 ${out.dropped}개를 비웠습니다.` : '저장했습니다.', out);
  }
  const told = (text, out) => toast(text + (out.told ? ` ${out.told}명에게 알렸습니다.` : ''));
  const send = (action, more, text) => run(async () => { await store(); const out = await post(action, { id: x.id, rev: x.rev, ...more }); take(out); if (text) told(text, out); refresh(); });
  const openTable = id => run(async () => { take(await get('table?id=' + encodeURIComponent(id))); tab = x.canManage && !x.held ? 'plan' : 'board'; past = false; find = ''; window.scrollTo(0, 0); });
  const back = () => run(async () => { await store(); x = null; list = await get('list'); });
  const touch = () => { dirty = true; ui.body.querySelectorAll('[data-save]').forEach(b => { b.disabled = false; }); };

  // ---------------------------------------------------------------- 화면
  function draw() {
    ui.actions.innerHTML = x ? `<button type="button" data-du="back">당번표 목록</button>${x.held ? `<a class="ui-button" href="/api/duties/export.xlsx?id=${h(x.id)}" download>엑셀로 내려받기</a>` : ''}`
      : list ? '<button type="button" class="primary" data-du="new">새 당번표</button>' : '';
    if (!x) { ui.body.innerHTML = list ? listView() : '<section class="ui-section"><p class="ui-empty">불러오는 중입니다.</p></section>'; return; }
    const scroll = [...ui.body.querySelectorAll('.ui-scroll')].map(s => [s.scrollLeft, s.scrollTop]);
    const tabs = x.canManage ? TABS : TABS.slice(1); if (!tabs.some(t => t[0] === tab)) tab = 'board';
    ui.body.innerHTML = `<h2 class="px-name">${h(x.name)}${x.canManage ? ` <span class="ui-pill ${x.open ? 'good' : ''}">${x.open ? '공개함' : '나만 봄'}</span>` : ''}${x.held && x.gaps ? ` <span class="ui-pill bad">빈자리 ${x.gaps}곳</span>` : ''}</h2>
      <div class="ui-tabs" role="tablist">${tabs.map(([k, t]) => `<button type="button" role="tab" aria-selected="${k === tab}" data-tab="${k}">${t}</button>`).join('')}</div>
      ${({ plan: planTab, board: boardTab, people: peopleTab })[tab]()}`;
    ui.body.querySelectorAll('.ui-scroll').forEach((s, i) => { if (scroll[i]) [s.scrollLeft, s.scrollTop] = scroll[i]; });
    showFound();
  }
  const askRow = a => `<li class="ui-row"><span class="ui-pill ${a.in ? 'warn' : ''}">${a.in ? '받은 부탁' : '답 기다림'}</span><div><b>${h(a.tableName)} · ${h(a.give)}</b><small>${a.in ? `${h(a.from)} 선생님이 ${a.back ? `내 ${h(a.back)} 당번과 맞바꾸자고 합니다` : '대신 맡아 달라고 합니다'}`
    : `${h(a.to)} 선생님에게 ${a.back ? `${h(a.back)}와 맞바꾸자고 했습니다` : '대신 맡아 달라고 했습니다'}`}</small></div><div class="ui-row-actions">${a.in ? `<button type="button" class="primary" data-answer="${h(a.id)}" data-yes="1">받아들이기</button><button type="button" data-answer="${h(a.id)}">어려워요</button>`
    : `<button type="button" data-answer="${h(a.id)}">부탁 거두기</button>`}</div></li>`;
  const askBox = asks => (asks.length ? `<section class="ui-section"><h2>당번 바꾸기 부탁</h2><ul class="ui-rows">${asks.map(askRow).join('')}</ul></section>` : '');
  function listView() {
    return askBox(list.asks) + `<section class="ui-section"><h2>당번표</h2>${list.tables.length ? `<ul class="ui-rows">${list.tables.map(t => `<li class="ui-row ${t.past ? 'past' : ''}"><span class="ui-pill ${t.open && !t.past ? 'good' : ''}">${t.past ? '끝남' : t.open ? '공개함' : '나만 봄'}</span>
      <div><b>${h(t.name)}</b><small>${h([`${nice(t.from)} ~ ${nice(t.to)}`, t.clock, t.owner === '관리자' ? '관리자' : `${t.owner} 선생님`].filter(Boolean).join(' · '))}</small>${t.mine ? `<small>내 당번 ${t.mine}번 남음 · 다음 ${h(t.next)}</small>` : ''}</div>
      <div class="ui-row-actions"><button type="button" data-open="${h(t.id)}">열기</button>${t.canManage ? `<button type="button" class="ui-danger" data-drop="${h(t.id)}">지우기</button>` : ''}</div></li>`).join('')}</ul>`
      : '<p class="ui-empty">아직 당번표가 없습니다. 급식 지도, 교문 지도, 자습 감독, 주번처럼 돌아가며 맡는 일이 있으면 [새 당번표]로 만들어 보세요. 선생님 누구나 만들 수 있습니다.</p>'}</section>`;
  }

  // ---------------------------------------------------------------- 정하기
  function planTab() {
    const box = (k, v, on, t) => `<label><input type="checkbox" data-set="${k}" value="${v}" ${on ? 'checked' : ''}>${t}</label>`, week = plan.unit === 'week';
    const depts = [...new Set(x.staff.map(p => p.dept).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'ko')), names = Object.fromEntries(x.staff.map(p => [p.id, p.name]));
    return `<section class="ui-section du-plan"><h2>언제, 어디를</h2>
        <div class="ui-fields"><label class="ui-field">이름<input maxlength="30" data-title value="${h(x.name)}"></label><label class="ui-field">맡는 방식<select data-k="unit" ${x.open ? 'disabled' : ''}><option value="day">하루씩</option><option value="week" ${week ? 'selected' : ''}>한 주씩(주번)</option></select></label>
          <label class="ui-field">첫날<input type="date" data-k="from" value="${plan.from}"></label><label class="ui-field">마지막 날<input type="date" data-k="to" value="${plan.to}"></label></div>
        <fieldset><legend>요일</legend><div class="ui-checks">${[...DOW].map((d, i) => box('weekdays', i, plan.weekdays.includes(i), d)).join('')}</div><small>학사일정에 적힌 방학, 공휴일, 휴업일은 저절로 뺍니다. 하루씩 넣고 빼는 것은 「당번표」에서 합니다.</small></fieldset>
        <fieldset><legend>맡을 곳</legend>${plan.spots.map((s, i) => `<div class="ui-bar du-spot"><input maxlength="20" data-spot="${i}" data-k="name" value="${h(s.name)}" aria-label="맡을 곳" placeholder="예: 식당 입구"><label>인원 <input type="number" inputmode="numeric" min="1" max="10" data-spot="${i}" data-k="need" value="${s.need}"></label>${plan.spots.length > 1 ? `<button type="button" class="ui-danger" data-du="spot-del" data-i="${i}">지우기</button>` : ''}</div>`).join('')}
          ${plan.spots.length < 8 ? '<button type="button" data-du="spot">맡을 곳 더하기</button>' : ''}</fieldset>
        <div class="ui-fields"><label class="ui-field">시작 시각<input type="time" data-k="start" value="${plan.start}"></label><label class="ui-field">끝 시각<input type="time" data-k="end" value="${plan.end}"></label></div>
        <label class="du-one"><input type="checkbox" data-k="remind" ${plan.remind ? 'checked' : ''}><span>전날과 당일 아침에 알리기<small>월요일 당번은 금요일에 알립니다.</small></span></label></section>
      <section class="ui-section du-plan"><h2>누가 <small>${plan.who.length}명</small></h2>
        <div class="ui-bar"><button type="button" data-du="who" data-w="teaches">수업하는 선생님</button><button type="button" data-du="who" data-w="all">모두</button><button type="button" data-du="who" data-w="homeroom">담임 빼기</button><button type="button" data-du="who" data-w="head">부장교사 빼기</button><button type="button" data-du="who" data-w="none">모두 풀기</button></div>
        <input type="search" data-find value="${h(find)}" placeholder="이름이나 부서로 찾기" aria-label="선생님 찾기">
        <div class="du-who">${['', ...depts].map(d => { const ps = x.staff.filter(p => (p.dept || '') === d); return ps.length ? `<div class="du-dept"><b>${h(d || '부서 없음')}</b><div class="ui-checks">${ps.map(p => `<label data-q="${h(`${p.name} ${p.dept}`)}"><input type="checkbox" data-in="${h(p.id)}" ${plan.who.includes(p.id) ? 'checked' : ''}>${h(p.name)}</label>`).join('')}</div></div>` : ''; }).join('')}</div></section>
      <section class="ui-section du-plan"><h2>못 하는 때</h2>
        <fieldset><legend>이 교시에 수업이 있으면 빼기</legend><div class="ui-checks">${[...Array(x.periods)].map((_, i) => box('periods', i + 1, plan.periods.includes(i + 1), `${i + 1}교시`)).join('')}</div><small>${week ? '한 주 가운데 하루라도 겹치면 그 주를 맡지 않습니다. ' : ''}지금 쓰는 시간표의 요일별 수업을 봅니다. 하루만 바뀐 교체는 보지 않습니다.</small></fieldset>
        <label class="ui-field du-gap">${week ? '다시 맡기까지 비울 주' : '다시 맡기까지 비울 날'}<input type="number" inputmode="numeric" min="0" max="14" data-k="gap" value="${plan.gap}"><small>되도록 지킵니다. 사람이 모자라면 지키지 못할 수 있습니다.</small></label>
        ${plan.off.length ? `<ul class="ui-rows">${plan.off.map((o, i) => `<li class="ui-row wide"><div><b>${h(names[o.who] || o.who)}</b> ${'weekday' in o ? `매주 ${DOW[o.weekday]}요일` : h(nice(o.from) + (o.to !== o.from ? ` ~ ${nice(o.to)}` : ''))}</div><button type="button" class="ui-danger" data-du="off-del" data-i="${i}">지우기</button></li>`).join('')}</ul>` : ''}
        <form class="du-off" id="duOff"><label class="ui-field">선생님<select name="who" required><option value="">고르기</option>${x.staff.map(p => `<option value="${h(p.id)}">${h(p.name)}${p.dept ? ` (${h(p.dept)})` : ''}</option>`).join('')}</select></label>
          <label class="ui-field">못 하는 때<select name="kind">${[...DOW].map((d, i) => `<option value="${i}">매주 ${d}요일</option>`).join('')}<option value="span">날짜로 적기</option></select></label>
          <label class="ui-field" hidden>부터<input type="date" name="from" min="${plan.from}" max="${plan.to}"></label><label class="ui-field" hidden>까지<input type="date" name="to" min="${plan.from}" max="${plan.to}"></label><button>더하기</button></form></section>
      <div class="ui-bar end"><button type="button" data-save ${dirty ? '' : 'disabled'}>저장</button><button type="button" class="primary" data-tab="board">다음: 당번표</button></div>`;
  }
  function showFound() {
    const q = find.trim(); ui.body.querySelectorAll('.du-who label').forEach(l => { l.hidden = !!q && !l.dataset.q.includes(q); });
    ui.body.querySelectorAll('.du-dept').forEach(d => { d.hidden = !d.querySelector('label:not([hidden])'); });
  }

  // ---------------------------------------------------------------- 당번표
  function boardTab() {
    const m = x.canManage, rows = x.rows.filter(r => past || !r.past), gone = x.rows.length - x.rows.filter(r => !r.past).length;
    const cell = (r, s, i, n) => {
      if (!x.held) return '<span class="px-seat">-</span>';
      const cls = `px-seat ${s.name ? '' : 'gap'} ${s.bad ? 'bad' : ''} ${s.mine ? 'on' : ''}`, note = s.bad || s.soft?.[0] || '', text = `<b>${h(s.name || '빈자리')}</b>${note ? `<small>${h(note)}</small>` : ''}`;
      return !r.past && (m || s.mine && x.open) ? `<button type="button" class="${cls}" data-turn="${r.turn}" data-spot="${h(x.spots[i].id)}" data-n="${n}" aria-label="${h(`${r.text} ${x.spots[i].name} ${s.name || '빈자리'}`)}">${text}</button>` : `<span class="${cls}">${text}</span>`;
    };
    const when = ds => { const a = ds[0], z = ds.at(-1), d = q => `${+q.slice(8)}일`; return x.unit === 'day' || a === z ? nice(a).replace(/^\d+월 /, '') : `${d(a)}~${a.slice(5, 7) === z.slice(5, 7) ? '' : `${+z.slice(5, 7)}월 `}${d(z)}`; };
    let month = '';
    const lines = rows.map(r => { const now = +r.days[0].slice(5, 7), head = now !== month ? `<tr class="du-month"><th colspan="${x.spots.length + 1}">${month = now}월</th></tr>` : '';
      return `${head}<tr class="${r.past ? 'past' : ''}"><th>${h(when(r.days))}${m && !r.past && r.days.length === 1 && x.unit === 'day' ? `<button type="button" class="ui-link" data-out="${r.turn}" aria-label="${h(r.text)} 빼기">빼기</button>` : ''}</th>${r.spots.map((ss, i) => `<td>${ss.map((s, n) => cell(r, s, i, n)).join('')}</td>`).join('')}</tr>`; }).join('');
    const some = x.rows.some(r => !r.past);
    return askBox(x.asks) + `<section class="ui-section">${m ? `<div class="ui-bar">${x.held ? `<button type="button" data-du="again">남은 날 새로 나누기</button>${x.gaps || x.bad ? '<button type="button" class="primary" data-du="gaps">빈자리 채우기</button>' : ''}` : `<button type="button" class="primary" data-du="first" ${some ? '' : 'disabled'}>당번 나누기</button>`}<span class="ui-fill"></span>${x.open ? '<button type="button" data-du="hide">공개 거두기</button>' : x.held ? '<button type="button" class="primary" data-du="publish">공개하고 알리기</button>' : ''}</div>` : ''}
      <p class="ui-note">${h([x.clock, m && x.held ? (x.open ? '이름을 눌러 바꾸면 바로 반영되고, 바뀐 분에게 알림이 갑니다.' : '이름을 누르면 다른 선생님으로 바꿀 수 있습니다.') : '', !m && x.open && x.rows.some(r => !r.past && r.spots.flat().some(s => s.mine)) ? '파란 칸은 내 당번입니다. 누르면 다른 선생님에게 바꿔 달라고 부탁할 수 있습니다.' : ''].filter(Boolean).join(' · '))}</p>
      ${x.rows.length ? (x.held || m ? `<div class="ui-scroll"><table class="px-board du-board"><thead><tr><th>날짜</th>${x.spots.map(s => `<th>${h(s.name)}</th>`).join('')}</tr></thead><tbody>${lines || `<tr><td colspan="${x.spots.length + 1}">남은 당번이 없습니다.</td></tr>`}</tbody></table></div>` : '') : '<p class="ui-empty">당번이 있는 날이 없습니다. 「정하기」에서 기간과 요일을 확인해 주세요.</p>'}
      ${gone ? `<button type="button" class="ui-link" data-du="past">${past ? '지난 당번 접기' : `지난 당번 ${gone}번 보기`}</button>` : ''}</section>
      ${m || x.out.length ? `<section class="ui-section"><h2>당번이 없는 날</h2>${x.out.length ? `<ul class="ui-rows">${x.out.map(o => `<li class="ui-row wide"><div>${h(nice(o.date))} <small>${h(o.why)}</small></div>${m && o.date >= ymd(new Date()) ? `<button type="button" data-in-day="${o.date}">당번 넣기</button>` : ''}</li>`).join('')}</ul>` : '<p>고른 요일 가운데 빠진 날이 없습니다.</p>'}
        ${m ? `<form class="ui-bar" id="duDay"><label class="ui-field">행사처럼 따로 더할 날<input type="date" name="date" min="${plan.from}" max="${plan.to}" required></label><button>더하기</button></form>` : ''}</section>` : ''}`;
  }
  function peopleTab() {
    const m = x.canManage, carried = m && x.people.some(p => p.before), unit = x.unit === 'week' ? '주' : '번';
    return `<section class="ui-section"><div class="ui-scroll"><table class="ui-table du-by"><thead><tr><th>선생님</th><th>부서</th><th class="num">횟수</th>${carried ? '<th class="num">지난 표에서 더</th>' : ''}<th>맡은 날</th></tr></thead><tbody>${[...x.people].sort((a, b) => b.mine - a.mine).map(p =>
      `<tr><td>${h(p.name)}${p.mine ? ' <span class="ui-pill accent">나</span>' : ''}${m && !p.in ? ' <small>고른 선생님이 아님</small>' : ''}</td><td>${h(p.dept)}</td><td class="num">${p.count}${unit}</td>${carried ? `<td class="num">${p.before ? `+${p.before}` : ''}</td>` : ''}<td>${h(p.days.join(', ')) || '-'}</td></tr>`).join('') || '<tr><td colspan="4">고른 선생님이 없습니다.</td></tr>'}</tbody></table></div></section>`;
  }

  // ---------------------------------------------------------------- 한 자리 고치기
  async function pick(b) {
    const r = x.rows.find(q => q.turn === b.dataset.turn), i = x.spots.findIndex(s => s.id === b.dataset.spot), s = r.spots[i][+b.dataset.n];
    if (!x.canManage) return askFor(r, x.spots[i]);
    try {
      const out = await get(`options?id=${x.id}&turn=${r.turn}&spot=${encodeURIComponent(b.dataset.spot)}&n=${b.dataset.n}`);
      seat = { turn: r.turn, spot: b.dataset.spot, n: +b.dataset.n, people: out.people, row: r, at: x.spots[i] };
      el('dsTitle').textContent = `${r.text} ${x.spots[i].name}`; el('dsNow').textContent = s.name ? `지금 ${s.name} 선생님` : '빈자리';
      el('dsBar').innerHTML = (s.name ? '<button type="button" data-ds="clear">비우기</button>' : '') + (s.mine && x.open ? '<button type="button" data-ds="ask">다른 선생님에게 부탁하기</button>' : ''); el('dsFind').value = ''; people(); el('duSeat').showModal();
    } catch (e) { ui.say(e.message, true); }
  }
  function people() {
    const q = el('dsFind').value.trim(), found = seat.people.filter(p => !q || `${p.name} ${p.dept}`.includes(q));
    el('dsList').innerHTML = found.map(p => `<button type="button" data-who="${h(p.id)}" ${p.why ? 'disabled' : ''}><b>${h(p.name)}</b><small>${h(p.dept)}${p.in ? '' : ' · 고른 선생님이 아님'}</small><span>${p.total}번</span>${p.why || p.soft.length ? `<span class="why">${h(p.why || p.soft.join(', '))}</span>` : ''}</button>`).join('') || '<p class="ui-empty">찾는 선생님이 없습니다.</p>';
  }
  el('dsFind').oninput = people;
  el('dsClose').onclick = () => el('duSeat').close();
  el('duSeat').addEventListener('click', e => {
    const b = e.target.closest('[data-who],[data-ds]'); if (!b || !seat) return;
    const { turn, spot, n, row, at } = seat; el('duSeat').close();
    if (b.dataset.ds === 'ask') return askFor(row, at);
    send('put', { turn, spot, n, who: b.dataset.ds ? '' : b.dataset.who }, b.dataset.ds ? '비웠습니다.' : '바꿨습니다.');
  });

  // ---------------------------------------------------------------- 바꿔 달라고 하기
  let partners = [], asking = null;
  async function askFor(r, spot) {
    try { partners = (await get(`partners?id=${x.id}&turn=${r.turn}`)).people; } catch (e) { ui.say(e.message, true); return; }
    if (!partners.length) { ui.say('이날 바꿔 줄 수 있는 선생님이 없습니다. 당번표를 만든 분께 말씀해 주세요.', true); return; }
    asking = r.turn; el('daSay').textContent = ''; el('daNow').textContent = `내 당번: ${r.text} ${spot.name}`;
    el('daWho').innerHTML = '<option value="">고르기</option>' + partners.map(p => `<option value="${h(p.id)}">${h(p.name)}${p.dept ? ` (${h(p.dept)})` : ''}</option>`).join(''); backs(); el('duAsk').showModal();
  }
  function backs() {
    const p = partners.find(q => q.id === el('daWho').value); el('daBack').disabled = !p;
    el('daBack').innerHTML = !p ? '<option value="">선생님을 먼저 고르세요</option>' : p.backs.map(b => `<option value="${b.turn}">${h(b.text)}</option>`).join('') + (p.alone ? '<option value="">맞바꾸지 않고 부탁만 하기</option>' : '');
  }
  el('daWho').onchange = backs;
  el('daCancel').onclick = () => el('duAsk').close();
  el('daForm').onsubmit = async e => {
    e.preventDefault(); const b = el('daForm').querySelector('.primary'); b.disabled = true;
    try { take(await post('ask', { id: x.id, turn: asking, to: el('daWho').value, back: el('daBack').value })); el('duAsk').close(); toast('부탁을 보냈습니다. 답이 오면 알려 드립니다.'); draw(); refresh(); }
    catch (err) { el('daSay').textContent = err.message; } finally { b.disabled = false; }
  };
  async function answer(b, where) {
    const yes = !!b.dataset.yes; if (yes && !confirm('받아들이면 당번표가 바로 바뀝니다. 받아들일까요?')) return;
    const go = async () => { const out = await post('answer', { ask: b.dataset.answer, yes }); toast(out.done ? '당번을 바꿨습니다.' : '답했습니다.'); if (x) take(await get('table?id=' + x.id)); else if (list) list = await get('list'); await refresh(); window.CampusReminders?.refresh?.(); };
    if (where === 'home') { b.disabled = true; try { await go(); } catch (e) { toast(e.message); await refresh(); } } else run(go);
  }

  // ---------------------------------------------------------------- 누르기와 적기
  const WHO = { all: p => p, teaches: p => p.filter(q => q.teaches), none: () => [] };
  function press(b) {
    const d = b.dataset, i = +d.i;
    switch (d.du) {
      case 'back': return back();
      case 'new': return newTable();
      case 'past': past = !past; return draw();
      case 'first': return send('assign', { again: true }, '당번을 나눴습니다.');
      case 'gaps': return send('assign', { again: false }, '빈자리를 채웠습니다.');
      case 'again': if (confirm(`아직 시작하지 않은 날의 당번을 모두 새로 나눌까요?\n손으로 바꾼 것도 바뀝니다. 지난 당번은 그대로 두고 횟수에 더합니다.${x.open ? '\n공개한 표라서 당번이 바뀐 선생님에게 알림이 갑니다.' : ''}`)) send('assign', { again: true }, '당번을 새로 나눴습니다.'); return;
      case 'publish': if (confirm(`${x.gaps ? `빈자리가 ${x.gaps}곳 있습니다. 그대로 공개할까요?` : '이 당번표를 공개할까요?'}\n로그인한 선생님 모두가 볼 수 있고, 당번을 맡은 선생님에게 알림이 갑니다.`)) send('publish', { gaps: x.gaps > 0 }, '공개했습니다.'); return;
      case 'hide': if (confirm('공개를 거둘까요?\n다른 선생님에게 보이지 않고, 당번을 맡았던 선생님에게 알림이 갑니다. 나눈 내용은 남습니다.')) send('hide', {}, '공개를 거뒀습니다.'); return;
      case 'spot': plan.spots.push({ name: '', need: 1 }); break;
      case 'spot-del': plan.spots.splice(i, 1); break;
      case 'off-del': plan.off.splice(i, 1); break;
      case 'who': { const w = d.w, drop = w === 'homeroom' ? p => p.homeroom : w === 'head' ? p => p.position.includes('부장') : null; plan.who = drop ? plan.who.filter(id => !drop(x.staff.find(p => p.id === id) || { position: '' })) : WHO[w](x.staff).map(p => p.id); break; }
      default: return;
    }
    dirty = true; draw(); if (d.du === 'spot') [...ui.body.querySelectorAll('.du-spot input[data-k=name]')].at(-1)?.focus();
  }
  ui.actions.addEventListener('click', e => { const b = e.target.closest('[data-du]'); if (b) press(b); });
  ui.body.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return; const d = b.dataset;
    if (d.du) press(b);
    else if (d.open) openTable(d.open);
    else if (d.answer) answer(b);
    else if (d.turn) pick(b);
    else if (d.out) send('day', { date: d.out, on: false }, `${nice(d.out)}을 뺐습니다.`);
    else if (d.inDay) send('day', { date: d.inDay, on: true }, `${nice(d.inDay)}을 넣었습니다. [빈자리 채우기]로 사람을 정하세요.`);
    else if ('save' in d) run(store);
    else if (d.tab) { const to = d.tab; if (dirty) run(async () => { await store(); tab = to; }); else { tab = to; draw(); } if (b.classList.contains('primary')) window.scrollTo(0, 0); }
    else if (d.drop) { const t = list.tables.find(q => q.id === d.drop); if (confirm(`「${t.name}」 당번표를 지울까요?\n되돌릴 수 없습니다.${t.open && !t.past ? ' 앞으로 당번이 있던 선생님에게는 알림이 갑니다.' : ''}`)) run(async () => { const now = await get('table?id=' + t.id); list.tables = (await post('delete', { id: t.id, rev: now.rev })).tables; refresh(); }); }
  });
  function typed(t) {
    const d = t.dataset, v = t.type === 'number' ? Math.round(+t.value) || 0 : t.type === 'checkbox' ? t.checked : t.value;
    if ('title' in d) x.name = v;
    else if (d.spot) plan.spots[+d.spot][d.k] = v;
    else if (d.set) { const n = +t.value; plan[d.set] = t.checked ? [...new Set([...plan[d.set], n])].sort((a, b) => a - b) : plan[d.set].filter(q => q !== n); }
    else if (d.in) { plan.who = t.checked ? [...plan.who, d.in] : plan.who.filter(q => q !== d.in); ui.body.querySelectorAll('.du-plan h2 small').forEach(s => { s.textContent = `${plan.who.length}명`; }); }
    else if (d.k) plan[d.k] = v;
    else return;
    touch(); if (d.k === 'unit') draw();
  }
  ui.body.addEventListener('input', e => { if ('find' in e.target.dataset) { find = e.target.value; showFound(); } else if (!e.target.closest('form')) typed(e.target); });
  ui.body.addEventListener('change', e => { if (e.target.name === 'kind') e.target.form.querySelectorAll('[type=date]').forEach(i => { i.closest('label').hidden = e.target.value !== 'span'; i.required = e.target.value === 'span' && i.name === 'from'; }); });
  ui.body.addEventListener('submit', e => {
    e.preventDefault(); const f = e.target;
    if (f.id === 'duDay') send('day', { date: f.date.value, on: true }, `${nice(f.date.value)}을 넣었습니다. [빈자리 채우기]로 사람을 정하세요.`);
    if (f.id === 'duOff') {
      if (f.kind.value === 'span' && f.to.value && f.to.value < f.from.value) { ui.say('못 하는 기간의 끝은 시작보다 뒤여야 합니다.', true); return; }
      plan.off.push(f.kind.value === 'span' ? { who: f.who.value, from: f.from.value, to: f.to.value || f.from.value } : { who: f.who.value, weekday: +f.kind.value }); dirty = true; ui.say(''); draw();
    }
  });

  // ---------------------------------------------------------------- 새 당번표
  function newTable() {
    const d = new Date(), own = list.tables.filter(t => t.canManage && t.held); el('dnForm').reset(); el('dnSay').textContent = ''; el('dnNote').hidden = true; el('dnUnit').closest('label').hidden = false;
    d.setDate(d.getDate() + ((8 - d.getDay()) % 7 || 7)); el('dnFirst').value = ymd(d); d.setDate(d.getDate() + 25); el('dnLast').value = ymd(d);
    el('dnFromBox').hidden = !own.length; el('dnFrom').innerHTML = '<option value="">이어서 만들지 않음</option>' + own.map(t => `<option value="${h(t.id)}">${h(t.name)}에 이어서</option>`).join('');
    el('duNew').showModal();
  }
  el('dnCancel').onclick = () => el('duNew').close();
  el('dnFrom').onchange = async () => {
    const id = el('dnFrom').value; el('dnNote').hidden = !id; el('dnUnit').closest('label').hidden = !!id; if (!id) return;
    const t = list.tables.find(q => q.id === id), next = day(t.to), length = Math.round((day(t.to) - day(t.from)) / 864e5); if (!el('dnName').value) el('dnName').value = t.name;
    next.setDate(next.getDate() + 1); if (ymd(next) > ymd(new Date())) { el('dnFirst').value = ymd(next); next.setDate(next.getDate() + length); el('dnLast').value = ymd(next); }
  };
  el('dnForm').onsubmit = async e => {
    e.preventDefault(); const from = el('dnFrom').value, b = el('dnForm').querySelector('.primary'); b.disabled = true;
    try {
      const old = from ? (await get('table?id=' + from)).plan : { weekdays: [0, 1, 2, 3, 4], unit: el('dnUnit').value, spots: [{ name: '당번', need: 1 }], start: '', end: '', periods: [], gap: 1, off: [], remind: true, who: list.staff.filter(p => p.teaches).map(p => p.id) };
      take(await post('create', { name: el('dnName').value, plan: { ...old, from: el('dnFirst').value, to: el('dnLast').value, days: {} }, ...(from ? { from } : {}) }));
      tab = 'plan'; find = ''; el('duNew').close(); ui.say(''); draw(); window.scrollTo(0, 0);
    } catch (err) { el('dnSay').textContent = err.message; } finally { b.disabled = false; }
  };

  // ---------------------------------------------------------------- 홈: 내 당번
  const card = document.createElement('section'); card.className = 'hm-card'; card.id = 'hmDuties'; card.dataset.feature = 'duties'; card.hidden = true;
  el('hmProctor').after(card);
  async function refresh() {
    let out = { duties: [], asks: [] }; if (usable()) try { out = await get('mine'); } catch { /* 다음에 다시 묻습니다 */ }
    const { duties, asks } = out; window.CampusUI.badge('dutiesNav', asks.length, asks.length ? `답할 당번 바꾸기 부탁 ${asks.length}건` : '');
    const hid = card.hidden; card.hidden = !duties.length && !asks.length; if (hid !== card.hidden) window.CampusReminders?.repaint(); if (card.hidden) return;
    card.innerHTML = `<h2>내 당번${duties.length > 4 ? `<small>모두 ${duties.length}번</small>` : ''}<span class="ui-fill"></span><button type="button" class="ui-link" data-du-open="${h((duties[0] || asks[0]).table)}">당번표</button></h2>
      ${asks.length ? `<ul class="ui-rows">${asks.map(askRow).join('')}</ul>` : ''}<ul class="hm-lessons">${duties.slice(0, 4).map(d => `<li><span>${h(nice(d.days[0]).split('(')[0])}</span><span><b>${h(d.name)}</b> ${h(d.clock)}<small class="bk-when">${h(d.days.length > 1 ? `${nice(d.days.at(-1))}까지` : `${nice(d.days[0]).match(/\((.)\)/)[1]}요일`)} · ${h(d.spot)}</small></span></li>`).join('')}</ul>`;
  }
  card.onclick = e => { const b = e.target.closest('button'); if (!b) return; if (b.dataset.answer) answer(b, 'home'); else if (b.dataset.duOpen) open(b.dataset.duOpen); };
  let was = '';
  const watch = () => { const now = `${signed()}|${body.classList.contains('is-admin')}|${body.classList.contains('no-duties')}`; if (now === was) return; was = now; if (!signed()) forget(); refresh(); };
  function forget() { list = x = plan = seat = null; dirty = false; for (const id of ['duNew', 'duSeat', 'duAsk']) el(id).close(); ui.body.innerHTML = ''; ui.actions.innerHTML = ''; }
  new MutationObserver(watch).observe(body, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('campus-staff-session', () => { forget(); refresh(); if (ui.isOpen()) load(); });
  window.addEventListener('beforeunload', e => { if (dirty) e.preventDefault(); });
  setTimeout(watch, 1500); setInterval(() => { if (!document.hidden) refresh(); }, 10 * 60 * 1000);

  const load = () => run(async () => { list = await get('list'); });
  async function open(id) {
    ui.dialog.showModal();
    if (dirty) return draw();
    x = null; draw(); await load();
    if (id && list?.tables.some(t => t.id === id)) await openTable(id);
  }
  return { open, usable };
})();
