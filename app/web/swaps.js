'use strict';
// 날짜별 교체(3단계): 시간표 창의 「교체」 탭.
// 선생님은 바꿀 수업을 골라 맞교체 상대나 보강 선생님을 담고(연습 시간표에서 겹침을 바로 확인), 묶음으로 보냅니다.
// 함께 바뀌는 선생님이 수락하면 시간표 담당 선생님이 한 번에 승인하고, 그날 시간표에만 반영됩니다.
// 담당 선생님(또는 관리자)은 요청 없이 「바로 반영」할 수 있습니다. 신청서는 기본 양식으로 인쇄하거나 엑셀·학교 HWPX 양식으로 내려받습니다.
// 승인 방식·만료·신청서 제목·결재란·학교 양식은 학교마다 학교 설정에서 정합니다.
(function () {
  const TT = () => window.CampusTimetable;
  const D = () => TT().data();
  const el = id => document.getElementById(id);
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const DAY = ['월', '화', '수', '목', '금', '토', '일'];
  const call = (path, body) => TT().call('/api/swaps' + path, body);
  const byCls = (a, b) => { const [x1, y1] = String(a).split('-').map(Number), [x2, y2] = String(b).split('-').map(Number); return x1 - x2 || y1 - y2; };
  const wd = v => (new Date(v + 'T00:00:00').getDay() + 6) % 7;
  const md = v => { const d = new Date(v + 'T00:00:00'); return `${d.getMonth() + 1}월 ${d.getDate()}일(${DAY[wd(v)]})`; };
  const STATUS_TONE = { draft: '', asked: 'warn', fix: 'bad', agreed: 'warn', approved: 'ok', rejected: 'bad', cancelled: '', expired: '', revoked: '' };

  let me = null, mgr = null, count = 0, box = null, ctx = null;
  // 작성 상태: mode 'ask'(선생님 요청) 또는 'direct'(담당 바로 반영), 고르는 날짜·학급, 고른 수업, 고치는 묶음.
  const ui = { mode: 'ask', date: '', cls: '', lesson: null, cand: null, target: null, until: '' };

  document.head.insertAdjacentHTML('beforeend', `<style>
  .sw-sec{border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:10px 0;background:#fbfcfe}
  .sw-sec>h4{margin:0 0 8px}.sw-sec.ok{border-color:#bfe5cc;background:#f0fbf4}.sw-sec.warn{border-color:#f0d89a;background:#fffbef}.sw-sec.bad{border-color:#efb3b3;background:#fff6f6}
  .sw-row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0}
  .sw-row select,.sw-row input,.sw-row textarea{width:auto;display:inline-block;margin:0;padding:6px 8px}
  .sw-chip{border:1px solid #c9d6ea;background:white;border-radius:8px;padding:6px 10px;font-size:13px;cursor:pointer}
  .sw-chip.on{border-color:var(--accent);background:#eaf1ff;font-weight:600}.sw-chip small{color:#6a7a90}
  .sw-list{list-style:none;margin:6px 0;padding:0}.sw-list li{border-top:1px solid #e5ebf3;padding:7px 0;font-size:13px}.sw-list li:first-child{border-top:0}
  .sw-tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:9px;background:#eef3fb;color:#3f5675;margin-right:4px}
  .sw-tag.ok{background:#dff5e6;color:#1f6b3a}.sw-tag.warn{background:#fff0c7;color:#7a5800}.sw-tag.bad{background:#ffe1e1;color:#a12a2a}
  .sw-cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px}
  .sw-scroll{max-height:240px;overflow:auto}
  .sw-cover{display:flex;flex-wrap:wrap;gap:4px 8px;align-items:center;width:100%;margin:0 0 4px;text-align:left}
  .sw-cover .sw-tag{margin:0}.sw-cover .load{margin-left:auto}
  .sw-order{list-style:none;margin:6px 0;padding:0;max-width:420px}
  .sw-order li{display:flex;gap:6px;align-items:center;padding:3px 0;border-top:1px solid #e5ebf3}.sw-order li:first-child{border-top:0}
  .sw-order label{display:flex;flex:1;gap:8px;align-items:center;margin:0;font-size:14px}.sw-order input{width:16px;height:16px;margin:0}
  .sw-card{border:1px solid #dfe6f0;border-radius:9px;padding:9px 11px;margin:8px 0;background:white}
  .sw-card header{display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:13px}.sw-card header b{font-size:14px}
  .sw-ans{font-size:12px;color:#5b6b80}.sw-ans .yes{color:#1f6b3a}.sw-ans .no{color:#a12a2a}
  </style>`);

  // ---------------------------------------------------------------- 알림 수(받은 요청 + 승인할 것)
  async function refreshCount() {
    try { me = await call('/me'); } catch { me = null; count = 0; paintBadge(); return; }
    count = (me.waiting || 0) + (me.toApprove || 0);
    paintBadge();
  }
  function paintBadge() {
    const nav = el('timetableNav');
    // 학사일정 알림(alerts.js)의 확인하지 않은 알림 수도 함께 셉니다.
    const alerts = window.CampusAlerts?.count?.() || 0, all = count + alerts;
    const tip = [count ? `답하거나 승인할 교체 요청 ${count}건` : '', alerts ? `확인할 학사일정 알림 ${alerts}건` : ''].filter(Boolean).join(', ');
    if (nav) window.CampusUI.badge('timetableNav', all, tip);
    TT()?.refreshTabs?.();
  }
  window.addEventListener('campus-staff-session', () => refreshCount());
  window.addEventListener('campus-staff-logout', () => { me = null; count = 0; paintBadge(); });
  setTimeout(refreshCount, 1500);

  // ---------------------------------------------------------------- 그리기
  async function render(target, context) {
    box = target; ctx = context;
    box.innerHTML = '<p class="tt-note">불러오는 중…</p>';
    me = await call('/me');
    count = (me.waiting || 0) + (me.toApprove || 0); paintBadge();
    mgr = me.canManage ? await call('/manage') : null;
    if (!me.canRequest && ui.mode === 'ask') ui.mode = me.canManage ? 'direct' : 'ask';
    if (!ui.date) ui.date = nextSchoolDay(me.today);
    const v = D().version;
    if (!v) { box.innerHTML = '<p>아직 확정된 시간표가 없어 교체할 수 없습니다.</p>'; return; }
    box.innerHTML = `
      ${inboxView()}
      ${me.canRequest || me.canManage ? composeView() : `<div class="sw-sec"><p>${me.settings.requests === 'off' ? '이 학교는 선생님 교체 요청을 쓰지 않습니다. 시간표 담당 선생님께 말씀해 주세요.' : '교직원 로그인을 하면 내 수업의 교체·보강을 요청할 수 있습니다. 시간표에 선생님 수업이 있어야 합니다.'}</p></div>`}
      ${mineView()}
      ${mgr ? manageView() : ''}`;
    bind();
    if (ui.lesson) await showCandidates(false);
  }
  const rerender = () => render(box, ctx).catch(e => ctx.say(e.message, true));
  function nextSchoolDay(today) {
    const days = D().settings.days;
    let d = today;
    for (let i = 0; i < 8 && wd(d) >= days; i++) d = TT().addDays(d, 1);
    return d;
  }
  const tag = b => `<span class="sw-tag ${STATUS_TONE[b.status] || ''}">${h(b.statusLabel)}</span>`;
  const itemLine = (it, owner) => `${h(it.text)}${it.parties.length ? `<div class="sw-ans">${it.parties.map(p => `${h(p.name)}: ${p.answer === 'yes' ? '<span class="yes">수락</span>' : p.answer === 'no' ? `<span class="no">거절</span>${p.comment ? ` (${h(p.comment)})` : ''}` : '답 기다림'}`).join(' · ')}</div>` : ''}`;

  function inboxView() {
    const open = me.inbox.filter(b => b.waitingMe.length);
    const done = me.inbox.filter(b => !b.waitingMe.length).slice(0, 5);
    if (!open.length && !done.length) return '';
    return `<div class="sw-sec ${open.length ? 'warn' : ''}"><h4>받은 교체 요청${open.length ? ` <span class="tt-badge">${open.length}</span>` : ''}</h4>
      ${open.map(b => `<div class="sw-card"><header><b>${h(b.ownerName)} 선생님</b>${tag(b)}<span class="tt-note">사유: ${h(b.reason)}</span></header>
        <ul class="sw-list">${b.items.filter(it => it.parties.some(p => p.id === me.me.id)).map(it => {
          const mine = it.parties.find(p => p.id === me.me.id);
          return `<li>${itemLine(it)}<div class="sw-row">${mine.answer ? `<span class="tt-note">답함: ${mine.answer === 'yes' ? '수락' : '거절'}</span>` : ''}
            <button type="button" class="primary" data-answer="yes" data-b="${b.id}" data-i="${h(it.id)}">수락</button>
            <button type="button" data-answer="no" data-b="${b.id}" data-i="${h(it.id)}">거절</button></div></li>`;
        }).join('')}</ul></div>`).join('')}
      ${done.length ? `<details><summary class="tt-note">최근에 답한 요청 ${done.length}건</summary>${done.map(b => `<div class="sw-card"><header><b>${h(b.ownerName)}</b>${tag(b)}</header><ul class="sw-list">${b.items.map(it => `<li>${itemLine(it)}</li>`).join('')}</ul></div>`).join('')}</details>` : ''}</div>`;
  }

  function draftOf() {
    if (ui.target) return me.mine.find(b => b.id === ui.target && b.canEdit) || null;
    return me.mine.find(b => b.status === 'draft' && b.direct === (ui.mode === 'direct')) || null;
  }

  function composeView() {
    const draft = draftOf();
    if (draft) ui.mode = draft.direct ? 'direct' : 'ask';
    const direct = ui.mode === 'direct';
    const modes = (me.canRequest ? [['ask', '교체 요청하기']] : []).concat(me.canManage ? [['direct', '바로 반영(담당)']] : []);
    const classes = D().classes;
    if (direct && !classes.includes(ui.cls)) ui.cls = classes[0] || '';
    return `<div class="sw-sec"><h4>${draft && draft.status === 'fix' ? `고칠 묶음 #${draft.id}` : '새 교체 만들기'}</h4>
      ${modes.length > 1 ? `<div class="sw-row">${modes.map(([k, t]) => `<button type="button" class="sw-chip ${k === ui.mode ? 'on' : ''}" data-mode="${k}">${t}</button>`).join('')}
        <span class="tt-note">${direct ? '담당 선생님이 정한 교체를 요청 없이 그날 시간표에 바로 넣습니다.' : '함께 바뀌는 선생님의 수락과 담당 승인을 받습니다.'}</span></div>` : ''}
      <div class="sw-row"><label>날짜 <input type="date" id="swDate" value="${h(ui.date)}" ${direct ? '' : `min="${h(me.today)}"`}></label>
        ${direct ? `<label>학급 <select id="swCls">${classes.map(c => `<option ${c === ui.cls ? 'selected' : ''}>${h(c)}</option>`).join('')}</select></label>` : ''}
        <span class="tt-note">${h(md(ui.date))} ${direct ? '이 학급' : '선생님'} 수업을 고르세요.</span></div>
      <div class="sw-row" id="swLessons"><span class="tt-note">불러오는 중…</span></div>
      <div id="swCand"></div>
      ${draft ? draftView(draft) : '<p class="tt-note">고른 교체는 아래 묶음에 쌓입니다. 여러 건을 담아 한 번에 보낼 수 있습니다.</p>'}</div>`;
  }
  function draftView(b) {
    const direct = b.direct;
    return `<div class="sw-card"><header><b>${direct ? '바로 반영할 묶음' : '보낼 묶음'} #${b.id}</b>${tag(b)}<span class="tt-note">${b.items.length}건 · 바뀌는 수업 ${b.rows.length}칸</span></header>
      <ul class="sw-list">${b.items.map(it => `<li>${itemLine(it)} <button type="button" data-remove="${h(it.id)}" data-b="${b.id}">빼기</button></li>`).join('') || '<li class="tt-note">아직 담은 교체가 없습니다.</li>'}</ul>
      <div class="sw-row"><label style="flex:1">사유 <input id="swReason" maxlength="200" style="width:100%" value="${h(b.reason)}" placeholder="예: 출장, 연수, 학교 행사"></label></div>
      <div class="sw-row"><button type="button" class="primary" id="swSend" data-b="${b.id}" ${b.items.length ? '' : 'disabled'}>${direct ? '시간표에 바로 반영' : b.status === 'fix' ? '고쳐서 다시 보내기' : '요청 보내기'}</button>
        ${b.status === 'draft' ? `<button type="button" id="swDiscard" data-b="${b.id}">묶음 버리기</button>` : ''}
        <button type="button" data-form="${b.id}">신청서 미리 보기</button>
        <span class="tt-note">${direct ? '반영하면 모든 선생님의 그 주 시간표에 바로 보입니다.' : me.settings.approval === 'agreed' ? '모두 수락하면 바로 반영됩니다.' : '모두 수락하면 시간표 담당 선생님이 승인합니다. 승인 전에는 시간표가 바뀌지 않습니다.'}</span></div></div>`;
  }

  function mineView() {
    const list = me.mine.filter(b => b.status !== 'draft');
    if (!list.length) return '';
    return `<div class="sw-sec"><h4>내가 보낸 요청</h4>${list.slice(0, 15).map(b => bundleCard(b, true)).join('')}</div>`;
  }
  function bundleCard(b, mine) {
    const forms = `<button type="button" data-form="${b.id}">신청서 인쇄</button><button type="button" data-dl="/api/swaps/form.xlsx?id=${b.id}">엑셀</button>${me.hasTemplate ? `<button type="button" data-dl="/api/swaps/form.hwpx?id=${b.id}">학교 양식(HWPX)</button>` : ''}`;
    return `<div class="sw-card"><header><b>#${b.id}${mine ? '' : ` ${h(b.ownerName)}`}</b>${tag(b)}${b.direct ? '<span class="sw-tag">바로 반영</span>' : ''}
        <span class="tt-note">${h(b.reason)} · ${h((b.sentAt || b.createdAt || '').slice(0, 10))}${b.firstAt && ['asked', 'fix', 'agreed'].includes(b.status) ? ` · ${h(b.firstAt.replace('T', ' '))}까지 승인 안 되면 만료` : ''}</span></header>
      <ul class="sw-list">${b.items.map(it => `<li>${itemLine(it)}</li>`).join('')}</ul>
      ${b.note ? `<p class="tt-note">메모: ${h(b.note)}</p>` : ''}
      <div class="sw-row">${b.canEdit && b.status === 'fix' ? `<button type="button" class="primary" data-fix="${b.id}">거절된 교체 고치기</button>` : ''}
        ${b.canCancel ? `<button type="button" data-cancel="${b.id}">요청 취소</button>` : ''}${forms}</div></div>`;
  }

  function manageView() {
    const agreed = mgr.bundles.filter(b => b.status === 'agreed');
    const waiting = mgr.bundles.filter(b => ['asked', 'fix'].includes(b.status));
    const approved = mgr.bundles.filter(b => b.status === 'approved').slice(0, 15);
    return `<div class="sw-sec ${agreed.length ? 'warn' : ''}"><h4>담당: 승인할 요청 ${agreed.length}건</h4>
      ${agreed.length ? `<div class="sw-row"><label><input type="checkbox" id="swAll" checked style="width:auto"> 모두 고르기</label>
        <button type="button" class="primary" id="swApprove">고른 요청 승인</button><span class="tt-note">승인할 때 지금 시간표로 다시 확인하고, 맞지 않는 요청은 이유와 함께 남깁니다.</span></div>
        ${agreed.map(b => `<div class="sw-card"><header><input type="checkbox" data-pick="${b.id}" checked style="width:auto"><b>#${b.id} ${h(b.ownerName)}</b>${tag(b)}<span class="tt-note">${h(b.reason)}</span></header>
          <ul class="sw-list">${b.items.map(it => `<li>${itemLine(it)}</li>`).join('')}</ul>
          <div class="sw-row"><button type="button" data-reject="${b.id}">반려</button><button type="button" data-form="${b.id}">신청서 보기</button></div></div>`).join('')}`
        : '<p class="tt-note">모두 수락해 승인을 기다리는 요청이 없습니다.</p>'}
      ${mgr.stale.length ? `<div class="sw-sec bad"><h4>확인할 것: 지금 시간표와 맞지 않는 교체 ${mgr.stale.length}칸</h4>
        <p class="tt-note">새 기본 시간표를 확정했거나 앞선 교체가 취소되어, 아래 교체는 시간표에 반영되지 않고 있습니다. 필요하면 승인을 취소하고 다시 만들어 주세요.</p>
        <ul class="sw-list">${mgr.stale.map(c => `<li>#${c.bundleId} ${h(c.dateText)} ${c.period}교시 ${h(c.cls)} ${h(c.beforeSubject)} ${h(c.beforeName)} → ${h(c.afterName)}</li>`).join('')}</ul></div>` : ''}
      ${waiting.length ? `<details><summary><b>수락을 기다리는 요청 ${waiting.length}건</b></summary>${waiting.map(b => `<div class="sw-card"><header><b>#${b.id} ${h(b.ownerName)}</b>${tag(b)}<span class="tt-note">${h(b.reason)}</span></header>
          <ul class="sw-list">${b.items.map(it => `<li>${itemLine(it)}</li>`).join('')}</ul><div class="sw-row"><button type="button" data-reject="${b.id}">반려</button></div></div>`).join('')}</details>` : ''}
      ${approved.length ? `<details><summary><b>최근 승인·반영 ${approved.length}건</b></summary>${approved.map(b => `<div class="sw-card"><header><b>#${b.id} ${h(b.ownerName)}</b>${tag(b)}${b.direct ? '<span class="sw-tag">바로 반영</span>' : ''}
          <span class="tt-note">${h(b.reason)} · ${h((b.decidedAt || '').slice(0, 10))} ${h(b.decidedBy || '')}</span></header><ul class="sw-list">${b.items.map(it => `<li>${h(it.text)}</li>`).join('')}</ul>
          <div class="sw-row"><button type="button" data-revoke="${b.id}">승인 취소</button><button type="button" data-form="${b.id}">신청서 인쇄</button><button type="button" data-dl="/api/swaps/form.xlsx?id=${b.id}">엑셀</button></div></div>`).join('')}</details>` : ''}
      <details><summary><b>교체 설정과 신청서 양식</b></summary><div id="swSetHere"></div></details></div>`;
  }

  // ---------------------------------------------------------------- 수업 고르기와 후보
  async function showLessons() {
    const row = el('swLessons'); if (!row) return;
    const direct = ui.mode === 'direct';
    let slots;
    try { slots = await TT().weekSlots(TT().mondayOf(ui.date)); } catch (e) { row.innerHTML = `<span class="st-error">${h(e.message)}</span>`; return; }
    const d = wd(ui.date);
    if (d >= D().settings.days) { row.innerHTML = '<span class="tt-note">수업하는 요일이 아닙니다.</span>'; return; }
    const lessons = slots.filter(x => x.d === d && x.k === '수업' && !x.b && x.t && x.c && (direct ? x.c === ui.cls : x.tid === me.me.id))
      .sort((a, b) => a.p - b.p || byCls(a.c, b.c));
    row.innerHTML = lessons.map((x, i) => `<button type="button" class="sw-chip ${ui.lesson && ui.lesson.p === x.p && ui.lesson.c === x.c && ui.lesson.key === (x.tid || x.t) ? 'on' : ''}" data-lesson="${i}">
      ${x.p}교시 ${h(x.c)} ${h(x.s)}${direct ? ` <small>${h(x.t)}</small>` : ''}${x.swp ? ' <small>(교체됨)</small>' : ''}</button>`).join('')
      || `<span class="tt-note">${h(md(ui.date))}에는 ${direct ? '이 학급의' : '선생님'} 수업이 없습니다.</span>`;
    row.querySelectorAll('[data-lesson]').forEach(b => {
      b.onclick = () => { const x = lessons[+b.dataset.lesson]; ui.lesson = { p: x.p, c: x.c, key: x.tid || x.t, s: x.s, t: x.t }; ui.until = ''; showLessons(); showCandidates(true).catch(e => ctx.say(e.message, true)); };
    });
  }
  async function showCandidates(fresh) {
    const area = el('swCand'); if (!area || !ui.lesson) return;
    const draft = draftOf();
    const q = new URLSearchParams({ date: ui.date, period: ui.lesson.p, cls: ui.lesson.c, teacher: ui.lesson.key });
    if (draft) q.set('bundle', draft.id); else if (ui.mode === 'direct') q.set('direct', '1');
    if (fresh || !ui.cand) { area.innerHTML = '<p class="tt-note">바꿀 수 있는 수업을 찾는 중…</p>'; ui.cand = await call('/candidates?' + q); }
    const c = ui.cand, L = c.lesson;
    area.innerHTML = `<div class="sw-card"><header><b>${h(L.dateText)} ${L.period}교시 ${h(L.cls)} ${h(L.subject)} (${h(L.teacherName)})</b></header>
      <div class="sw-row"><label>매주 반복 <input type="date" id="swUntil" value="${h(ui.until)}" min="${h(ui.date)}"></label><span class="tt-note">비워 두면 그날만 바꿉니다. 날짜를 넣으면 그날까지 매주 같은 요일·교시를 바꿉니다.</span></div>
      <div class="sw-cols"><div><b>맞교체</b> <span class="tt-note">같은 반의 그 주 다른 수업과 서로 바꿉니다. 두 선생님 모두 빈 시간인 것만 보입니다.</span>
        <div class="sw-scroll">${c.swaps.map((x, i) => `<button type="button" class="sw-chip" data-swap="${i}" style="margin:3px">${h(x.dateText)} ${x.period}교시 ${h(x.subject)} <small>${h(x.teacherName)}</small></button>`).join('')
          || '<p class="tt-note">바꿀 수 있는 수업이 없습니다.</p>'}</div></div>
       <div><b>보강</b> <span class="tt-note">그 시간에 수업이 없는 선생님이 대신 들어갑니다.</span>
        <p class="tt-note">순서: ${h(c.coverOrder.join(' → '))}. ${c.term.inside ? `보강 횟수는 ${h(c.term.fromText)}부터 ${h(c.term.toText)}까지 승인된 것입니다.` : `이 날짜는 시수 점검의 학기(${h(c.term.fromText)}~${h(c.term.toText)}) 밖이라 보강 횟수가 맞지 않을 수 있습니다. 시간표 담당 선생님이 「시수 점검 › 기준 정하기」에서 학기를 고칠 수 있습니다.`}</p>
        <div class="sw-scroll">${c.covers.map((x, i) => `<button type="button" class="sw-chip sw-cover" data-cover="${i}"><span>${h(x.name)} <small>${h(x.subject)}</small></span>${x.sameSubject ? '<span class="sw-tag ok">같은 교과</span>' : ''}${x.sameGrade ? '<span class="sw-tag">같은 학년</span>' : ''}<small class="load">이번 학기 보강 ${x.covered}회 · 그날 ${x.lessons}시간 · 주 ${x.weekly}시간</small></button>`).join('')
          || '<p class="tt-note">비어 있는 선생님이 없습니다.</p>'}</div></div></div></div>`;
    el('swUntil').onchange = e => { ui.until = e.target.value; };
    area.querySelectorAll('[data-swap]').forEach(b => { b.onclick = () => addItem({ type: 'swap', date2: c.swaps[+b.dataset.swap].date, period2: c.swaps[+b.dataset.swap].period, teacher2: c.swaps[+b.dataset.swap].teacher }); });
    area.querySelectorAll('[data-cover]').forEach(b => { b.onclick = () => addItem({ type: 'cover', cover: c.covers[+b.dataset.cover].key }); });
  }
  async function addItem(extra) {
    const draft = draftOf();
    const item = { date: ui.date, period: ui.lesson.p, cls: ui.lesson.c, teacher: ui.lesson.key, ...extra };
    if (ui.until) item.until = ui.until;
    try {
      const out = await call('/item/add', { item, ...(draft ? { bundleId: draft.id } : { direct: ui.mode === 'direct' }) });
      ui.target = out.bundle.id; ui.lesson = null; ui.cand = null; ui.until = '';
      await rerender();
      ctx.say(`담았습니다: ${out.added}`);
    } catch (e) { ctx.say(e.message, true); }
  }

  // ---------------------------------------------------------------- 버튼
  function bind() {
    box.querySelectorAll('[data-mode]').forEach(b => { b.onclick = () => { ui.mode = b.dataset.mode; ui.target = null; ui.lesson = null; rerender(); }; });
    if (el('swDate')) el('swDate').onchange = e => { if (e.target.value) { ui.date = e.target.value; ui.lesson = null; el('swCand').innerHTML = ''; showLessons(); } };
    if (el('swCls')) el('swCls').onchange = e => { ui.cls = e.target.value; ui.lesson = null; el('swCand').innerHTML = ''; showLessons(); };
    showLessons();
    box.onclick = e => {
      const t = e.target.closest('button'); if (!t) return;
      const id = +t.dataset.b || 0;
      if (t.dataset.answer) return answer(id, t.dataset.i, t.dataset.answer);
      if (t.dataset.remove) return run(async () => { const out = await call('/item/remove', { bundleId: id, itemId: t.dataset.remove }); return out.dropped.length ? `뺐습니다. 함께 맞지 않게 된 교체도 뺐습니다: ${out.dropped.join(' / ')}` : '뺐습니다.'; });
      if (t.id === 'swSend') return send(id);
      if (t.id === 'swDiscard') return run(async () => { if (!confirm('이 묶음을 버릴까요?')) return null; await call('/discard', { bundleId: id }); ui.target = null; return '묶음을 버렸습니다.'; });
      if (t.dataset.fix) { ui.target = +t.dataset.fix; ui.mode = 'ask'; ui.lesson = null; rerender(); box.scrollIntoView?.(); return; }
      if (t.dataset.cancel) return run(async () => { if (!confirm('이 요청을 취소할까요?')) return null; await call('/cancel', { bundleId: +t.dataset.cancel }); return '요청을 취소했습니다.'; });
      if (t.dataset.reject) return run(async () => { const note = prompt('반려하는 까닭을 적어 주세요(요청한 선생님이 봅니다).', ''); if (note === null) return null; await call('/reject', { bundleId: +t.dataset.reject, note }); return '반려했습니다.'; });
      if (t.dataset.revoke) return run(async () => { const note = prompt('승인을 취소하면 그날 시간표가 원래대로 돌아갑니다. 까닭을 적어 주세요.', ''); if (note === null) return null; await call('/revoke', { bundleId: +t.dataset.revoke, note }); await ctx.reload(); return '승인을 취소했습니다.'; });
      if (t.id === 'swApprove') return approve();
      if (t.dataset.form) return printForm(+t.dataset.form).catch(err => ctx.say(err.message, true));
      // data-dl(내려받기)은 시간표 창이 함께 처리합니다.
    };
    if (el('swAll')) el('swAll').onchange = e => box.querySelectorAll('[data-pick]').forEach(c => { c.checked = e.target.checked; });
    if (el('swSetHere')) settingsBox(el('swSetHere')).catch(e => { el('swSetHere').textContent = e.message; });
  }
  async function run(fn) {
    try { const msg = await fn(); if (msg === null) return; await rerender(); if (msg) ctx.say(msg); } catch (e) { ctx.say(e.message, true); }
  }
  function answer(bid, itemId, ans) {
    return run(async () => {
      let comment = '';
      if (ans === 'no') { comment = prompt('거절하는 까닭을 짧게 적어 주세요(요청한 선생님이 봅니다).', ''); if (comment === null) return null; }
      const out = await call('/answer', { bundleId: bid, itemId, answer: ans, comment });
      if (out.bundle.status === 'approved') await ctx.reload();
      return ans === 'yes' ? (out.bundle.status === 'approved' ? '수락했습니다. 모두 수락해 시간표에 반영되었습니다.' : '수락했습니다.') : '거절했습니다. 요청한 선생님이 고쳐서 다시 보냅니다.';
    });
  }
  function send(bid) {
    const draft = draftOf();
    const reason = (el('swReason')?.value || '').trim();
    if (!reason) { ctx.say('사유를 적어 주세요.', true); el('swReason')?.focus(); return; }
    return run(async () => {
      const direct = draft && draft.direct;
      if (direct && !confirm(`${draft.rows.length}칸을 요청 없이 시간표에 바로 반영할까요?`)) return null;
      const out = await call(direct ? '/publish' : '/send', { bundleId: bid, reason });
      ui.target = null;
      if (out.bundle.status === 'approved') await ctx.reload();
      return direct ? '시간표에 반영했습니다. 「보는 주」를 고르면 바뀐 시간표가 보입니다.'
        : out.bundle.status === 'agreed' ? '보냈습니다. 시간표 담당 선생님의 승인을 기다립니다.' : '보냈습니다. 함께 바뀌는 선생님이 수락하면 담당 선생님이 승인합니다.';
    });
  }
  function approve() {
    const ids = [...box.querySelectorAll('[data-pick]:checked')].map(c => +c.dataset.pick);
    if (!ids.length) { ctx.say('승인할 요청을 고르세요.', true); return; }
    return run(async () => {
      const out = await call('/approve', { bundleIds: ids });
      const ok = out.results.filter(r => r.ok).length, bad = out.results.filter(r => !r.ok);
      await ctx.reload();
      return `${ok}건을 승인해 시간표에 반영했습니다.${bad.length ? ` 승인하지 못한 요청: ${bad.map(r => `#${r.id} ${r.error}`).join(' / ')}` : ''}`;
    });
  }

  // ---------------------------------------------------------------- 신청서(기본 양식): 결재란 + 교체 목록을 A4 한 장으로
  async function printForm(bid) {
    const b = (await call('/bundle?id=' + bid)).bundle;
    const s = me.settings, school = me.school || '';
    const w = window.open('', '_blank');
    if (!w) { ctx.say('팝업이 막혀 인쇄 창을 열지 못했습니다. 엑셀로 내려받아 인쇄해 주세요.', true); return; }
    const dates = b.dates.length ? md(b.dates[0]) + (b.dates.length > 1 ? ` ~ ${md(b.dates[b.dates.length - 1])}` : '') : '';
    w.document.write(`<!doctype html><meta charset="utf-8"><title>${h(s.title)}</title><style>
      body{font:13px 'Malgun Gothic',sans-serif;margin:15mm}h1{text-align:center;font-size:22px;margin:0 0 14px}
      table{border-collapse:collapse;width:100%}th,td{border:1px solid #333;padding:6px;text-align:center}th{background:#f2f2f2}
      .sign{width:auto;margin-left:auto;margin-bottom:14px}.sign td{width:70px;height:56px}.info th{width:90px}.info td{text-align:left}
      .list{margin-top:14px}.foot{margin-top:18px;color:#555;font-size:12px}@page{size:A4}</style>
      <h1>${h(school ? school + ' ' : '')}${h(s.title)}</h1>
      ${s.signers.length ? `<table class="sign"><tr><th rowspan="2" style="width:28px">결<br>재</th>${s.signers.map(x => `<th>${h(x)}</th>`).join('')}</tr><tr>${s.signers.map(() => '<td></td>').join('')}</tr></table>` : ''}
      <table class="info"><tr><th>신청자</th><td>${h(b.ownerName)}</td><th>신청일</th><td>${h((b.sentAt || b.createdAt || '').slice(0, 10))}</td></tr>
       <tr><th>기간</th><td>${h(dates)}</td><th>바뀌는 수업</th><td>${b.rows.length}칸</td></tr><tr><th>사유</th><td colspan="3">${h(b.reason)}</td></tr></table>
      <table class="list"><thead><tr><th>날짜</th><th>교시</th><th>학급</th><th>바꾸기 전</th><th>바꾼 뒤</th><th>구분</th></tr></thead><tbody>
       ${b.rows.map(r => `<tr><td>${h(r.dateText)}</td><td>${r.period}</td><td>${h(r.cls)}</td><td>${h(r.before)}</td><td>${h(r.after)}</td><td>${h(r.kind)}</td></tr>`).join('')}</tbody></table>
      <p class="foot">${b.status === 'approved' ? `CampusView 승인: ${h((b.decidedAt || '').slice(0, 10))} ${h(b.decidedBy || '')}` : `상태: ${h(b.statusLabel)} (아직 승인 전입니다)`}</p>`);
    w.document.close(); w.focus(); w.print();
  }

  // ---------------------------------------------------------------- 교체 설정(교체 탭과 학교 설정 › 시간표에서 함께 씁니다)
  async function settingsBox(target) {
    const info = await call('/manage');
    const s = info.settings, t = info.template;
    target.innerHTML = `<div class="tt-set">
      <label>선생님 교체 요청<select id="swsReq"><option value="on" ${s.requests === 'on' ? 'selected' : ''}>받기</option><option value="off" ${s.requests === 'off' ? 'selected' : ''}>받지 않기(담당만 반영)</option></select></label>
      <label>승인<select id="swsAppr"><option value="manager" ${s.approval === 'manager' ? 'selected' : ''}>모두 수락하면 담당이 승인</option><option value="agreed" ${s.approval === 'agreed' ? 'selected' : ''}>모두 수락하면 바로 반영</option></select></label>
      <label>승인 안 된 요청 만료<select id="swsExp"><option value="lesson" ${s.expire === 'lesson' ? 'selected' : ''}>첫 수업 시작 시각</option><option value="day" ${s.expire === 'day' ? 'selected' : ''}>첫 교체 날짜 0시</option></select></label>
      <label>신청서 제목<input id="swsTitle" maxlength="40" value="${h(s.title)}"></label>
      <label>결재란(쉼표로, 6칸까지)<input id="swsSign" maxlength="80" value="${h(s.signers.join(', '))}"></label>
      <h4>보강 선생님 추천 순서</h4>
      <p class="tt-note">위에 있는 기준부터 봅니다. 표시를 끈 기준은 쓰지 않고, 모두 같으면 이름순입니다.</p>
      <ol class="sw-order" id="swsOrder" aria-label="보강 선생님 추천 순서">${[...s.coverOrder, ...Object.keys(info.coverChoices).filter(k => !s.coverOrder.includes(k))].map(k => `<li data-key="${h(k)}"><label><input type="checkbox" ${s.coverOrder.includes(k) ? 'checked' : ''}>${h(info.coverChoices[k])}</label>
        <button type="button" data-move="up" aria-label="${h(info.coverChoices[k])} 위로">↑</button><button type="button" data-move="down" aria-label="${h(info.coverChoices[k])} 아래로">↓</button></li>`).join('')}</ol>
      <div class="tt-bar"><button type="button" class="primary" id="swsSave">교체 설정 저장</button><span id="swsMsg" class="tt-note" role="status"></span></div>
      <h4>학교 신청서 양식(HWPX)</h4>
      <p class="tt-note">한글에서 학교 양식을 열어 채울 칸에 {{신청자}}, {{사유}}, {{날짜1}}, {{교시1}}처럼 적고 「HWPX 문서」로 저장해 올립니다. 올리지 않으면 기본 양식으로 인쇄합니다.</p>
      <p>${t ? `지금 양식: <b>${h(t.name)}</b> <span class="tt-note">${h((t.uploadedAt || '').slice(0, 10))} ${h(t.uploadedBy)} · 찾은 표시 ${t.tokens.length}개: ${h(t.tokens.join(', '))}</span> <button type="button" id="swsDel">기본 양식으로 돌아가기</button>` : '<span class="tt-note">올린 양식이 없습니다(기본 양식 사용).</span>'}</p>
      <div class="tt-bar"><div class="ui-drop" data-kind="HWPX"><input type="file" id="swsFile" accept=".hwpx"></div><button type="button" id="swsUp">양식 올리기</button></div>
      <details><summary class="tt-note">쓸 수 있는 표시 보기</summary><ul class="tt-note">${Object.entries(info.tokens).map(([k, v]) => `<li>{{${h(k)}}}: ${h(v)}</li>`).join('')}
        <li>{{날짜1}}~{{날짜30}}, {{교시N}}, {{학급N}}, {{전N}}, {{후N}}, {{종류N}}: N번째 줄</li></ul></details></div>`;
    const msg = (text, bad) => { const m = target.querySelector('#swsMsg'); m.textContent = text; m.classList.toggle('st-error', !!bad); };
    const order = target.querySelector('#swsOrder');
    const ends = () => [...order.children].forEach((li, i, all) => { li.querySelector('[data-move=up]').disabled = !i; li.querySelector('[data-move=down]').disabled = i === all.length - 1; });
    ends();
    order.onclick = e => {
      const b = e.target.closest('[data-move]'); if (!b) return;
      const li = b.closest('li');
      if (b.dataset.move === 'up') li.previousElementSibling?.before(li); else li.nextElementSibling?.after(li);
      ends();
      (b.disabled ? li.querySelector('[data-move]:not(:disabled)') : b).focus();      // 자리를 옮겨도 키보드로 이어서 누를 수 있게
      msg(`${li.textContent.replace(/[↑↓]/g, '').trim()}: ${[...order.children].indexOf(li) + 1}번째. 저장하면 바뀝니다.`);
    };
    target.querySelector('#swsSave').onclick = async () => {
      const signers = target.querySelector('#swsSign').value.split(',').map(x => x.trim()).filter(Boolean);
      try {
        await call('/settings', { settings: { requests: target.querySelector('#swsReq').value, approval: target.querySelector('#swsAppr').value,
          expire: target.querySelector('#swsExp').value, title: target.querySelector('#swsTitle').value.trim(), signers,
          coverOrder: [...order.children].filter(li => li.querySelector('input').checked).map(li => li.dataset.key) } });
        msg('저장했습니다.');
        ui.cand = null;
        if (me) me.settings = (await call('/me')).settings;
      } catch (e) { msg(e.message, true); }
    };
    target.querySelector('#swsDel')?.addEventListener('click', async () => {
      if (!confirm('올린 학교 양식을 지우고 기본 양식으로 돌아갈까요?')) return;
      try { await call('/template', { remove: true }); await settingsBox(target); } catch (e) { msg(e.message, true); }
    });
    target.querySelector('#swsUp').onclick = async () => {
      const f = target.querySelector('#swsFile').files[0];
      if (!f) { msg('올릴 HWPX 파일을 고르세요.', true); return; }
      if (f.size > 5 * 1024 * 1024) { msg('양식 파일은 5MB 이하만 올릴 수 있습니다.', true); return; }
      const file = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = () => no(Error('파일을 읽지 못했습니다.')); r.readAsDataURL(f); });
      try { await call('/template', { fileName: f.name, file }); await settingsBox(target); if (me) me.hasTemplate = true; } catch (e) { msg(e.message, true); }
    };
  }

  window.CampusSwaps = { render, settingsBox, count: () => count, refresh: refreshCount, repaint: paintBadge };
})();
