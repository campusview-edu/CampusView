'use strict';
// 시간표 자동 만들기: 준비물 → 편제표(curriculum.js) → 시수표 → 조건 → 만들기 → 손으로 다듬기 → 시간표 초안. 배치는 server/maker.py가 합니다.
// 관리자와 시간표 담당 선생님에게만 메뉴가 보입니다.
(function () {
  const { h, el, call, readFile } = window.CampusUI;
  const DAY = ['월', '화', '수', '목', '금', '토'];
  const STEPS = [['prep', '준비물'], ['cur', '편제표'], ['rows', '시수표'], ['rules', '조건'], ['run', '만들기'], ['result', '다듬기'], ['confirm', '확정']];
  let data = null, step = '', plan = null, dirty = false, seconds = 20, view = '', held = null, options = [], timer = 0;

  const ui = window.CampusUI.addScreen('maker', '시간표 만들기', '시수표와 조건을 넣으면 선생님·학급·특별실이 겹치지 않는 시간표를 짭니다.', () => open());
  const range = n => Array.from({ length: n }, (_, i) => i);
  const take = out => { data = { ...data, ...out }; if (out.plan) { plan = structuredClone(out.plan); dirty = false; } draw(); if (data.run?.running) watch(); };
  const post = (action, body) => ui.act(async () => take(await call('/api/maker/' + action, body || {})));
  const savePlan = async () => { if (dirty) take(await call('/api/maker/save', { plan })); };
  const CU = window.CampusCurriculum, tools = { ui, call, take, save: savePlan, data: () => data, plan: () => plan, dirty: () => { dirty = true; }, draw, go: to => { step = to; draw(); window.scrollTo(0, 0); } };
  const touch = () => { dirty = true; ui.body.querySelectorAll('[data-save]').forEach(b => { b.disabled = false; }); };

  function draw() {
    if (!data) { ui.body.innerHTML = '<section class="ui-section"><p class="ui-empty">불러오는 중입니다.</p></section>'; return; }
    const top = ui.body.querySelector('.ui-scroll')?.scrollTop || 0;
    const at = state();
    if (!step) step = plan.rows.length ? (data.result ? 'result' : 'rows') : 'prep';
    ui.body.innerHTML = `<ol class="mk-steps">${STEPS.map(([k, t], i) => `<li class="${at[k][0] ? 'done' : ''}"><button type="button" data-step="${k}" ${k === step ? 'aria-current="step"' : ''}><i>${at[k][0] ? '✓' : i + 1}</i><b>${t}</b><small>${h(at[k][1])}</small></button></li>`).join('')}</ol>
      ${({ prep: prepStep, cur: () => CU.step(data), rows: rowsStep, rules: rulesStep, run: runStep, result: resultStep, confirm: confirmStep })[step]()}`;
    const box = ui.body.querySelector('.ui-scroll'); if (box) box.scrollTop = top;
  }
  // 단계마다 [끝났는지, 지금 상태 한 줄]
  function state() {
    const r = data.result, n = plan.rows.length, ready = data.ready, real = ready.staff - ready.sampleStaff;
    return {
      prep: [real > 0 && n > 0, real > 0 ? (n ? '꼭 필요한 것 있음' : '시수표가 필요함') : '교직원 명렬 확인'],
      cur: [data.curriculum.grades.length > 0, data.curriculum.grades.length ? data.curriculum.grades.map(g => g.grade).join('·') + '학년 읽음' : '올리면 자동 대조'],
      rows: [n > 0 && !data.errors.length, n ? `${n}줄, 주 ${plan.rows.reduce((a, x) => a + x.hours, 0)}시간` : '아직 없음'],
      rules: [n > 0 && !data.errors.length, data.errors.length ? `고칠 것 ${data.errors.length}건` : `비우는 시간 ${plan.rules.off.length}개`],
      run: [!!r, data.run?.running ? '만드는 중' : r ? '만든 시간표 있음' : '아직 안 만듦'],
      result: [!!r && !r.missing.length, !r ? '만든 뒤에' : r.missing.length ? `${r.missing.length}개 자리 못 찾음` : '모두 배치'],
      confirm: [false, data.hasDraft ? '확정할 초안 있음' : '마지막 단계'],
    };
  }

  // ---------------------------------------------------------------- 준비물
  const isBoss = () => document.body.classList.contains('is-admin'), manages = () => !!window.CampusTimetable.data()?.canManage;
  const may = go => (go === 'staff' ? isBoss() : go === 'timetable' ? manages() : true);
  const NEED = { must: ['꼭 필요', 'warn'], some: ['있으면', ''] };
  function prepStep() {
    const r = data.ready, real = r.staff - r.sampleStaff, days = r.periods.map(g => `${g.grade}학년 ${g.days.map((n, i) => DAY[i] + n).join(' ')}`).join(' · '), blocks = new Set(plan.rows.filter(x => x.group).map(x => x.group)).size;
    const list = [
      ['must', '교직원 명렬', real > 0, real > 0 ? `${real}명 등록${r.noSubject ? `, 담당 과목이 빈 사람 ${r.noSubject}명` : ''}` : r.sampleStaff ? '가상의 샘플 선생님만 있습니다' : '등록된 선생님이 없습니다',
        '이름, 부서, 담당 과목', '학교에 있는 교직원 명단', '선생님을 알아보고, 부서별로 비우는 시간을 정합니다', '명렬 열기', 'staff'],
      ['must', '교사별 수업 시수표', plan.rows.length > 0, plan.rows.length ? `${plan.rows.length}줄 넣음` : '아직 없습니다',
        '학급, 과목, 담당 교사, 주당 시수(연강, 선택군)', '교무부의 수업 배정표. 엑셀 양식에 옮겨 적거나, 전에 확정한 시간표에서 불러옵니다', '이것으로 수업을 하나씩 만듭니다. 편제표를 올리면 교사 칸만 남기고 채워 줍니다', '시수표 넣기', 'rows'],
      ['must', '일과표', r.periods.length > 0, days || '학급이 없어 아직 보여 드릴 수 없습니다',
        '학년·요일별 교시 수(8교시가 있는 학년 포함), 점심이 몇 교시 뒤인지', '학교 일과 운영 계획', '수업을 넣을 수 있는 칸을 정합니다. 지금 설정이 맞는지 꼭 확인하세요', '교시 수 고치기', 'timetable'],
      ['some', '교육과정 편제표', data.curriculum.grades.length > 0, data.curriculum.grades.length ? `${data.curriculum.grades.map(g => g.grade).join('·')}학년 읽음` : '',
        '학년별 과목과 학점, 선택 과목(택3 같은 표시)', '교육과정부의 학교 교육과정 편제표 엑셀', '시수표의 학급·과목·시수를 채워 주고, 다 적은 뒤에는 빠진 과목과 다른 시수를 찾아 줍니다', '편제표 올리기', 'cur'],
      ['some', '선택과목 편성표', blocks > 0, blocks ? `선택군 ${blocks}개` : '',
        '같은 시간에 함께 여는 선택 과목과 듣는 학급', '선택과목 수강 신청 결과', '과목마다 신청 인원을 적으면 분반 수를 정해 과목군에 나눕니다', '선택 과목 묶기', data.curriculum.pools.length ? 'cur' : 'rows'],
      ['some', '특별실 사용 과목', r.roomRules > 0, r.roomRules ? `과목별 교실 ${r.roomRules}개` : '',
        '과학실·음악실·체육관처럼 정해진 교실을 쓰는 과목', '특별실 배치표', '같은 특별실을 두 반이 동시에 쓰지 않게 합니다', '과목별 교실 정하기', 'timetable'],
      ['some', '창체·동아리 시간', plan.fixed.length > 0, plan.fixed.length ? `${plan.fixed.length}개 정함` : '',
        '요일과 교시, 대상 학년', '창의적 체험활동 계획', '그 시간에는 수업을 넣지 않습니다', '조건에 적기', 'rules'],
      ['some', '수업을 못 하는 시간', plan.rules.off.length > 0, plan.rules.off.length ? `${plan.rules.off.length}개 정함` : '',
        '시간강사·순회교사가 오지 않는 날, 교과협의회, 부장회의', '강사 계약서, 협의회 일정', '그 선생님이나 부서의 수업을 비웁니다', '조건에 적기', 'rules'],
    ];
    return `<section class="ui-section"><h2>먼저 이 서류를 모아 주세요</h2><p>「꼭 필요」부터 준비하면 됩니다. 나머지는 해당하는 학교만 있으면 되고, 나중에 더해도 됩니다.</p>
      <ul class="mk-need">${list.map(([kind, name, ok, now, what, where, use, button, go]) => `<li><span class="ui-pill ${ok ? 'good' : NEED[kind][1]}">${ok ? '준비됨' : NEED[kind][0]}</span>
        <div><b>${name}</b>${now ? `<p>${h(now)}</p>` : ''}<dl><dt>들어갈 내용</dt><dd>${what}</dd><dt>어디에 있나요</dt><dd>${where}</dd><dt>어디에 쓰나요</dt><dd>${use}</dd></dl></div>
        ${may(go) ? `<button type="button" data-go="${go}">${button}</button>` : `<small class="ui-note">${go === 'staff' ? '관리자' : '시간표 담당'}에게 부탁하세요</small>`}</li>`).join('')}</ul>
      <div class="ui-bar end"><button type="button" class="primary" data-step="cur">다음: 편제표</button></div></section>`;
  }
  // ---------------------------------------------------------------- 확정
  function confirmStep() {
    const r = data.result, ok = r && !r.missing.length;
    return `<section class="ui-section"><h2>초안으로 보내고 확정하기</h2><p>만든 시간표는 확정하기 전까지 선생님들에게 보이지 않습니다.</p>
      <ol class="tray-steps"><li class="${data.hasDraft ? 'done' : ''}"><h3>시간표 초안으로 보내기</h3><p>${!r ? '아직 만든 시간표가 없습니다.' : ok ? '만든 시간표를 시간표 [관리] 탭에 초안으로 넣습니다. 여러 번 보내면 마지막 것이 남습니다.' : `자리를 찾지 못한 수업 ${r.missing.length}개를 먼저 넣어 주세요.`}</p>
          <div class="ui-bar">${ok ? `<button type="button" ${data.hasDraft ? '' : 'class="primary"'} data-do="draft">${data.hasDraft ? '초안 다시 보내기' : '초안으로 보내기'}</button>` : `<button type="button" class="primary" data-step="${r ? 'result' : 'run'}">${r ? '다듬으러 가기' : '만들러 가기'}</button>`}</div></li>
        <li><h3>[관리] 탭에서 확인하고 확정하기</h3><p>겹치는 수업과 달라진 칸을 보고, 쓰기 시작할 날(기준일)을 정해 확정합니다. 앞날로 정하면 예약되어 그날 저절로 바뀝니다. 확정하거나 예약하면 수업이 달라진 선생님에게 알림이 갑니다.</p>
          <div class="ui-bar">${manages() ? `<button type="button" ${data.hasDraft ? 'class="primary"' : 'disabled'} data-go="timetable">확인하고 확정하러 가기</button>` : '<span>확정은 관리자나 시간표 담당 선생님이 합니다. 초안을 보낸 뒤 알려 주세요.</span>'}</div></li>
        <li><h3>NEIS에 입력하기</h3><p>NEIS에는 자동으로 들어가지 않습니다. 확정한 시간표를 엑셀로 내려받아 보면서 입력하세요.</p></li></ol></section>`;
  }

  const saveBar = next => `<div class="ui-bar end"><button type="button" data-save ${dirty ? '' : 'disabled'}>저장</button><button type="button" class="primary" data-next="${next}">저장하고 다음</button></div>`;
  const list = (title, items, bad) => items.length ? `<p class="ui-status ${bad ? 'bad' : ''}"><b>${title}</b><br>${items.slice(0, 12).map(h).join('<br>')}${items.length > 12 ? `<br>외 ${items.length - 12}건` : ''}</p>` : '';

  // ---------------------------------------------------------------- 1. 시수표
  const cell = (i, k, v, extra = '') => `<td><input data-row="${i}" data-k="${k}" value="${h(v)}" ${extra}></td>`;
  function rowsStep() {
    const total = plan.rows.reduce((n, r) => n + r.hours, 0);
    return `<section class="ui-section"><h2>누가 어느 반을 몇 시간 가르치나요 <small>${plan.rows.length}줄, 주 ${total}시간</small></h2>
      <div class="ui-bar">${data.hasCurrent ? '<button type="button" data-do="current">지금 시간표에서 불러오기</button>' : ''}<a class="ui-button" href="/api/maker/template.xlsx" download>엑셀 양식 내려받기</a>
        <span class="ui-fill"></span><button type="button" data-do="add">줄 더하기</button></div>
      <div class="ui-drop" data-kind="엑셀(.xlsx)"><button type="button" data-do="pick">채운 엑셀 올리기</button><input type="file" id="mkFile" accept=".xlsx" hidden></div>
      <p class="ui-note">학급은 1-1 또는 1-1·1-2처럼 적습니다. 연강은 이어서 하는 시간 수(보통 1)이고, 선택군은 같은 시간에 함께 여는 선택 과목끼리 같은 이름(A, B1, 가)을 적습니다. 한 과목을 두 선생님이 나눠 맡으면 줄을 나눠 시수를 2와 1처럼 적습니다.</p>
      ${list('불러온 시수표에서 확인해 주세요', data.notes || [])}
      ${plan.rows.length ? `<div class="ui-scroll"><table class="ui-table mk-rows"><thead><tr><th>학급</th><th>과목</th><th>교사</th><th>주당 시수</th><th>연강</th><th>선택군</th><th></th></tr></thead><tbody>${plan.rows.map((r, i) =>
        `<tr>${cell(i, 'classes', r.classes.join('·'), 'aria-label="학급"')}${cell(i, 'subject', r.subject, 'maxlength="40" aria-label="과목"')}${cell(i, 'teacher', r.teacher, 'maxlength="20" list="mkTeachers" aria-label="교사"')}${cell(i, 'hours', r.hours, 'type="number" min="1" max="20" aria-label="주당 시수"')}${cell(i, 'run', r.run, 'type="number" min="1" max="4" aria-label="연강"')}${cell(i, 'group', r.group, 'maxlength="2" aria-label="선택군"')}<td><button type="button" class="ui-danger" data-del="${i}" aria-label="${i + 1}번째 줄 지우기">지우기</button></td></tr>`).join('')}</tbody></table></div>` : '<p class="ui-empty">아직 시수표가 없습니다. 위에서 불러오거나 올리거나 직접 적어 주세요.</p>'}
      <datalist id="mkTeachers">${data.teachers.map(t => `<option value="${h(t.name ?? t)}">`).join('')}</datalist>
      ${saveBar('rules')}</section>${CU.check(data)}${plan.rows.length ? CU.collect(data) : ''}${plan.rows.length ? `<section class="ui-section"><h2>학급별 합계</h2>
        <p>마지막으로 저장한 시수표 기준입니다. 수업이 넣을 수 있는 칸보다 많으면 만들 수 없고, 적으면 빈 시간이 생깁니다.</p>
        <div class="ui-scroll"><table class="ui-table"><thead><tr><th>학급</th><th class="num">주당 수업</th><th class="num">넣을 수 있는 칸</th><th>확인</th></tr></thead><tbody>${data.classHours.map(c => `<tr><td>${h(c.cls)}</td><td class="num">${c.hours}</td><td class="num">${c.room}</td><td>${c.hours > c.room ? `<span class="ui-pill bad">${c.hours - c.room}시간 많음</span>` : c.hours < c.room ? `<span class="ui-pill warn">${c.room - c.hours}시간 빔</span>` : '<span class="ui-pill good">꼭 맞음</span>'}</td></tr>`).join('')}</tbody></table></div></section>` : ''}`;
  }
  // ---------------------------------------------------------------- 2. 조건
  function rulesStep() {
    const r = plan.rules, days = range(data.days), perDay = p => Array.isArray(data.periods) ? Math.max(...data.periods.flat()) : p;
    const max = perDay(data.periods), who = o => (o.type === 'all' ? '모든 선생님' : o.type === 'dept' ? `${o.who} 부서` : `${o.who} 선생님`);
    const at = o => `${DAY[o.day]}요일 ${o.period ? o.period + '교시' : '하루 종일'}`;
    const daySel = `<select name="day" aria-label="요일">${days.map(d => `<option value="${d}">${DAY[d]}요일</option>`).join('')}</select>`;
    const perSel = all => `<select name="period" aria-label="교시">${all ? '<option value="0">하루 종일</option>' : ''}${range(max).map(p => `<option>${p + 1}</option>`).join('')}</select>`;
    return `<section class="ui-section"><h2>선생님 하루</h2><div class="ui-fields"><label class="ui-field">하루 수업은 많아도<input type="number" inputmode="numeric" min="1" max="12" data-rule="maxDay" value="${r.maxDay}"></label>
        <label class="ui-field">이어서 하는 수업은 되도록<input type="number" inputmode="numeric" min="1" max="12" data-rule="maxRun" value="${r.maxRun}"></label>
        <label class="ui-field">점심은 몇 교시 뒤인가요<input type="number" inputmode="numeric" min="0" max="12" data-rule="lunchAfter" value="${r.lunchAfter}"></label></div>
        <div class="ui-checks"><label><input type="checkbox" data-rule="useRooms" ${r.useRooms ? 'checked' : ''}>교과교실 규칙을 지켜 같은 특별실을 동시에 쓰지 않게 하기</label></div></section>
      <section class="ui-section"><h2>수업을 비우는 시간</h2><p>교과협의회, 부장회의, 시간강사 출근하지 않는 날처럼 수업을 넣지 않을 시간입니다.</p>
        ${r.off.length ? `<ul class="ui-rows">${r.off.map((o, i) => `<li class="ui-row wide"><div><b>${h(who(o))}</b><small>${at(o)}</small></div><div class="ui-row-actions"><button type="button" class="ui-danger" data-off="${i}">지우기</button></div></li>`).join('')}</ul>` : ''}
        <form class="ui-bar" id="mkOff"><select name="who" aria-label="누구"><option value="all:">모든 선생님</option>${data.depts.length ? `<optgroup label="부서">${data.depts.map(d => `<option value="dept:${h(d)}">${h(d)}</option>`).join('')}</optgroup>` : ''}<optgroup label="선생님">${[...new Set(plan.rows.map(x => x.teacher))].sort().map(t => `<option value="teacher:${h(t)}">${h(t)}</option>`).join('')}</optgroup></select>${daySel}${perSel(true)}<button>더하기</button></form></section>
      <section class="ui-section"><h2>미리 정해 둔 시간 <small>창체·동아리</small></h2><p>이 시간에는 해당 학급 수업을 넣지 않습니다.</p>
        ${plan.fixed.length ? `<ul class="ui-rows">${plan.fixed.map((f, i) => `<li class="ui-row wide"><div><b>${h(f.subject)}</b><small>${f.cls ? h(f.cls) : f.grade ? f.grade + '학년' : '전교'} · ${DAY[f.day]}요일 ${f.period}교시</small></div><div class="ui-row-actions"><button type="button" class="ui-danger" data-fixed="${i}">지우기</button></div></li>`).join('')}</ul>` : ''}
        <form class="ui-bar" id="mkFixed"><input name="subject" required maxlength="40" placeholder="예: 자율활동" aria-label="이름"><select name="kind" aria-label="종류"><option>창체</option><option>동아리</option></select>
          <select name="target" aria-label="대상"><option value="g0">전교</option>${[...new Set(data.classes.map(c => c.split('-')[0]))].map(g => `<option value="g${g}">${g}학년</option>`).join('')}${data.classes.map(c => `<option>${h(c)}</option>`).join('')}</select>${daySel}${perSel(false)}<button>더하기</button></form></section>${CU.slots(data, plan)}${saveBar('run')}`;
  }
  // ---------------------------------------------------------------- 3. 만들기
  function runStep() {
    const r = data.run || {};
    return `<section class="ui-section"><h2>시간표 만들기</h2>${list('먼저 고쳐 주세요', data.errors, true)}${list('알아 두세요', data.warnings)}
      ${r.error ? `<p class="ui-status bad">${h(r.error)}</p>` : ''}
      ${r.running ? `<p>${h(r.phase || '만드는 중')} (${r.placed}/${r.total}시간 배치${r.left ? `, ${Math.ceil(r.left)}초 남음` : ''})</p><progress class="mk-bar" max="${r.total || 1}" value="${r.placed || 0}"></progress><div class="ui-bar"><button type="button" data-do="stop">지금까지 만든 것으로 멈추기</button></div>`
        : `<p>오래 돌릴수록 이어지는 수업과 빈 시간이 줄어듭니다. ${data.result ? '고정해 둔 수업은 그 자리에 두고 나머지를 다시 짭니다.' : ''}</p><div class="ui-bar"><select id="mkSec" aria-label="만드는 시간">${[10, 20, 60, 180].map(s => `<option value="${s}" ${s === seconds ? 'selected' : ''}>${s < 60 ? s + '초' : s / 60 + '분'}</option>`).join('')}</select>
          <button type="button" class="primary" data-do="start" ${data.errors.length || !plan.rows.length ? 'disabled' : ''}>${data.result ? '다시 만들기' : '만들기'}</button></div>`}</section>
      ${data.load.length ? `<section class="ui-section"><h2>선생님별 주당 시수</h2><div class="ui-scroll"><table class="ui-table"><thead><tr><th>교사</th><th class="num">주당 시수</th></tr></thead><tbody>${data.load.map(x => `<tr><td>${h(x.name)}</td><td class="num">${x.hours}</td></tr>`).join('')}</tbody></table></div></section>` : ''}`;
  }
  // ---------------------------------------------------------------- 4. 다듬기
  function resultStep() {
    const r = data.result;
    if (!r) return '<section class="ui-section"><p class="ui-empty">아직 만든 시간표가 없습니다.</p><button type="button" class="primary" data-step="run">만들러 가기</button></section>';
    const teachers = [...new Set(r.items.concat(r.missing).flatMap(x => x.lessons.map(l => l.teacher)))].sort();
    const classes = data.classes.filter(c => r.items.some(x => x.classes.includes(c)));
    if (!view) view = 'c:' + (classes[0] || '');
    const id = view.slice(2), byCls = view[0] === 'c';
    const mine = r.items.filter(x => (byCls ? x.classes.includes(id) : x.lessons.some(l => l.teacher === id)));
    const max = Math.max(...[data.periods].flat(3)), picked = held !== null && r.items.concat(r.missing).find(x => x.id === held);
    const box = (d, p) => {
      const here = mine.filter(x => x.day === d && p >= x.period && p < x.period + x.size), opt = options.find(o => o.day === d && o.period === p);
      const fix = here.length ? null : plan.fixed.find(f => f.day === d && f.period === p && byCls && (f.cls ? f.cls === id : !f.grade || String(f.grade) === id.split('-')[0]));
      const text = here.map(x => { const ls = x.lessons.filter(l => (byCls ? l.classes.includes(id) : l.teacher === id)); return `<button type="button" class="mk-lesson ${x.id === held ? 'on' : ''}" data-hold="${x.id}"><b>${h(ls.map(l => l.subject).join('/'))}</b><small>${h(byCls ? ls.map(l => l.teacher).join('/') : ls.flatMap(l => l.classes).join('·'))}${x.pin ? ' · 고정' : ''}</small></button>`; }).join('');
      return `<td>${text}${fix ? `<span class="ui-note">${h(fix.subject)}</span>` : ''}${opt && opt.kind !== 'no' && !here.some(x => x.id === held) ? `<button type="button" class="mk-move ${opt.kind}" data-move="${d}:${p}" title="${h(opt.text)}">${opt.kind === 'ok' ? '여기로' : '맞바꾸기'}</button>` : ''}</td>`;
    };
    return `${r.missing.length ? `<section class="ui-section"><h2>자리를 찾지 못한 수업 ${r.missing.length}개</h2><p>누르면 넣을 수 있는 자리가 아래 표에 나옵니다. 조건을 느슨하게 하고 다시 만들어도 됩니다. 모두 넣어야 초안으로 보낼 수 있습니다.</p><div class="ui-bar">${r.missing.map(x => `<button type="button" data-hold="${x.id}">${h(x.label || x.lessons.map(l => l.subject + ' ' + l.teacher).join('/'))} (${h(x.classes.join('·'))})</button>`).join('')}</div></section>` : ''}
      <section class="ui-section"><h2>만든 시간표 <small>${r.missing.length ? `${r.missing.length}개 못 넣음` : '모두 배치'} · 하루 최대 ${r.busiest}시간 · 선생님 빈 시간 합계 ${r.gaps}시간</small></h2>
        ${list('이어지는 수업이 긴 선생님', r.longRuns)}
        <div class="ui-bar"><select id="mkView" aria-label="볼 시간표"><optgroup label="학급">${classes.map(c => `<option value="c:${h(c)}" ${view === 'c:' + c ? 'selected' : ''}>${h(c)}</option>`).join('')}</optgroup><optgroup label="교사">${teachers.map(t => `<option value="t:${h(t)}" ${view === 't:' + t ? 'selected' : ''}>${h(t)}</option>`).join('')}</optgroup></select>
          <span class="ui-fill"></span><button type="button" class="primary" data-step="confirm" ${r.missing.length ? 'disabled title="자리를 찾지 못한 수업을 모두 넣어야 확정할 수 있습니다"' : ''}>다음: 확정</button></div>
        ${picked ? `<div class="ui-bar mk-held"><span><b>${h(picked.lessons.map(l => l.subject + ' ' + l.teacher).join(', '))}</b> 수업을 옮길 자리를 고르세요.${options.some(o => o.kind !== 'no') ? '' : ' 지금 옮길 수 있는 자리가 없습니다.'}</span>${picked.day !== undefined ? `<button type="button" data-do="pin">${picked.pin ? '고정 풀기' : '이 자리에 고정'}</button>` : ''}<button type="button" data-do="drop">그만두기</button></div>` : '<p class="ui-note">수업을 누르면 옮길 수 있는 자리가 표시됩니다. 고정하면 다시 만들어도 그 자리에 남습니다.</p>'}
        <div class="ui-scroll"><table class="ui-table mk-grid"><thead><tr><th></th>${range(data.days).map(d => `<th>${DAY[d]}</th>`).join('')}</tr></thead><tbody>${range(max).map(p => `<tr><th>${p + 1}</th>${range(data.days).map(d => box(d, p + 1)).join('')}</tr>`).join('')}</tbody></table></div></section>`;
  }

  // ---------------------------------------------------------------- 누르기
  function watch() {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try {
        const { run } = await call('/api/maker/run'); data.run = run;
        if (run.running) { if (ui.isOpen() && step === 'run') draw(); return watch(); }
        take(await call('/api/maker/data')); if (!run.error && data.result) { step = 'result'; held = null; options = []; draw(); }
      } catch { watch(); }
    }, 1000);
  }
  async function act(what) {
    if (what === 'pick') el('mkFile').click();
    else if (what === 'current') { if (!plan.rows.length || confirm('지금 적어 둔 시수표를 확정 시간표의 내용으로 바꿀까요?')) post('from-current'); }
    else if (what === 'add') { const last = plan.rows.at(-1); plan.rows.push({ classes: last ? last.classes : [data.classes[0] || '1-1'], subject: '', teacher: '', hours: 1, run: 1, group: '' }); dirty = true; draw(); const b = ui.body.querySelector('.ui-scroll'); b.scrollTop = b.scrollHeight; b.querySelector('tbody tr:last-child input').focus(); }
    else if (what === 'start') ui.act(async () => { await savePlan(); const out = await call('/api/maker/start', { seconds }); data.run = out.run || { running: true, placed: 0, total: 0 }; draw(); watch(); });
    else if (what === 'stop') post('stop');
    else if (what === 'drop') { held = null; options = []; draw(); }
    else if (what === 'pin') { const x = data.result.items.find(i => i.id === held); post('pin', { id: held, pin: !x.pin }); }
    else if (what === 'draft') {
      if (confirm(`${data.hasDraft ? '지금 있는 시간표 초안을 이것으로 바꿉니다. ' : ''}시간표 [관리] 탭에 초안으로 넣을까요?\n거기서 겹침을 확인하고 확정해야 선생님들에게 보입니다.`)) ui.act(async () => { await call('/api/maker/draft', {}); data.hasDraft = true; draw(); if (manages()) { toast('초안으로 보냈습니다. 확인한 뒤 확정해 주세요.'); await window.CampusTimetable.open('manage'); } else toast('초안으로 보냈습니다. 시간표 담당 선생님에게 확정을 부탁하세요.'); });
    }
  }
  ui.body.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    const d = b.dataset;
    if (CU.click(b, tools)) return;
    if (d.step) { step = d.step; draw(); window.scrollTo(0, 0); }
    else if (d.go === 'staff') window.CampusStaff?.open('admin');
    else if (d.go === 'timetable') window.CampusTimetable.open('manage');
    else if (d.go) { step = d.go; draw(); window.scrollTo(0, 0); }
    else if (d.do) act(d.do);
    else if (d.save !== undefined) ui.act(async () => { await savePlan(); toast('저장했습니다.'); });
    else if (d.next) ui.act(async () => { await savePlan(); step = d.next; draw(); window.scrollTo(0, 0); });
    else if (d.del) { plan.rows.splice(+d.del, 1); dirty = true; draw(); }
    else if (d.off) { plan.rules.off.splice(+d.off, 1); dirty = true; draw(); }
    else if (d.fixed) { plan.fixed.splice(+d.fixed, 1); dirty = true; draw(); }
    else if (d.hold) { held = +d.hold; options = []; ui.act(async () => { options = (await call('/api/maker/options', { id: held })).options; draw(); }); }
    else if (d.move) { const [day, period] = d.move.split(':').map(Number); ui.act(async () => { const out = await call('/api/maker/move', { id: held, day, period }); held = null; options = []; take(out); }); }
  });
  ui.body.addEventListener('change', e => {
    const t = e.target, d = t.dataset;
    if (CU.change(t, tools)) return;
    if (t.id === 'mkFile') { const f = t.files[0]; if (f) ui.act(async () => { take(await call('/api/maker/upload', { file: await readFile(f) })); toast(`시수표 ${plan.rows.length}줄을 읽었습니다.`); }); }
    else if (t.id === 'mkSec') seconds = +t.value;
    else if (t.id === 'mkView') { view = t.value; draw(); }
    else if (d.k) { plan.rows[+d.row][d.k] = d.k === 'classes' ? t.value.split(/[·,\s]+/).filter(Boolean) : ['hours', 'run'].includes(d.k) ? +t.value : d.k === 'group' ? t.value.trim().toUpperCase() : t.value.trim(); touch(); }
    else if (d.rule) { plan.rules[d.rule] = t.type === 'checkbox' ? t.checked : +t.value; touch(); }
  });
  ui.body.addEventListener('submit', e => {
    e.preventDefault(); const f = e.target;
    if (f.id === 'mkOff') { const [type, who] = f.who.value.split(/:(.*)/s); plan.rules.off.push({ type, who, day: +f.day.value, period: +f.period.value }); }
    else { const v = f.target.value, g = v[0] === 'g'; plan.fixed.push({ grade: g ? +v.slice(1) : +v.split('-')[0], cls: g ? '' : v, day: +f.day.value, period: +f.period.value, subject: f.subject.value, kind: f.kind.value }); }
    dirty = true; draw();
  });

  async function open(at) {
    if (at) { step = at; el('makerNav').click(); return; }
    ui.dialog.showModal(); draw();
    await ui.act(async () => { const out = await call('/api/maker/data'); if (dirty) delete out.plan; take(out); });
    if (!data) ui.body.innerHTML = '';
  }
  window.addEventListener('beforeunload', e => { if (dirty) e.preventDefault(); });

  // 시간표를 관리할 수 있는 사람에게만 메뉴를 보여 줍니다
  async function permit() {
    try { await window.CampusTimetable.reload(); } catch { /* 시간표를 못 읽으면 메뉴를 숨깁니다 */ }
    document.body.classList.toggle('can-maker', !!window.CampusTimetable.data()?.canMake);
  }
  let admin = null;
  new MutationObserver(() => { const now = document.body.classList.contains('is-admin'); if (now !== admin) { admin = now; permit(); } }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  ['campus-staff-session', 'campus-staff-logout'].forEach(n => window.addEventListener(n, () => { if (n.endsWith('logout')) { data = plan = null; dirty = false; CU.forget(); } permit(); }));
  window.CampusMaker = { open };
})();
