'use strict';
// 학기말 시수 점검: 확정 시간표·승인된 교체·학사일정을 겹쳐 학급·과목별 실제 시수를 셉니다(계산은 server/hours.py).
(function () {
  const { h, el, call } = window.CampusUI;
  const DAY = ['월', '화', '수', '목', '금', '토'];
  const CATEGORIES = ['시험', '수능', '모의고사', '방학', '휴업일', '공휴일', '행사', '기타'];
  const KINDS = { off: '쉬는 날', nolesson: '등교하지만 수업 없음', lesson: '정상 수업', as: '다른 요일 시간표로 수업' };
  const TABS = [['rows', '과목별 시수'], ['days', '수업일수'], ['teachers', '교사별 시수'], ['check', '확인할 날'], ['set', '기준 정하기']];
  let r = null, tab = 'rows', cls = '', shortOnly = false, error = '';

  const ui = window.CampusUI.addScreen('hours', '시수 점검', '', () => open());
  const load = async () => { try { r = await call('/api/hours/report'); error = ''; } catch (e) { r = null; error = e.message; } draw(); };
  const save = settings => ui.act(async () => { await call('/api/hours/settings', { settings }); r = await call('/api/hours/report'); draw(); toast('저장하고 다시 셌습니다.'); });
  const dateText = iso => { const d = new Date(iso + 'T00:00'); return `${d.getMonth() + 1}월 ${d.getDate()}일(${'일월화수목금토'[d.getDay()]})`; };
  const signed = n => (n > 0 ? '+' + n : String(n));
  const diff = n => (n < 0 ? `<span class="ui-pill bad">${-n}시간 부족</span>` : (n ? `${n}시간 남음` : '맞음'));
  const table = (head, body) => `<div class="ui-scroll"><table class="ui-table"><thead><tr>${head.map(([t, num]) => `<th${num ? ' class="num"' : ''}>${t}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table></div>`;
  const num = v => `<td class="num">${v}</td>`;

  function draw() {
    ui.actions.innerHTML = r?.ready ? '<a class="ui-button" href="/api/hours/export.xlsx" download>엑셀로 내려받기</a>' : '';
    if (!r) {
      ui.body.innerHTML = `<section class="ui-section"><p class="ui-empty">${h(error || '시수를 세는 중입니다.')}</p>${error.includes('로그인') ? '<button type="button" class="primary" data-hm-login>교직원 로그인</button>' : ''}</section>`;
      return;
    }
    if (!r.ready) { ui.body.innerHTML = '<section class="ui-section"><p class="ui-empty">확정된 시간표가 없어 시수를 셀 수 없습니다. 시간표 담당 선생님이 시간표를 확정하면 여기에 나옵니다.</p></section>'; return; }
    if (tab === 'set' && !r.canManage) tab = 'rows';
    ui.body.innerHTML = `${r.warnings.length ? `<div class="notice">${r.warnings.map(w => `<p>${h(w)}</p>`).join('')}</div>` : ''}
      <div class="ui-tabs" role="tablist">${TABS.filter(([k]) => k !== 'set' || r.canManage).map(([k, t]) => `<button type="button" role="tab" aria-selected="${k === tab}" data-tab="${k}">${t}${k === 'check' && r.check.length ? ` <small>${r.check.length}</small>` : ''}</button>`).join('')}</div>
      ${({ rows: rowsTab, days: daysTab, teachers: teachersTab, check: checkTab, set: setTab })[tab]()}`;
  }
  function rowsTab() {
    const rows = r.rows.filter(x => (!cls || x.cls === cls) && (!shortOnly || x.diff < 0));
    return `<section class="ui-section"><h2>${r.short ? `기준보다 모자란 과목이 ${r.short}개 있습니다` : '모자란 과목이 없습니다'}</h2>
      <p>${h(dateText(r.settings.from))}부터 ${h(dateText(r.settings.to))}까지 셌습니다. 「기준」을 따로 정하지 않은 과목은 주당 시수 × ${r.settings.weeks}주로 봅니다.</p>
      <div class="ui-bar"><select id="hrCls" aria-label="학급"><option value="">모든 학급</option>${r.classes.map(c => `<option ${c === cls ? 'selected' : ''}>${h(c)}</option>`).join('')}</select>
        <div class="ui-checks"><label><input type="checkbox" id="hrShort" ${shortOnly ? 'checked' : ''}>모자란 과목만</label></div></div>
      ${rows.length ? table([['학급'], ['과목'], ['주당', 1], ['한 시수', 1], ['남은 시수', 1], ['학기 합계', 1], ['기준', 1], ['결과']],
        rows.map(x => `<tr><td>${h(x.cls)}</td><td>${h(x.subject)}</td>${num(x.weekly)}${num(x.done)}${num(x.left)}${num(x.total)}${num(x.target)}<td>${diff(x.diff)}</td></tr>`).join('')) : '<p class="ui-empty">보여 줄 과목이 없습니다.</p>'}</section>`;
  }
  function daysTab() {
    const need = r.settings.schoolDays, week = DAY.slice(0, r.weekdays);
    return `<section class="ui-section"><h2>학년별 수업일수</h2><p>요일 칸은 그 요일 시간표로 수업하는 날의 수이고, 괄호 안은 오늘부터 남은 날입니다.</p>
      ${table([['학년'], ['등교일', 1], ['수업한 날', 1], ['수업 없는 날', 1], ...week.map(d => [d, 1]), ...(need ? [[`기준 ${need}일`, 1]] : [])],
        r.days.map(d => `<tr><td>${d.grade}학년</td>${num(d.schoolDays)}${num(d.lessonDays)}${num(d.noLesson)}${week.map((_, i) => num(`${d.byWeekday[i]} (${d.aheadByWeekday[i]})`)).join('')}${need ? `<td class="num ${d.diff < 0 ? 'bad' : ''}">${signed(d.diff)}일</td>` : ''}</tr>`).join(''))}</section>`;
  }
  const teachersTab = () => `<section class="ui-section"><h2>교사별 학기 시수</h2><p>승인된 교체와 보강까지 넣어 센 시수입니다. 「그중 보강」은 이번 학기에 승인된 보강 횟수(한 교시 = 1회)이며 학기 합계에 이미 들어 있습니다. 수당은 계산하지 않습니다.</p>
      ${table([['교사'], ['한 시수', 1], ['남은 시수', 1], ['학기 합계', 1], ['그중 보강', 1]], r.teachers.map(t => `<tr><td>${h(t.name)}</td>${num(t.done)}${num(t.left)}${num(t.total)}${num(`${t.covers}회`)}</tr>`).join(''))}</section>`;

  // 학사일정만으로는 알 수 없는 날(시험 첫날 오후 수업, 행사 날 단축 수업 등)을 사람이 정합니다
  function checkTab() {
    const own = r.settings.overrides;
    const asOptions = DAY.slice(0, r.weekdays).map((d, i) => `<option value="as:${i}">${d}요일 시간표로 수업</option>`).join('');
    return `<section class="ui-section"><h2>수업을 했는지 정해 주세요</h2><p>학사일정에 행사가 있는 날입니다. 정하지 않으면 정상 수업으로 셉니다.</p>
      ${r.check.length ? `<ul class="ui-rows">${r.check.map((c, i) => `<li class="ui-row"><span class="ui-pill">${h(dateText(c.date))}</span><div><b>${h(c.title)}</b><small>${h([c.category, c.grades?.length ? c.grades.join('·') + '학년' : '전 학년'].filter(Boolean).join(' · '))}</small></div>
        ${r.canManage ? `<div class="ui-row-actions"><select data-check="${i}" aria-label="${h(c.title)} 날 수업"><option value="">정하기</option><option value="lesson">정상 수업</option><option value="nolesson">수업 없음</option><option value="off">쉬는 날</option>${asOptions}</select></div>` : ''}</li>`).join('')}</ul>` : '<p class="ui-empty">확인할 날이 없습니다.</p>'}</section>
      <section class="ui-section"><h2>따로 정한 날</h2>
      ${own.length ? `<ul class="ui-rows">${own.map((o, i) => `<li class="ui-row"><span class="ui-pill">${h(dateText(o.date))}</span><div><b>${o.kind === 'as' ? `${DAY[o.weekday]}요일 시간표로 수업` : KINDS[o.kind]}</b><small>${h([o.grades.length ? o.grades.join('·') + '학년' : '전 학년', o.note].filter(Boolean).join(' · '))}</small></div>
        ${r.canManage ? `<div class="ui-row-actions"><button type="button" class="ui-danger" data-undo="${i}">지우기</button></div>` : ''}</li>`).join('')}</ul>` : '<p class="ui-empty">따로 정한 날이 없습니다.</p>'}
      ${r.canManage ? `<form class="ui-bar" id="hrAdd"><input type="date" name="date" required aria-label="날짜" min="${r.settings.from}" max="${r.settings.to}"><select name="grade" aria-label="학년"><option value="">전 학년</option>${r.grades.map(g => `<option value="${g}">${g}학년</option>`).join('')}</select>
        <select name="kind" aria-label="수업"><option value="nolesson">수업 없음</option><option value="off">쉬는 날</option><option value="lesson">정상 수업</option>${asOptions}</select><input name="note" maxlength="60" placeholder="메모" aria-label="메모"><button>날짜 더하기</button></form>` : ''}</section>`;
  }
  function setTab() {
    const s = r.settings, seen = new Map();
    r.rows.forEach(x => { const k = `${x.cls.split('-')[0]}|${x.subject}`; if (!seen.has(k) || seen.get(k) < x.weekly) seen.set(k, x.weekly); });
    const cats = (key, title, note) => `<fieldset><legend>${title} <small>${note}</small></legend><div class="ui-checks">${CATEGORIES.map(c => `<label><input type="checkbox" name="${key}" value="${c}" ${s[key].includes(c) ? 'checked' : ''}>${c}</label>`).join('')}</div></fieldset>`;
    return `<form class="ui-section ui-form" id="hrSet"><div class="ui-fields"><label class="ui-field">학기 시작<input type="date" name="from" required value="${s.from}"></label><label class="ui-field">학기 끝<input type="date" name="to" required value="${s.to}"></label>
        <label class="ui-field">기준 주수 <small>과목 기준 = 주당 시수 × 주수</small><input type="number" inputmode="numeric" name="weeks" min="1" max="30" required value="${s.weeks}"></label><label class="ui-field">기준 수업일수 <small>0이면 비교하지 않음</small><input type="number" inputmode="numeric" name="schoolDays" min="0" max="220" required value="${s.schoolDays}"></label></div>
      ${cats('offCategories', '쉬는 날', '수업일수에서 뺍니다')}${cats('noLessonCategories', '수업 없는 날', '수업일수에는 넣고 시수에서 뺍니다')}
      <fieldset><legend>과목별 기준 시수 <small>비워 두면 주당 시수 × 주수로 셉니다</small></legend>${table([['학년'], ['과목'], ['주당', 1], ['기준 시수']],
        [...seen].map(([k, w]) => { const [g, sub] = k.split(/\|(.*)/s); return `<tr><td>${g}학년</td><td>${h(sub)}</td>${num(w)}<td><input type="number" inputmode="numeric" min="0" max="400" data-target="${h(k)}" value="${s.targets[k] ?? ''}" placeholder="${w * s.weeks}" aria-label="${g}학년 ${h(sub)} 기준 시수"></td></tr>`; }).join(''))}</fieldset>
      <div class="ui-bar end"><button class="primary">저장하고 다시 세기</button></div></form>`;
  }

  const override = (date, grades, value, note) => { const [kind, day] = value.split(':'); return { date, grades, kind, note, ...(kind === 'as' ? { weekday: +day } : {}) }; };
  ui.body.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.tab) { tab = b.dataset.tab; draw(); }
    else if (b.dataset.undo) save({ overrides: r.settings.overrides.filter((_, i) => i !== +b.dataset.undo) });
  });
  ui.body.addEventListener('change', e => {
    const t = e.target;
    if (t.id === 'hrCls') { cls = t.value; draw(); }
    else if (t.id === 'hrShort') { shortOnly = t.checked; draw(); }
    else if (t.dataset.check && t.value) { const c = r.check[+t.dataset.check]; save({ overrides: [...r.settings.overrides, override(c.date, c.grades || [], t.value, c.title.slice(0, 60))] }); }
  });
  ui.body.addEventListener('submit', e => {
    e.preventDefault(); const f = e.target;
    if (f.id === 'hrAdd') return save({ overrides: [...r.settings.overrides, override(f.date.value, f.grade.value ? [+f.grade.value] : [], f.kind.value, f.note.value)] });
    const picked = k => [...f.querySelectorAll(`[name=${k}]:checked`)].map(x => x.value), targets = { ...r.settings.targets };
    f.querySelectorAll('[data-target]').forEach(x => { if (x.value === '') delete targets[x.dataset.target]; else targets[x.dataset.target] = +x.value; });
    save({ from: f.from.value, to: f.to.value, weeks: +f.weeks.value, schoolDays: +f.schoolDays.value, offCategories: picked('offCategories'), noLessonCategories: picked('noLessonCategories'), targets });
  });

  async function open() { ui.dialog.showModal(); draw(); await load(); }
  ['campus-staff-session', 'campus-staff-logout'].forEach(n => window.addEventListener(n, () => { if (ui.isOpen()) load(); }));
  window.CampusHours = { open };
})();
