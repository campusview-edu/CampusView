'use strict';
// 최성보(최소 성취수준 보장지도): 과목별 결석 한도와 챙길 날. 학생에 대한 것은 아무것도 다루지 않습니다(계산은 server/minimum.py).
(function () {
  const { h, el, call } = window.CampusUI;
  const TABS = [['limit', '결석 한도'], ['steps', '챙길 날'], ['set', '기준 정하기']];
  const KIND = { common: '공통', choice: '선택', skip: '제외' };
  let r = null, tab = 'limit', cls = '', mine = null, error = '', steps = null;

  const ui = window.CampusUI.addScreen('minimum', '최성보', '최소 성취수준 보장지도에 필요한 결석 한도와 날짜입니다. 학생 이름이나 성적은 넣지 않습니다.', () => open());
  const take = out => { r = out; steps = out.settings.steps.map(x => ({ ...x })); error = ''; };
  const load = async () => { try { take(await call('/api/minimum/data')); } catch (e) { r = null; error = e.message; } draw(); };
  const save = settings => ui.act(async () => { take(await call('/api/minimum/settings', { settings })); draw(); toast('저장했습니다.'); });
  const dateText = iso => { const d = new Date(iso + 'T00:00'); return `${d.getMonth() + 1}월 ${d.getDate()}일(${'일월화수목금토'[d.getDay()]})`; };
  const num = v => `<td class="num">${v}</td>`;
  const share = () => r.settings.attend.join('/').replace(/^(\d+)\/100$/, '$1%');
  const table = (head, body) => `<div class="ui-scroll"><table class="ui-table"><thead><tr>${head.map(([t, n]) => `<th${n ? ' class="num"' : ''}>${t}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table></div>`;

  function draw() {
    ui.actions.innerHTML = r?.ready ? '<a class="ui-button" href="/api/minimum/export.xlsx" download>엑셀로 내려받기</a>' : '';
    if (!r) {
      ui.body.innerHTML = `<section class="ui-section"><p class="ui-empty">${h(error || '시수를 세는 중입니다.')}</p>${error.includes('로그인') ? '<button type="button" class="primary" data-hm-login>교직원 로그인</button>' : ''}</section>`;
      return;
    }
    if (tab === 'set' && !r.canManage) tab = 'limit';
    ui.body.innerHTML = `<div class="ui-tabs" role="tablist">${TABS.filter(([k]) => k !== 'set' || r.canManage).map(([k, t]) => `<button type="button" role="tab" aria-selected="${k === tab}" data-tab="${k}">${t}</button>`).join('')}</div>
      ${({ limit: limitTab, steps: r.canManage ? stepsForm : stepsTab, set: setTab })[tab]()}`;
  }

  function limitTab() {
    if (!r.ready) return '<section class="ui-section"><p class="ui-empty">확정된 시간표가 없어 시수를 셀 수 없습니다. 시간표 담당 선생님이 시간표를 확정하면 여기에 나옵니다.</p></section>';
    const has = r.rows.some(x => x.mine), only = mine ?? has;
    const rows = r.rows.filter(x => (!cls || x.cls === cls) && (!only || !has || x.mine));
    return `${r.warnings.length ? `<div class="notice">${r.warnings.map(w => `<p>${h(w)}</p>`).join('')}</div>` : ''}
      <section class="ui-section"><h2>이번 학기에 결석할 수 있는 시간</h2>
      <p>${h(dateText(r.from))}부터 ${h(dateText(r.to))}까지의 수업을 세어, 출석률 ${h(share())} 이상을 지키는 결석 시수입니다. 공통 과목은 성취율 ${r.settings.score}%도 함께 넘어야 합니다.</p>
      <p>수업 교체나 학사일정이 바뀌면 숫자도 바뀝니다. 학생의 실제 결석 시수와 판정은 NEIS에서 확인해 주세요.</p>
      <div class="ui-bar"><select id="mnCls" aria-label="학급"><option value="">모든 학급</option>${r.classes.map(c => `<option ${c === cls ? 'selected' : ''}>${h(c)}</option>`).join('')}</select>
        ${has ? `<div class="ui-checks"><label><input type="checkbox" id="mnMine" ${only ? 'checked' : ''}>내 과목만</label></div>` : ''}</div>
      ${rows.length ? table([['학급'], ['과목'], ['구분'], ['학기 시수', 1], ['한 시수', 1], ['결석 한도', 1], ['선생님']],
        rows.map(x => `<tr><td>${h(x.cls)}</td><td>${h(x.subject)}</td><td>${KIND[x.kind]}</td>${num(x.total)}${num(x.done)}<td class="num"><b>${x.limit}시간</b></td><td>${h(x.teachers.join(', '))}</td></tr>`).join('')) : '<p class="ui-empty">보여 줄 과목이 없습니다.</p>'}</section>`;
  }

  const told = x => `${x.days.map(d => (d ? `${d}일 전` : '당일')).join(', ')}에 ${x.to.map(t => r.audiences[t]).join(', ')}께 알림`;
  function stepsTab() {
    const list = r.settings.steps.filter(x => x.on && x.date).sort((a, b) => a.date.localeCompare(b.date));
    return `<section class="ui-section"><h2>챙길 날</h2>${list.length ? `<ul class="ui-rows">${list.map(x => `<li class="ui-row"><span class="ui-pill">${h(dateText(x.date))}</span><div><b>${h(x.name)}</b><small>${h([x.date < r.today ? '지난 일정' : told(x), x.note].filter(Boolean).join(' · '))}</small></div></li>`).join('')}</ul>`
      : '<p class="ui-empty">아직 정한 날이 없습니다. 최성보 담당 선생님이 날짜를 넣으면 여기에 나옵니다.</p>'}</section>`;
  }
  // 담당 선생님은 같은 자리에서 바로 고칩니다
  function stepsForm() {
    return `<form class="ui-section ui-form" id="mnSteps"><h2>챙길 날</h2><p>날짜를 넣으면 받을 분의 홈 화면과 PC 알림으로 아침 8시부터 알립니다. 날짜를 비워 두면 알리지 않습니다.</p>
      ${r.exams.length ? `<p>학사일정의 시험: ${r.exams.map(e => `${h(e.title)} ${h(dateText(e.start))}${e.end !== e.start ? ` ~ ${h(dateText(e.end))}` : ''}`).join(', ')}</p>` : ''}
      ${steps.map((x, i) => `<fieldset data-step="${i}"><legend>${h(x.name || '새 일정')}${x.on && x.date && x.id in r.counts ? ` <small>저장된 설정으로 ${r.counts[x.id]}명이 받습니다</small>` : ''}</legend>
        <div class="ui-fields"><label class="ui-field">날짜<input type="date" name="date" value="${h(x.date)}"></label>
          <label class="ui-field">며칠 전에 알릴까요 <small>0은 당일, 세 번까지</small><input name="days" required pattern="\\s*\\d{1,2}(\\s*,\\s*\\d{1,2}){0,2}\\s*" value="${x.days.join(', ')}" placeholder="7, 0"></label></div>
        <details ${x.name ? '' : 'open'}><summary>${x.name ? h(`${x.to.map(t => r.audiences[t]).join(', ')}께 ${x.on ? '알립니다' : '알리지 않습니다'} · 바꾸기`) : '이름과 받을 분'}</summary>
          <label class="ui-field">이름<input name="name" required maxlength="30" value="${h(x.name)}"></label>
          <div class="ui-checks">${Object.entries(r.audiences).map(([k, t]) => `<label><input type="checkbox" name="to" value="${k}" ${x.to.includes(k) ? 'checked' : ''}>${t}</label>`).join('')}</div>
          <label class="ui-field">함께 보낼 말<input name="note" maxlength="200" value="${h(x.note)}"></label>
          <div class="ui-bar"><div class="ui-checks"><label><input type="checkbox" name="on" ${x.on ? 'checked' : ''}>알리기</label></div><button type="button" class="ui-danger" data-del="${i}">이 일정 지우기</button></div></details></fieldset>`).join('')}
      <div class="ui-bar end"><button type="button" data-add ${steps.length >= 12 ? 'disabled' : ''}>일정 더하기</button><button class="primary">챙길 날 저장</button></div></form>`;
  }
  const readSteps = () => [...el('mnSteps').querySelectorAll('[data-step]')].map((f, i) => {
    const v = n => f.querySelector(`[name=${n}]`);
    return { ...steps[i], name: v('name').value, date: v('date').value, days: [...new Set((v('days').value.match(/\d+/g) || []).map(Number))], to: [...f.querySelectorAll('[name=to]:checked')].map(x => x.value), note: v('note').value, on: v('on').checked };
  });

  function setTab() {
    const s = r.settings, grades = [...new Set([...(r.allGrades || []), ...s.grades])].sort((a, b) => a - b);
    return `<form class="ui-section ui-form" id="mnSet"><h2>기준</h2><p>해마다 지침이 바뀔 수 있어 학교가 정합니다. 처음 값은 2026학년도 교육부 기준이며, 교육청 공문과 맞는지 확인해 주세요.</p>
      <div class="ui-fields"><label class="ui-field">출석률 기준 <small>2/3이나 70%처럼 적습니다</small><input name="attend" required pattern="\\s*\\d{1,3}\\s*(/\\s*\\d{1,3}|%)\\s*" value="${h(share())}"></label>
        <label class="ui-field">공통 과목 성취율 기준(%)<input type="number" inputmode="numeric" name="score" min="0" max="100" required value="${s.score}"></label></div>
      <fieldset><legend>대상 학년</legend><div class="ui-checks">${grades.map(g => `<label><input type="checkbox" name="grade" value="${g}" ${s.grades.includes(g) ? 'checked' : ''}>${g}학년</label>`).join('')}</div></fieldset>
      ${r.ready ? `<fieldset><legend>과목 구분 <small>과목 이름으로 미리 골라 두었습니다. 다르면 바꿔 주세요</small></legend>${table([['학년'], ['과목'], ['구분']],
        r.subjects.map(x => `<tr><td>${x.grade}학년</td><td>${h(x.subject)}</td><td><select data-kind="${h(`${x.grade}|${x.subject}`)}" data-was="${x.kind}" aria-label="${x.grade}학년 ${h(x.subject)} 구분">${Object.entries({ common: '공통 과목 (출석률과 성취율)', choice: '선택 과목 (출석률만)', skip: '제외' }).map(([k, t]) => `<option value="${k}" ${k === x.kind ? 'selected' : ''}>${t}</option>`).join('')}</select></td></tr>`).join(''))}</fieldset>` : ''}
      <div class="ui-bar end"><button class="primary">기준 저장</button></div></form>`;
  }

  ui.body.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (el('mnSteps') && (b.dataset.tab || b.dataset.del || 'add' in b.dataset)) steps = readSteps();      // 적던 것을 잃지 않게
    if (b.dataset.tab) { tab = b.dataset.tab; draw(); }
    else if (b.dataset.del) { steps.splice(+b.dataset.del, 1); draw(); }
    else if ('add' in b.dataset) { steps.push({ name: '', date: '', days: [7, 0], to: ['teachers'], note: '', on: true }); draw(); [...el('mnSteps').querySelectorAll('[name=name]')].pop().focus(); }
  });
  ui.body.addEventListener('change', e => {
    if (e.target.id === 'mnCls') { cls = e.target.value; draw(); }
    else if (e.target.id === 'mnMine') { mine = e.target.checked; draw(); }
  });
  ui.body.addEventListener('invalid', e => { const d = e.target.closest('details'); if (d) d.open = true; }, true);      // 접힌 칸의 잘못도 보이게
  ui.body.addEventListener('submit', e => {
    e.preventDefault(); const f = e.target;
    if (f.id === 'mnSteps') { steps = readSteps(); return save({ steps }); }
    const kinds = { ...r.settings.kinds };
    f.querySelectorAll('[data-kind]').forEach(x => { if (x.value !== x.dataset.was) kinds[x.dataset.kind] = x.value; });
    save({ attend: f.attend.value.includes('%') ? [parseInt(f.attend.value, 10), 100] : f.attend.value.split('/').map(Number), score: +f.score.value, grades: [...f.querySelectorAll('[name=grade]:checked')].map(x => +x.value), kinds });
  });

  async function open() { ui.dialog.showModal(); draw(); await load(); }
  ['campus-staff-session', 'campus-staff-logout'].forEach(n => window.addEventListener(n, () => { if (ui.isOpen()) load(); }));
  window.CampusMinimum = { open };
})();
