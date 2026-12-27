/* 새 학년 안내: 받는 사람별 체크리스트, 올해 연수, 아직 적지 않은 안내, 안내 책자 인쇄. */
// 「학교 생활 안내」(staff.js)의 탭 안을 그립니다. 저장·수정·삭제는 staff.js의 폼을 그대로 쓰고, 누가 마쳤는지는 server/newyear.py가 정합니다.
window.CampusNewyear = (function () {
  const { h, el } = window.CampusUI, body = document.body;
  const WHO = { '': '모두', new: '새로 온 분', homeroom: '담임', head: '부장교사' };
  const HEADING = { '': '모두 확인할 것', new: '새로 온 분', homeroom: '담임 준비', head: '부장교사 준비' };
  const today = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const yearOf = day => +day.slice(0, 4) - (+day.slice(5, 7) < 2 ? 1 : 0);            // 학년도는 2월에 바뀐 것으로 봅니다(newyear.py와 같음)
  const day = iso => { const d = new Date(iso + 'T00:00:00'); return `${d.getMonth() + 1}월 ${d.getDate()}일(${'일월화수목금토'[d.getDay()]})`; };
  const forMe = (c, i) => !c.me.staff || !i.who || (i.who === 'new' ? c.me.fresh : i.who === 'homeroom' ? !!c.person?.homeroom : (c.person?.position || '').includes('부장'));
  const old = d => !!d && yearOf(d) < yearOf(today());
  let board = null, wide = false;

  // ---------------------------------------------------------------- 체크리스트
  function checklist(c) {
    const done = new Set(c.me.done), all = c.data.onboarding.filter(i => (c.admin || wide || forMe(c, i)) && (c.admin || !old(i.date)));
    const mine = c.data.onboarding.filter(i => forMe(c, i) && !old(i.date)), n = mine.filter(i => done.has(i.id)).length;
    const row = i => `<div class="st-check ${done.has(i.id) ? 'done' : ''}">
        ${c.me.staff ? `<input type="checkbox" data-done="${h(i.id)}" ${done.has(i.id) ? 'checked' : ''} aria-label="${h(i.title)} 확인">` : '<span></span>'}
        <div><b>${i.date ? `${day(i.date)} ` : ''}${h(i.title)}</b>${i.date && i.who ? ` <span class="st-muted">${WHO[i.who]}</span>` : ''}${old(i.date) ? ' <span class="st-muted">지난 학년도 날짜라 선생님께는 보이지 않습니다</span>' : ''}<div class="st-muted">${h(i.detail)}</div></div>
        <div>${i.target ? `<button data-go="${h(i.target)}">바로 가기</button>` : ''} ${c.editBtn('onboarding', i.id)}</div></div>`;
    const part = (title, list) => list.length ? `<section><h3>${title}</h3><div class="st-list">${list.map(row).join('')}</div></section>` : '';
    const dated = all.filter(i => i.date).sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : 0), rest = all.filter(i => !i.date);
    return `<p>${c.me.staff ? '선생님께 해당하는 것만 보입니다. 확인한 항목은 체크해 두면 남아 있습니다.' : c.admin ? '받는 사람과 날짜는 [수정]에서 정합니다. 날짜를 적으면 준비 주간 일정으로 맨 위에 모입니다.' : '교직원 로그인을 하면 선생님께 해당하는 것만 보이고, 확인한 것을 체크해 둘 수 있습니다.'}</p>
      ${c.me.staff ? `<div class="ui-checks"><label><input type="checkbox" data-ny-fresh ${c.me.fresh ? 'checked' : ''}>올해 이 학교에 새로 왔습니다</label><label><input type="checkbox" data-ny-wide ${wide ? 'checked' : ''}>다른 분 것도 보기</label></div>
      <div class="st-muted">${n} / ${mine.length} 확인</div><div class="st-progress"><i style="width:${mine.length ? n / mine.length * 100 : 0}%"></i></div>` : ''}
      <div class="st-bar">${c.addBtn('onboarding', '항목 추가')}${c.admin ? '<button data-ny="presets">흔한 항목 넣기</button>' : ''}${c.me.staff || c.admin ? '<button data-ny="print">안내 책자 인쇄</button>' : ''}</div><div id="nyPick"></div>
      ${all.length ? part('날짜가 정해진 것', dated) + Object.keys(WHO).map(w => part(HEADING[w], rest.filter(i => (i.who || '') === w))).join('') : '<p class="st-muted">체크리스트 항목이 없습니다.</p>'}`;
  }

  // ---------------------------------------------------------------- 올해 연수
  function courses(c) {
    const now = today(), byDue = (a, b) => a.due < b.due ? -1 : a.due > b.due ? 1 : 0;
    const all = c.data.courses.filter(i => !old(i.due) && (c.admin || forMe(c, i))).sort(byDue), past = c.admin ? c.data.courses.filter(i => old(i.due)).sort(byDue) : [];
    const done = new Set(c.me.done), proof = new Set(c.me.proof);
    const link = p => /^https?:\/\//.test(p) ? `<a href="${h(p)}" target="_blank" rel="noopener noreferrer">듣는 곳 열기</a>` : h(p);
    const row = i => {
      const b = board?.find(x => x.id === i.id), ok = proof.has(i.id) || done.has(i.id);
      const mine = !c.me.staff ? '' : proof.has(i.id) ? '이수증 냄' : `<label class="st-show"><input type="checkbox" data-done="${h(i.id)}" ${done.has(i.id) ? 'checked' : ''} aria-label="${h(i.title)} 마침">마쳤습니다</label>`;
      const about = [`${day(i.due)}까지`, h(i.hours), link(i.place)].filter(Boolean).join(' · ');
      return `<div class="st-check ${ok ? 'done' : ''}"><div><b>${h(i.title)}</b>${i.who ? ` <span class="st-muted">${WHO[i.who]}</span>` : ''}<div class="st-muted">${about}${!ok && c.me.staff && i.due < now ? ' <span class="st-error">기한 지남</span>' : ''}</div>
          ${b ? b.left.length ? `<details class="st-muted"><summary>${b.total}명 중 ${b.total - b.left.length}명 마침</summary>남은 분: ${b.left.map(p => h(p.name + (p.dept ? `(${p.dept})` : ''))).join(', ')}</details>` : `<div class="st-muted">${b.total ? `${b.total}명 모두 마침` : '받는 분이 없음'}</div>` : ''}</div>
        <div>${mine}${c.me.staff && i.collection && !proof.has(i.id) ? ' <button data-ny="hand">이수증 내기</button>' : ''} ${c.editBtn('course', i.id)}</div></div>`;
    };
    return `<p>학교가 올해 받으라고 한 연수입니다. ${c.me.staff ? '이수증을 내면 저절로 표시되고, 이수증이 없는 연수는 직접 표시합니다. 누가 마쳤는지는 관리자도 봅니다.' : '교직원 로그인을 하면 내가 마친 것을 표시할 수 있습니다.'}</p>
      ${c.admin ? '<p class="st-muted">의무연수의 이름과 시간은 해마다 바뀌므로 프로그램이 정해 두지 않습니다. 올해 공문을 보고 적어 주세요. 다음 해에는 기한만 고치면 표시가 새로 시작됩니다.</p>' : ''}
      ${c.admin ? `<div class="st-bar">${c.addBtn('course', '연수 추가')}</div>` : ''}
      ${all.length ? `<div class="st-list">${all.map(row).join('')}</div>` : '<p class="st-muted">아직 적은 연수가 없습니다. 관리자가 적으면 여기에 나옵니다.</p>'}
      ${past.length ? `<h3>지난 학년도 연수</h3><p class="st-muted">선생님께는 보이지 않습니다. [수정]에서 기한을 올해로 바꾸면 다시 나옵니다.</p><div class="st-list">${past.map(i => `<div class="st-item"><span>${h(i.title)} <span class="st-muted">${h(i.due)}까지</span></span>${c.editBtn('course', i.id)}</div>`).join('')}</div>` : ''}`;
  }
  async function loadBoard(c) { board = c.admin ? (await c.adminApi('/courses')).courses : null; }

  // ---------------------------------------------------------------- 업무 가이드: 아직 적지 않은 안내
  function gaps(c, category) {
    const list = c.data.guideGaps.filter(g => !category || g.category === category), open = list.filter(g => !g.skip), skipped = list.length - open.length;
    if (!list.length || !c.admin && !open.length) return '';
    if (!c.admin) return `<p class="st-muted">아직 올라오지 않은 안내: ${open.map(g => h(g.title)).join(', ')}. 필요하면 관리자나 담당 부서에 물어보세요.</p>`;
    return `<details class="st-gaps" ${open.length ? 'open' : ''}><summary>학교들이 흔히 적는 안내 가운데 아직 없는 것 ${open.length}개</summary>
      <ul class="ui-rows">${open.map(g => `<li class="ui-row wide"><div><b>${h(g.title)}</b><small>${h(g.category)} · ${h(g.hint)}</small></div><div class="ui-row-actions"><button data-ny="write" data-id="${g.id}">적기</button><button data-ny="skip" data-id="${g.id}" aria-label="${h(g.title)} 필요 없음">필요 없음</button></div></li>`).join('')}</ul>
      ${skipped ? `<button class="ui-link" data-ny="unskip">필요 없다고 한 ${skipped}개 다시 보기</button>` : ''}</details>`;
  }

  // ---------------------------------------------------------------- 안내 책자 (A4 세로)
  const PARTS = [['list', '체크리스트', true], ['class', '담임·부장교사 준비', false], ['course', '올해 연수', true], ['event', '학사일정', true], ['duty', '업무분장', true], ['name', '교직원 이름과 내선', true], ['room', '교실 위치', true], ['guide', '안내 글', true]];
  let sheet = '';
  const pick = () => `<fieldset><legend>책자에 넣을 것</legend><div class="ui-checks">${PARTS.map(([k, t, on]) => `<label><input type="checkbox" data-ny-part="${k}" ${on ? 'checked' : ''}>${t}</label>`).join('')}</div>
      <p class="st-muted">휴대전화, 생년월일, 공용 계정은 들어가지 않습니다. 「교직원 이름과 내선」을 빼면 업무분장의 담당 이름도 빠집니다. 인쇄 창에서 PDF로 저장할 수도 있습니다.</p>
      <div class="st-bar"><button class="primary" data-ny="go">인쇄하기</button><button data-ny="close">닫기</button></div></fieldset>`;
  function booklet(c, on) {
    const d = c.data, ko = (a, b) => String(a || '').localeCompare(String(b || ''), 'ko'), out = [], now = today(), people = Object.fromEntries(d.staff.map(s => [s.id, s]));
    const table = (heads, rows) => `<table class="ny-t"><thead><tr>${heads.map(x => `<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(x => `<td>${h(x ?? '')}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
    const add = (title, html, has) => has && out.push(`<section><h2>${title}</h2>${html}</section>`);
    const items = d.onboarding.filter(i => !old(i.date)), when = i => i.date ? day(i.date) + ' ' : '';
    const lines = list => `<ul>${list.map(i => `<li><b>${h(when(i) + i.title)}</b>${i.detail ? `<br>${h(i.detail)}` : ''}</li>`).join('')}</ul>`;
    const group = keys => keys.map(w => [w, items.filter(i => (i.who || '') === w).sort((a, b) => (a.date || '9') < (b.date || '9') ? -1 : 1)]).filter(([, l]) => l.length);
    const html = keys => group(keys).map(([w, l]) => `<h3>${HEADING[w]}</h3>${lines(l)}`).join('');
    if (on.list) add('체크리스트', html(['', 'new']), group(['', 'new']).length);
    if (on.class) add('담임과 부장교사 준비', html(['homeroom', 'head']), group(['homeroom', 'head']).length);
    const cs = d.courses.filter(i => !old(i.due)).sort((a, b) => a.due < b.due ? -1 : 1);
    if (on.course) add('올해 연수', table(['연수', '받는 사람', '기한', '시간', '듣는 곳'], cs.map(i => [i.title, WHO[i.who || ''], day(i.due), i.hours, i.place])), cs.length);
    const until = new Date(); until.setMonth(until.getMonth() + 6); const last = today(until), ev = d.events.filter(e => (e.end || e.start) >= now && e.start <= last).sort((a, b) => a.start < b.start ? -1 : 1);
    if (on.event) add('앞으로 여섯 달 학사일정', table(['날짜', '일정', '분류'], ev.map(e => [e.end && e.end !== e.start ? `${day(e.start)} ~ ${day(e.end)}` : day(e.start), e.title, e.category])), ev.length);
    if (on.duty) add('업무분장', table(['부서·팀', '업무', ...(on.name ? ['담당'] : [])], d.duties.map(x => [x.team, x.title, ...(on.name ? [people[x.staffId]?.name] : [])])), d.duties.length);
    const st = d.staff.filter(s => s.active !== false).sort((a, b) => ko(a.dept, b.dept) || ko(a.name, b.name));
    if (on.name) add('교직원과 내선번호', table(['부서', '이름', '직위', '과목', '내선', '근무 장소'], st.map(s => [s.dept, s.name, s.position, s.subject, s.extension, s.workplace])), st.length);
    const rooms = [...d.rooms].sort((a, b) => ko(a.building, b.building) || ko(a.floor, b.floor) || ko(a.name, b.name));
    if (on.room) add('교실 위치', table(['건물', '층', '이름', '용도'], rooms.map(r => [r.building, r.floor, r.name, r.use || r.kind])) + '<p>지도는 현황판의 「학교 지도」에서 봅니다.</p>', rooms.length);
    if (on.guide) add('안내', d.guides.map(g => `<h3>${h(g.title)} <small>${h(g.category)}</small></h3><pre>${h(g.body)}</pre>`).join(''), d.guides.length);
    return out;
  }
  const endPrint = () => { if (!sheet) return; sheet = ''; el('pxPrint')?.remove(); el('pxPage')?.remove(); body.classList.remove('px-printing'); };
  window.addEventListener('beforeprint', () => {
    if (!sheet) return;
    el('pxPrint')?.remove(); el('pxPage')?.remove();
    document.head.insertAdjacentHTML('beforeend', '<style id="pxPage">@page{size:A4 portrait;margin:14mm}</style>');
    body.insertAdjacentHTML('beforeend', `<div id="pxPrint" class="ho-print ny-print">${sheet}</div>`);
    body.classList.add('px-printing');
  });
  window.addEventListener('afterprint', endPrint);

  // ---------------------------------------------------------------- 단추. staff.js가 자기 화면의 누름을 넘겨 줍니다.
  function click(b, c) {
    const k = b.dataset.ny, id = b.dataset.id;
    if (k === 'print') { el('nyPick').innerHTML = pick(); return el('nyPick').querySelector('input').focus(); }
    if (k === 'close') return void (el('nyPick').innerHTML = '');
    if (k === 'go') {
      const on = Object.fromEntries([...el('nyPick').querySelectorAll('[data-ny-part]')].map(x => [x.dataset.nyPart, x.checked])), parts = booklet(c, on);
      if (!parts.length) return c.say('고른 것 가운데 아직 적힌 내용이 없습니다.', true);
      const name = (el('sceneSchoolName')?.textContent || '학교').trim(), t = today();
      sheet = `<h1>${h(name)} ${yearOf(t)}학년도 안내</h1><p>${h(t.replaceAll('-', '. '))}. 기준입니다. 뒤에 바뀐 내용은 현황판에서 봅니다.</p>${parts.join('')}`;
      return window.print();
    }
    if (k === 'hand') { el('staffDialog').close(); return el('trainingNav')?.click(); }
    if (k === 'presets') return c.act(async () => { const { added, ...rest } = await c.adminApi('/presets', {}); await c.afterSave(rest, added ? `${added}개를 넣었습니다. 학교에 맞지 않는 것은 지우거나 고쳐 주세요.` : '흔한 항목이 이미 모두 있습니다.'); });
    const gap = c.data.guideGaps, skip = gap.filter(g => g.skip).map(g => g.id);
    if (k === 'write') { const g = gap.find(x => x.id === id); return c.openForm('guide', null, { category: g.category, title: g.title }); }
    if (k === 'skip' || k === 'unskip') return c.act(async () => c.afterSave(await c.adminApi('/guide-skip', { ids: k === 'skip' ? [...skip, id] : [] }), k === 'skip' ? '목록에서 뺐습니다.' : '다시 보입니다.'));
  }
  function change(t, c) {
    if ('nyWide' in t.dataset) { wide = t.checked; return c.render(); }
    if ('nyFresh' in t.dataset) return c.mark('@new', t.checked);
  }
  return { WHO, checklist, courses, loadBoard, gaps, click, change };
})();
