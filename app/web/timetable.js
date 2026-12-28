'use strict';
// 시간표(2단계): NEIS에서 내려받은 엑셀을 올려 확인한 뒤 확정하고, 학급·교사·교실별로 보고, 엑셀로 내려받습니다.
// 기준은 늘 NEIS입니다. 여기서 칸을 직접 고치지 않고, 고친 파일을 다시 올려 확정합니다.
// 요일 수, 학년·요일별 교시 수, 시작 시각, 과목별 교실, 볼 수 있는 사람, 시간표 담당 선생님은 학교마다 학교 설정에서 정합니다.
// 3단계: 주를 고르면 그 주에 승인된 날짜별 교체·보강이 반영된 시간표를 보여 주고(분홍 칸), 「교체」 탭은 swaps.js가 그립니다.
(function () {
  const el = id => document.getElementById(id);
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ko = (a, b) => String(a || '').localeCompare(String(b || ''), 'ko');
  const isAdmin = () => typeof authState !== 'undefined' && !!authState.authenticated;
  const DAY = ['월', '화', '수', '목', '금', '토'];
  const clsKey = c => String(c).split('-').map(Number);
  const byCls = (a, b) => { const [x1, y1] = clsKey(a), [x2, y2] = clsKey(b); return x1 - x2 || y1 - y2; };
  const clsName = c => { const [g, n] = String(c).split('-'); return `${g}학년 ${n}반`; };
  const range = n => Array.from({ length: n }, (_, i) => i);
  let data = null, manage = null, tab = 'mine', busy = false, loadedAt = 0;
  // 보는 주: ''이면 기본 시간표, 'YYYY-MM-DD'(월요일)이면 그 주의 날짜별 교체를 반영해 봅니다.
  let week = '', weekInfo = null;
  let ahead = false;                  // 예약한 새 시간표를 미리 보는 중
  // 이 PC에서 마지막으로 로그인한 선생님. 로그인이 끝나도(8시간) 「내 시간표」가 그 선생님 것으로 열리게 하고, [로그아웃]하면 지웁니다.
  const REMEMBER = 'campusTimetableMe';
  const remembered = () => { try { return JSON.parse(localStorage.getItem(REMEMBER) || 'null'); } catch { return null; } };
  const remember = who => { try { if (who) localStorage.setItem(REMEMBER, JSON.stringify(who)); else localStorage.removeItem(REMEMBER); } catch { } };
  const pick = { teacher: '', cls: '', room: '' };

  const api = (path, body) => call('/api/timetable' + path, body);
  async function call(url, body) {
    let csrf = '';
    if (body !== undefined) {
      if (isAdmin()) csrf = authState.csrfToken;
      else {
        try { csrf = (await (await fetch('/api/staff/session', { credentials: 'same-origin', cache: 'no-store' })).json()).csrfToken || ''; }
        catch { csrf = ''; }
      }
    }
    const res = await fetch(url, {
      method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: body === undefined ? {} : { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: body === undefined ? undefined : JSON.stringify(body)
    });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) { const e = Error(out.error || '서버 요청에 실패했습니다.'); e.status = res.status; e.data = out; throw e; }
    return out;
  }
  const say = (text, error) => { const s = el('ttStatus'); if (!s) return; s.textContent = text || ''; s.classList.toggle('st-error', !!error); };
  async function act(fn) {
    if (busy) return;
    busy = true; el('ttDialog').classList.add('tt-busy');
    try { await fn(); } catch (e) { say(e.message, true); } finally { busy = false; el('ttDialog').classList.remove('tt-busy'); }
  }

  // ---------------------------------------------------------------- markup
  document.head.insertAdjacentHTML('beforeend', `<style>
  #ttDialog{width:min(1200px,97vw);max-width:none;max-height:94vh}
  #ttDialog .tt-tabs{display:flex;flex-wrap:wrap;gap:4px;margin:10px 0;border-bottom:1px solid var(--line)}
  #ttDialog .tt-tabs button{border:0;border-bottom:3px solid transparent;border-radius:0;padding:9px 12px;background:transparent;color:var(--muted)}
  #ttDialog .tt-tabs button.on{border-color:var(--accent);color:var(--accent);font-weight:600}
  .tt-bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0}
  .tt-bar select,.tt-bar input{width:auto;display:inline-block;margin:0;padding:7px 9px}
  .tt-bar label{display:inline-flex;gap:6px;align-items:center}
  #ttDialog.tt-busy{cursor:progress}#ttDialog.tt-busy button{pointer-events:none;opacity:.6}
  .tt-grid{border-collapse:collapse;width:100%;table-layout:fixed;font-size:13px;background:white}
  .tt-grid th,.tt-grid td{border:1px solid #d6dee9;padding:6px 4px;text-align:center;vertical-align:middle}
  .tt-grid thead th{background:#eef3fb}.tt-grid tbody th{background:#f6f8fc;width:74px;font-weight:600}
  .tt-grid td b{display:block;font-size:13px}.tt-grid td small{display:block;color:#6a7a90;font-size:11px;line-height:1.35}
  .tt-grid td.off{background:#f1f1f1}.tt-grid td.chg{background:#fff2a8}.tt-grid td.fix{background:#eef8f1;color:#2b6a44}
  .tt-wide{overflow:auto;max-height:60vh;border:1px solid var(--line);border-radius:8px}
  .tt-wide table{border-collapse:collapse;font-size:11px;background:white}
  .tt-wide th,.tt-wide td{border:1px solid #d6dee9;padding:3px 4px;text-align:center;white-space:pre-line;min-width:44px}
  .tt-wide thead th{position:sticky;top:0;background:#eef3fb;z-index:1}.tt-wide thead tr:nth-child(2) th{top:22px}
  .tt-wide tbody th{position:sticky;left:0;background:#f6f8fc;text-align:left;min-width:74px;z-index:1}
  .tt-wide td.chg{background:#fff2a8}.tt-wide .day{border-left:2px solid #9fb2cc}
  .tt-note,.tt-mini-note{color:var(--muted);font-size:12px}
  .tt-legend{display:inline-block;width:12px;height:12px;background:#fff2a8;border:1px solid #e3cf5a;vertical-align:-2px;margin-right:4px}
  .tt-box{border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:10px 0;background:#fbfcfe}
  .tt-box.bad{border-color:#efb3b3;background:#fff6f6}.tt-box.warn{border-color:#f0d89a;background:#fffbef}.tt-box.ok{border-color:#bfe5cc;background:#f0fbf4}
  .tt-box h4{margin:0 0 6px}.tt-box ul{margin:4px 0;padding-left:20px;max-height:200px;overflow:auto}
  .tt-box summary{cursor:pointer}
  .tt-steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:8px;margin:8px 0}
  .tt-steps div{border:1px solid var(--line);border-radius:9px;padding:9px 11px;background:white;font-size:12px}.tt-steps b{display:block;font-size:13px}
  .tt-mini{margin-top:8px}.tt-mini table{border-collapse:collapse;font-size:11px;width:100%;table-layout:fixed}
  .tt-mini th,.tt-mini td{border:1px solid #dde4ee;padding:2px;text-align:center;height:20px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
  .tt-mini thead th{background:#eef3fb}.tt-mini td.has{background:#e8f0ff;color:#1d4ed8;font-weight:600}.tt-mini td.off{background:#f3f3f3}
  .tt-set label{display:inline-grid;gap:4px;margin:4px 12px 8px 0;font-size:12px;vertical-align:top}
  .tt-set table{border-collapse:collapse;font-size:12px;margin:4px 0 10px}.tt-set th,.tt-set td{border:1px solid var(--line);padding:4px 6px;text-align:center}
  .tt-set input[type=number]{width:56px;margin:0;padding:4px}.tt-set input[type=time]{width:110px;margin:0;padding:4px}
  .tt-set .tt-people{max-height:180px;overflow:auto;border:1px solid var(--line);border-radius:8px;padding:6px 10px;columns:2}
  .tt-set .tt-people label{display:flex;gap:6px;margin:3px 0;align-items:center}.tt-set .tt-people input{width:auto;margin:0}
  .tt-set h4{margin:14px 0 4px}
  .tt-grid td.swp,.tt-wide td.swp{background:#ffd9e6}.tt-legend.swp{background:#ffd9e6;border-color:#e79ab4}
  .tt-week{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:4px 0 2px;font-size:13px}
  .tt-week select,.tt-week input{width:auto;display:inline-block;margin:0;padding:5px 8px}
  .tt-badge{display:inline-block;min-width:18px;padding:0 6px;border-radius:9px;background:#e0335f;color:white;font-size:11px;line-height:18px;text-align:center;margin-left:6px}
  </style>`);

  const nav = document.createElement('button');
  nav.className = 'nav'; nav.id = 'timetableNav'; nav.textContent = '시간표';
  (el('staffNav') || el('sceneNav')).after(nav);
  nav.onclick = () => open();

  document.body.insertAdjacentHTML('beforeend', `
  <dialog id="ttDialog" aria-label="시간표"><div class="modal-title"><h2>시간표</h2><button type="button" class="close" aria-label="닫기">✕</button></div>
   <p class="tt-note" id="ttWho"></p>
   <div class="tt-tabs" role="tablist"></div>
   <p id="ttStatus" role="status"></p>
   <div id="ttBody"></div>
  </dialog>`);
  el('ttDialog').querySelector('.close').onclick = () => el('ttDialog').close();
  el('ttDialog').addEventListener('close', () => { if (ahead && data?.base.version) { ahead = false; Object.assign(data, data.base, { slots: data.baseSlots }); } });      // 미리 보기는 창을 닫으면 끝납니다

  // ---------------------------------------------------------------- data
  async function load(force) {
    if (!force && data && Date.now() - loadedAt < 15000) return data;
    data = await api('/data'); loadedAt = Date.now();
    data.baseSlots = data.slots;
    data.base = { version: data.version, settings: data.settings, teachers: data.teachers, classes: data.classes, changed: data.changed };
    if (!data.next) ahead = false; else if (!data.version) { ahead = true; week = ''; }
    if (ahead) await applyWeek();
    if (week) await applyWeek().catch(() => { week = ''; weekInfo = null; });
    const t = data.me && data.teachers.find(x => x.id === data.me);
    if (t) remember({ id: t.id, name: t.name });
    return data;
  }
  const S = () => data.settings;
  // ---------------------------------------------------------------- 날짜별 교체를 반영한 주
  const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const mondayOf = v => { const d = v ? new Date(v + 'T00:00:00') : new Date(); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return iso(d); };
  const addDays = (v, n) => { const d = new Date(v + 'T00:00:00'); d.setDate(d.getDate() + n); return iso(d); };
  const mdOf = v => { const d = new Date(v + 'T00:00:00'); return `${d.getMonth() + 1}/${d.getDate()}`; };
  const dayText = v => { const d = new Date(v + 'T00:00:00'); return `${d.getMonth() + 1}월 ${d.getDate()}일`; };
  async function weekChanges(start) {
    return call('/api/swaps/week?start=' + encodeURIComponent(start));
  }
  // slots: 기본 시간표(짧은 이름), changes: 그 주에 승인된 교체. 바뀐 칸은 swp, 빠진 선생님 칸은 gone에 남깁니다.
  function overlay(slots, changes) {
    const out = slots.map(x => ({ ...x })), gone = [];
    for (const ch of changes) {
      if (ch.lines) {                       // 선택군처럼 칸 전체가 자리를 바꾼 교체
        const at = y => y.d === ch.day && y.p === ch.period && y.c === ch.cls, left = out.filter(at);
        for (const x of left) { out.splice(out.indexOf(x), 1); gone.push({ key: x.tid || x.t, d: x.d, p: x.p, c: x.c, s: x.s, to: '다른 시간' }); }
        out.push(...ch.lines.after.map(n => ({ d: ch.day, p: ch.period, g: ch.grade, c: ch.cls, t: n.name, tid: n.id, s: n.subject, b: n.block, k: n.block ? '블록' : '수업', r: n.room || '', swp: true })));
        continue;
      }
      const x = out.find(y => y.d === ch.day && y.p === ch.period && y.c === ch.cls && (y.k === '수업' || y.k === '블록') && (y.tid || y.t) === ch.beforeKey);
      if (!x) continue;
      gone.push({ key: ch.beforeKey, d: ch.day, p: ch.period, c: ch.cls, s: ch.beforeSubject, to: ch.afterName });
      Object.assign(x, { t: ch.afterName, tid: ch.afterId, s: ch.afterSubject, swp: true, was: ch.beforeName });
    }
    return { slots: out, gone };
  }
  // 그 주의 바탕 시간표: 예약한 시간표의 기준일부터는 새 시간표의 칸을 씁니다.
  const turnsIn = start => !!data.next && addDays(start, 6) >= data.next.version.baseDate;
  // old: 지난 시간표를 쓰던 날의 칸. 서버가 그 주에 있을 때만 보냅니다.
  const slotsIn = (start, old = {}) => {
    const later = x => turnsIn(start) && addDays(start, x.d) >= data.next.version.baseDate, past = x => !!old[addDays(start, x.d)];
    return [...data.baseSlots.filter(x => !later(x) && !past(x)), ...(turnsIn(start) ? data.next.slots.filter(later) : []), ...Object.values(old).flat()];
  };
  // 그날의 교시 수와 시각: 예약한 시간표나 지난 시간표를 쓰는 날은 학교 설정과 다를 수 있습니다.
  const settingsOn = (date, info) => ({ ...data.base.settings, ...(info?.hours?.[date] || {}) });
  async function applyWeek() {
    Object.assign(data, data.base);
    if (ahead) { Object.assign(data, data.next); weekInfo = null; return; }
    if (!week) { data.slots = data.baseSlots; weekInfo = null; return; }
    const info = await weekChanges(week);
    const old = Object.values(info.old || {}).flat(), o = overlay(slotsIn(week, info.old), info.changes);
    if (turnsIn(week) || old.length) {                 // 그 주에 쓰는 시간표에 나오는 선생님과 학급을 모두 보여 줍니다
      const gone = old.filter(x => x.t).map(x => ({ key: x.tid || x.t, id: x.tid, name: x.t, dept: '', subjects: [x.s] }));
      const all = new Map([...gone, ...(turnsIn(week) ? data.next.teachers : []), ...data.base.teachers].map(t => [t.key, t]));
      data.teachers = [...all.values()].sort((a, b) => a.name.localeCompare(b.name, 'ko')); data.classes = [...new Set([...data.base.classes, ...(turnsIn(week) ? data.next.classes : []), ...old.map(x => x.c).filter(Boolean)])].sort(byCls);
      data.changed = null;
    }
    data.settings = { ...data.settings, days: Math.max(...range(7).map(d => settingsOn(addDays(week, d), info).days)) };
    data.slots = o.slots; weekInfo = { ...info, gone: o.gone };
  }
  const goneAt = (key, d, p) => (weekInfo?.gone || []).filter(g => g.key === key && g.d === d && g.p === p);
  function weekBar() {
    const plan = data.next?.version;
    if (!data.base.version) return plan ? `<p class="tt-week">${h(dayText(plan.baseDate))}부터 쓰는 시간표입니다. 그 전에 쓰는 시간표는 없습니다.</p>` : '';
    const thisWeek = mondayOf(), next = addDays(thisWeek, 7);
    const opts = [['', '기본 시간표'], [thisWeek, `이번 주 (${mdOf(thisWeek)}~)`], [next, `다음 주 (${mdOf(next)}~)`]];
    if (week && !opts.some(([v]) => v === week)) opts.push([week, `${mdOf(week)}~ 주`]);
    if (plan) opts.push(['next', `새 시간표 (${mdOf(plan.baseDate)}부터)`]);
    const n = weekInfo ? weekInfo.changes.length : 0, now = ahead ? 'next' : week;
    return `<div class="tt-week"><label>보는 주 <select id="ttWeek">${opts.map(([v, t]) => `<option value="${v}" ${v === now ? 'selected' : ''}>${h(t)}</option>`).join('')}</select></label>
      <label>날짜로 <input type="date" id="ttWeekDate" value="${h(week)}"></label>
      ${ahead ? `<span class="tt-note"><b>${h(dayText(plan.baseDate))}부터 쓰는 새 시간표</b>를 미리 보는 중입니다. 그날 저절로 바뀝니다.</span>`
        : week ? `<span class="tt-note">${turnsIn(week) ? `<b>${h(dayText(plan.baseDate))}부터는 새 시간표</b>로 보입니다. ` : ''}${Object.keys(weekInfo?.old || {}).length ? '그때 쓰던 지난 시간표로 보입니다. ' : ''}<span class="tt-legend swp"></span>분홍 칸은 그 주에 승인된 교체·보강 ${n}건입니다.${weekInfo?.stale ? ` 지금 시간표와 맞지 않아 빠진 교체 ${weekInfo.stale}건은 「교체」 탭에서 확인하세요.` : ''}</span>`
        : plan ? `<span class="tt-note"><b>${h(dayText(plan.baseDate))}부터 새 시간표</b>로 바뀝니다. <button type="button" id="ttAhead">미리 보기</button></span>`
        : '<span class="tt-note">주를 고르면 그 주의 교체·보강이 반영된 시간표를 봅니다.</span>'}</div>`;
  }
  async function setWeek(v) {
    ahead = v === 'next'; week = v && !ahead ? mondayOf(v) : '';
    try { await applyWeek(); } catch (e) { week = ''; await applyWeek(); say(e.message, true); return; }
    render();
  }
  const dayHead = d => week ? `${DAY[d]} <small class="tt-note">${mdOf(addDays(week, d))}</small>` : DAY[d];
  // 학년·요일별 교시 수. grade 0은 학교 전체에서 가장 많은 교시 수입니다.
  const onDay = d => (week && weekInfo ? settingsOn(addDays(week, d), weekInfo) : S());
  function periodsOf(grade, day, s = onDay(day)) {
    if (day >= s.days) return 0;
    if (grade) return s.periods[grade] ? s.periods[grade][day] : s.defaultPeriods;
    const all = Object.values(s.periods);
    return all.length ? Math.max(...all.map(v => v[day])) : s.defaultPeriods;
  }
  const maxPeriods = () => Math.max(1, ...range(S().days).map(d => periodsOf(0, d)), ...data.slots.map(x => x.p));
  const roomName = id => data.rooms.find(r => r.id === id)?.name || '';
  const label = x => (x.b ? x.b + '_' : '') + x.s;
  const changed = (kind, key, d, p) => (data.changed?.[kind] || []).includes(`${key}|${d}|${p}`);
  const ofTeacher = t => data.slots.filter(x => (x.tid || x.t) === t.key);

  // 교사·학급·교실 한 장짜리 표. cell(d, p) -> {html, cls}
  function grid(cell, grade) {
    const s = S(), at = p => [...new Set(range(s.days).map(d => onDay(d).times[p - 1]).filter(Boolean))].join(' → ');       // 주 가운데 시각이 바뀌면 둘 다
    return `<table class="tt-grid"><thead><tr><th></th>${range(s.days).map(d => `<th>${dayHead(d)}</th>`).join('')}</tr></thead><tbody>
      ${range(maxPeriods()).map(i => i + 1).map(p => `<tr><th>${p}교시${at(p) ? `<br><small class="tt-note">${h(at(p))}</small>` : ''}</th>
        ${range(s.days).map(d => { const c = cell(d, p); const off = p > periodsOf(grade || 0, d); return `<td class="${c.cls || ''}${!c.html && off ? ' off' : ''}">${c.html || ''}</td>`; }).join('')}</tr>`).join('')}
    </tbody></table>`;
  }
  function teacherGrid(t) {
    const mine = ofTeacher(t);
    return grid((d, p) => {
      const here = mine.filter(x => x.d === d && x.p === p);
      if (!here.length) {
        const g = goneAt(t.key, d, p);
        return g.length ? { html: `<small>${h(g.map(x => `${x.c} ${x.s} → ${x.to}`).join(', '))}</small>`, cls: 'swp' } : {};
      }
      const classes = [...new Set(here.map(x => x.c).filter(Boolean))].sort(byCls).join('·') || (here[0].g ? `${here[0].g}학년` : '전체');
      const rooms = [...new Set(here.map(x => roomName(x.r)).filter(Boolean))].join('·');
      return { html: `<b>${h(classes)}</b><small>${h([...new Set(here.map(label))].join('/'))}${rooms ? ' · ' + h(rooms) : ''}</small>`,
        cls: here.some(x => x.swp) ? 'swp' : changed('teacher', t.key, d, p) ? 'chg' : '' };
    });
  }
  function classGrid(c) {
    const g = +String(c).split('-')[0];
    return grid((d, p) => {
      const here = data.slots.filter(x => x.d === d && x.p === p && (x.c === c || (!x.c && (!x.g || x.g === g))));
      if (!here.length) return {};
      const fixed = here.every(x => !x.t && (x.k === '창체' || x.k === '동아리'));
      const chg = changed('class', c, d, p) || changed('class', `${g}학년`, d, p) || changed('class', '전체', d, p);
      if (here.some(x => x.b)) {
        const blocks = [...new Set(here.filter(x => x.b).map(x => x.b))];
        return { html: `<b>${h(blocks.map(b => b + '블록').join('·'))}</b><small>${h(here.map(x => `${x.s}${x.t ? ' ' + x.t : ''}`).join(', '))}</small>`, cls: chg ? 'chg' : '' };
      }
      const rooms = [...new Set(here.map(x => roomName(x.r)).filter(Boolean))].join('·');
      return { html: `<b>${h([...new Set(here.map(label))].join('/'))}</b><small>${h(here.map(x => x.t).filter(Boolean).join('·'))}${rooms ? ' · ' + h(rooms) : ''}</small>`,
        cls: here.some(x => x.swp) ? 'swp' : chg ? 'chg' : fixed ? 'fix' : '' };
    }, g);
  }
  function roomGrid(id) {
    return grid((d, p) => {
      const here = data.slots.filter(x => x.r === id && x.d === d && x.p === p);
      if (!here.length) return {};
      return { html: `<b>${h([...new Set(here.map(x => x.c))].sort(byCls).join('·'))}</b><small>${h(here.map(x => `${label(x)} ${x.t}`.trim()).join(', '))}</small>`,
        cls: here.some(x => x.swp) ? 'swp' : here.some(x => changed('class', x.c, d, p)) ? 'chg' : '' };
    });
  }
  const hoursOf = slots => new Set(slots.filter(x => x.k === '수업' || x.k === '블록').map(x => x.d + '|' + x.p)).size;
  function wideBoard() {
    const cols = [];
    range(S().days).forEach(d => range(periodsOf(0, d)).forEach(i => cols.push([d, i + 1])));
    const edge = i => (i && cols[i - 1][0] !== cols[i][0] ? 'day' : '');
    const rows = data.teachers.map(t => {
      const mine = ofTeacher(t);
      return `<tr><th title="${h(t.dept)}">${h(t.name)}<span class="tt-note"> ${hoursOf(mine)}</span></th>${cols.map(([d, p], i) => {
        const here = mine.filter(x => x.d === d && x.p === p);
        const text = here.length ? [...new Set(here.map(x => x.c))].sort(byCls).join('·') + '\n' + [...new Set(here.map(label))].join('/') : '';
        const gone = !here.length && goneAt(t.key, d, p).length;
        return `<td class="${here.some(x => x.swp) || gone ? 'swp ' : changed('teacher', t.key, d, p) ? 'chg ' : ''}${edge(i)}">${h(text || (gone ? '교체' : ''))}</td>`;
      }).join('')}</tr>`;
    }).join('');
    return `<div class="tt-wide"><table><thead><tr><th>교사 <span class="tt-note">시수</span></th>${cols.map(([d, p], i) => `<th class="${edge(i)}">${p === 1 ? (week ? `${DAY[d]} ${mdOf(addDays(week, d))}` : DAY[d]) : ''}</th>`).join('')}</tr>
      <tr><th></th>${cols.map(([, p], i) => `<th class="${edge(i)}">${p}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  // ---------------------------------------------------------------- tabs
  const TABS = [['mine', '내 시간표'], ['teacher', '교사'], ['cls', '학급'], ['room', '교실'], ['board', '전체판'], ['swap', '교체'], ['manage', '관리']];
  const canSwap = () => !!window.CampusSwaps && (data.tier !== 'public' || data.canManage);
  function renderTabs() {
    const badge = window.CampusSwaps?.count?.() || 0;
    el('ttDialog').querySelector('.tt-tabs').innerHTML = TABS.filter(([k]) => (k !== 'manage' || data.canManage) && (k !== 'swap' || canSwap()))
      .map(([k, t]) => `<button type="button" role="tab" data-tab="${k}" class="${k === tab ? 'on' : ''}">${t}${k === 'swap' && badge ? `<span class="tt-badge">${badge}</span>` : ''}</button>`).join('');
    const v = data.version;
    el('ttWho').innerHTML = v ? `<b>${h(v.label)}</b> · 기준일 ${h(v.baseDate || '-')} · ${ahead ? '예약' : '확정'} ${h(campusTime(v.confirmedAt, 10))}${data.changed?.previous ? ` · <span class="tt-legend"></span>노란 칸은 바로 전 시간표와 달라진 칸입니다.` : ''}` : '';
  }
  el('ttDialog').querySelector('.tt-tabs').onclick = e => { const b = e.target.closest('[data-tab]'); if (b) { tab = b.dataset.tab; render(); } };
  const tools = () => data.version ? `<span style="flex:1"></span><button type="button" data-dl="/api/timetable/export.xlsx">엑셀로 내려받기</button><button type="button" data-dl="/api/timetable/export.xlsx?sheet=class">학급별만 받기</button><button type="button" data-dl="/api/timetable/export.xlsx?sheet=teacher">교사별만 받기</button><button type="button" data-print>인쇄</button>` : '';

  async function open(target) {
    try { await load(true); } catch { data = null; }
    if (!el('ttDialog').open) el('ttDialog').showModal();
    if (!data) { el('ttWho').textContent = ''; el('ttBody').innerHTML = '<p class="st-error">시간표를 불러오지 못했습니다. 잠시 뒤 다시 열어 주세요.</p>'; return; }
    const [kind, id = ''] = String(target || '').split(':');
    if (kind === 'manage') tab = 'manage';
    else if (kind === 'swap') tab = 'swap';
    else if (kind === 'teacher') { tab = 'teacher'; pick.teacher = id; }
    else if (kind === 'cls') { tab = 'cls'; pick.cls = id; }
    else if (kind === 'room') { tab = 'room'; pick.room = id; }
    else if (kind === 'board') tab = 'board';
    else if (!target && myTeacher()) tab = 'mine';
    else if (!target && isAdmin() && tab === 'mine') tab = 'board';       // 관리자는 자기 시간표가 없으니 전체판부터
    return render();
  }

  function render() {
    if (!data) return;
    if (tab === 'manage' && !data.canManage) tab = 'mine';
    if (tab === 'swap' && !canSwap()) tab = 'mine';
    renderTabs(); say('');
    if (tab === 'manage') return renderManage().catch(e => say(e.message, true));
    if (tab === 'swap') { window.CampusSwaps.render(el('ttBody'), { say, data, reload: async () => { await load(true); renderTabs(); } }).catch(e => say(e.message, true)); return; }
    if (data.hidden) { el('ttBody').innerHTML = '<p>이 학교는 시간표를 교직원만 볼 수 있게 정했습니다. 「교직원 로그인」 후 다시 열어 주세요.</p>'; return; }
    if (!data.version) {
      el('ttBody').innerHTML = `<p>아직 확정된 시간표가 없습니다.</p>${data.canManage ? '<p><button type="button" class="primary" data-tab-go="manage">NEIS 시간표 가져오기</button></p>' : '<p class="tt-note">시간표 담당 선생님이 NEIS 시간표를 올리고 확정하면 여기에 보입니다.</p>'}`;
      return;
    }
    ({ mine: renderMine, teacher: renderTeacher, cls: renderClass, room: renderRoom, board: renderBoard })[tab]();
    el('ttBody').insertAdjacentHTML('afterbegin', weekBar());
    if (el('ttAhead')) el('ttAhead').onclick = () => act(() => setWeek('next'));
    if (el('ttWeek')) {
      el('ttWeek').onchange = e => act(() => setWeek(e.target.value));
      el('ttWeekDate').onchange = e => act(() => setWeek(e.target.value));
    }
  }
  // 내 시간표: 로그인한 선생님, 로그인이 끝났으면 이 PC에서 마지막으로 로그인한 선생님.
  function myTeacher() {
    if (!data) return null;
    if (data.me) return { t: data.teachers.find(x => x.id === data.me) || null, live: true };
    const last = remembered();
    const t = last && data.teachers.find(x => x.id === last.id);
    return t ? { t, live: false } : null;
  }
  const loginLink = text => `<button type="button" data-tt-login>${text}</button>`;
  function renderMine() {
    const mine = myTeacher();
    if (!mine || !mine.t) {
      el('ttBody').innerHTML = mine ? '<p>확정된 시간표에 선생님 수업이 없습니다. 이름이 교직원 명렬과 다르게 적혀 있으면 시간표 담당 선생님께 알려 주세요.</p>'
        : isAdmin() ? '<p class="tt-note">선생님 시간표는 「교사」 탭에서 이름을 골라 봅니다.</p>'
        : `<p>교직원 로그인을 하면 내 시간표가 바로 보이고, 이 PC에서는 다음에도 선생님 시간표로 열립니다.</p><p>${loginLink('교직원 로그인')} <span class="tt-note">로그인하지 않고 보려면 「교사」 탭에서 이름을 고르세요.</span></p>`;
      return;
    }
    const t = mine.t;
    el('ttBody').innerHTML = `<div class="tt-bar"><b>${h(t.name)} 선생님</b><span class="tt-note">${h(t.subjects.join(', '))} · 주 ${hoursOf(ofTeacher(t))}시간</span>${tools()}</div>
      ${mine.live || isAdmin() ? '' : `<p class="tt-note">이 PC에서 마지막으로 로그인한 선생님의 시간표입니다. 다른 선생님이면 ${loginLink('교직원 로그인')} 해 주세요.</p>`}${teacherGrid(t)}`;
  }
  const picker = (id, items, value, placeholder) =>
    `<select id="${id}"><option value="">${placeholder}</option>${items.map(([v, t]) => `<option value="${h(v)}" ${v === value ? 'selected' : ''}>${h(t)}</option>`).join('')}</select>`;
  function renderTeacher() {
    const count = {}; data.teachers.forEach(t => { count[t.name] = (count[t.name] || 0) + 1; });
    const items = data.teachers.map(t => [t.key, t.name + (!t.id ? ' (명렬에 없음)' : count[t.name] > 1 ? ` (${t.subjects.join(',')})` : '')]);
    if (!data.teachers.some(t => t.key === pick.teacher)) pick.teacher = myTeacher()?.t?.key || '';
    const t = data.teachers.find(x => x.key === pick.teacher);
    el('ttBody').innerHTML = `<div class="tt-bar">${picker('ttPickTeacher', items, pick.teacher, '선생님 고르기')}${t ? `<span class="tt-note">${h([t.dept, t.subjects.join(', ')].filter(Boolean).join(' · '))} · 주 ${hoursOf(ofTeacher(t))}시간</span>` : ''}${tools()}</div>
      ${t ? teacherGrid(t) : '<p class="tt-note">선생님을 고르면 시간표가 보입니다.</p>'}`;
    el('ttPickTeacher').onchange = e => { pick.teacher = e.target.value; render(); };
  }
  function renderClass() {
    if (!data.classes.includes(pick.cls)) pick.cls = data.classes[0] || '';
    el('ttBody').innerHTML = `<div class="tt-bar">${picker('ttPickClass', data.classes.map(c => [c, clsName(c)]), pick.cls, '학급 고르기')}${tools()}</div>
      ${pick.cls ? classGrid(pick.cls) + '<p class="tt-note">초록 칸은 창체·동아리처럼 학년이 함께 하는 시간입니다.</p>' : '<p class="tt-note">학급이 없습니다.</p>'}`;
    el('ttPickClass').onchange = e => { pick.cls = e.target.value; render(); };
  }
  function renderRoom() {
    const used = new Set(data.slots.map(x => x.r).filter(Boolean));
    if (!data.rooms.some(r => r.id === pick.room)) pick.room = data.rooms.find(r => used.has(r.id))?.id || '';
    el('ttBody').innerHTML = `<div class="tt-bar">${picker('ttPickRoom', data.rooms.map(r => [r.id, r.name + (used.has(r.id) ? '' : ' (수업 없음)')]), pick.room, '교실 고르기')}${pick.room ? `<button type="button" data-room-id="${h(pick.room)}">교실 정보</button>` : ''}<button type="button" data-bk-open data-feature="booking">특별실 예약</button>${tools()}</div>
      ${pick.room ? roomGrid(pick.room) : '<p class="tt-note">교실이 없습니다. 「학교 생활 안내」의 교실 목록을 먼저 채워 주세요.</p>'}
      <p class="tt-note">학교 설정의 「과목별 교실」 규칙을 먼저 보고, 규칙이 없으면 그 반 교실로 정합니다. 이동 수업(블록)은 규칙이 있을 때만 교실이 정해집니다.</p>`;
    el('ttPickRoom').onchange = e => { pick.room = e.target.value; render(); };
  }
  function renderBoard() {
    el('ttBody').innerHTML = `<div class="tt-bar"><span class="tt-note">선생님 ${data.teachers.length}명 · 이름 옆 숫자는 주당 시수입니다.</span>${tools()}</div>${wideBoard()}`;
  }

  // ---------------------------------------------------------------- print: 지금 보이는 표만 새 창에 담아 인쇄합니다.
  // 전체판은 칸을 종이 폭에 맞춰 나눕니다. 폭을 두면 브라우저가 오른쪽 요일을 잘라 냅니다. 색 칸(달라진 칸·교체)도 그대로 찍습니다.
  function printNow() {
    const table = el('ttBody').querySelector('.tt-wide') || el('ttBody').querySelector('.tt-grid');
    if (!table) return;
    const title = (el('ttBody').querySelector('.tt-bar select option:checked')?.textContent || el('ttBody').querySelector('.tt-bar b')?.textContent || '전체판').trim();
    const w = window.open('', '_blank');
    if (!w) { say('팝업이 막혀 인쇄 창을 열지 못했습니다. 엑셀로 내려받아 인쇄해 주세요.', true); return; }
    const css = [...document.head.querySelectorAll('style')].map(s => s.textContent).filter(t => t.includes('.tt-grid')).join('\n');
    w.document.write(`<!doctype html><meta charset="utf-8"><title>${h(title)} 시간표</title><style>${css}
      body{font:12px sans-serif;margin:0;-webkit-print-color-adjust:exact;print-color-adjust:exact}h2{margin:0 0 6px}tr{break-inside:avoid}
      .tt-wide{max-height:none;overflow:visible;border:0}.tt-wide table{width:100%;table-layout:fixed;font-size:7.5px}.tt-wide .tt-note{font-size:inherit}
      .tt-wide thead th,.tt-wide tbody th{position:static;min-width:0}.tt-wide th,.tt-wide td{min-width:0;padding:2px 1px;overflow-wrap:anywhere}
      .tt-wide tr th:first-child{width:52px}@page{size:A4 landscape;margin:10mm}</style>
      <h2>${h(title)} 시간표${week ? ` (${h(week)} 주, 교체 반영)` : ''}</h2><p class="tt-note">${h(el('ttWho').textContent)}</p>${table.outerHTML}`);
    w.document.close(); w.focus(); w.print();
  }
  el('ttDialog').addEventListener('click', e => {
    const dl = e.target.closest('[data-dl]'); if (dl) { const url = dl.dataset.dl, own = !ahead || tab === 'manage'; location.href = own ? url : `${url}${url.includes('?') ? '&' : '?'}version=${data.version.id}`; return; }      // 미리 보는 중이면 그 시간표를
    if (e.target.closest('[data-print]')) { printNow(); return; }
    const go = e.target.closest('[data-tab-go]'); if (go) { tab = go.dataset.tabGo; render(); return; }
    if (e.target.closest('[data-tt-login]')) { el('ttDialog').close(); el('staffLoginButton')?.click(); }
  });
  // 교직원 로그인·로그아웃이 바뀌면 바로 다시 읽어 「내 시간표」를 맞춥니다. 로그아웃하면 이 PC의 기억도 지웁니다.
  window.addEventListener('campus-staff-logout', () => remember(null));
  window.addEventListener('campus-staff-session', async e => {
    const who = e.detail?.staff;
    if (who) remember(who);
    if (!data && !el('ttDialog').open) return;
    try { await load(true); } catch { return; }
    document.querySelectorAll('.tt-mini[data-filled]').forEach(n => { delete n.dataset.filled; });
    if (el('ttDialog').open && !busy) { if (who) tab = 'mine'; render(); }
  });

  // ---------------------------------------------------------------- 관리(관리자 또는 시간표 담당 선생님)
  const file64 = f => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = () => no(Error('파일을 읽지 못했습니다.')); r.readAsDataURL(f); });
  async function renderManage() {
    manage = await api('/manage');
    const d = manage.draft, cur = manage.current;
    el('ttBody').innerHTML = `
      <div class="tt-steps"><div><b>① NEIS에서 내려받기</b>학급별 또는 교사별 시간표를 엑셀로 내려받습니다. .xls 파일이면 엑셀에서 「Excel 통합 문서(.xlsx)」로 저장해 주세요.</div>
       <div><b>② 올리고 확인하기</b>겹치는 수업, 교시 수, 같은 이름의 선생님, 달라진 칸을 확인합니다.</div>
       <div><b>③ 확정하기</b>기준일이 오늘이거나 지난 날이면 바로 바뀌고, 앞날이면 예약되어 그날 저절로 바뀝니다.</div></div>
      <div class="tt-box"><h4>시간표 파일 올리기</h4>
       <div class="tt-bar"><div class="ui-drop" data-kind="엑셀(.xlsx)"><input type="file" id="ttFile" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"></div>
        <select id="ttSource"><option>NEIS 내보내기</option><option>고친 엑셀</option><option>기타</option></select>
        <button type="button" class="primary" id="ttImport">가져와서 확인하기</button></div>
       <p class="tt-note">지금 시간표: ${cur ? `<b>${h(cur.label)}</b> (기준일 ${h(cur.baseDate || '-')})` : '없음'}. 새 파일을 올리면 확정하지 않은 초안은 새 파일로 바뀝니다.
        CampusView에서 내려받은 엑셀은 「전체판」 시트만 다시 읽으니, 고칠 때는 전체판에서 고쳐 주세요.</p></div>
      ${manage.planned ? plannedView(manage.planned) : ''}
      <div id="ttDraft">${d ? draftView(d) : ''}</div>
      ${cur ? `<details class="tt-box" id="ttHand"><summary><b>수업 넘기기</b> <span class="tt-note">휴직·복직이나 기간제 선생님 교대처럼 한 분의 수업을 다른 분이 이어받을 때</span></summary><div id="ttHandBox"></div></details>` : ''}
      <details class="tt-box"><summary><b>시간표 설정</b> <span class="tt-note">요일·교시 수·시작 시각·과목별 교실${manage.isAdmin ? '·볼 수 있는 사람·담당 선생님' : ''}</span></summary><div id="ttSetBox"></div></details>
      <details class="tt-box" id="alManage"><summary><b>학사일정 알림</b> <span class="tt-note">시험·수능·방학처럼 시간표를 준비할 일정을 며칠 전에 누구에게 알릴지</span></summary><div id="alManageBox"></div></details>
      <details class="tt-box"><summary><b>지난 시간표</b> <span class="tt-note">최근 ${manage.versions.length}개</span></summary>
       <table class="tt-grid" style="table-layout:auto"><thead><tr><th>이름</th><th>기준일</th><th>상태</th><th>확정</th><th></th></tr></thead><tbody>
       ${manage.versions.map(v => `<tr><td>${h(v.label)}</td><td>${h(v.baseDate || '')}</td><td>${v.status === 'current' ? '<b>지금 시간표</b>' : '지난 시간표'}</td>
        <td>${h(campusTime(v.confirmedAt, 10))} ${h(v.confirmedBy || '')}</td><td><button type="button" data-dl="/api/timetable/export.xlsx?version=${v.id}">엑셀</button></td></tr>`).join('')
        || '<tr><td colspan="5" class="tt-note">아직 없습니다.</td></tr>'}</tbody></table></details>
      <details class="tt-box"><summary><b>변경 기록</b></summary><ul>${manage.log.map(l => `<li>${h(campusTime(l.at))} · ${h(l.by)} · <b>${h(l.action)}</b> ${h(l.detail)}</li>`).join('') || '<li class="tt-note">기록이 없습니다.</li>'}</ul></details>`;
    settingsForm(el('ttSetBox'), manage, async () => { await load(true); await renderManage(); });
    el('alManage').addEventListener('toggle', () => { if (el('alManage').open && window.CampusAlerts) window.CampusAlerts.settingsBox(el('alManageBox')).catch(e => { el('alManageBox').textContent = e.message; }); });
    el('ttImport').onclick = () => act(async () => {
      const f = el('ttFile').files[0];
      if (!f) { say('올릴 엑셀 파일을 고르세요.', true); return; }
      if (f.size > 8 * 1024 * 1024) { say('엑셀 파일은 8MB 이하만 올릴 수 있습니다.', true); return; }
      say('파일을 읽는 중…');
      const out = await api('/import', { fileName: f.name, file: await file64(f), source: el('ttSource').value });
      await renderManage();
      say(`${out.draft.lessonCount}개 수업을 읽었습니다(${out.draft.version.layouts.join('·')}). 아래에서 확인한 뒤 확정하세요.`);
    });
    handBox(); bindDraft(); [manage.planned, d?.version].forEach(v => v && bindOwnHours(v));
    el('ttUnplan')?.addEventListener('click', () => act(async () => {
      const p = manage.planned;
      if (!confirm(`${dayText(p.baseDate)}부터 쓰기로 한 「${p.label}」 예약을 취소할까요?\n\n지금 시간표를 계속 쓰고, 이 시간표는 초안으로 돌아갑니다. 수업이 바뀔 예정이던 선생님에게 취소 알림이 갑니다.`)) return;
      const out = await api('/unplan', { versionId: p.id }); await load(true); await renderManage(); renderTabs(); say('예약을 취소했습니다. 아래 초안으로 돌아왔습니다.' + lostText(out));
    }));
  }
  const lostText = out => (out.lostSwaps ? ` 승인된 교체 ${out.lostSwaps}칸이 이 시간표와 맞지 않아 빠졌고, 해당 선생님에게 알렸습니다. 「교체」 탭에서 확인해 주세요.` : '');
  const plannedView = p => `<div class="tt-box ok"><h4>${h(dayText(p.baseDate))}에 바뀔 시간표: ${h(p.label)}</h4>
      <p>그날 저절로 지금 시간표가 됩니다. 선생님들은 「보는 주」에서 새 시간표를 골라 미리 볼 수 있습니다.</p>
      <div class="tt-bar"><button type="button" data-dl="/api/timetable/export.xlsx?version=${p.id}">엑셀</button><button type="button" id="ttUnplan">예약 취소</button></div></div>${ownHours(p)}`;
  function draftView(d) {
    const v = d.version, s = d.settings, list = (a, f) => a.map(f).join('');
    const amb = Object.entries(d.ambiguous || {});
    const now = g => range(6).map(i => (i < s.days ? (s.periods[g] ? s.periods[g][i] : s.defaultPeriods) : 0));
    const suggest = Object.entries(d.suggestedPeriods || {}).filter(([g, read]) => read.some((n, i) => n > now(g)[i]));
    return `<div class="tt-box ${d.canConfirm ? 'ok' : 'bad'}"><h4>확인할 초안: ${h(v.label)}</h4>
      <p>${h(v.source)} · 읽은 모양 ${h(v.layouts.join(', '))} · 수업 ${d.lessonCount}개 · 선생님 ${d.teacherCount}명 · 학급 ${d.classCount}개 · 올린 사람 ${h(v.createdBy)}</p>
      ${d.blockers.length ? `<ul class="st-error">${list(d.blockers, b => `<li>${h(b)}</li>`)}</ul>` : '<p>겹치는 수업이 없고 교시 수도 맞습니다. 기준일을 정해 확정할 수 있습니다.</p>'}
      ${v.notes.length ? `<ul class="tt-note">${list(v.notes, n => `<li>${h(n)}</li>`)}</ul>` : ''}</div>
     ${d.clashCount ? `<div class="tt-box bad"><h4>겹치는 수업 ${d.clashCount}곳</h4><ul>${list(d.clashes, c => `<li>${h(c.text)}</li>`)}</ul>
       <p class="tt-note">${d.noStaff ? '명렬을 올린 뒤에도 남는 것만 ' : ''}NEIS에서 고치거나, 「초안 엑셀」을 내려받아 전체판 시트에서 고친 뒤 다시 올려 주세요.</p></div>` : ''}
     ${d.outsideCount ? `<div class="tt-box bad"><h4>정해 둔 교시 수를 넘는 수업 ${d.outsideCount}개</h4><ul>${list(d.outside, o => `<li>${DAY[o.day] || ''} ${o.period}교시 ${h(o.cls)} ${h(o.subject)}</li>`)}</ul>
       ${suggest.length ? `<p>파일에서 읽은 교시 수: ${h(suggest.map(([g, read]) => `${g}학년 ${read.slice(0, s.days).map((n, i) => DAY[i] + n).join(' ')}`).join(' / '))}</p>
        <button type="button" id="ttUsePeriods">읽은 교시 수를 이 시간표에 쓰기</button>` : ''}</div>` : ''}
     ${amb.length ? `<div class="tt-box warn"><h4>같은 이름의 선생님</h4><p class="tt-note">과목으로 구별하지 못한 이름입니다. 누구인지 골라 주세요.</p>
       ${amb.map(([name, cands]) => `<label class="tt-bar">${h(name)} <select data-name="${h(name)}"><option value="">고르기</option>${cands.map(c => `<option value="${h(c.id)}">${h(c.name)} (${h([c.subject, c.dept].filter(Boolean).join(', '))})</option>`).join('')}</select></label>`).join('')}
       <button type="button" id="ttSaveNames">이렇게 연결하기</button></div>` : ''}
     ${d.leaving?.length ? `<div class="tt-box warn"><h4>떠날 예정인데 이 시간표에 수업이 있는 분 ${d.leaving.length}명</h4><p>${h(d.leaving.map(p => `${p.name} (${mdOf(p.date)}부터 빠짐)`).join(', '))}</p>
       <p class="tt-note">새로 오신 분으로 바꿔 적었는지 확인해 주세요. 이 안내는 관리자에게만 보입니다.</p></div>` : ''}
     ${d.unknownTeachers.length ? `<div class="tt-box warn"><h4>교직원 명렬에 없는 이름 ${d.unknownTeachers.length}명</h4><p>${h(d.unknownTeachers.join(', '))}</p>
       <p class="tt-note">강사 선생님처럼 명렬에 없는 분이면 그대로 확정해도 됩니다. 이름이 잘못 적혔다면 명렬이나 파일을 고쳐 주세요.</p></div>` : ''}
     ${d.missingClasses.length ? `<div class="tt-box warn"><h4>학교 정보에 없는 학급</h4><p>${h(d.missingClasses.join(', '))}</p><p class="tt-note">「학교 생활 안내」 학교 정보의 학급 수를 확인해 주세요.</p></div>` : ''}
     ${d.diff ? `<div class="tt-box"><h4>지금 시간표와 달라진 칸 ${d.diff.count}개</h4>
       ${d.diff.teachers.length ? `<p>시간표가 바뀌는 선생님: ${h(d.diff.teachers.map(t => `${t.name}(${t.count})`).join(', '))}</p>` : '<p>달라진 칸이 없습니다.</p>'}
       ${d.diff.changes.length ? `<details><summary>달라진 칸 보기</summary><table class="tt-grid" style="table-layout:auto"><thead><tr><th>학급</th><th>요일·교시</th><th>전</th><th>후</th></tr></thead><tbody>
        ${d.diff.changes.slice(0, 300).map(c => `<tr><td>${h(c.cls)}</td><td>${DAY[c.day] || ''} ${c.period}</td><td>${h(c.before)}</td><td class="chg">${h(c.after)}</td></tr>`).join('')}</tbody></table></details>` : ''}</div>` : ''}
     ${ownHours(v)}
     <div class="tt-box"><h4>확정</h4><div class="tt-bar">
       <label>시간표 이름 <input id="ttLabel" maxlength="60" value="${h(v.label)}"></label>
       <label>기준일 <input type="date" id="ttBase"></label>
       <button type="button" class="primary" id="ttConfirm" ${d.canConfirm ? '' : 'disabled'}>확정하기</button>
       <button type="button" data-dl="/api/timetable/export.xlsx?version=${v.id}">초안 엑셀</button>
       <button type="button" id="ttDiscard">초안 버리기</button></div>
      <p class="tt-note">기준일은 이 시간표를 쓰기 시작하는 날입니다. 오늘이거나 지난 날이면 바로 바뀌고, 앞날을 고르면 <b>그날까지 지금 시간표를 쓰다가 저절로 바뀝니다.</b> 지금 시간표는 「지난 시간표」로 남습니다.</p></div>`;
  }
  // 한 분의 수업을 다른 분에게: 초안이 만들어지고, 확인과 기준일은 파일을 올렸을 때와 같습니다.
  function handBox(who = '', from = 'current') {
    const box = el('ttHandBox'); if (!box) return;
    const src = from === 'planned' ? data.next : data.base.version ? { version: data.base.version, slots: data.baseSlots || data.slots, teachers: data.base.teachers } : null; if (!src) return;
    const key = x => x.tid || x.t, mine = src.slots.filter(x => key(x) === who), sets = {};
    mine.forEach(x => { (sets[JSON.stringify([x.c, x.s, x.b])] ||= []).push(x); });
    const rows = Object.entries(sets).map(([k, v]) => [JSON.parse(k), v.length]).sort(([a], [b]) => byCls(a[0], b[0]));
    const people = first => `<option value="">${first}</option>` + [...manage.staff].filter(p => p.id !== who).sort((a, b) => a.name.localeCompare(b.name, 'ko')).map(p => `<option value="${h(p.id)}">${h(p.name)} (${h([p.subject, p.dept].filter(Boolean).join(', '))})</option>`).join('');
    box.innerHTML = `<p class="tt-note">고른 수업의 선생님만 바꾼 초안을 만듭니다. 위에서 확인하고 이어받는 날을 기준일로 정해 확정하세요. 돌아오시면 같은 방법으로 되돌립니다. NEIS에서도 선생님을 바꿔야 다음에 올릴 때 이름이 맞습니다.</p>
      <div class="tt-bar">${data.next ? `<label>바꿀 시간표 <select id="thSrc"><option value="current">지금 시간표</option><option value="planned" ${from === 'planned' ? 'selected' : ''}>${dayText(data.next.version.baseDate)}부터 쓸 시간표</option></select></label>` : ''}
       <label>넘기는 분 <select id="thFrom"><option value="">고르기</option>${src.teachers.map(t => `<option value="${h(t.key)}" ${t.key === who ? 'selected' : ''}>${h(t.name)} (${h([t.subjects.join('·'), t.dept].filter(Boolean).join(', '))})</option>`).join('')}</select></label>
       ${rows.length ? `<label>모두 이어받는 분 <select id="thAll">${people('고르기')}</select></label>` : ''}</div>
      ${rows.length ? `<details><summary>여러 분이 나눠 받기</summary><p class="tt-note">고르지 않은 수업은 그대로 둡니다.</p>${rows.map(([[c, s, b], n], i) => `<label class="tt-bar">${h([c, (b ? b + '_' : '') + s].filter(Boolean).join(' '))} ${n}시간 <select data-th="${i}">${people('그대로')}</select></label>`).join('')}</details>
       ${data.next && from === 'current' ? `<p class="tt-note">${dayText(data.next.version.baseDate)}부터 쓸 시간표는 따로 바꿔야 합니다. 예약은 하나만 둘 수 있으니, 지금 시간표를 바꾼 것은 기준일을 오늘로 정해 주세요.</p>` : ''}
       <div class="tt-bar"><button type="button" class="primary" id="thMake">초안 만들기</button></div>` : who ? '<p class="tt-note">이 시간표에는 이 선생님의 수업이 없습니다.</p>' : ''}`;
    const all = [...box.querySelectorAll('[data-th]')];
    box.querySelector('#thSrc')?.addEventListener('change', e => handBox(who, e.target.value));
    box.querySelector('#thFrom').onchange = e => handBox(e.target.value, from);
    box.querySelector('#thAll')?.addEventListener('change', e => all.forEach(x => { x.value = e.target.value; }));
    box.querySelector('#thMake')?.addEventListener('click', () => act(async () => {
      const parts = all.map((x, i) => ({ cls: rows[i][0][0], subject: rows[i][0][1], block: rows[i][0][2], to: x.value })).filter(p => p.to);
      if (!parts.length) { say('이어받을 선생님을 고르세요.', true); return; }
      if (manage.draft && !confirm('확정하지 않은 초안이 있습니다. 그 초안을 버리고 새로 만들까요?')) return;
      const out = await api('/handover', { versionId: src.version.id, from: who, parts, ...(manage.draft ? { replace: true } : {}) });
      await renderManage(); el('ttDraft').scrollIntoView({ block: 'start' }); say(`${out.moved}시간을 넘긴 초안을 만들었습니다. 아래에서 확인하고 이어받는 날을 정해 확정하세요.`);
    }));
  }
  async function handover(who) {
    await open('manage'); handBox(who);
    const box = el('ttHand'); if (box) { box.open = true; box.scrollIntoView({ block: 'start' }); }
  }
  function bindDraft() {
    const d = manage.draft; if (!d) return;
    const vid = d.version.id;
    const name = () => { el('ttConfirm').textContent = el('ttBase').value > manage.today ? '예약하기' : '확정하기'; };
    el('ttBase').addEventListener('input', name);
    el('ttConfirm')?.addEventListener('click', () => act(async () => {
      const baseDate = el('ttBase').value;
      if (!baseDate) { say('기준일을 고르세요.', true); return; }
      const later = baseDate > manage.today, old = later && manage.planned;
      if (old && !confirm(`${dayText(old.baseDate)}부터 쓰기로 예약한 「${old.label}」이 있습니다. 그 예약을 지우고 이 시간표로 바꿀까요?`)) return;
      const out = await api('/confirm', { versionId: vid, baseDate, label: el('ttLabel').value.trim(), ...(old ? { replace: true } : {}) });
      await load(true); await renderManage(); renderTabs();
      say(later ? `예약했습니다. ${dayText(baseDate)}에 저절로 바뀌고, 수업이 달라지는 선생님에게 미리 알렸습니다.${lostText(out)}` : `확정했습니다. 모든 선생님 화면에 새 시간표가 보입니다.${lostText(out)}`);
    }));
    el('ttDiscard')?.addEventListener('click', () => act(async () => {
      if (!confirm('확정하지 않은 초안을 버릴까요?')) return;
      await api('/discard', { versionId: vid }); await renderManage(); say('초안을 버렸습니다.');
    }));
    el('ttSaveNames')?.addEventListener('click', () => act(async () => {
      const names = {};
      el('ttDraft').querySelectorAll('select[data-name]').forEach(s => { if (s.value) names[s.dataset.name] = s.value; });
      if (!Object.keys(names).length) { say('연결할 선생님을 고르세요.', true); return; }
      await api('/names', { versionId: vid, names }); await renderManage(); say('선생님을 연결했습니다.');
    }));
    el('ttUsePeriods')?.addEventListener('click', () => act(async () => {
      const s = d.settings, periods = { ...s.periods };
      for (const [g, read] of Object.entries(d.suggestedPeriods)) {
        const was = periods[g] || range(6).map(i => (i < s.days ? s.defaultPeriods : 0));
        periods[g] = range(6).map(i => (i < s.days ? Math.max(read[i] || 0, was[i] || 0) : 0));
      }
      const { days, defaultPeriods, times, length } = s;
      await api('/hours', { versionId: vid, hours: { days, defaultPeriods, times, length, periods } }); await load(true); await renderManage(); say('읽은 교시 수를 이 시간표에 넣었습니다. 이 시간표를 쓰기 시작하는 날 학교 설정도 바뀝니다.');
    }));
  }

  // ---------------------------------------------------------------- 시간표 설정(관리 탭과 학교 설정 › 시간표에서 함께 씁니다)
  // 교시 수와 시각 칸. 학교 설정과, 예약하는 시간표가 따로 갖는 교시 설정이 함께 씁니다.
  const gradesOf = (s, classes) => [...new Set([...classes.map(c => c.split('-')[0]), ...Object.keys(s.periods)])].sort((a, b) => a - b);
  const hoursFields = (s, grades) => `
       <label>수업 요일<select data-hf="days"><option value="5" ${s.days === 5 ? 'selected' : ''}>월~금</option><option value="6" ${s.days === 6 ? 'selected' : ''}>월~토</option></select></label>
       <label>기본 교시 수<input type="number" inputmode="numeric" data-hf="defaultPeriods" min="1" max="12" value="${s.defaultPeriods}"></label>
       <label>수업 시간(분)<input type="number" inputmode="numeric" data-hf="length" min="20" max="120" value="${s.length}"></label>
       <h4>학년·요일별 교시 수</h4><p class="tt-note">학년마다 요일별로 몇 교시까지 있는지 적습니다. 따로 적지 않은 학년은 기본 교시 수를 씁니다.</p>
       <table><thead><tr><th>학년</th>${range(6).map(d => `<th>${DAY[d]}</th>`).join('')}</tr></thead><tbody>
        ${grades.map(g => `<tr><th>${h(g)}학년</th>${range(6).map(d => `<td><input type="number" inputmode="numeric" min="0" max="12" data-g="${h(g)}" data-d="${d}" value="${s.periods[g] ? s.periods[g][d] : d < s.days ? s.defaultPeriods : 0}" aria-label="${h(g)}학년 ${DAY[d]}요일 교시 수"></td>`).join('')}</tr>`).join('')
          || '<tr><td colspan="7" class="tt-note">학교 정보에 학년이 없습니다.</td></tr>'}
       </tbody></table>
       <h4>교시 시작 시각</h4><div>${range(12).map(i => `<label>${i + 1}교시<input type="time" data-t="${i}" value="${h(s.times[i] || '')}"></label>`).join('')}</div>`;
  function readHours(box, grades) {
    const num = k => +box.querySelector(`[data-hf="${k}"]`).value, times = range(12).map(i => box.querySelector(`[data-t="${i}"]`).value);
    while (times.length && !times[times.length - 1]) times.pop();
    return { days: num('days'), defaultPeriods: num('defaultPeriods'), length: num('length'), times,
      periods: Object.fromEntries(grades.map(g => [g, range(6).map(d => +box.querySelector(`[data-g="${g}"][data-d="${d}"]`).value || 0)])) };
  }
  // 초안이나 예약한 시간표에만 붙는 교시 수와 시각. 그 시간표를 쓰기 시작하는 날 학교 설정이 됩니다.
  const ownHours = v => `<details class="tt-box" data-own="${v.id}"><summary><b>이 시간표의 교시 수·시작 시각</b> <span class="tt-note">${v.hours ? '이 시간표부터 새로 정한 값을 씁니다' : '지금 학교 설정과 같습니다. 새 학기에 함께 달라지면 여기에 적어 두세요'}</span></summary><div class="tt-set"></div></details>`;
  function bindOwnHours(v) {
    const node = el('ttBody').querySelector(`[data-own="${v.id}"]`), box = node?.querySelector('.tt-set'); if (!box) return;
    const s = { ...manage.settings, ...(v.hours || {}) }, grades = gradesOf(s, manage.schoolClasses);
    box.innerHTML = `<p class="tt-note">이 시간표를 쓰기 시작하는 날 학교 설정이 이 값으로 바뀝니다. 그 전에는 지금 설정을 씁니다.</p>${hoursFields(s, grades)}
      <div class="tt-bar"><button type="button" class="primary" data-own-save>이 시간표에 저장</button>${v.hours ? '<button type="button" data-own-clear>지금 학교 설정과 같게</button>' : ''}</div>`;
    const send = (hours, done) => act(async () => { await api('/hours', { versionId: v.id, hours }); await load(true); await renderManage(); say(done); });
    box.querySelector('[data-own-save]').onclick = () => send(readHours(box, grades), '이 시간표의 교시 수와 시작 시각을 저장했습니다.');
    box.querySelector('[data-own-clear]')?.addEventListener('click', () => send(null, '지금 학교 설정과 같게 했습니다.'));
  }
  function settingsForm(box, info, after) {
    const s = info.settings, admin = info.isAdmin;
    const grades = gradesOf(s, info.schoolClasses);
    const rules = s.subjectRooms.map(r => ({ ...r }));
    const collect = () => rules.forEach((r, i) => {
      const subj = box.querySelector(`[data-rs="${i}"]`), room = box.querySelector(`[data-rr="${i}"]`);
      if (subj) r.subject = subj.value.trim();
      if (room) r.roomId = room.value;
    });
    const draw = () => {
      box.innerHTML = `<div class="tt-set">
       ${hoursFields(s, grades)}
       <h4>과목별 교실</h4><p class="tt-note">과학은 과학실처럼 특별실을 쓰는 과목을 적습니다. 규칙이 없는 수업은 그 반 교실로 봅니다.</p>
       <div>${rules.map((r, i) => `<div class="tt-bar"><input data-rs="${i}" maxlength="40" value="${h(r.subject)}" placeholder="과목">
         <select data-rr="${i}">${info.rooms.map(x => `<option value="${h(x.id)}" ${x.id === r.roomId ? 'selected' : ''}>${h(x.name)}</option>`).join('')}</select><button type="button" data-rdel="${i}">빼기</button></div>`).join('')}</div>
       <button type="button" id="tsAddRule" ${info.rooms.length ? '' : 'disabled'}>규칙 추가</button>
       ${admin ? `<h4>시간표를 볼 수 있는 사람</h4>
        <label><select id="tsVis"><option value="all" ${s.visibility === 'all' ? 'selected' : ''}>CampusView를 여는 누구나</option><option value="staff" ${s.visibility === 'staff' ? 'selected' : ''}>교직원 로그인한 사람만</option></select></label>
        <h4>시간표 담당 선생님</h4><p class="tt-note">시간표를 만들거나 확정할 사람은 부장교사·부서·개인으로 고를 수 있습니다.</p><button type="button" data-open-grants>권한에서 정하기</button>` : ''}
       <div class="tt-bar"><button type="button" class="primary" id="tsSave">시간표 설정 저장</button><span id="tsMsg" class="tt-note"></span></div></div>`;
      box.querySelector('#tsAddRule').onclick = () => { collect(); rules.push({ subject: '', roomId: info.rooms[0]?.id || '' }); draw(); };
      box.querySelectorAll('[data-rdel]').forEach(b => { b.onclick = () => { collect(); rules.splice(+b.dataset.rdel, 1); draw(); }; });
      box.querySelector('[data-open-grants]')?.addEventListener('click', () => window.CampusGrants.open());
      box.querySelector('#tsSave').onclick = save;
    };
    async function save() {
      collect();
      const msg = box.querySelector('#tsMsg');
      const next = {
        ...readHours(box, grades), subjectRooms: rules.filter(r => r.subject)
      };
      if (admin) { next.visibility = box.querySelector('#tsVis').value; }
      msg.classList.remove('st-error'); msg.textContent = '저장하는 중…';
      try {
        const out = await api('/settings', { settings: next });
        Object.assign(s, out.settings); data = null;
        if (after) await after();
        const again = box.querySelector('#tsMsg'); if (again) again.textContent = '저장했습니다.';
      } catch (e) { msg.textContent = e.message; msg.classList.add('st-error'); }
    }
    draw();
  }

  // 학교 설정 창에 「시간표」 칸을 더합니다(관리자 화면).
  const setMenu = el('setMenu'), setBody = el('settingsDialog')?.querySelector('.hm-set-body');
  if (setMenu && setBody) {
    setMenu.insertAdjacentHTML('beforeend', '<button type="button" data-sec="timetable" data-feature="timetable">시간표</button>');
    setBody.insertAdjacentHTML('beforeend', `<section data-sec="timetable" hidden><h3>시간표</h3>
      <p class="hm-lead">이 학교의 수업 요일, 학년·요일별 교시 수, 시작 시각, 과목별 교실, 시간표를 볼 수 있는 사람을 정합니다.</p><div id="ttSchoolSet"></div>
      <h3 style="margin-top:22px">날짜별 교체</h3><p class="hm-lead">선생님 교체 요청을 받을지, 누가 승인할지, 신청서 제목·결재란과 학교 신청서 양식(HWPX)을 정합니다.</p><div id="swSchoolSet"></div></section>`);
    setMenu.addEventListener('click', async e => {
      if (!e.target.closest('[data-sec="timetable"]')) return;
      const box = el('ttSchoolSet'); box.textContent = '불러오는 중…';
      try { settingsForm(box, await api('/manage'), async () => { data = null; }); } catch (err) { box.textContent = err.message; }
      if (window.CampusSwaps && el('swSchoolSet')) window.CampusSwaps.settingsBox(el('swSchoolSet')).catch(err => { el('swSchoolSet').textContent = err.message; });
    });
  }

  // ---------------------------------------------------------------- 교직원 카드의 작은 시간표, 곳곳의 [시간표] 버튼
  async function fillMini(node) {
    node.dataset.filled = '1';
    const [kind, id] = String(node.dataset.tt).split(':');
    if (window.CampusHome?.features?.().timetable === 'off') return;
    try { await load(); } catch { return; }
    if (!data || data.hidden || !data.base.version) return;
    const mine = (data.baseSlots || data.slots).filter(x => (kind === 'teacher' ? x.tid === id : x.r === id));
    if (!mine.length) { node.innerHTML = '<div class="tt-mini-note">확정된 시간표에 수업이 없습니다.</div>'; return; }
    const s = data.base.settings, days = range(s.days), most = Math.max(1, ...days.map(d => periodsOf(0, d, s)), ...mine.map(x => x.p));
    node.innerHTML = `<div style="font-size:13px"><b>시간표</b> <span class="tt-mini-note">주 ${hoursOf(mine)}시간</span>
      <button type="button" data-tt-open="${h(kind)}:${h(id)}" style="padding:2px 8px;font-size:12px">크게 보기</button></div>
      <table><thead><tr><th></th>${days.map(d => `<th>${DAY[d]}</th>`).join('')}</tr></thead><tbody>${range(most).map(i => i + 1).map(p => `<tr><th>${p}</th>${days.map(d => {
        const here = mine.filter(x => x.d === d && x.p === p);
        return `<td class="${here.length ? 'has' : p > periodsOf(0, d, s) ? 'off' : ''}" title="${h(here.map(x => `${x.c} ${label(x)}`).join(', '))}">${h([...new Set(here.map(x => x.c))].sort(byCls).join('·'))}</td>`;
      }).join('')}</tr>`).join('')}</tbody></table>`;
  }
  const scan = () => document.querySelectorAll('.tt-mini[data-tt]:not([data-filled])').forEach(fillMini);
  new MutationObserver(scan).observe(document.body, { childList: true, subtree: true });
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-tt-open]');
    if (!b) return;
    e.preventDefault(); open(b.dataset.ttOpen);
  });

  // 홈 화면 통합 검색에 학급 시간표를 넣습니다(한 번 불러온 뒤부터).
  function searchItems() {
    if (!data) { load().catch(() => {}); return []; }
    if (data.hidden || !data.version) return [];
    return data.classes.map(c => ({ k: '시간표', t: `${clsName(c)} 시간표`, d: data.version.label, q: `${c} ${clsName(c)} 시간표`, go: () => open('cls:' + c) }));
  }

  // rooms.js가 씁니다: 한 교실의 하루 수업(교체 반영). cls는 교실이 따로 정해지지 않은 학급 수업까지 찾을 때 씁니다.
  async function roomDay(id, cls, iso) {
    await load();
    if (data.hidden) return { state: 'hidden' };
    if (!data.base.version) return { state: 'none' };
    const [y, m, day] = iso.split('-').map(Number), d = (new Date(y, m - 1, day).getDay() + 6) % 7;
    const info = await weekChanges(mondayOf(iso)), s = settingsOn(iso, info);
    if (d >= s.days) return { state: 'off' };
    const slots = overlay(slotsIn(mondayOf(iso), info.old), info.changes).slots.filter(x => x.d === d && (id && x.r === id || !x.r && cls && x.c === cls && x.k === '수업'));
    const clock = new Date().toTimeString().slice(0, 5), at = p => s.times[p - 1] || '', n = Math.max(periodsOf(0, d, s), ...slots.map(x => x.p));
    const from = range(n).map(i => i + 1).filter(p => /^\d\d:\d\d/.test(at(p)) && at(p).slice(0, 5) <= clock).pop();
    return { state: 'ok', rows: range(n).map(i => i + 1).map(p => ({ p, time: at(p), now: p === from, list: slots.filter(x => x.p === p).map(x => ({ c: x.c, s: x.s || x.b, t: x.t, swp: !!x.swp })) })) };
  }

  // swaps.js가 함께 씁니다: 요청 보내기, 지금 데이터, 그 주 시간표(교체 반영), 탭 다시 그리기.
  const weekSlots = async start => (data ? weekChanges(start).then(w => overlay(slotsIn(start, w.old), w.changes).slots) : []);
  // alerts.js가 씁니다: 학사일정 알림의 [그 주 시간표]는 내 시간표(교사가 아니면 전체판)를 그 주로 엽니다.
  async function openWeek(iso) { await open(myTeacher()?.t ? '' : 'board'); if (data) await setWeek(iso); }
  // 홈 화면의 「오늘 내 수업」: 오늘 날짜에 승인된 교체까지 반영합니다.
  async function today(force) {
    await load(force);
    if (data.hidden) return { state: 'hidden' };
    if (!data.base.version) return { state: 'none', from: data.next ? dayText(data.next.version.baseDate) : '' };
    const mine = myTeacher();
    if (!mine?.t) return { state: mine ? 'nolessons' : 'signin' };
    const now = iso(new Date()), d = (new Date().getDay() + 6) % 7, weeks = {};
    const week = m => weeks[m] ||= weekChanges(m).catch(() => ({ changes: [] })), day = await dayOf(mine.t.key, now, week);
    // 내 수업이 있는 다음 날: 주말과 학사일정의 방학·공휴일·휴업일은 건너뜁니다. 3주 안에 없으면 비워 둡니다.
    let next = null, then = now;
    for (let k = 0; k < 21 && !next; k++) {
      then = addDays(then, 1); if (new Date(then + 'T00:00').getDay() === 0) continue;
      const x = await dayOf(mine.t.key, then, week); if (!x.off && x.rows.length) next = { date: then, ...x };
    }
    return { state: 'ok', name: mine.t.name, live: mine.live, schoolDay: d < day.days && !day.off, ...day, next };
  }
  async function dayOf(key, date, week) {
    const d = (new Date(date + 'T00:00').getDay() + 6) % 7, info = await week(mondayOf(date)), s = settingsOn(date, info);
    const o = overlay(slotsIn(mondayOf(date), info.old), info.changes), rows = {};
    o.slots.filter(x => (x.tid || x.t) === key && x.d === d).forEach(x => {
      const r = rows[x.p] ||= { p: x.p, time: s.times[x.p - 1] || '', classes: new Set(), subjects: new Set(), room: roomName(x.r), swapped: false };
      if (x.c) r.classes.add(x.c); r.subjects.add(x.s); r.swapped ||= !!x.swp;
    });
    return { times: s.times, days: s.days, total: d < s.days ? periodsOf(0, d, s) : 0, off: info.off?.[date] || '',
      rows: Object.values(rows).sort((a, b) => a.p - b.p).map(r => ({ ...r, classes: [...r.classes].sort(byCls).join('·'), subjects: [...r.subjects].join('/') })),
      gone: o.gone.filter(g => g.key === key && g.d === d) };
  }

  window.CampusTimetable = { isPublic: () => !!data?.version && S()?.visibility === 'all', today, roomDay, open, openWeek, handover, reload: () => load(true), searchItems, call, data: () => data, weekSlots, mondayOf, addDays, refreshTabs: () => { if (data && el('ttDialog').open) renderTabs(); } };
})();
