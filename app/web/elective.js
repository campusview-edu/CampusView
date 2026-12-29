'use strict';
// 시간표 만들기의 편제표 단계에 있는 「수요조사로 과목군 짜기」: 양식 받기 → 올리기 → 안 비교 → 채택 → 배정표 받기.
// 편성과 검산은 서버(server/elective.py, elective_solve.py, elective_check.py)가 합니다. 외부 서비스는 쓰지 않습니다.
window.CampusElective = (function () {
  const { h, el, call, readFile } = window.CampusUI;
  const API = '/api/maker/elective/';
  let grade = 0, info = null, stamp = '', asked = '', failure = '', problem = '', note = '', pasted = '', cap = 0, fixed = {}, seconds = 30, timer = 0;

  const fit = view => {
    info = view; grade = view.grade; cap = view.cap; failure = '';
    // 직접 적은 분반 수만 기억합니다. 나머지는 정원이 바뀌면 다시 계산합니다.
    fixed = {};
    Object.entries(view.subjects || {}).forEach(([key, list]) => list.forEach(s => { if (s.asked != null) fix(key, s.subject, s.asked); }));
  };
  const fix = (key, subject, n) => { (fixed[key] ||= {})[subject] = n; };
  const unfix = (key, subject) => { delete fixed[key]?.[subject]; if (!Object.keys(fixed[key] || {}).length) delete fixed[key]; };
  const auto = people => (cap > 0 ? Math.ceil(people / cap) : '');
  const typed = (key, x) => fixed[key]?.[x.subject] !== undefined;
  const roomsOf = (key, x) => (typed(key, x) ? fixed[key][x.subject] : auto(x.people));
  // 정원이나 분반 수를 고치면 표만 고쳐 씁니다(접어 둔 부분이 닫히지 않게).
  const refill = () => {
    document.querySelectorAll('#elBox input[data-el="rooms"]').forEach(i => {
      const x = info.subjects[i.dataset.key].find(v => v.subject === i.dataset.subject), tr = i.closest('tr');
      i.value = roomsOf(i.dataset.key, x);
      tr.querySelector('[data-least]').textContent = auto(x.people);
      tr.querySelector('[data-typed]').hidden = !typed(i.dataset.key, x);
    });
    const b = document.querySelector('#elBox [data-el="auto"]');
    if (b) b.hidden = !Object.keys(fixed).length;
  };
  const when = at => new Date(at).toLocaleString('ko-KR', { dateStyle: 'medium', timeStyle: 'short' });
  const paint = () => { const box = el('elBox'); if (box) box.innerHTML = inner(); };

  async function load() {
    const want = stamp;
    try {
      const view = await call(API + grade);
      if (want !== stamp) return;
      fit(view); paint();
      if (view.run.running) watch();
    } catch (e) { failure = e.message; info = null; paint(); }
  }

  // 편제표, 과목군 표, 시수표의 선생님이 바뀌면 다시 묻습니다.
  function section(data) {
    const c = data.curriculum, grades = [...new Set(c.pools.map(p => p.grade))];
    if (!grades.length) return '';
    if (!grades.includes(grade)) { grade = grades.includes(2) ? 2 : grades[0]; info = null; }
    stamp = JSON.stringify([grade, c.year, c.term, c.size, c.pools, data.plan.rows.filter(r => r.group).map(r => [r.subject, r.teacher])]);
    if (stamp !== asked) { asked = stamp; load(); }
    return `<section class="ui-section" id="elBox">${inner()}</section>`;
  }

  const blockLine = p => `<li>묶음 ${h(p.label)}: ${p.decided ? `${p.pick}과목 고르기, 과목군 <b>${p.names.map(h).join('·')}</b>` : '<b>몇 과목을 고르는지 정해지지 않았습니다.</b> 아래 「선택 과목 묶기」에서 과목군 수를 맞추고 [저장]을 눌러 주세요'} (과목 ${p.subjects.length}개: ${p.subjects.map(h).join(', ')})</li>`;

  function inner() {
    const title = '<h2>수요조사로 과목군 짜기 <small>모든 학생이 고른 과목을 다 듣게</small></h2>';
    if (failure) return `${title}<p class="ui-status bad">${h(failure)}</p>`;
    if (!info || info.grade !== grade) return `${title}<p class="ui-empty">불러오는 중입니다.</p>`;
    const s = info.survey, running = info.run.running;
    return `${title}<p>학생이 고른 과목을 올리면, 누구도 같은 시간에 두 과목이 걸리지 않는 과목군 안을 만듭니다. 인터넷이나 AI에 보내지 않고 이 서버에서 계산합니다.</p>
      <p class="ui-status"><b>이름은 저장하지 않습니다.</b> 학생 번호와 고른 과목만 저장합니다. 파일에 이름 열이 있어도 읽지 않습니다.</p>
      <div class="ui-fields"><label class="ui-field">학년<select data-el="grade" ${running ? 'disabled' : ''}>${info.grades.map(g => `<option value="${g}" ${g === grade ? 'selected' : ''}>${g}학년</option>`).join('')}</select></label></div>
      <ul class="cu-list">${info.pools.map(blockLine).join('')}</ul>
      <h3>1. 수요조사 올리기</h3>
      <div class="ui-bar"><a class="ui-button" href="${API}template/${grade}.xlsx" download>수요조사 양식 받기</a></div>
      <div class="ui-drop" data-kind="엑셀(.xlsx)"><button type="button" data-el="pick" ${s || running ? '' : 'class="primary"'} ${running ? 'disabled' : ''}>채운 수요조사 올리기</button><input type="file" id="elFile" accept=".xlsx" hidden></div>
      <details class="el-paste" ${pasted ? 'open' : ''}><summary>엑셀에서 표를 복사해 붙여 넣기</summary>
        <textarea id="elText" rows="5" aria-label="수요조사 표" placeholder="번호&#9;묶음 … 선택1&#9;… (첫 줄은 머리글)">${h(pasted)}</textarea>
        <div class="ui-bar"><button type="button" data-el="paste" ${running ? 'disabled' : ''}>붙여 넣은 표 읽기</button></div></details>
      ${problem ? `<p class="ui-status bad el-lines" role="alert">${h(problem)}</p>` : ''}
      ${s ? `<div class="ui-bar"><span><b>학생 ${s.count}명</b>의 수요조사가 있습니다. <span class="ui-note">${h(when(s.at))}</span></span><span class="ui-fill"></span><button type="button" class="ui-danger" data-el="clear" ${running ? 'disabled' : ''}>수요조사 지우기</button></div>` : ''}
      ${note ? `<p class="ui-status">${h(note)}</p>` : ''}
      ${s && !s.fits ? '<p class="ui-status bad">수요조사를 올린 뒤에 편제표가 바뀌었습니다. 양식을 새로 받아 다시 올려 주세요.</p>' : ''}
      ${s && s.fits ? conditions() + outcome() + adopted() : ''}`;
  }

  function conditions() {
    const run = info.run;
    const table = p => `<h4>묶음 ${h(p.label)}</h4><div class="ui-scroll"><table class="ui-table el-need"><thead><tr><th>과목</th><th class="num">신청 인원</th><th class="num">분반 수</th><th class="num">적어도</th></tr></thead>
      <tbody>${info.subjects[p.key].map(x => `<tr><td>${h(x.subject)}</td><td class="num">${x.people}</td><td class="num"><input type="number" inputmode="numeric" min="0" max="40" data-el="rooms" data-key="${h(p.key)}" data-subject="${h(x.subject)}" value="${roomsOf(p.key, x)}" aria-label="${h(x.subject)} 분반 수"> <span class="ui-note" data-typed ${typed(p.key, x) ? '' : 'hidden'}>직접 정함</span></td><td class="num" data-least>${auto(x.people)}</td></tr>`).join('')}</tbody></table></div>`;
    return `<h3>2. 안 만들기</h3>
      <div class="ui-fields"><label class="ui-field">한 분반은 많아도(명)<input type="number" inputmode="numeric" min="5" max="60" data-el="cap" value="${cap}"></label>
        <label class="ui-field">찾는 시간<select data-el="seconds">${[10, 30, 60, 180].map(n => `<option value="${n}" ${n === seconds ? 'selected' : ''}>${n < 60 ? n + '초까지' : n / 60 + '분까지'}</option>`).join('')}</select></label></div>
      <details ${Object.keys(fixed).length ? 'open' : ''}><summary>과목별 신청 인원과 분반 수</summary><p class="ui-note">분반 수는 신청 인원을 정원으로 나눠 정합니다. 선생님과 교실이 더 있으면 늘려 적을 수 있습니다. 직접 적은 칸만 그 값으로 고정하고, 칸을 비우면 다시 자동으로 정합니다.</p>${info.pools.map(table).join('')}
        <div class="ui-bar"><button type="button" data-el="auto" ${Object.keys(fixed).length ? '' : 'hidden'} ${run.running ? 'disabled' : ''}>분반 수 모두 자동으로</button></div></details>
      ${run.running ? `<p role="status">${h(run.phase || '편성 중')}${run.left ? ` (${Math.ceil(run.left)}초 안)` : ''}</p><progress class="mk-bar"></progress><div class="ui-bar"><button type="button" data-el="stop">멈추기</button></div>`
        : `${run.error ? `<p class="ui-status bad">${h(run.error)}</p>` : ''}<div class="ui-bar"><button type="button" class="primary" data-el="start">${info.result || info.oldResult ? '다시 만들기' : '안 만들기'}</button></div>`}`;
  }

  function headline(r) {
    const n = info.survey.count, k = r.plans.length;
    if (r.status !== 'ok' && Object.values(r.pools).some(t => t.auto > t.count)) {
      const got = r.status === 'one' ? '안이 하나뿐입니다' : r.proven ? '모든 학생이 고른 과목을 다 들을 수 없습니다' : '안을 못 찾았습니다';
      return ['bad', `직접 정한 분반 수 때문입니다. 적어 둔 분반 수로는 ${got}. 자동으로 두면 안이 더 나옵니다.`];
    }
    if (r.status === 'ok') return ['good', `학생 ${n}명 모두가 고른 과목을 다 듣는 안을 ${k}개 만들었습니다. 안마다 ${n}명 전원을 다시 확인했습니다.`];
    if (r.status === 'one') return ['bad', r.proven ? '가능한 안이 하나뿐입니다. 모든 배치를 확인했지만 다른 안은 없습니다.' : `안을 하나만 ${r.stopped ? '찾고 멈췄습니다' : '찾았습니다'}. 시간 안에 더 찾지 못했을 뿐, 없다는 뜻은 아닙니다.`];
    if (r.proven) return ['bad', '불가능: 이 조건으로는 모든 학생이 고른 과목을 다 들을 수 없습니다. 아래 걸리는 곳을 확인해 주세요.'];
    return ['bad', `${r.stopped ? '중간에 멈춰' : '시간 안에'} 못 찾았습니다. 불가능하다고 확인된 것은 아닙니다. 찾는 시간을 늘리거나 아래처럼 조건을 바꿔 보세요.`];
  }

  const subjectList = x => x.map(h).join(' + ');
  // 직접 정한 분반 수가 자동 값과 다를 때: 무엇이 다른지, 자동이면 어떤지
  function byHand(p, t) {
    if (!t.fixed) return '';
    const list = t.fixed.map(x => `「${h(x.subject)}」 ${x.rooms}개(자동이면 ${x.auto}개)`).join(', ');
    const then = t.auto > t.count ? `<b>자동으로 두면 안이 ${t.auto >= 2 ? '2개 이상' : '1개'} 나옵니다.</b>` : '자동으로 두었을 때 안이 더 나오는 것은 확인하지 못했습니다.';
    return `<p class="ui-status bad">묶음 ${h(p.label)}에 직접 정한 분반 수가 있습니다: ${list}. ${then}</p><div class="ui-bar"><button type="button" data-el="auto" data-again="1">분반 수를 모두 자동으로 두고 다시 찾기</button></div>`;
  }

  function why(r) {
    const parts = info.pools.map(p => {
      const t = r.pools[p.key], s = t.stuck;
      if (!s || (t.count && r.status === 'ok')) return '';
      const items = t.reasons.map(h);
      s.pairs.forEach(x => items.push(`분반이 하나뿐인 두 과목(${x.subjects.map(h).join(', ')})을 함께 고른 학생 ${x.students}명`));
      const left = s.combos.length ? `<p>가장 많이 앉힌 편성에서도 <b>${s.left}명</b>이 자리를 받지 못했습니다. 그 학생들이 고른 조합입니다.</p><ul class="cu-list">${s.combos.map(c => `<li>${subjectList(c.subjects)}: ${c.students}명</li>`).join('')}</ul>` : '';
      const hand = byHand(p, t);
      return items.length || left || hand ? `<h4>묶음 ${h(p.label)}에서 걸리는 곳</h4>${hand}${items.length ? `<ul class="cu-list bad">${items.map(t2 => `<li>${t2}</li>`).join('')}</ul>` : ''}${left}` : '';
    }).join('');
    const fix = r.suggestions.map((x, i) => {
      const label = info.pools.find(p => p.key === x.key)?.label || '';
      const what = x.kind === 'cap' ? `묶음 ${h(label)}를 볼 때, 분반 수는 지금대로 두고 정원만 ${x.value}명으로 올리면` : x.kind === 'rooms' ? `「${h(x.subject)}」 분반을 ${x.value}개로 늘리면` : `「${h(x.subject)}」 선생님이 한 분 더 있으면`;
      return `<li><span>${what} 이 묶음의 안이 ${x.count >= 2 ? '2개 이상' : '1개'} 나옵니다.</span>${x.kind === 'teacher' ? ' <span class="ui-note">시수표에 선생님을 더 적어 주세요.</span>' : ` <button type="button" data-el="apply" data-i="${i}">이렇게 바꿔 다시 찾기</button>`}</li>`;
    }).join('');
    const nothing = r.status !== 'ok' && !fix && !r.stopped && !Object.values(r.pools).some(t => t.auto > t.count) ? '<p>한 가지만 바꿔서는 안이 더 나오지 않았습니다. 분반 수를 여러 과목에서 늘리거나 고를 수 있는 과목을 조정해 보세요.</p>' : '';
    return parts + (fix ? `<h4>이렇게 바꾸면 안이 더 나옵니다</h4><ul class="el-fix">${fix}</ul>` : '') + nothing;
  }

  function compare(r) {
    if (!r.plans.length) return '';
    const th = r.plans.map((_, i) => `<th>${i + 1}안</th>`).join('');
    const row = (name, f) => `<tr><th>${name}</th>${r.plans.map((p, i) => `<td>${f(p, i)}</td>`).join('')}</tr>`;
    const detail = (p, i) => `<details><summary>${i + 1}안의 과목군 표</summary>${p.pools.map(pool => `<h4>묶음 ${h(pool.label)}</h4><div class="ui-scroll"><table class="ui-table"><thead><tr><th>과목군</th><th>여는 과목 (반마다 인원)</th></tr></thead><tbody>${pool.groups.map(g => `<tr><th>${h(g.name)}</th><td>${g.parts.map(x => `${h(x.subject)} <span class="ui-note">(${x.sizes.map(n => n + '명').join(', ')})</span>`).join(' · ') || '없음'}</td></tr>`).join('')}</tbody></table></div>`).join('')}</details>`;
    return `<div class="ui-scroll"><table class="ui-table el-compare"><thead><tr><th>비교</th>${th}</tr></thead><tbody>
      ${row('여는 반 수', p => `${p.sections}개`)}${row('가장 많은 반', p => `${p.largest}명`)}${row('가장 적은 반', p => `${p.smallest}명`)}
      ${row('반 인원 차이', p => `${p.largest - p.smallest}명`)}${row('한 시간에 필요한 교실', p => `많을 때 ${p.rooms}개`)}
      ${row('1안과 다른 점', (p, i) => (i ? `분반 ${p.moved}개가 다른 과목군에 있음` : '기준'))}${row('전원 확인', p => `${p.checked}명 모두 통과`)}
      ${row('', (p, i) => `<button type="button" ${info.adopted?.index === i ? 'disabled' : i ? '' : 'class="primary"'} data-el="adopt" data-i="${i}">${info.adopted?.index === i ? '채택함' : `${i + 1}안 채택`}</button>`)}
      </tbody></table></div>${r.plans.map(detail).join('')}`;
  }

  function outcome() {
    if (info.run.running) return '';
    const r = info.result;
    if (!r) return info.oldResult ? '<p class="ui-note">수요조사, 편제표, 선생님 또는 조건이 바뀌었습니다. 안을 다시 만들어 주세요.</p>' : '';
    const [kind, text] = headline(r), t = info.teachers;
    return `<h3>3. 안 비교하고 채택하기</h3><p class="ui-status ${kind === 'bad' ? 'bad' : ''}" role="status">${h(text)} <span class="ui-note">(${r.took}초)</span></p>
      ${r.rejected ? `<p class="ui-status bad">검산에서 걸린 안 ${r.rejected}개는 버렸습니다.</p>` : ''}${compare(r)}${why(r)}
      <ul class="cu-list ui-note"><li>선생님: ${t.checked.length ? `시수표에 적힌 선생님 수로 확인한 과목: ${t.checked.map(h).join(', ')}.` : '확인한 과목이 없습니다.'}${t.unchecked.length ? ` <b>확인하지 않음</b>: ${t.unchecked.map(h).join(', ')} (시수표에 선생님이 다 적혀 있지 않거나 나눠 맡는 과목)` : ''}</li>
        <li>교실 수와 특별실은 여기서 확인하지 않았습니다. 시간표를 만들 때 확인합니다.</li></ul>`;
  }

  function adopted() {
    const a = info.adopted;
    if (!a) return '';
    if (!a.matches) return '<p class="ui-status bad">채택한 뒤에 분반 표, 편제표 또는 수요조사가 바뀌어 배정표를 받을 수 없습니다. 안을 다시 만들어 채택해 주세요.</p>';
    return `<p class="ui-status"><b>채택한 안을 아래 「선택 과목 묶기」 표에 넣었습니다.</b> <span class="ui-note">${h(when(a.at))}</span><br>다음은 맨 아래 [뼈대 만들고 다음]을 눌러 시수표에 넣고, 교사를 적은 뒤 시간표를 만듭니다.${a.teachers ? `<br>시수표에 적혀 있던 선택 과목 선생님 ${a.teachers}줄 가운데 ${a.kept}줄이 같은 수업에 남습니다.` : ''}</p>
      <div class="ui-bar"><a class="ui-button" href="${API}assignment/${grade}.xlsx" download>학생별 분반 배정표 받기</a></div>`;
  }

  function watch() {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try {
        const { run } = await call(API + 'run');
        if (!info) return;
        if (run.running) { info.run = run; const at = document.querySelector('#elBox [role="status"]'); if (at) at.textContent = `${run.phase || '편성 중'}${run.left ? ` (${Math.ceil(run.left)}초 안)` : ''}`; return watch(); }
        fit(await call(API + grade));
        info.run.error = run.error; paint();
      } catch { watch(); }
    }, 1000);
  }

  // m: maker.js가 넘기는 도구
  async function upload(m, body) {
    await m.save();
    problem = note = '';
    try {
      const out = await call(API + 'upload', { ...body, grade });
      fit(out); pasted = '';
      note = `학생 ${out.count}명을 읽었습니다.${out.namesSkipped ? ' 이름 열은 저장하지 않았습니다.' : ''}`;
    } catch (e) { problem = e.message; }
    paint();
  }

  async function start(m) {
    await m.save();
    problem = note = '';
    const out = await call(API + 'start', { grade, cap, seconds, rooms: fixed });
    info.run = out.run; info.result = null; info.oldResult = false; paint(); watch();
  }

  function click(b, m) {
    const d = b.dataset;
    if (!d.el) return false;
    if (d.el === 'pick') el('elFile').click();
    else if (d.el === 'paste') { pasted = el('elText').value; if (!info.survey || confirm('올려 둔 수요조사와 그 안, 배정표를 지우고 새로 읽을까요?')) m.ui.act(() => upload(m, { text: pasted })); }
    else if (d.el === 'clear') { if (confirm(`${grade}학년 수요조사와 만든 안, 배정표를 지울까요? 「선택 과목 묶기」 표의 숫자는 남습니다.`)) m.ui.act(async () => { fit(await call(API + 'clear', { grade })); problem = note = ''; paint(); }); }
    else if (d.el === 'start') m.ui.act(() => start(m));
    else if (d.el === 'stop') m.ui.act(async () => { await call(API + 'stop', {}); });
    else if (d.el === 'apply') {
      const x = info.result.suggestions[+d.i];
      if (x.kind === 'cap') {             // 시험해 본 그대로: 지금 분반 수를 두고 정원만 바꿉니다
        Object.entries(info.subjects).forEach(([key, list]) => list.forEach(s => { if (s.people) fix(key, s.subject, s.rooms); }));
        cap = x.value;
      } else fix(x.key, x.subject, x.value);
      m.ui.act(() => start(m));
    } else if (d.el === 'auto') {
      fixed = {};
      if (d.again) m.ui.act(() => start(m)); else refill();
    } else if (d.el === 'adopt') {
      if (confirm(`${+d.i + 1}안을 「선택 과목 묶기」 표에 넣을까요? ${grade}학년 과목군의 분반 수가 이 안으로 바뀝니다.`)) m.ui.act(async () => {
        await m.save();
        const out = await call(API + 'adopt', { grade, plan: +d.i, fp: info.result.fp });
        fit(out); window.CampusCurriculum.dropEdits();
        m.take(await call('/api/maker/data'));
      });
    }
    return true;
  }

  function change(t, m) {
    const d = t.dataset;
    if (t.id === 'elFile') {
      const f = t.files[0];
      if (f && (!info.survey || confirm('올려 둔 수요조사와 그 안, 배정표를 지우고 새로 읽을까요?'))) m.ui.act(async () => { await upload(m, { file: await readFile(f), fileName: f.name }); });
      else t.value = '';
    } else if (t.id === 'elText') pasted = t.value;
    else if (d.el === 'grade') { grade = +t.value; info = null; problem = note = pasted = ''; m.draw(); }
    else if (d.el === 'cap') { cap = +t.value; refill(); }
    else if (d.el === 'seconds') seconds = +t.value;
    else if (d.el === 'rooms') {
      if (String(t.value).trim() === '') unfix(d.key, d.subject); else fix(d.key, d.subject, +t.value || 0);
      refill();
    }
    else return false;
    return true;
  }

  const forget = () => { info = null; stamp = asked = failure = problem = note = pasted = ''; grade = 0; clearTimeout(timer); };
  return { section, click, change, forget };
})();
