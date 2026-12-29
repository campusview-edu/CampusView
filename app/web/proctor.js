'use strict';
// 시험 감독 배정: 시험 시간 → 고사실 → 선생님 → 기준 → 배정표. 배정과 확인은 server/proctor.py가 합니다.
// 담당 선생님은 초안을 다듬고, 다른 선생님은 확정한 배정표만 봅니다. 홈에는 다가오는 내 감독이 있을 때만 카드가 나옵니다.
window.CampusProctor = (function () {
  const { h, el, call, readFile } = window.CampusUI, body = document.body;
  const get = p => call('/api/proctor/' + p), post = (p, d) => call('/api/proctor/' + p, d);
  const pad = n => String(n).padStart(2, '0'), ymd = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const day = iso => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d); };
  const nice = iso => { const d = day(iso); return `${d.getMonth() + 1}월 ${d.getDate()}일(${'일월화수목금토'[d.getDay()]})`; };
  const signed = () => body.matches('.has-staff,.is-admin'), usable = () => signed() && window.CampusHome?.features?.().proctor !== 'off';
  const TABS = [['days', '시험 시간'], ['places', '고사실'], ['who', '선생님'], ['rules', '기준'], ['board', '배정표'], ['people', '교사별']];
  const STATE = { draft: ['초안', ''], open: ['확정', 'good'], changed: ['확정 뒤 바뀜', 'warn'] };
  let list = null, x = null, plan = null, dirty = false, tab = '', held = null, picked = null;

  const ui = window.CampusUI.addScreen('proctor', '시험 감독', '', () => open());
  body.insertAdjacentHTML('beforeend', `
  <dialog id="pxNew" class="ui-modal" aria-labelledby="pnTitle"><div class="ui-head"><div><h1 id="pnTitle">새 시험</h1><p>날짜와 교시는 만든 뒤에도 바꿀 수 있습니다.</p></div></div>
    <form class="ui-form" id="pnForm"><label class="ui-field" id="pnEventBox">학사일정에서 고르기<select id="pnEvent"></select></label>
      <label class="ui-field">시험 이름<input id="pnName" maxlength="40" required autocomplete="off" placeholder="예: 1학기 1차 지필평가"></label>
      <div class="ui-fields"><label class="ui-field">첫날<input type="date" id="pnFirst" required></label><label class="ui-field">마지막 날 <small>주말은 뺍니다</small><input type="date" id="pnLast" required></label>
        <label class="ui-field">하루 교시 수<input type="number" inputmode="numeric" id="pnCount" min="1" max="12" value="3" required></label><label class="ui-field">고사실과 기준<select id="pnFrom"></select></label></div>
      <p class="ui-status bad" id="pnSay" role="status"></p><div class="ui-actions"><button type="button" id="pnCancel">취소</button><button class="primary">시험 만들기</button></div></form></dialog>
  <dialog id="pxSeat" class="ui-modal" aria-labelledby="psTitle"><div class="ui-head"><div><h1 id="psTitle"></h1><p id="psNow"></p></div><button type="button" id="psClose">닫기</button></div>
    <div class="ui-bar" id="psBar"></div><p class="ui-status" id="psSay" role="status"></p><input type="search" id="psFind" placeholder="이름이나 부서로 찾기" aria-label="선생님 찾기"><div class="px-people" id="psList"></div></dialog>`);

  // ---------------------------------------------------------------- 불러오기와 저장
  const take = out => { x = { ...out, me: out.me ?? x?.me };  plan = out.draft ? structuredClone(out.plan) : null; dirty = false; held = null; };
  // 다른 분이 먼저 바꾸었으면(409) 새로 불러온 화면 위에 까닭을 보여 줍니다.
  const run = fn => ui.act(async () => {
    try { await fn(); } catch (e) {
      if (e.status === 409 && x) { try { take(await get('exam?id=' + x.id)); } catch { x = null; } }
      if (e.status === 404 && x) { x = null; list = await get('list'); }
      draw(); throw e;
    }
    draw();
  });
  const send = (action, more) => run(async () => { await store(); take(await post(action, { id: x.id, rev: x.rev, ...more })); });
  async function store() {
    if (!dirty) return;
    const out = await post('save', { id: x.id, rev: x.rev, name: x.name, plan });
    take(out); if (out.dropped) toast(`없어진 자리에 있던 배정 ${out.dropped}개를 뺐습니다.`);
  }
  const touch = () => { dirty = true; ui.body.querySelectorAll('[data-save]').forEach(b => { b.disabled = false; }); };
  const openExam = id => run(async () => { take(await get('exam?id=' + encodeURIComponent(id))); tab = x.draft && !x.seats.some(s => s.who) ? 'days' : 'board'; window.scrollTo(0, 0); });
  const back = () => run(async () => { await store(); x = null; list = await get('list'); });

  // ---------------------------------------------------------------- 화면
  function draw() {
    const file = x && (!x.draft || x.seats.some(s => s.who));
    ui.actions.innerHTML = x ? `<button type="button" data-px="back">시험 목록</button>${file ? `<a class="ui-button" href="/api/proctor/export.xlsx?id=${h(x.id)}" download>엑셀로 내려받기</a><button type="button" data-px="print">인쇄</button>` : ''}`
      : list?.canManage ? '<button type="button" class="primary" data-px="new">새 시험</button>' : '';
    if (!x) { ui.body.innerHTML = list ? listView() : '<section class="ui-section"><p class="ui-empty">불러오는 중입니다.</p></section>'; return; }
    const scroll = [...ui.body.querySelectorAll('.ui-scroll')].map(s => [s.scrollLeft, s.scrollTop]);
    ui.body.innerHTML = x.draft ? `<h2 class="px-name">${h(x.name)} <span class="ui-pill ${STATE[x.state][1]}">${STATE[x.state][0]}</span>${x.gaps && x.seats.some(s => s.who) ? ` <span class="ui-pill bad">빈자리 ${x.gaps}곳</span>` : ''}</h2>
      <div class="ui-tabs" role="tablist">${TABS.map(([k, t]) => `<button type="button" role="tab" aria-selected="${k === tab}" data-tab="${k}">${t}</button>`).join('')}</div>
      ${({ days: daysTab, places: placesTab, who: whoTab, rules: rulesTab, board: boardTab, people: peopleTab })[tab]()}` : shownView();
    ui.body.querySelectorAll('.ui-scroll').forEach((s, i) => { if (scroll[i]) [s.scrollLeft, s.scrollTop] = scroll[i]; });
  }
  function listView() {
    const m = list.canManage, span = e => (e.first ? nice(e.first) + (e.last !== e.first ? ` ~ ${nice(e.last)}` : '') : '날짜 없음');
    return `<section class="ui-section"><h2>시험</h2>${list.exams.length ? `<ul class="ui-rows">${list.exams.map(e => `<li class="ui-row"><span class="ui-pill ${STATE[e.state][1]}">${STATE[e.state][0]}</span>
      <div><b>${h(e.name)}</b><small>${h(span(e))} · ${e.assigned ? `${e.assigned}자리 배정${e.gaps ? `, 빈자리 ${e.gaps}곳` : ''}` : '아직 배정하지 않음'}</small></div>
      <div class="ui-row-actions"><button type="button" data-exam="${h(e.id)}">열기</button>${m ? `<button type="button" class="ui-danger" data-drop="${h(e.id)}">지우기</button>` : ''}</div></li>`).join('')}</ul>`
      : `<p class="ui-empty">${m ? '아직 만든 시험이 없습니다. [새 시험]을 누르면 날짜와 고사실을 채워 드립니다.' : '확정한 감독 배정이 아직 없습니다. 담당 선생님이 확정하면 여기에 나옵니다.'}</p>`}</section>`;
  }
  const saveBar = next => `<div class="ui-bar end"><button type="button" data-save ${dirty ? '' : 'disabled'}>저장</button><button type="button" class="primary" data-tab="${next}">다음: ${TABS.find(t => t[0] === next)[1]}</button></div>`;

  // ---------------------------------------------------------------- 시험 시간
  const EXTRA = [['hall', 'halls', '복도'], ['roam', 'roams', '순회'], ['study', 'studies', '자습']];      // 고사실 밖의 감독 자리
  const grades = () => [...new Set(plan.places.map(p => p.grade).filter(Boolean))].sort((a, b) => a - b);
  function daysTab() {
    const gs = grades();
    return `<section class="ui-section"><label class="ui-field px-title">시험 이름<input maxlength="40" data-title value="${h(x.name)}"></label><h2>날짜와 교시</h2><p>과목은 학년마다 다르게 적습니다. 과목을 비운 학년은 그 교시에 시험이 없는 것으로 보고 감독을 넣지 않습니다. 자습에도 감독이 필요하면 「자습」이라고 적으세요. 과목을 하나도 안 적은 교시는 모든 고사실에 감독을 넣습니다. 고사실을 돌아보는 분은 「순회 감독」, 자습실처럼 따로 모인 곳을 맡는 분은 「자습 감독」에 몇 명인지 적습니다.</p>
      ${plan.days.map((d, i) => `<div class="px-day"><div class="ui-bar"><input type="date" data-day="${i}" value="${h(d.date)}" aria-label="시험 날짜"><b>${h(nice(d.date))}</b><span class="ui-fill"></span><button type="button" data-px="period" data-i="${i}">교시 더하기</button><button type="button" class="ui-danger" data-px="day-del" data-i="${i}">날짜 지우기</button></div>
        <div class="ui-scroll"><table class="ui-table px-edit"><thead><tr><th>교시</th><th>시작</th><th>끝</th>${gs.map(g => `<th>${g}학년 과목</th>`).join('')}<th>복도 감독</th><th>순회 감독</th><th>자습 감독</th><th></th></tr></thead><tbody>${d.periods.map((p, k) => { const at = `data-day="${i}" data-p="${k}"`; return `<tr>
          <td><input type="number" inputmode="numeric" min="1" max="12" ${at} data-k="no" value="${p.no}" aria-label="교시"></td><td><input type="time" ${at} data-k="start" value="${h(p.start)}" aria-label="시작"></td><td><input type="time" ${at} data-k="end" value="${h(p.end)}" aria-label="끝"></td>
          ${gs.map(g => `<td><input maxlength="40" ${at} data-g="${g}" value="${h(p.subjects[g] || '')}" aria-label="${g}학년 과목"></td>`).join('')}${EXTRA.map(([, k, t]) => `<td><input type="number" inputmode="numeric" min="0" max="20" ${at} data-k="${k}" value="${p[k] || 0}" aria-label="${t} 감독 수"></td>`).join('')}
          <td><button type="button" class="ui-danger" data-px="period-del" data-i="${i}" data-p="${k}">지우기</button></td></tr>`; }).join('')}</tbody></table></div></div>`).join('') || '<p class="ui-empty">시험 날짜가 없습니다. [날짜 더하기]를 누르세요.</p>'}
      <button type="button" data-px="day">날짜 더하기</button>${saveBar('places')}</section>`;
  }
  function nextDay() {
    const d = plan.days.length ? day(plan.days.map(q => q.date).sort().at(-1)) : new Date();
    do d.setDate(d.getDate() + 1); while (d.getDay() % 6 === 0);
    return ymd(d);
  }
  const blank = k => ({ no: k + 1, ...(list.times[k] || { start: '09:00', end: '09:50' }), halls: 1, subjects: {} });

  // ---------------------------------------------------------------- 고사실
  function placesTab() {
    const all = [...new Set(list.classes.map(c => +c.split('-')[0]))], has = new Set(plan.places.map(p => p.cls));
    return `<section class="ui-section"><h2>고사실 <small>${plan.places.length}곳, 교시마다 감독 ${plan.places.reduce((n, p) => n + p.need, 0)}명</small></h2>
      <p>학급은 확정 시간표에서 가져옵니다. 시험을 안 보는 학년은 빼고, 별도 고사실은 더해 주세요. 감독 수가 2명 이상이면 첫 분이 정감독, 나머지가 부감독입니다.</p>
      <div class="ui-bar">${all.map(g => { const on = list.classes.filter(c => +c.split('-')[0] === g).every(c => has.has(c)); return `<button type="button" data-px="grade" data-g="${g}" data-on="${on ? 1 : ''}">${g}학년 학급 ${on ? '빼기' : '넣기'}</button>`; }).join('') || '<span class="ui-note">확정한 시간표나 학교 정보에 학급이 없어 직접 더해야 합니다.</span>'}
        <span class="ui-fill"></span>${plan.places.length ? '<label class="px-all">감독 수 한꺼번에 <input type="number" inputmode="numeric" id="pxNeedAll" min="0" max="5" placeholder="1"></label>' : ''}<button type="button" data-px="place">고사실 더하기</button></div>
      ${plan.places.length ? `<div class="ui-scroll"><table class="ui-table px-edit"><thead><tr><th>고사실</th><th>시험 보는 학년</th><th>감독 수</th><th></th></tr></thead><tbody>${plan.places.map((p, i) => `<tr><td><input maxlength="20" data-place="${i}" data-k="name" value="${h(p.name)}" aria-label="고사실 이름"></td>
        <td><select data-place="${i}" data-k="grade" aria-label="학년"><option value="0">여러 학년</option>${[...Array(12)].map((_, g) => g + 1).filter(g => all.includes(g) || g === p.grade || !all.length && g < 7).map(g => `<option value="${g}" ${g === p.grade ? 'selected' : ''}>${g}학년</option>`).join('')}</select></td>
        <td><input type="number" inputmode="numeric" min="0" max="5" data-place="${i}" data-k="need" value="${p.need}" aria-label="감독 수"></td><td><button type="button" class="ui-danger" data-px="place-del" data-i="${i}">지우기</button></td></tr>`).join('')}</tbody></table></div>` : '<p class="ui-empty">고사실이 없습니다.</p>'}
      ${saveBar('who')}</section>`;
  }

  // ---------------------------------------------------------------- 선생님
  const isIn = p => plan.who[p.id] ?? p.teaches;
  function whoTab() {
    const name = id => x.people.find(p => p.id === id)?.name || '', on = x.people.filter(isIn).length;
    return `<section class="ui-section"><h2>감독을 뺄 시간</h2><p>출장, 연수, 수유 시간처럼 감독을 맡을 수 없는 시간입니다. 그날 시험이 없는 학년의 수업 시간은 저절로 빠지니 적지 않아도 됩니다(「기준」에서 끌 수 있습니다). 까닭은 담당자에게만 보입니다.</p>
      <form class="ui-bar" id="pxOff"><select name="who" required aria-label="선생님"><option value="">선생님 고르기</option>${x.people.filter(isIn).map(p => `<option value="${h(p.id)}">${h(p.name)}</option>`).join('')}</select>
        <select name="when" aria-label="언제">${plan.days.map(d => `<option value="${h(d.id || d.date)}|0">${h(nice(d.date))} 하루 종일</option>${d.periods.map(p => `<option value="${h(d.id || d.date)}|${p.no}">${h(nice(d.date))} ${p.no}교시</option>`).join('')}`).join('')}</select>
        <input name="note" maxlength="30" placeholder="까닭(선택)" aria-label="까닭"><button ${plan.days.length ? '' : 'disabled'}>시간 빼기</button></form>
      ${plan.off.length ? `<ul class="ui-rows">${plan.off.map((o, i) => { const d = plan.days.find(q => q.id === o.day); return `<li class="ui-row wide"><div><b>${h(name(o.who))}</b><small>${d ? h(nice(d.date)) : ''} ${o.no ? o.no + '교시' : '하루 종일'}${o.note ? ` · ${h(o.note)}` : ''}</small></div><button type="button" data-px="off-del" data-i="${i}">지우기</button></li>`; }).join('')}</ul>` : '<p class="ui-empty">뺀 시간이 없습니다.</p>'}</section>
      <section class="ui-section"><h2>선생님별 조건</h2><p>시간강사나 순회교사처럼 이번 시험에서 다르게 맡길 분만 적습니다. 학교에 안 오는 요일과 시간은 「시간표」의 「교체」 탭 아래 「순회교사·시간강사의 근무 요일」에서 정하고, 그 시간에는 언제나 넣지 않습니다${x.part.length ? `(지금 정한 분: ${h(x.part.join(', '))})` : ''}.</p>
      <form class="ui-bar" id="pxLimit"><select name="who" required aria-label="선생님"><option value="">선생님 고르기</option>${x.people.filter(isIn).map(p => `<option value="${h(p.id)}">${h(p.name)}</option>`).join('')}</select>
        <label class="px-all">많아도 <input type="number" name="max" inputmode="numeric" min="1" max="99" aria-label="많아도 몇 교시"> 교시</label><label class="px-all"><input type="checkbox" name="sub"> 정감독 빼기</label><button>조건 넣기</button></form>
      ${Object.keys(plan.limits ||= {}).length ? `<ul class="ui-rows">${Object.entries(plan.limits).map(([id, v]) => `<li class="ui-row wide"><div><b>${h(name(id))}</b><small>${[v.max ? `많아도 ${v.max}교시` : '', v.sub ? '정감독과 혼자 하는 감독은 되도록 빼기' : ''].filter(Boolean).join(' · ')}</small></div><button type="button" data-px="limit-del" data-id="${h(id)}">지우기</button></li>`).join('')}</ul>` : '<p class="ui-empty">따로 정한 조건이 없습니다.</p>'}</section>
      <section class="ui-section"><h2>감독할 선생님 <small>${on}명</small></h2><p>담당 과목이나 수업이 있는 선생님이 처음부터 들어 있습니다. 이번 시험 내내 빼려면 표시를 지우세요. 휴직이거나 쉬는 선생님은 나오지 않습니다.</p>
      ${x.people.length ? `<div class="ui-people px-who">${x.people.map(p => `<label><input type="checkbox" data-in="${h(p.id)}" ${isIn(p) ? 'checked' : ''}><span>${h(p.name)}<small>${h([p.dept, p.homeroom && p.homeroom + ' 담임'].filter(Boolean).join(' · '))}</small></span></label>`).join('')}</div>` : '<p class="ui-empty">교직원 명렬이 비어 있습니다. 관리자가 「학교 생활 안내」에서 명렬을 올리면 나옵니다.</p>'}
      ${saveBar('rules')}</section>`;
  }

  // ---------------------------------------------------------------- 기준
  // 배정하기 전에 보는 한 사람 몫: 자리마다 실제 시간에 학교가 정한 비율을 곱해 나눕니다.
  const KINDS = [['main', '정감독·혼자 하는 감독'], ['sub', '부감독'], ['hall', '복도 감독'], ['roam', '순회 감독'], ['study', '자습 감독']];
  const weight = k => plan.rules.weights?.[k] ?? 100;
  function share() {
    const seats = KINDS.reduce((n, [k]) => n + x.raw[k][0], 0), minutes = KINDS.reduce((n, [k]) => n + x.raw[k][1] * weight(k) / 100, 0);
    return seats && x.pool ? `<b>한 분에 평균 ${(seats / x.pool).toFixed(1)}교시, 인정 시간 ${Math.round(minutes / x.pool)}분</b>입니다. 감독 ${seats}자리를 ${x.pool}명이 나눕니다.` : '날짜와 고사실, 선생님을 넣으면 한 분의 평균이 여기에 나옵니다.';
  }
  function rulesTab() {
    const r = plan.rules, box = (k, t, note) => `<label><input type="checkbox" data-rule="${k}" ${r[k] ?? true ? 'checked' : ''}><span>${t}<small>${note}</small></span></label>`;
    return `<section class="ui-section"><h2>되도록 지킬 기준</h2><p>한 사람이 같은 시간에 두 곳을 맡지 않고, 빼 달라고 한 시간은 언제나 지킵니다. 아래 기준은 사람이 모자라면 어길 수 있고, 어긴 자리는 배정표에 까닭이 나옵니다.</p>
      <div class="px-rules">${box('fair', '감독 시간을 고르게', '지난 시험의 누적까지 더해 비슷하게 맞춥니다')}${box('homeroom', '담임 반 피하기', '명렬의 담임 학급을 봅니다')}${box('subject', '자기 과목 시험 시간 피하기', '확정 시간표에서 그 학년에 그 과목을 가르치는 선생님입니다')}${box('run', '이어서 맡는 교시 제한', '쉬는 시간이 30분보다 길면 이어지지 않은 것으로 봅니다')}</div>
      <h2>감독 시간을 세는 비율</h2><p>감독 종류마다 얼마로 셀지 학교가 정합니다. 100%면 50분 감독을 50분으로, 50%면 25분으로 셉니다. 고르게 나눌 때와 누적에 이 시간을 씁니다.</p>
      <p class="px-share" id="pxShare">${share()}</p>
      <div class="ui-scroll"><table class="ui-table px-edit"><thead><tr><th>감독</th><th class="num">이번 시험 자리</th><th>세는 비율(%)</th></tr></thead><tbody>${KINDS.map(([k, t]) => `<tr><td>${t}</td><td class="num">${x.raw[k][0]}</td><td><input type="number" inputmode="numeric" min="0" max="200" step="10" data-weight="${k}" value="${weight(k)}" aria-label="${t} 비율"></td></tr>`).join('')}</tbody></table></div>
      <h2>수업 시간 빼기</h2><div class="px-rules">${box('lessons', '시험이 없는 학년의 수업 시간에는 넣지 않기', '그날 과목을 하나도 안 적은 학년은 평소처럼 수업하는 것으로 봅니다. 그 학년이 등교하지 않는 날이면 끄세요. 이 기준은 사람이 모자라도 어기지 않습니다')}</div>
      <div class="ui-form"><div class="ui-fields"><label class="ui-field">이어서 맡는 것은 되도록 몇 교시까지<input type="number" inputmode="numeric" min="1" max="12" data-rule="maxRun" value="${r.maxRun}"></label>
        <label class="ui-field">누적을 세기 시작할 날 <small>비우면 학년도 첫날(3월 1일)</small><input type="date" data-rule="since" value="${h(r.since)}"></label></div></div>${saveBar('board')}</section>
      <section class="ui-section"><h2>지난 감독 누적 <small>${list.before ? `${list.before}명 넣음` : '넣은 것 없음'}</small></h2><p>여기서 확정한 시험은 저절로 더합니다. 전에 다른 방법으로 배정한 감독 시간이 있으면 엑셀로 넣어 주세요. 새로 올리면 전에 올린 것을 모두 바꿉니다.</p>
      <div class="ui-bar"><a class="ui-button" href="/api/proctor/before.xlsx" download>엑셀 양식 내려받기</a>${list.before ? '<button type="button" class="ui-danger" data-px="before-clear">넣은 누적 지우기</button>' : ''}</div>
      <div class="ui-drop" data-kind="엑셀(.xlsx)"><button type="button" data-px="before">채운 엑셀 올리기</button><input type="file" id="pxFile" accept=".xlsx" hidden></div></section>`;
  }

  // ---------------------------------------------------------------- 배정표
  const rooms = p => [...p.places.map(q => [q.id, q.name, q.grade]), ...EXTRA.filter(([, k]) => p.days.some(d => d.periods.some(q => q[k]))).map(([id, , t]) => [id, t, 0])];
  // 한 고사실에 둘 이상이면 첫 자리가 정감독입니다.
  const role = (s, all) => EXTRA.some(([id]) => id === s.room) || all.filter(q => q.day === s.day && q.no === s.no && q.room === s.room).length < 2 ? '' : s.seat.endsWith('|0') ? '정' : '부';
  // cell: 자리 하나를 어떻게 그릴지. 화면과 인쇄가 같이 씁니다.
  function table(v, d, cell) {
    const at = {}; v.seats.forEach(s => { if (s.day === d.id) (at[`${s.no}|${s.room}`] ||= []).push(s); });
    return `<table class="px-board"><thead><tr><th>고사실</th>${d.periods.map(p => `<th>${p.no}교시<br><small>${h(p.start)}~${h(p.end)}</small></th>`).join('')}</tr></thead><tbody>${rooms(v).map(([id, name, g]) => `<tr><th>${h(name)}</th>${d.periods.map(p => { const s = at[`${p.no}|${id}`]; return s ? `<td>${p.subjects[g] ? `<small>${h(p.subjects[g])}</small>` : ''}${s.map(q => cell(q, role(q, s))).join('')}</td>` : '<td class="none"></td>'; }).join('')}</tr>`).join('')}</tbody></table>`;
  }
  const where = s => { const d = x.plan.days.find(q => q.id === s.day); return `${nice(d.date)} ${s.no}교시 ${EXTRA.find(([id]) => id === s.room)?.[2] || x.plan.places.find(p => p.id === s.room).name}${{ 정: ' 정감독', 부: ' 부감독' }[role(s, x.seats)] || ''}`; };
  function seat(s, r) {
    const off = held && s.seat !== held.seat ? held.swaps[s.seat] : '';
    return `<button type="button" class="px-seat ${s.who ? '' : 'gap'} ${s.bad ? 'bad' : ''} ${(held ? held.seat === s.seat : s.who && s.who === x.me) ? 'on' : ''} ${off ? 'dim' : ''}" data-seat="${h(s.seat)}" ${off ? `title="${h(off)}" aria-disabled="true"` : ''}>
      ${r ? `<span class="px-role">${r}</span>` : ''}<b>${s.who ? h(s.name) : '빈자리'}</b>${s.pin ? '<span class="ui-pill accent">고정</span>' : ''}${s.bad || s.soft.length ? `<small>${h(s.bad || s.soft.join(', '))}</small>` : ''}</button>`;
  }
  function boardTab() {
    const any = x.seats.some(s => s.who), bad = x.seats.filter(s => s.bad), soft = x.seats.filter(s => s.soft.length), over = x.people.filter(p => p.note);
    if (!x.seats.length) return '<section class="ui-section"><p class="ui-empty">감독할 자리가 없습니다. 「시험 시간」에 날짜와 교시를, 「고사실」에 교실을 넣어 주세요.</p></section>';
    const done = any && x.state !== 'open' && !bad.length;
    return `<section class="ui-section"><h2>${any ? '배정표' : `감독 ${x.seats.length}자리를 선생님 ${x.pool}명에게 나눕니다`}</h2>
      <p>${any ? '이름을 누르면 다른 선생님으로 바꾸거나 두 칸을 맞바꿉니다. 고정한 칸은 다시 배정해도 그대로 있습니다.' : '배정한 뒤에 손으로 바꿀 수 있고, 확정하기 전에는 다른 선생님에게 보이지 않습니다.'}</p>
      ${any ? '' : `<p class="px-share">${share()}</p>`}
      <div class="ui-bar"><button type="button" ${done ? '' : any ? '' : 'class="primary"'} data-px="assign">${any ? '다시 배정하기' : '감독 배정하기'}</button>${any && x.state !== 'open' ? `<button type="button" ${done ? 'class="primary"' : 'disabled'} data-px="confirm">${x.state === 'changed' ? '바뀐 내용으로 다시 확정' : '확정하고 알리기'}</button>` : ''}${x.state !== 'draft' ? '<button type="button" class="ui-danger" data-px="hide">확정 취소</button>' : ''}</div>
      ${x.state === 'changed' ? '<p class="notice">확정한 뒤에 바뀐 내용이 있습니다. 다시 확정하기 전까지 다른 선생님은 전에 확정한 배정표를 봅니다.</p>' : ''}
      ${x.gaps && any ? `<p class="ui-status bad">맡을 수 있는 선생님이 모자라거나 비워 둔 자리가 ${x.gaps}곳 있습니다. 억지로 채우지 않았습니다.</p>` : ''}
      ${held ? `<div class="ui-bar px-held"><span><b>${h(held.name || '빈자리')}</b> ${h(held.where)} 자리와 맞바꿀 칸을 누르세요. 흐린 칸은 바꿀 수 없습니다.</span><button type="button" data-px="unhold">그만두기</button></div>` : ''}
      ${x.plan.days.map(d => `<h3>${h(nice(d.date))}</h3><div class="ui-scroll">${table({ ...x.plan, seats: x.seats }, d, seat)}</div>`).join('')}</section>
      ${any ? `<section class="ui-section"><h2>지키지 못한 것</h2>${bad.length || soft.length || over.length ? `<ul class="ui-rows">${bad.map(s => [s, s.bad, '바꿔야 함', 'bad']).concat(soft.map(s => [s, s.soft.join(', '), '기준 어김', 'warn'])).map(([s, why, t, c]) => `<li class="ui-row"><span class="ui-pill ${c}">${t}</span><div><b>${h(s.name)}</b><small>${h(where(s))}: ${h(why)}</small></div><button type="button" data-seat="${h(s.seat)}">바꾸기</button></li>`).join('')}
        ${over.map(p => `<li class="ui-row"><span class="ui-pill">누적 많음</span><div><b>${h(p.name)}</b><small>${h(p.note)}</small></div></li>`).join('')}</ul>` : '<p class="ui-empty">모든 기준을 지켰습니다.</p>'}</section>` : ''}`;
  }
  const duty = d => `${nice(d.date).replace(/월 /, '/').replace(/일\(.*/, '')} ${d.no}교시 ${d.place}`;
  function peopleTab() {
    const rows = x.people.filter(p => p.in || p.count).sort((a, b) => b.total - a.total || a.name.localeCompare(b.name, 'ko'));
    return `<section class="ui-section"><h2>교사별</h2><p>누적은 ${h(nice(x.since))}부터 확정한 시험과 엑셀로 넣은 시간을 더한 것입니다.</p><div class="ui-scroll"><table class="ui-table"><thead><tr><th>선생님</th><th class="num">이번 횟수</th><th class="num">이번(분)</th><th class="num">지난 누적(분)</th><th class="num">합계(분)</th><th>맡은 감독</th></tr></thead><tbody>
      ${rows.map(p => `<tr><td>${h(p.name)}</td><td class="num">${p.count}</td><td class="num">${p.minutes}</td><td class="num">${p.before}</td><td class="num">${p.total}</td><td>${p.duties.map(d => h(duty(d))).join(', ')}</td></tr>`).join('')}</tbody></table></div></section>`;
  }
  // 확정한 배정표: 로그인한 선생님 모두
  const plain = (s, r) => `<span class="px-seat ${s.name ? '' : 'gap'} ${s.mine ? 'on' : ''}">${r ? `<span class="px-role">${r}</span>` : ''}<b>${s.name ? h(s.name) : '빈자리'}</b></span>`;
  function shownView() {
    const mine = x.seats.filter(s => s.mine).length;
    return `<section class="ui-section"><h2>${h(x.name)}</h2><p>${mine ? `내가 맡은 감독은 ${mine}번입니다. 배정표에서 파랗게 보입니다.` : '이 시험에서 내가 맡은 감독은 없습니다.'}</p>
      ${x.days.map(d => `<h3>${h(nice(d.date))}</h3><div class="ui-scroll">${table(x, d, plain)}</div>`).join('')}</section>
      <section class="ui-section"><h2>교사별</h2><div class="ui-scroll"><table class="ui-table"><thead><tr><th>선생님</th><th class="num">횟수</th><th>맡은 감독</th></tr></thead><tbody>${x.people.map(p => `<tr><td>${h(p.name)}</td><td class="num">${p.count}</td><td>${p.duties.map(d => h(duty(d))).join(', ')}</td></tr>`).join('')}</tbody></table></div></section>`;
  }

  // ---------------------------------------------------------------- 한 자리 바꾸기
  const seatSay = (t, bad) => { el('psSay').textContent = t || ''; el('psSay').classList.toggle('bad', !!bad); };
  async function pick(key) {
    const s = x.seats.find(q => q.seat === key); picked = { s, people: [] };
    el('psTitle').textContent = where(s); el('psNow').textContent = s.who ? `지금 ${s.name} 선생님` : '지금 빈자리입니다';
    el('psBar').innerHTML = `<button type="button" data-ps="swap">맞바꿀 칸 고르기</button>${s.who ? `<button type="button" data-ps="pin">${s.pin ? '고정 풀기' : '이 칸 고정'}</button>${s.pin ? '' : '<button type="button" class="ui-danger" data-ps="clear">자리 비우기</button>'}` : ''}`;
    el('psFind').value = ''; el('psList').innerHTML = ''; seatSay(s.pin ? '고정한 칸입니다. 바꾸려면 고정을 먼저 풀어 주세요.' : '');
    el('psBar').querySelector('[data-ps=swap]').disabled = s.pin;
    el('pxSeat').showModal(); if (s.pin) return;
    try { const o = await get(`options?id=${encodeURIComponent(x.id)}&seat=${encodeURIComponent(key)}`); if (picked?.s !== s) return; picked = { s, ...o }; people(); } catch (e) { seatSay(e.message, true); }
  }
  function people() {
    const q = el('psFind').value.trim().toLowerCase();
    el('psList').innerHTML = picked.people.filter(p => !q || `${p.name} ${p.dept}`.toLowerCase().includes(q)).map(p => `<button type="button" data-who="${h(p.id)}" ${p.why ? 'disabled' : ''}><b>${h(p.name)}</b><small>${h(p.dept)}</small><span>누적 ${p.total}분</span>
      <small class="why">${h(p.why || [p.from && `${p.from} 감독과 자리를 바꿈`, ...p.soft].filter(Boolean).join(', '))}</small></button>`).join('') || '<p class="ui-empty">찾는 선생님이 없습니다.</p>';
  }
  el('psFind').oninput = people;
  el('psClose').onclick = () => el('pxSeat').close();
  el('pxSeat').addEventListener('close', () => { picked = null; });
  el('pxSeat').addEventListener('click', e => {
    const b = e.target.closest('[data-who],[data-ps]'); if (!b || !picked) return;
    const { s, swaps } = picked;
    if (b.dataset.ps === 'swap') { if (!swaps) return; held = { seat: s.seat, name: s.name, where: where(s), swaps }; el('pxSeat').close(); tab = 'board'; draw(); ui.body.querySelector('.px-held').scrollIntoView({ block: 'center' }); return; }
    el('pxSeat').close();
    if (b.dataset.ps === 'pin') send('pin', { seat: s.seat, pin: !s.pin }); else send('put', { seat: s.seat, who: b.dataset.ps === 'clear' ? '' : b.dataset.who });
  });

  // ---------------------------------------------------------------- 누르기와 적기
  function press(b) {
    const d = b.dataset, i = +d.i;
    switch (d.px) {
      case 'back': return back();
      case 'new': return newExam();
      case 'print': return window.print();
      case 'day': plan.days.push({ id: 'd' + Math.random().toString(36).slice(2, 10), date: nextDay(), periods: structuredClone(plan.days.at(-1)?.periods.map(p => ({ ...p, subjects: {} })) || [blank(0), blank(1), blank(2)]) }); break;
      case 'day-del': plan.days.splice(i, 1); break;
      case 'period': { const ps = plan.days[i].periods, no = Math.max(0, ...ps.map(p => p.no)) + 1; if (no > 12) return; ps.push({ ...blank(no - 1), halls: ps.at(-1)?.halls ?? 1 }); break; }
      case 'period-del': plan.days[i].periods.splice(+d.p, 1); break;
      case 'grade': {
        const mine = list.classes.filter(c => c.startsWith(d.g + '-')), have = new Set(plan.places.map(p => p.cls));
        plan.places = d.on ? plan.places.filter(p => !mine.includes(p.cls)) : [...plan.places, ...mine.filter(c => !have.has(c)).map(room)].sort((a, b) => (a.cls ? 0 : 1) - (b.cls ? 0 : 1) || a.cls.localeCompare(b.cls, 'ko', { numeric: true })); break;
      }
      case 'place': { let n = 1; while (plan.places.some(p => p.name === `별도 고사실 ${n}`)) n++; plan.places.push({ name: `별도 고사실 ${n}`, cls: '', grade: 0, need: 1 }); break; }
      case 'place-del': plan.places.splice(i, 1); break;
      case 'limit-del': delete plan.limits[d.id]; break;
      case 'off-del': plan.off.splice(i, 1); break;
      case 'unhold': held = null; return draw();
      case 'assign': if (x.seats.some(s => s.who && !s.pin) && !confirm('고정하지 않은 칸을 모두 새로 배정합니다. 손으로 바꾼 칸도 고정하지 않았으면 바뀝니다.')) return; return assign();
      case 'confirm': return settle();
      case 'hide': if (confirm('확정을 취소할까요?\n배정표가 다른 선생님에게 보이지 않고, 맡았던 선생님들에게 알림이 갑니다. 초안은 남습니다.')) send('hide').then(() => x?.state === 'draft' && toast('확정을 취소했습니다.')); return;
      case 'before': return el('pxFile').click();
      case 'before-clear': if (confirm('엑셀로 넣은 지난 누적을 모두 지울까요?')) past({ clear: true }); return;
      default: return;
    }
    dirty = true; draw();
  }
  const room = c => ({ name: c, cls: c, grade: +c.split('-')[0], need: 1 });
  const assign = () => { ui.say('감독을 배정하는 중입니다. 10초 안에 끝납니다.'); return run(async () => { ui.say('감독을 배정하는 중입니다. 10초 안에 끝납니다.'); await store(); take(await post('assign', { id: x.id, rev: x.rev })); tab = 'board'; ui.say(''); }); };
  const settle = () => {
    const who = x.state === 'changed' ? '감독이 바뀐 선생님에게만' : '감독을 맡은 선생님에게';
    if (!confirm(`${x.gaps ? `빈자리가 ${x.gaps}곳 있습니다. 그대로 확정할까요?` : '이 배정표로 확정할까요?'}\n로그인한 선생님 모두가 볼 수 있고, ${who} 알림이 갑니다.`)) return;
    run(async () => { const out = await post('confirm', { id: x.id, rev: x.rev, gaps: x.gaps > 0 }); take(out); toast(`확정했습니다. ${out.told ? `${out.told}명에게 알렸습니다.` : '새로 알릴 선생님은 없습니다.'}`); refresh(); });
  };
  const past = data => run(async () => { await store(); const out = await post('before', data); list = await get('list'); take(await get('exam?id=' + x.id)); toast(data.clear ? '지난 누적을 지웠습니다.' : `${out.count}명의 지난 누적을 넣었습니다.`); });

  ui.actions.addEventListener('click', e => { const b = e.target.closest('[data-px]'); if (b) press(b); });
  ui.body.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.px) press(b);
    else if (b.dataset.exam) openExam(b.dataset.exam);
    else if (b.dataset.drop) {
      const ex = list.exams.find(q => q.id === b.dataset.drop);
      if (confirm(`「${ex.name}」을 지울까요?\n${ex.state === 'draft' ? '배정한 내용도 함께 지워집니다.' : '확정한 배정표가 사라지고, 이 시험의 감독 시간이 누적에서 빠집니다. 앞으로 감독이 있던 선생님에게는 알림이 갑니다.'}`)) run(async () => { const now = await get('exam?id=' + ex.id); list.exams = (await post('delete', { id: ex.id, rev: now.rev })).exams; refresh(); });
    } else if (b.dataset.tab) { const to = b.dataset.tab; if (dirty) run(async () => { await store(); tab = to; }); else { tab = to; held = null; draw(); } if (b.classList.contains('primary')) window.scrollTo(0, 0); }
    else if ('save' in b.dataset) run(async () => { await store(); toast('저장했습니다.'); });
    else if (b.dataset.seat) {
      if (!held) return pick(b.dataset.seat);
      const why = held.swaps[b.dataset.seat], from = held.seat;
      if (from === b.dataset.seat) { held = null; draw(); } else if (why) ui.say(`바꿀 수 없습니다. ${why}.`, true); else send('swap', { seat: from, other: b.dataset.seat });
    }
  });
  function typed(t) {
    const d = t.dataset, v = t.type === 'number' ? Math.round(+t.value) || 0 : t.value;
    if ('title' in d) x.name = v;
    else if (d.place) { const p = plan.places[+d.place]; p[d.k] = d.k === 'grade' ? +v : v; if (d.k === 'grade' && p.cls && +p.cls.split('-')[0] !== +v) p.cls = ''; }
    else if (d.p) { const p = plan.days[+d.day].periods[+d.p]; if (d.g) p.subjects[d.g] = v; else p[d.k] = v; }
    else if (d.rule) plan.rules[d.rule] = t.type === 'checkbox' ? t.checked : v;
    else if (d.weight) { plan.rules.weights = { ...plan.rules.weights, [d.weight]: v }; el('pxShare').innerHTML = share(); }
    else if (d.in) plan.who[d.in] = t.checked;
    else return false;
    touch(); return true;
  }
  ui.body.addEventListener('input', e => { typed(e.target); });
  ui.body.addEventListener('change', async e => {
    const t = e.target;
    if (t.id === 'pxFile') { const file = t.files[0]; t.value = ''; if (file) past({ file: await readFile(file) }); }
    else if (t.id === 'pxNeedAll' && t.value !== '') { plan.places.forEach(p => { p.need = +t.value; }); dirty = true; draw(); }
    else if (t.dataset.day && !t.dataset.p && t.value) { plan.days[+t.dataset.day].date = t.value; dirty = true; draw(); }
  });
  ui.body.addEventListener('submit', e => {
    if (e.target.id === 'pxLimit') {
      e.preventDefault(); const f = e.target, max = +f.max.value || 0, sub = f.sub.checked, id = f.who.value;
      if (!max && !sub) return ui.say('많아도 몇 교시인지 적거나 「정감독 빼기」를 고르세요.', true);
      const was = plan.limits[id];
      return void run(async () => { plan.limits[id] = { max, sub }; dirty = true; try { await store(); } catch (err) { if (was) plan.limits[id] = was; else delete plan.limits[id]; throw err; } });
    }
    if (e.target.id !== 'pxOff') return;
    e.preventDefault(); const f = e.target, [d, no] = f.when.value.split('|');
    run(async () => { plan.off.push({ who: f.who.value, day: d, no: +no, note: f.note.value }); dirty = true; try { await store(); } catch (err) { plan.off.pop(); throw err; } });
  });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && held && ui.isOpen() && !document.querySelector('dialog:modal')) { held = null; draw(); } });

  // ---------------------------------------------------------------- 새 시험
  function newExam() {
    el('pnForm').reset(); el('pnSay').textContent = '';
    el('pnEventBox').hidden = !list.events.length;
    el('pnEvent').innerHTML = '<option value="">직접 적기</option>' + list.events.map((e, i) => `<option value="${i}">${h(e.title)} (${h(nice(e.start))}${e.end !== e.start ? ` ~ ${h(nice(e.end))}` : ''})</option>`).join('');
    el('pnFrom').innerHTML = '<option value="">학급에서 새로</option>' + list.exams.map(e => `<option value="${h(e.id)}">${h(e.name)}에서 가져오기</option>`).join('');
    el('pxNew').showModal();
  }
  el('pnCancel').onclick = () => el('pxNew').close();
  el('pnEvent').onchange = () => { const e = list.events[el('pnEvent').value]; if (e) { el('pnName').value = e.title.slice(0, 40); el('pnFirst').value = e.start; el('pnLast').value = e.end; } };
  el('pnFirst').onchange = () => { if (!el('pnLast').value || el('pnLast').value < el('pnFirst').value) el('pnLast').value = el('pnFirst').value; };
  el('pnForm').onsubmit = async e => {
    e.preventDefault();
    const days = [], last = el('pnLast').value, d = day(el('pnFirst').value), periods = [...Array(+el('pnCount').value)].map((_, k) => blank(k));
    if (last < el('pnFirst').value) { el('pnSay').textContent = '마지막 날은 첫날보다 뒤여야 합니다.'; return; }
    for (; ymd(d) <= last && days.length < 11; d.setDate(d.getDate() + 1)) if (d.getDay() % 6 || last === el('pnFirst').value) days.push({ date: ymd(d), periods });
    if (!days.length || days.length > 10) { el('pnSay').textContent = days.length ? '한 시험은 10일까지 둘 수 있습니다.' : '고른 날이 모두 주말입니다.'; return; }
    const from = el('pnFrom').value, b = el('pnForm').querySelector('.primary'); b.disabled = true;
    try { take(await post('create', { name: el('pnName').value, days, ...(from ? { from } : { places: list.classes.slice(0, 120).map(room) }) })); tab = 'days'; el('pxNew').close(); ui.say(''); draw(); window.scrollTo(0, 0); }
    catch (err) { el('pnSay').textContent = err.message; } finally { b.disabled = false; }
  };

  // ---------------------------------------------------------------- 인쇄(A4): 날마다 한 쪽, 마지막에 교사별
  function endPrint() { el('pxPrint')?.remove(); el('pxPage')?.remove(); body.classList.remove('px-printing'); }
  window.addEventListener('beforeprint', () => {
    endPrint(); if (!ui.isOpen() || !x) return;
    const v = x.draft ? { ...x.plan, name: x.name, seats: x.seats } : x, name = s => `<span>${s.name ? h(s.name) : '(빈자리)'}</span>`;
    const wide = v.days.some(d => d.periods.length > 5), title = `${h(v.name)} 감독 배정${x.draft && x.state !== 'open' ? ' (초안)' : ''}`, who = x.people.filter(p => p.count);
    document.head.insertAdjacentHTML('beforeend', `<style id="pxPage">@page{size:A4 ${wide ? 'landscape' : 'portrait'};margin:10mm}</style>`);
    body.insertAdjacentHTML('beforeend', `<div id="pxPrint">${v.days.map(d => `<section><h1>${title}</h1><h2>${h(nice(d.date))}</h2>${table(v, d, name)}</section>`).join('')}
      <section><h1>${title}</h1><h2>교사별</h2><table class="px-board px-by"><thead><tr><th>선생님</th><th>횟수</th><th>맡은 감독</th></tr></thead><tbody>${who.map(p => `<tr><th>${h(p.name)}</th><td>${p.count}</td><td class="px-list">${p.duties.map(d => h(duty(d))).join(', ')}</td></tr>`).join('')}</tbody></table></section></div>`);
    body.classList.add('px-printing');
  });
  window.addEventListener('afterprint', endPrint);

  // ---------------------------------------------------------------- 홈: 다가오는 내 감독
  const card = document.createElement('section'); card.className = 'hm-card'; card.id = 'hmProctor'; card.dataset.feature = 'proctor'; card.hidden = true;
  el('hmToday').after(card);
  async function refresh() {
    let mine = []; if (usable()) try { mine = (await get('mine')).duties; } catch { /* 다음에 다시 묻습니다 */ }
    card.hidden = !mine.length; if (!mine.length) return;
    card.innerHTML = `<h2>내 시험 감독${mine.length > 4 ? `<small>모두 ${mine.length}번</small>` : ''}<span class="ui-fill"></span><button type="button" class="ui-link" data-px-open="${h(mine[0].exam)}">배정표</button></h2><ul class="hm-lessons">${mine.slice(0, 4).map(d => `<li><span>${h(nice(d.date).split('(')[0])}</span><span><b>${h(d.place)}</b> ${h(d.start)}~${h(d.end)}<small class="bk-when">${h(nice(d.date).match(/\((.)\)/)?.[1] || '')}요일 ${d.no}교시 · ${h(d.name)}</small></span></li>`).join('')}</ul>`;
  }
  card.onclick = e => { const b = e.target.closest('[data-px-open]'); if (b) open(b.dataset.pxOpen); };
  let was = '';
  const watch = () => {
    const now = `${signed()}|${body.classList.contains('is-admin')}|${body.classList.contains('no-proctor')}`; if (now === was) return;
    was = now; if (!signed()) forget(); refresh();
  };
  function forget() { list = x = plan = held = null; dirty = false; for (const id of ['pxNew', 'pxSeat']) el(id).close(); ui.body.innerHTML = ''; ui.actions.innerHTML = ''; }
  new MutationObserver(watch).observe(body, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('campus-staff-session', () => { forget(); refresh(); if (ui.isOpen()) load(); });
  window.addEventListener('beforeunload', e => { if (dirty) e.preventDefault(); });
  setTimeout(watch, 1500); setInterval(() => { if (!document.hidden) refresh(); }, 10 * 60 * 1000);

  const load = () => run(async () => { try { list = await get('list'); } catch (e) { list = { canManage: false, exams: [] }; throw e; } });
  async function open(id) {
    ui.dialog.showModal();
    if (dirty) return draw();
    x = null; draw(); await load();
    if (id && list?.exams.some(e => e.id === id)) await openExam(id);
  }
  return { open, usable };
})();
