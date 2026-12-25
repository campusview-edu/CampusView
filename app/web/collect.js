'use strict';
// 자료 취합: 파일·한 줄 답·엑셀 표를 동료 선생님에게서 걷습니다. 받은 요청은 홈의 「낼 자료」에도 나옵니다.
// 누가 무엇을 볼 수 있는지, 올린 엑셀이 양식과 맞는지는 서버(server/collect.py)가 정합니다. 연수 이수증은 reminders.js의 화면을 그대로 씁니다.
window.CampusCollect = (function () {
  const { h, el, readFile } = window.CampusUI, body = document.body;
  const KIND = { file: '파일 올리기', line: '한 줄 답', table: '표 채우기' };
  const HOW = { file: '한 사람이 파일 하나씩 올립니다.', line: '참석·불참처럼 고르거나 짧게 적습니다.', table: '엑셀 양식을 올리면 선생님들이 채워 내고, 한 파일로 합쳐집니다.' };
  const EMPTY = { signedIn: false, admin: false, inbox: [], made: [], count: 0, keeps: [], types: [] };
  let info = EMPTY, tab = 'inbox', error = '', shown = null, filter = 'all';

  const ui = window.CampusUI.addScreen('collect', '자료 취합', '파일, 한 줄 답, 엑셀 표를 걷고 한 번에 내려받습니다.', () => open());
  body.insertAdjacentHTML('beforeend', '<dialog id="clGive" class="ui-modal" aria-labelledby="clGiveTitle"></dialog><dialog id="clEdit" class="ui-modal" aria-labelledby="clEditTitle"></dialog>');

  // 관리자로도 로그인한 브라우저가 있어, 인증 값은 이 화면이 받은 것을 그대로 씁니다.
  async function req(path, data) {
    let res;
    try {
      res = await fetch('/api/collect/' + path, data === undefined ? { credentials: 'same-origin', cache: 'no-store' }
        : { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': info.csrfToken || '' }, body: JSON.stringify(data) });
    } catch { throw Error('서버에 연결할 수 없습니다.'); }
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw Error(out.error || '요청을 처리하지 못했습니다.');
    return out;
  }
  const signed = () => body.matches('.has-staff,.is-admin'), usable = () => signed() && !body.classList.contains('no-collect');
  const link = (path, id, text) => `<a class="ui-button" href="/api/collect/${path}?id=${encodeURIComponent(id)}" download>${text}</a>`;
  const when = at => { const d = new Date(at), p = n => String(n).padStart(2, '0'); return at ? `${d.getMonth() + 1}월 ${d.getDate()}일 ${p(d.getHours())}:${p(d.getMinutes())}` : ''; };
  const iso = n => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  const nice = day => { const [, m, d] = day.split('-').map(Number); return `${m}월 ${d}일`; };
  const size = n => (n < 1048576 ? `${Math.max(1, Math.round(n / 1024))}KB` : `${(n / 1048576).toFixed(1)}MB`);
  const limit = n => `${Math.floor(n / 1048576)}MB`;
  const bad = (box, text) => { const s = box.querySelector('.ui-status'); s.textContent = text; s.classList.toggle('bad', !!text); };

  // ---------------------------------------------------------------- 자료
  async function load() {
    try { info = usable() ? await req('me') : EMPTY; error = ''; } catch (e) { info = EMPTY; error = e.message; }
    window.CampusUI.badge('collectNav', info.count, info.count ? `아직 내지 않은 자료 ${info.count}건` : '');
    if (info.admin && !info.signedIn) tab = 'all'; else if (tab === 'all' && !info.admin) tab = 'inbox';
    if (shown) try { shown = await req('detail?id=' + shown.id); } catch { shown = null; }
    card(); if (ui.isOpen()) draw();
  }

  // ---------------------------------------------------------------- 홈: 낼 자료
  const home = document.createElement('section'); home.className = 'hm-card'; home.id = 'hmCollect'; home.dataset.feature = 'collect'; home.hidden = true;
  el('hmDeadlines').after(home);
  const todo = () => info.inbox.filter(x => x.asked && !x.closed && !x.mine);
  function card() {
    const list = todo(), was = home.hidden; home.hidden = !list.length; if (was !== home.hidden) window.CampusReminders?.repaint();
    home.innerHTML = `<h2>낼 자료<small>${list.length}건</small></h2><ul class="ui-rows">${list.slice(0, 5).map(x => row(x, true)).join('')}</ul>${list.length > 5 ? `<button type="button" class="ui-link" data-cl="open">모두 보기 (${list.length}건)</button>` : ''}`;
  }

  // ---------------------------------------------------------------- 화면
  const left = x => { const n = Math.round((new Date(x.due + 'T00:00:00') - new Date(iso(0) + 'T00:00:00')) / 864e5); return n > 0 ? `D-${n}` : '오늘'; };
  function row(x, small) {
    const state = x.mine ? ['good', '냈음'] : x.closed ? ['', '마감'] : [left(x) === '오늘' ? 'bad' : 'accent', left(x)];
    const said = x.mine && (x.kind === 'line' ? x.mine.answer : x.kind === 'table' ? `${x.mine.count}줄` : x.mine.file?.shown);
    return `<li class="ui-row ${x.closed ? 'past' : ''}"><span class="ui-pill ${state[0]}">${state[1]}</span>
      <div><b>${h(x.title)}</b><small>${h([KIND[x.kind], `${x.owner} 선생님`, `${x.dueText}까지`].join(' · '))}</small>${said ? `<small>내가 낸 것: ${h(said)}</small>` : ''}${!small && x.note ? `<p>${h(x.note)}</p>` : ''}</div>
      <div class="ui-row-actions">${x.closed && !x.open && !x.mine ? '' : `<button type="button" data-cl-give="${h(x.id)}">${x.closed || !x.asked ? '보기' : x.mine ? '고치기' : '내기'}</button>`}</div></li>`;
  }
  const empty = text => `<section class="ui-section"><p class="ui-empty">${text}</p></section>`;
  function draw() {
    const canMake = info.signedIn && !info.blocked;
    ui.actions.innerHTML = canMake && tab === 'made' && !shown ? '<button type="button" class="primary" data-cl="new">새 취합 만들기</button>' : '';
    if (!info.signedIn && !info.admin) {
      ui.body.innerHTML = `<section class="ui-section"><p class="ui-empty">${h(error || '교직원 로그인을 하면 자료를 내거나 걷을 수 있습니다.')}</p><button type="button" class="primary" data-hm-login>교직원 로그인</button></section>`; return;
    }
    if (shown) return detail(shown);
    const tabs = [...(info.signedIn ? [['inbox', '낼 자료'], ['made', '내가 걷는 자료']] : []), ...(info.admin ? [['all', '모든 취합']] : [])];
    const mine = info.made.filter(x => x.own), all = tab === 'all' ? info.made : mine;
    const line = x => `<li class="ui-row"><span class="ui-pill ${x.wiped ? '' : x.closed ? 'warn' : 'accent'}">${x.wiped ? '지움' : x.closed ? '마감' : left(x)}</span><div><b>${h(x.title)}</b>
      <small>${h([KIND[x.kind], ...(tab === 'all' ? [`${x.owner} 선생님`] : []), `${x.dueText}까지`, x.wiped ? '보관 기간이 지나 답과 파일을 지웠습니다' : `${x.total}명 중 ${x.done}명 냄`, ...(x.closed && !x.wiped ? [`${nice(x.wipe)}에 지워짐`] : [])].join(' · '))}</small></div>
      <div class="ui-row-actions"><button type="button" data-cl-show="${h(x.id)}">열기</button></div></li>`;
    ui.body.innerHTML = `<div class="ui-tabs" role="tablist">${tabs.map(([k, t]) => `<button type="button" role="tab" aria-selected="${k === tab}" data-cl-tab="${k}">${t}</button>`).join('')}</div>`
      + (tab === 'inbox' ? (info.inbox.length ? `<section class="ui-section"><ul class="ui-rows">${[...info.inbox].sort((a, b) => a.closed - b.closed || !!a.mine - !!b.mine).map(x => row(x)).join('')}</ul></section>` : empty('지금 낼 자료가 없습니다. 다른 선생님이 요청하면 여기와 홈에 나옵니다.'))
        : info.blocked && tab === 'made' ? empty('관리자가 취합 권한을 차단했습니다. 관리자에게 문의하세요.')
        : all.length ? `<section class="ui-section"><ul class="ui-rows">${all.map(line).join('')}</ul></section>`
        : empty(tab === 'all' ? '아직 취합이 없습니다. 선생님이 본인 로그인으로 만듭니다.' : '아직 걷는 자료가 없습니다. 「새 취합 만들기」로 시작하세요.'));
  }

  function detail(x) {
    const done = x.people.filter(p => p.done), total = x.people.length, list = x.people.filter(p => filter === 'all' || (filter === 'done') === p.done);
    const last = { line: '답', file: '낸 파일', table: '낸 줄' }[x.kind];
    const cell = p => (!p.done ? '' : x.kind === 'line' ? h(p.answer) : x.kind === 'table' ? `${p.count}줄` : p.file ? `<a href="/api/collect/file?id=${h(p.file.id)}" download>${h(p.file.shown)}</a> <small>${size(p.file.size)}</small>` : '');
    const tally = x.choices.map(c => `${h(c)} ${done.filter(p => p.answer === c).length}명`).join(' · ');
    const manage = `<div class="ui-bar">${x.wiped ? '' : '<button type="button" data-cl="edit">고치기</button>'}${x.closed ? '' : '<button type="button" data-cl="close">지금 마감</button>'}<button type="button" class="ui-danger" data-cl="delete">취합 지우기</button></div>`;
    ui.body.innerHTML = `<div class="ui-bar"><button type="button" data-cl="back">← 목록</button></div>
      <section class="ui-section"><h2>${h(x.title)} ${x.closed ? '<span class="ui-pill warn">마감</span>' : ''}</h2>
        <p class="ui-note">${h([KIND[x.kind], `${x.owner} 선생님`, `${x.dueText}까지`, `받을 사람: ${x.rules.map(r => r.label).join(', ') || '없음'}`, ...(x.open ? ['서로 보임'] : [])].join(' · '))}</p>
        ${x.note ? `<p class="fx-text">${h(x.note)}</p>` : ''}${x.columns.length ? `<p class="ui-note">양식의 머리글: ${h(x.columns.map(c => c || '(빈칸)').join(', '))}</p>` : ''}
        ${x.wiped ? '<p>보관 기간이 지나 답과 파일을 지웠습니다.</p>' : `<p class="ui-note">${x.closed ? `${h(x.wipeText)}에 받은 답과 파일을 지웁니다. 필요하면 그 전에 내려받아 주세요.` : `마감하고 ${x.keep}일 뒤에 받은 답과 파일을 지웁니다.`}</p>`}
        ${x.closed && !x.wiped ? `<form class="ui-bar" id="clReopen"><label>새 마감 <input type="date" name="due" required min="${iso(0)}" max="${iso(365)}" value="${iso(3)}"></label><button>다시 열기</button></form>` : ''}${manage}</section>
      ${x.wiped ? '' : `<section class="ui-section"><h2>현황 <small>${total}명 중 ${done.length}명 냄</small></h2>${tally && done.length ? `<p>${tally}</p>` : ''}
        <div class="ui-bar">${x.kind === 'file' ? (done.length ? link('files.zip', x.id, '파일 모두 받기(zip)') : '') + link('result.xlsx', x.id, '현황 엑셀') : link('result.xlsx', x.id, x.kind === 'table' ? '합친 엑셀 받기' : '엑셀로 받기')}${x.kind === 'table' ? link('form.xlsx', x.id, '빈 양식') : ''}
          ${x.closed ? '' : x.waiting ? `<button type="button" data-cl="nag" ${x.nagged ? 'disabled' : ''}>안 낸 ${x.waiting}명에게 다시 알리기</button>` : ''}</div>
        ${!x.closed && x.waiting && x.nagged ? '<p class="ui-note">알림은 하루에 한 번 보냅니다. 오늘은 이미 알렸습니다.</p>' : ''}${x.kind === 'table' ? '<p class="ui-note">엑셀의 모든 칸은 글자로 들어갑니다. 합계를 내려면 그 열을 고르고 엑셀에서 「숫자로 변환」을 누르세요.</p>' : ''}
        <div class="ui-bar"><select id="clFilter" aria-label="낸 사람 고르기">${[['all', '모두 보기'], ['todo', '안 낸 사람만'], ['done', '낸 사람만']].map(([k, t]) => `<option value="${k}" ${k === filter ? 'selected' : ''}>${t}</option>`).join('')}</select></div>
        <div class="ui-scroll"><table class="ui-table"><thead><tr><th>이름</th><th>부서</th><th>${last}</th><th>낸 때</th></tr></thead><tbody>${list.map(p => `<tr><td>${h(p.name)}${p.asked ? '' : ' <span class="ui-pill">지금은 대상 아님</span>'}</td><td>${h(p.dept)}</td><td>${p.done ? cell(p) : '<span class="ui-pill">안 냄</span>'}</td><td>${h(when(p.at))}</td></tr>`).join('') || '<tr><td colspan="4">해당하는 사람이 없습니다.</td></tr>'}</tbody></table></div></section>`}`;
  }

  // ---------------------------------------------------------------- 내기
  async function give(id) {
    const x = info.inbox.find(i => i.id === id), d = el('clGive'); if (!x) return;
    const mine = x.mine, shut = x.closed || !x.asked, drop = (accept, kind, max) => `<div class="ui-drop" data-kind="${kind}"><input type="file" name="handIn" accept="${accept}" required></div><small>${kind}, ${limit(max)}까지${mine ? '. 새로 내면 전에 낸 것과 바뀝니다' : ''}</small>`;
    const ask = shut ? '' : x.kind === 'line' ? (x.choices.length ? `<fieldset><legend>답</legend><div class="ui-checks">${x.choices.map(c => `<label><input type="radio" name="answer" value="${h(c)}" required ${mine?.answer === c ? 'checked' : ''}>${h(c)}</label>`).join('')}</div></fieldset>`
        : `<label class="ui-field">답<input name="answer" maxlength="200" required autocomplete="off" value="${h(mine?.answer || '')}"></label>`)
      : x.kind === 'table' ? `<div class="ui-field">1. 양식을 받아 채우기 <small>머리글 줄은 그대로 두세요: ${h(x.columns.join(', '))}</small><div>${link('form.xlsx', x.id, '양식 내려받기')}</div></div>
        <label class="ui-field">2. 채운 엑셀 올리기${drop('.xlsx', '엑셀(.xlsx)', info.maxXlsx)}</label>`
      : `<label class="ui-field">파일${drop(info.types.map(t => '.' + t).join(','), info.types.join('·'), info.maxFile)}</label>`;
    d.innerHTML = `<form class="ui-form"><div class="modal-title"><h2 id="clGiveTitle">${h(x.title)}</h2><button type="button" class="close" aria-label="닫기">✕</button></div>
      <p class="ui-note">${h(`${x.owner} 선생님 · ${x.dueText}까지${x.closed ? ' · 마감됨' : x.asked ? '' : ' · 지금은 받을 사람이 아니어서 바꿀 수 없습니다'}`)}</p>${x.note ? `<p class="fx-text">${h(x.note)}</p>` : ''}
      ${mine ? `<p>낸 것: <b>${h(x.kind === 'line' ? mine.answer : x.kind === 'table' ? mine.count + '줄' : mine.file?.shown || '')}</b> <small>${h(when(mine.at))}</small>${mine.file ? ` ${link('file', mine.file.id, '내려받기')}` : ''}</p>` : ''}${ask}
      <p class="ui-note">${x.open ? '이 답은 요청을 받은 선생님 모두에게 보입니다.' : `낸 것은 ${h(x.owner)} 선생님과 관리자만 봅니다.`}</p>${x.open ? '<ul class="ui-rows" id="clShared"></ul>' : ''}
      <p class="ui-status" role="alert"></p><div class="ui-bar end">${mine && !x.closed ? '<button type="button" class="ui-danger" data-withdraw>낸 것 거두기</button>' : ''}<button type="button" data-cancel>${shut ? '닫기' : '취소'}</button>${shut ? '' : `<button type="submit" class="primary">${mine ? '바꿔 내기' : '내기'}</button>`}</div></form>`;
    const f = d.querySelector('form');
    const send = async (path, data, text) => {
      const go = [...f.querySelectorAll('button')]; go.forEach(b => { b.disabled = true; }); bad(f, '');
      try { const out = await req(path, data); d.close(); toast(typeof text === 'function' ? text(out) : text); await load(); } catch (e) { bad(f, e.message); } finally { go.forEach(b => { b.disabled = false; }); }
    };
    f.onclick = e => {
      if (e.target.closest('.close,[data-cancel]')) d.close();
      else if (e.target.closest('[data-withdraw]') && confirm('낸 것을 거둘까요? 되돌릴 수 없습니다.')) send('withdraw', { id }, '거두었습니다.');
    };
    f.onsubmit = async e => {
      e.preventDefault();
      if (x.kind === 'line') return send('answer', { id, answer: f.elements.answer.value }, '냈습니다.');
      const file = f.elements.handIn.files[0], max = x.kind === 'table' ? info.maxXlsx : info.maxFile;
      if (file.size > max) return bad(f, `파일은 ${limit(max)}까지 올릴 수 있습니다. 고른 파일은 ${size(file.size)}입니다.`);
      let data; try { data = await readFile(file); } catch (err) { return bad(f, err.message); }
      send('upload', { id, name: file.name, file: data }, out => (x.kind === 'table' ? `${out.count}줄을 냈습니다.` : '냈습니다.'));
    };
    if (!d.open) d.showModal();
    if (x.open && x.asked) try {
      const all = (await req('shared?id=' + id)).answers, box = d.querySelector('#clShared');
      if (box) box.innerHTML = all.map(a => `<li class="ui-row wide"><div><b>${h(a.name)}</b><small>${h(a.dept)}</small></div><span>${h(a.answer)}</span></li>`).join('') || '<li class="ui-empty">아직 답한 선생님이 없습니다.</li>';
    } catch (e) { bad(f, e.message); }
  }

  // ---------------------------------------------------------------- 만들기·고치기
  async function edit(x) {
    const d = el('clEdit'), who = await req('people'), rules = x ? x.rules.map(r => ({ ...r })) : [];
    const kinds = x ? `<p class="ui-note">취합 방법: ${KIND[x.kind]}. 방법과 ${x.kind === 'table' ? '양식은' : '고를 답은'} 만든 뒤에 바꿀 수 없습니다.</p>`
      : `<fieldset><legend>취합 방법</legend><div class="cl-kinds">${Object.keys(KIND).map((k, i) => `<label><input type="radio" name="kind" value="${k}" ${i ? '' : 'checked'}><span><b>${KIND[k]}</b><small>${HOW[k]}</small></span></label>`).join('')}</div></fieldset>
        <label class="ui-field" data-for="line">고를 답 <small>한 줄에 하나, 12개까지. 비워 두면 짧은 글로 받습니다</small><textarea name="choices" rows="3" placeholder="참석&#10;불참"></textarea></label>
        <div data-for="table"><label class="ui-field">엑셀 양식 <small>.xlsx, 1MB까지. 첫 시트를 씁니다</small><div class="ui-drop" data-kind="엑셀(.xlsx)"><input type="file" name="blankForm" accept=".xlsx"></div></label>
          <label class="ui-field">머리글(칸 이름)이 있는 줄<select name="head"><option value="0">알아서 찾기</option>${[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(n => `<option value="${n}">${n}번째 줄</option>`).join('')}</select><small>만든 뒤 화면에 찾은 머리글이 나옵니다. 다르면 지우고 줄을 골라 다시 만드세요.</small></label></div>`;
    d.innerHTML = `<form class="ui-form"><div class="modal-title"><h2 id="clEditTitle">${x ? '취합 고치기' : '새 취합 만들기'}</h2><button type="button" class="close" aria-label="닫기">✕</button></div>
      <p class="cl-warn">학생 개인정보(이름, 학번, 연락처, 성적, 건강 정보 등)를 걷지 마세요. 그런 자료는 나이스에서 다룹니다.</p>
      <label class="ui-field">제목<input name="title" maxlength="80" required autocomplete="off" value="${h(x?.title || '')}" placeholder="예: 2학기 동아리 계획"></label>
      <label class="ui-field">안내 <small>적지 않아도 됩니다</small><textarea name="note" rows="2" maxlength="300">${h(x?.note || '')}</textarea></label>${kinds}
      <fieldset><legend>받을 사람</legend><ul class="gr-who" id="clWho"></ul><select id="clAdd" aria-label="받을 사람 더하기"></select><small>부서·직위로 고르면 명렬이 바뀔 때 받을 사람도 따라 바뀝니다.</small></fieldset>
      <div class="ui-fields"><label class="ui-field">마감 <small>그날 밤까지 받습니다</small><input type="date" name="due" required min="${iso(0)}" max="${iso(365)}" value="${x ? x.due : iso(7)}" ${x?.closed ? 'disabled' : ''}></label>
        <label class="ui-field">답과 파일 지우기 <small>지우기 전에 알려 드립니다</small><select name="keep">${info.keeps.map(n => `<option value="${n}" ${n === (x ? x.keep : info.keep) ? 'selected' : ''}>마감 ${n}일 뒤</option>`).join('')}</select></label></div>
      <div class="ui-checks" data-for="line"><label><input type="checkbox" name="open" ${x?.open ? 'checked' : ''}>서로 보이게 <small>받은 선생님 모두가 서로의 답을 봅니다. 답이 들어온 뒤에는 켤 수 없습니다</small></label></div>
      <p class="ui-status" role="alert"></p><div class="ui-bar end"><button type="button" data-cancel>취소</button><button type="submit" class="primary">${x ? '저장' : '만들고 알리기'}</button></div></form>`;
    const f = d.querySelector('form'), has = (t, w) => rules.some(r => r.type === t && r.who === w);
    const kind = () => (x ? x.kind : f.elements.kind.value);
    const people = () => {
      const opt = (t, w, text) => (has(t, w) ? '' : `<option value="${h(`${t}:${w}`)}">${h(text)}</option>`);
      el('clWho').innerHTML = rules.map((r, i) => `<li>${h(r.label)}<button type="button" data-drop="${i}" aria-label="${h(r.label)} 빼기">✕</button></li>`).join('') || '<li class="none">아직 고르지 않았습니다</li>';
      el('clAdd').innerHTML = `<option value="">＋ 부서·직위·선생님 고르기</option>${[['묶음', opt('all', '', `모두 (${who.total}명)`) + opt('head', '', `부장교사 모두 (직위에 「부장」, ${who.heads}명)`)], ['부서', who.dept.map(v => opt('dept', v, v)).join('')],
        ['직위', who.position.map(v => opt('position', v, v)).join('')], ['개인', who.person.map(p => opt('person', p.id, p.name + (p.dept ? ` (${p.dept})` : ''))).join('')]].map(([t, o]) => (o ? `<optgroup label="${t}">${o}</optgroup>` : '')).join('')}`;
    };
    const swap = () => { f.querySelectorAll('[data-for]').forEach(b => { b.hidden = b.dataset.for !== kind(); }); if (f.elements.blankForm) f.elements.blankForm.required = kind() === 'table'; };
    f.onchange = e => {
      if (e.target.name === 'kind') swap();
      if (e.target.id !== 'clAdd' || !e.target.value) return;
      const v = e.target.value, type = v.slice(0, v.indexOf(':')), text = e.target.selectedOptions[0].textContent;
      rules.push({ type, who: v.slice(v.indexOf(':') + 1), label: type === 'all' ? '모두' : type === 'head' ? '부장교사 모두' : text }); people();
    };
    f.onclick = e => { const b = e.target.closest('button'); if (!b) return; if (b.matches('.close,[data-cancel]')) d.close(); else if (b.dataset.drop) { rules.splice(+b.dataset.drop, 1); people(); } };
    f.onsubmit = async e => {
      e.preventDefault(); const go = f.querySelector('[type=submit]'), v = f.elements;
      if (!rules.length) return bad(f, '받을 사람을 골라 주세요.');
      go.disabled = true; bad(f, '');
      try {
        const file = kind() === 'table' && !x ? v.blankForm.files[0] : null;
        const out = await req('save', { ...(x ? { id: x.id } : { kind: kind() }), title: v.title.value, note: v.note.value, rules: rules.map(({ type, who: w }) => ({ type, who: w })), due: v.due.value, keep: +v.keep.value, open: kind() === 'line' && v.open.checked,
          ...(x || kind() !== 'line' ? {} : { choices: v.choices.value.split('\n').map(t => t.trim()).filter(Boolean) }), ...(file ? { form: await readFile(file), formName: file.name, head: +v.head.value } : {}) });
        d.close(); tab = x && tab === 'all' ? 'all' : 'made'; filter = 'all'; shown = { id: out.id }; await load(); window.scrollTo(0, 0);
        ui.say(x ? '저장했습니다.' : `만들고 ${out.total}명에게 요청했습니다.${out.columns.length ? ` ${out.head}번째 줄을 머리글로 읽었습니다.` : ''}`);
      } catch (err) { bad(f, err.message); } finally { go.disabled = false; }
    };
    people(); swap(); d.showModal(); f.elements.title.focus();
  }

  // ---------------------------------------------------------------- 누르기
  const change = (fn, message) => ui.act(async () => { const out = await fn(); await load(); ui.say(typeof message === 'function' ? message(out) : message); });
  ui.dialog.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return; const d = b.dataset, x = shown;
    if (d.clTab) { tab = d.clTab; ui.say(''); draw(); }
    else if (d.clShow) ui.act(async () => { filter = 'all'; shown = await req('detail?id=' + d.clShow); draw(); window.scrollTo(0, 0); });
    else if (d.cl === 'back') { shown = null; ui.say(''); draw(); }
    else if (d.cl === 'new') ui.act(() => edit(null));
    else if (d.cl === 'edit') ui.act(() => edit(x));
    else if (d.cl === 'nag') change(() => req('nag', { id: x.id }), out => `${out.sent}명에게 다시 알렸습니다.`);
    else if (d.cl === 'close') { if (confirm(`「${x.title}」을(를) 지금 마감할까요?\n다시 열 때까지 아무도 낼 수 없습니다.`)) change(() => req('close', { id: x.id }), '마감했습니다.'); }
    else if (d.cl === 'delete') { if (confirm(`「${x.title}」을(를) 지울까요?\n받은 답과 파일도 모두 지워지고 되돌릴 수 없습니다.`)) change(async () => { await req('delete', { id: x.id }); shown = null; }, '지웠습니다.'); }
  });
  ui.dialog.addEventListener('change', e => { if (e.target.id === 'clFilter') { filter = e.target.value; draw(); } });
  ui.dialog.addEventListener('submit', e => { e.preventDefault(); if (e.target.id === 'clReopen') { const due = e.target.elements.due.value; change(() => req('reopen', { id: shown.id, due }), '다시 열었습니다. 안 낸 선생님에게는 [다시 알리기]로 알려 주세요.'); } });
  document.addEventListener('click', e => { const b = e.target.closest('[data-cl-give],[data-cl=open]'); if (b) b.dataset.clGive ? give(b.dataset.clGive) : open('inbox'); });

  async function open(which) { if (which) tab = which; shown = null; ui.dialog.showModal(); ui.say(''); draw(); await ui.act(load); }
  let was = '';
  const watch = () => { const now = `${body.classList.contains('has-staff')}|${body.classList.contains('is-admin')}|${usable()}`; if (now === was) return; was = now; if (!usable()) { ['clGive', 'clEdit'].forEach(i => el(i).close()); shown = null; } load(); };
  new MutationObserver(watch).observe(body, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('campus-staff-session', load);
  window.addEventListener('campus-staff-logout', () => { info = EMPTY; shown = null; ['clGive', 'clEdit'].forEach(i => el(i).close()); load(); });
  setTimeout(watch, 1500); setInterval(() => { if (!document.hidden && usable() && !el('clGive').open && !el('clEdit').open) load(); }, 10 * 60 * 1000);
  return { open, give, usable };
})();
