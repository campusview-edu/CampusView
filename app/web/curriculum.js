'use strict';
// 시간표 만들기의 편제표 단계: 편제표 올리기 → 선택 과목 묶기(과목군·분반) → 시수표 뼈대. 교과별로 시수표를 나눠 받고 대조하는 화면도 여기 있습니다.
// 읽기와 계산은 서버(server/curriculum.py)가 규칙으로 합니다. 읽지 못하는 편제표만 AI에게 옮겨 달라고 할 수 있게 요청 글을 둡니다.
window.CampusCurriculum = (function () {
  const { h, el, readFile } = window.CampusUI;
  const PROMPT = `붙임 파일은 우리 학교의 교육과정 편제표입니다. 과목을 하나도 빠뜨리지 말고 아래 형식의 CSV 표로만 옮겨 주세요. 설명은 쓰지 마세요.

첫 줄: 학년,학기,구분,교과,과목,주당시수,선택묶음,고르는 수

- 한 줄에 과목 하나, 학기마다 한 줄입니다. 1년 내내 배우는 과목은 1학기와 2학기를 각각 적습니다.
- 구분: 모두 듣는 과목은 지정, 골라 듣는 과목은 선택
- 주당시수: 그 학기의 일주일 수업 시간(학점이나 단위 숫자 그대로). 한 학기 전체 시수(34, 51, 68 등)로 적혀 있으면 17로 나눕니다.
- 선택묶음: 함께 놓고 고르는 과목끼리 같은 글자(a, b, c). 지정 과목은 비웁니다.
- 고르는 수: 그 묶음에서 몇 과목을 고르는지(택3이면 3). 지정 과목은 비웁니다.
- 창의적 체험활동은 과목 칸에 창의적 체험활동이라고 적고 구분은 지정으로 합니다.
- 소계, 합계 줄은 옮기지 않습니다. 알아볼 수 없는 숫자는 지어내지 말고 그 줄의 주당시수를 비워 두세요.

예시
학년,학기,구분,교과,과목,주당시수,선택묶음,고르는 수
1,1,지정,국어,공통국어1,4,,
2,1,선택,과학,물리학,4,a,3
2,1,선택,사회,세계사,4,a,3`;
  let failed = false, news = [], pasted = '', edits = {}, grade = '';

  const totals = (p, i) => p.subjects.reduce((n, s) => n + s.rooms[i], 0);
  const seats = (p, i) => Math.round(p.subjects.reduce((n, s) => { const all = s.rooms.reduce((a, b) => a + b, 0); return n + (all ? s.people * s.rooms[i] / all : 0); }, 0));
  const poolOf = (data, key) => edits[key] || (edits[key] = structuredClone(data.curriculum.pools.find(p => p.key === key)));

  function step(data) {
    const c = data.curriculum, some = c.grades.length > 0;
    return `<section class="ui-section"><h2>교육과정 편제표 올리기</h2>
      <p>교육과정부의 편제표 엑셀을 그대로 올리면 학년별 과목과 시수, 선택 과목을 읽습니다. 입학연도가 적힌 편제표는 맞는 학년에만 넣으니, 학년마다 하나씩 올리면 됩니다.</p>
      <div class="ui-fields"><label class="ui-field">학년도<input type="number" inputmode="numeric" min="2020" max="2100" data-cs="year" value="${c.year}"></label>
        <label class="ui-field">학기<select data-cs="term"><option value="1" ${c.term === 1 ? 'selected' : ''}>1학기</option><option value="2" ${c.term === 2 ? 'selected' : ''}>2학기</option></select></label>
        <label class="ui-field">넣을 학년<select id="cuGrade">${[['', '저절로'], ...[1, 2, 3, 4, 5, 6].map(g => [g, g + '학년만'])].map(([v, t]) => `<option value="${v}" ${String(v) === grade ? 'selected' : ''}>${t}</option>`).join('')}</select></label></div>
      <div class="ui-drop" data-kind="엑셀(.xlsx)"><button type="button" ${some ? '' : 'class="primary"'} data-cu="pick">편제표 올리기</button><input type="file" id="cuFile" accept=".xlsx" hidden></div>
      <div class="ui-bar"><a class="ui-button" href="/samples/curriculum.xlsx" download>예시 편제표 받기</a><a class="ui-button" href="/api/maker/curriculum/template.xlsx" download>간단 양식 받기</a></div>
      ${some ? `<ul class="ui-rows">${c.grades.map(g => `<li class="ui-row wide"><div><b>${g.grade}학년 <span class="${g.fixed.length || g.choiceHours ? '' : 'ui-note'}">${g.fixed.length || g.choiceHours ? `주 ${g.fixedHours + g.choiceHours}시간` : '이 학기 과목 없음'}</span></b>
        <small>모두 듣는 과목 ${g.fixedHours}시간${g.choiceHours ? `, 고르는 과목 ${g.choiceHours}시간` : ''}${g.creative ? `, 창체 ${g.creative}시간 따로` : ''} · ${g.classes ? g.classes + '학급' : '학급 없음'} · ${h(g.file)}</small>
        ${g.fixed.length ? `<details><summary>모두 듣는 과목 ${g.fixed.length}개</summary><p>${g.fixed.map(s => `${h(s.subject)} ${s.hours}`).join(', ')}</p></details>` : ''}</div>
        <div class="ui-row-actions"><button type="button" class="ui-danger" data-cu="remove" data-grade="${g.grade}">지우기</button></div></li>`).join('')}</ul>` : ''}
      ${news.length ? `<p class="ui-status">${news.map(h).join('<br>')}</p>` : ''}${helper()}</section>
      ${window.CampusElective.section(data)}
      ${c.pools.length ? `<section class="ui-section"><h2>선택 과목 묶기 <small>과목군과 분반</small></h2>
        <p>「택3」이면 학생이 세 과목을 고르므로 같은 시간에 함께 여는 과목군이 세 개 필요합니다. 과목마다 신청 인원을 적고 [인원으로 나누기]를 누르면 분반 수를 정해 과목군에 고르게 나눕니다. 표의 숫자는 직접 고쳐도 됩니다.</p>
        <div class="ui-fields"><label class="ui-field">한 분반은 많아도(명)<input type="number" inputmode="numeric" min="5" max="60" data-cs="size" value="${c.size}"></label>
          <label class="ui-field">한 과목을 나눠 맡는 선생님은 많아도(명)<input type="number" inputmode="numeric" min="1" max="6" data-cs="split" value="${c.split}"></label></div>
        <p id="cuPoolNote" role="status"></p>${c.pools.map(p => poolTable(data, p.key)).join('')}</section>` : ''}
      <section class="ui-section"><h2>시수표 뼈대 만들기</h2><p>편제표에 맞춰 학급·과목·시수·선택군을 채운 시수표를 만듭니다. 이미 적어 둔 선생님은 같은 수업에 그대로 남고, 비어 있는 교사 칸만 채우면 됩니다.</p>
        ${some && !c.hasClasses ? '<p class="ui-status bad">학년과 학급이 아직 없습니다. 학교 생활 안내의 「학교 정보·교실」에서 학급 수를 먼저 적어 주세요.</p>' : ''}
        <div class="ui-bar end"><button type="button" data-step="rows">편제표 없이 넘어가기</button><button type="button" ${some ? 'class="primary"' : ''} data-cu="fill" ${some && c.hasClasses ? '' : 'disabled'}>뼈대 만들고 다음</button></div></section>`;
  }
  // 규칙으로 읽지 못하는 편제표를 위한 안내. 올리기가 실패하면 펼쳐서 보여 줍니다.
  function helper() {
    return `<details class="ui-ai" ${failed ? 'open' : ''}><summary><b>편제표를 읽지 못할 때: AI에게 옮겨 달라고 하기</b></summary>
      <p>그림이나 한글 파일로 된 편제표, 모양이 아주 다른 편제표는 이 프로그램이 읽지 못합니다. 쓰시던 제미나이·GPT·클로드에 맡기면 됩니다. API 키나 결제는 필요 없습니다. 편제표에는 학생이나 선생님 이름이 없지만, 함께 붙는 다른 시트가 있으면 지우고 올려 주세요.</p>
      <ol><li>아래 요청 글을 복사합니다. <button type="button" data-cu="copy">요청 글 복사</button></li><li>AI 대화창에 붙여 넣고 편제표 파일이나 화면 그림을 함께 올립니다.</li><li>받은 표를 통째로 복사해 여기에 붙여 넣습니다.</li></ol>
      <textarea id="cuText" rows="5" aria-label="AI가 답한 표" placeholder="학년,학기,구분,교과,과목,주당시수,선택묶음,고르는 수">${h(pasted)}</textarea>
      <div class="ui-bar"><button type="button" data-cu="paste">붙여 넣은 표 읽기</button></div>
      <p>AI는 숫자를 잘못 옮길 때가 있습니다. 읽은 뒤에 학년별 합계가 편제표의 소계와 같은지 꼭 확인하세요. 표가 짧으면 「간단 양식」에 직접 옮겨 적는 편이 빠릅니다.</p>
      <details><summary>요청 글 보기</summary><pre>${h(PROMPT)}</pre></details></details>`;
  }
  function poolTable(data, key) {
    const p = poolOf(data, key), g = data.curriculum.grades.find(x => x.grade === p.grade), cols = p.names.map((_, i) => i);
    const people = p.subjects.reduce((n, s) => n + s.people, 0), each = p.pick ? Math.round(people / p.pick) : 0;
    return `<div class="cu-pool" data-pool="${h(key)}"><h3>${p.grade}학년 묶음 ${h(p.pool)} <small>${p.pick ? `택${p.pick}, ` : ''}과목마다 주 ${p.hours}시간</small></h3>
      <div class="ui-scroll"><table class="ui-table"><thead><tr><th>과목</th><th>신청 인원</th>${cols.map(i => `<th><input data-name="${i}" value="${h(p.names[i])}" maxlength="2" aria-label="${i + 1}번째 과목군 이름"></th>`).join('')}</tr></thead>
        <tbody>${p.subjects.map((s, n) => `<tr><td>${h(s.subject)}</td><td><input type="number" inputmode="numeric" min="0" max="2000" data-people="${n}" value="${s.people || ''}" aria-label="${h(s.subject)} 신청 인원"></td>${cols.map(i => `<td><input type="number" inputmode="numeric" min="0" max="20" data-room="${n}:${i}" value="${s.rooms[i] || ''}" aria-label="${h(s.subject)} ${h(p.names[i])} 분반 수"></td>`).join('')}</tr>`).join('')}</tbody>
        <tfoot><tr><th>분반 합계</th><td>${people || ''}</td>${cols.map(i => `<td>${totals(p, i)}개${people ? ` · 약 ${seats(p, i)}명` : ''}</td>`).join('')}</tr></tfoot></table></div>
      ${each ? `<p class="ui-note">신청 인원으로 보면 학생은 약 ${each}명입니다. 과목군마다 이 인원이 모두 들어가야 하고, 가장 많은 과목군을 열 때 교실이 ${Math.max(...cols.map(i => totals(p, i)))}개 필요합니다${g?.classes ? `(이 학년 학급은 ${g.classes}개)` : ''}.</p>` : ''}
      <div class="ui-bar"><button type="button" data-cu="auto">인원으로 나누기</button><button type="button" data-cu="more">과목군 더하기</button>${p.names.length > 1 ? '<button type="button" data-cu="less">과목군 빼기</button>' : ''}<span class="ui-fill"></span><button type="button" data-cu="pool">저장</button></div></div>`;
  }

  // ---------------------------------------------------------------- 시수표 단계: 교과별로 나눠 받기, 편제표와 대조
  function collect(data) {
    return `<section class="ui-section"><h2>교과별로 나눠 받기</h2><p>교과마다 시트가 하나씩 든 엑셀을 교과부장 선생님께 보내고, 교사 칸을 채워 돌아온 파일을 한꺼번에 올리면 합쳐집니다. 첫 시트에 작성 안내가 들어 있습니다.</p>
      <div class="ui-bar"><a class="ui-button" href="/api/maker/curriculum/areas.xlsx" download>교과별 시수표 받기</a><button type="button" data-cu="notice">작성 안내 보기</button></div><div id="cuNotice"></div>
      <div class="ui-drop" data-kind="엑셀(.xlsx)"><button type="button" data-cu="pickback">채운 파일 합치기</button><input type="file" id="cuBack" accept=".xlsx" multiple hidden></div></section>`;
  }
  function check(data) {
    const c = data.curriculum, k = c.check;
    if (!k) return data.plan.rows.length && !c.grades.length ? '<section class="ui-section"><h2>편제표와 대조</h2><p class="ui-empty">편제표를 올리면 빠진 과목과 다른 시수를 찾아 줍니다.</p><button type="button" data-step="cur">편제표 올리러 가기</button></section>' : '';
    const show = (items, cls) => (items.length ? `<ul class="cu-list ${cls}">${items.map(t => `<li>${h(t)}</li>`).join('')}</ul>` : '');
    return `<section class="ui-section"><h2>편제표와 대조 <small>${c.year}학년도 ${c.term}학기</small></h2>
      ${k.bad.length || k.warn.length ? show(k.bad, 'bad') + show(k.warn, '') : '<p class="ui-status">시수표가 편제표와 같습니다.</p>'}</section>
      <section class="ui-section"><h2>교과별 평균 시수</h2><p>한 교과의 시수를 그 교과를 맡은 선생님 수로 나눈 값입니다. 괄호 안은 다른 교과까지 더한 시수입니다.</p>
        <div class="ui-scroll"><table class="ui-table"><thead><tr><th>교과</th><th class="num">주당 시수</th><th class="num">교사</th><th class="num">평균</th><th>선생님별</th></tr></thead><tbody>${k.areas.map(a => `<tr><td>${h(a.area)}</td><td class="num">${a.hours}</td><td class="num">${a.people || ''}</td><td class="num">${a.average || ''}</td>
          <td>${a.teachers.map(t => `${h(t.name)} ${t.hours}${t.all !== t.hours ? `(${t.all})` : ''}`).concat(a.idle.map(n => `${h(n)} 0`)).join(', ')}${a.empty ? `${a.teachers.length || a.idle.length ? ', ' : ''}<b>정하지 않음 ${a.empty}</b>` : ''}</td></tr>`).join('')}</tbody></table></div></section>`;
  }

  // ---------------------------------------------------------------- 조건 단계: 선택군 시간 미리 정하기
  let slotAt = '';
  const DAY = ['월', '화', '수', '목', '금', '토'];
  function slots(data, plan) {
    const groups = {};
    plan.rows.filter(r => r.group).forEach(r => { const k = r.classes[0].split('-')[0] + ':' + r.group; groups[k] = Math.max(groups[k] || 0, r.hours); });
    const keys = Object.keys(groups).sort((a, b) => a.localeCompare(b, 'ko', { numeric: true }));
    if (!keys.length) return '';
    if (!keys.includes(slotAt)) slotAt = keys[0];
    const [g, name] = slotAt.split(':'), of = k => plan.slots.find(x => `${x.grade}:${x.group}` === k)?.at || [], on = of(slotAt), need = groups[slotAt];
    const has = (at, d, p) => at.some(x => x[0] === d && x[1] === p), title = k => k.replace(':', '학년 ');
    const max = Math.max(...[data.periods].flat(3));
    const cell = (d, p) => {
      const here = keys.filter(k => k !== slotAt && has(of(k), d, p)), same = here.filter(k => k.split(':')[0] === g);
      const fix = plan.fixed.find(f => f.day === d && f.period === p && !f.cls && (!f.grade || String(f.grade) === g));
      if (fix || same.length) return `<td><span class="ui-note">${h(fix ? fix.subject : same.map(title).join(', '))}</span></td>`;
      const lit = has(on, d, p);
      return `<td><button type="button" class="mk-lesson ${lit ? 'on' : ''}" data-slot="${d}:${p}" aria-pressed="${lit}" aria-label="${DAY[d]}요일 ${p}교시"><b>${lit ? h(name) : '&nbsp;'}</b><small>${h(here.map(title).join(', '))}</small></button></td>`;
    };
    return `<section class="ui-section"><h2>선택군 시간 <small>미리 정한 학교만</small></h2><p>과목군 시간을 먼저 정해 두는 학교는 여기서 칸을 고르세요. 비워 두면 만들 때 알맞은 시간을 찾습니다. 다른 학년의 선택군은 작은 글씨로 보이고, 같은 칸에 있는 두 과목군은 한 선생님이 함께 맡지 못합니다.</p>
      <div class="ui-bar"><select id="cuSlotGroup" aria-label="선택군">${keys.map(k => `<option value="${h(k)}" ${k === slotAt ? 'selected' : ''}>${h(title(k))} (${of(k).length ? `${of(k).length}/` : ''}${groups[k]}시간)</option>`).join('')}</select>
        <span class="${on.length && on.length < need ? 'ui-error' : 'ui-note'}">${on.length ? `${need}칸 가운데 ${on.length}칸 정함` : '정하지 않음'}</span><span class="ui-fill"></span>${on.length ? '<button type="button" data-cu="unslot">이 선택군 비우기</button>' : ''}</div>
      <div class="ui-scroll"><table class="ui-table mk-grid cu-slots"><thead><tr><th></th>${DAY.slice(0, data.days).map(d => `<th>${d}</th>`).join('')}</tr></thead><tbody>${Array.from({ length: max }, (_, p) => `<tr><th>${p + 1}</th>${DAY.slice(0, data.days).map((_, d) => cell(d, p + 1)).join('')}</tr>`).join('')}</tbody></table></div></section>`;
  }

  // ---------------------------------------------------------------- 누르기. m: maker.js가 넘기는 도구 {ui, call, take, data, plan, dirty(), draw(), go(step), save()}
  const send = (m, action, body) => m.call('/api/maker/curriculum/' + action, body).then(out => { edits = {}; news = action === 'upload' ? out.notes || [] : []; m.take(out); return out; });
  async function upload(m, body) {
    await m.save();
    try { await send(m, 'upload', { ...body, ...(grade ? { grade: +grade } : {}) }); failed = false; pasted = ''; m.draw(); }
    catch (e) { failed = true; m.draw(); throw e; }
  }
  function click(b, m) {
    if (window.CampusElective.click(b, m)) return true;
    const d = b.dataset, key = b.closest('[data-pool]')?.dataset.pool, p = key && poolOf(m.data(), key);
    if (d.slot) {
      const [day, period] = d.slot.split(':').map(Number), [g, name] = slotAt.split(':'), plan = m.plan();
      let x = plan.slots.find(v => `${v.grade}:${v.group}` === slotAt);
      if (!x) plan.slots.push(x = { grade: +g, group: name, at: [] });
      const i = x.at.findIndex(v => v[0] === day && v[1] === period);
      if (i >= 0) x.at.splice(i, 1); else x.at.push([day, period]);
      plan.slots = plan.slots.filter(v => v.at.length); m.dirty(); m.draw(); return true;
    }
    if (!d.cu) return false;
    if (d.cu === 'pick') el('cuFile').click();
    else if (d.cu === 'pickback') el('cuBack').click();
    else if (d.cu === 'unslot') { m.plan().slots = m.plan().slots.filter(v => `${v.grade}:${v.group}` !== slotAt); m.dirty(); m.draw(); }
    else if (d.cu === 'copy') { window.CampusUI.copy(PROMPT).then(ok => { b.textContent = ok ? '복사했습니다' : '아래 글을 직접 복사해 주세요'; }); }
    else if (d.cu === 'paste') { pasted = el('cuText').value; m.ui.act(() => upload(m, { text: pasted })); }
    else if (d.cu === 'remove') { if (confirm(`${d.grade}학년 편제표를 지울까요? 이미 만든 시수표는 그대로 남습니다.`)) m.ui.act(() => send(m, 'remove', { grade: +d.grade })); }
    else if (d.cu === 'more') { const used = new Set(m.data().curriculum.pools.filter(x => x.grade === p.grade).flatMap(x => (edits[x.key] || x).names)); p.names.push([...'ABCDEFGHIJKLMNOPQRSTUVWXYZ가나다라마바사아자차카타파하'].find(c => !used.has(c)) || 'A2'); p.subjects.forEach(s => s.rooms.push(0)); m.draw(); }
    else if (d.cu === 'less') { p.names.pop(); p.subjects.forEach(s => s.rooms.pop()); m.draw(); }
    else if (d.cu === 'auto' || d.cu === 'pool') m.ui.act(async () => { await m.save(); await send(m, 'pool', { ...p, auto: d.cu === 'auto' }); if (d.cu === 'auto') { news = []; el('cuPoolNote').textContent = m.data().notes[0]; } else toast('저장했습니다.'); });
    else if (d.cu === 'fill') {
      const n = m.plan().rows.filter(r => r.teacher).length;
      if (!m.plan().rows.length || confirm(`편제표가 있는 학년의 시수표를 편제표에 맞게 바꿉니다. 같은 수업에 적힌 선생님은 그대로 두고, 편제표에 없는 줄은 지웁니다.${n ? ` 지금 선생님이 적힌 줄은 ${n}개입니다.` : ''} 계속할까요?`))
        m.ui.act(async () => { await m.save(); for (const [k, x] of Object.entries(edits)) if (JSON.stringify(x) !== JSON.stringify(m.data().curriculum.pools.find(v => v.key === k))) await m.call('/api/maker/curriculum/pool', { ...x, auto: false }); await send(m, 'fill', {}); m.go('rows'); });
    } else if (d.cu === 'notice') m.ui.act(async () => {
      await m.save(); const { text } = await m.call('/api/maker/curriculum/notice');
      el('cuNotice').innerHTML = `<textarea id="cuNoticeText" rows="14" readonly aria-label="시수표 작성 안내">${h(text)}</textarea><div class="ui-bar"><button type="button" data-cu="copynotice">안내 복사</button></div>`;
    });
    else if (d.cu === 'copynotice') window.CampusUI.copy(el('cuNoticeText').value).then(ok => { b.textContent = ok ? '복사했습니다' : '직접 골라 복사해 주세요'; });
    return true;
  }
  function change(t, m) {
    if (window.CampusElective.change(t, m)) return true;
    const d = t.dataset, key = t.closest('[data-pool]')?.dataset.pool;
    if (t.id === 'cuGrade') grade = t.value;
    else if (t.id === 'cuSlotGroup') { slotAt = t.value; m.draw(); }
    else if (t.id === 'cuFile') { const f = t.files[0]; if (f) m.ui.act(async () => { await upload(m, { file: await readFile(f), fileName: f.name }); }); }
    else if (t.id === 'cuBack') {
      const files = [...t.files];
      if (files.length) m.ui.act(async () => {
        await m.save(); const notes = [];
        for (const f of files) { try { const out = await m.call('/api/maker/upload', { file: await readFile(f), merge: true }); notes.push(...(out.notes || []).map(n => `${f.name}: ${n}`)); m.take(out); } catch (e) { notes.push(`${f.name}: ${e.message}`); } }
        m.data().notes = notes; m.draw(); toast(`파일 ${files.length}개를 읽었습니다.`);
      });
    } else if (d.cs) {
      const c = m.data().curriculum, body = { year: c.year, term: c.term, size: c.size, split: c.split, [d.cs]: +t.value };
      m.ui.act(async () => { await m.save(); await send(m, 'settings', body); });
    } else if (key) {
      const p = poolOf(m.data(), key);
      if (d.name !== undefined) p.names[+d.name] = t.value.trim().toUpperCase();
      else if (d.people !== undefined) p.subjects[+d.people].people = +t.value || 0;
      else if (d.room) { const [n, i] = d.room.split(':').map(Number); p.subjects[n].rooms[i] = +t.value || 0; }
      // 표를 다시 그리면 다음 칸으로 넘어가던 커서를 잃으므로 합계만 바꿉니다.
      const now = document.createElement('div'), box = t.closest('[data-pool]'); now.innerHTML = poolTable(m.data(), key);
      box.querySelector('tfoot').innerHTML = now.querySelector('tfoot').innerHTML;
      const note = now.querySelector('.ui-note'), had = box.querySelector('.ui-note');
      if (had) had.replaceWith(...(note ? [note] : [])); else if (note) box.querySelector('.ui-scroll').after(note);
    } else return false;
    return true;
  }
  return { step, collect, check, slots, click, change, dropEdits: () => { edits = {}; }, forget: () => { edits = {}; failed = false; pasted = ''; news = []; window.CampusElective.forget(); } };
})();
