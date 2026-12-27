'use strict';
// 인수인계 장: 업무마다 다음 분께 알려 줄 것을 여섯 칸에 적습니다. 누가 보고 고치는지는 서버(server/handover.py)가 정합니다.
// 메뉴를 따로 두지 않고 「학교 생활 안내 › 업무분장」과 홈의 「할 일」에서 엽니다. 관리자는 같은 자리에서 날짜와 다음 업무분장을 봅니다.
window.CampusHandover = (function () {
  const { h, el, call } = window.CampusUI, body = document.body;
  const get = p => call('/api/handover/' + p), post = (p, d) => call('/api/handover/' + p, d || {});
  const signed = () => body.matches('.has-staff,.is-admin'), usable = () => signed() && window.CampusHome?.features?.().staff !== 'off';
  const nice = iso => { const [y, m, d] = iso.split('-').map(Number); return `${m}월 ${d}일(${'일월화수목금토'[new Date(y, m - 1, d).getDay()]})`; };
  const long = iso => (iso.slice(0, 4) === String(new Date().getFullYear()) ? '' : `${iso.slice(0, 4)}년 `) + nice(iso);
  const PARTS = [['about', '어떤 일인가요', '한두 줄이면 됩니다.'], ['left', '지금 남은 일', '끝나지 않아 다음 분이 이어서 해야 하는 일입니다.'], ['year', '한 해에 하는 일', '언제 무엇을 하는지 적으면 다음 분이 미리 준비할 수 있습니다.'],
    ['where', '자료가 있는 곳', '폴더, K-에듀파인 과제, 책장처럼 찾아갈 자리를 적습니다. 비밀번호는 적지 마세요.'], ['who', '물어볼 곳', '업체, 교육청 담당 부서, 함께 하는 선생님입니다. 개인 휴대전화 말고 업무용 번호를 적으세요.'], ['tips', '꼭 하고 싶은 말', '하면서 알게 된 것, 헷갈리기 쉬운 것을 적습니다.']];
  const COLS = { left: [['what', '할 일', 120], ['until', '언제까지', 30], ['state', '어디까지 했나', 200]], year: [['when', '언제'], ['what', '할 일', 120], ['tip', '알아 둘 것', 200]], where: [['place', '어디', 60], ['path', '자세한 자리', 300]], who: [['name', '누구', 60], ['why', '무슨 일로', 120], ['call', '연락', 60]] };
  const STATUS = { none: ['', '아직'], asked: ['warn', '아직'], writing: ['accent', '적는 중'], done: ['good', '다 적음'], taken: ['good', '넘겨받음'] };
  const pill = x => `<span class="ui-pill ${STATUS[x.status][0]}">${STATUS[x.status][1]}</span>`;
  let list = null, x = null, panel = '', next = null, timer = 0, dirty = false, saving = null, stopped = false;

  body.insertAdjacentHTML('beforeend', `<dialog id="hoSheet" class="ui-modal" aria-labelledby="hoTitle"></dialog><dialog id="hoNext" class="ui-modal" aria-labelledby="hnTitle"></dialog>
  <dialog id="hoDays" class="ui-modal" aria-labelledby="hdTitle"></dialog>`);

  // ---------------------------------------------------------------- 불러오기
  // 첫 겨울의 날짜를 정하지 않은 학교: 관리자의 「확인할 것」에 한 줄로 보입니다.
  let offered = false;
  const nudge = () => { const now = !!list?.days?.offer; if (now !== offered) { offered = now; window.CampusHome?.redraw(); } };
  const take = out => { if (out?.list) list = out.list; if (out?.next) next = out.next; fill(); window.CampusReminders?.repaint(); nudge(); return out; };
  async function load() {
    if (!usable()) { list = null; fill(); nudge(); return window.CampusReminders?.repaint(); }
    try { take({ list: await get('list') }); } catch { list = null; fill(); }
  }
  const act = (fn, say) => fn().catch(e => { if (say) { const s = el(say); s.textContent = e.message; s.classList.add('bad'); s.scrollIntoView({ block: 'nearest' }); } else toast(e.message); });

  // ---------------------------------------------------------------- 홈의 「할 일」: 적을 장과 받을 장
  function home() {
    if (!list) return '';
    const write = list.sheets.filter(s => s.role === 'own' && s.asked && s.status !== 'done'), get = list.sheets.filter(s => s.role === 'next' && s.told), all = [...get, ...write];
    return all.length ? `<ul class="ui-rows">${all.slice(0, 4).map(s => `<li class="ui-row new"><span class="ui-pill warn">${s.role === 'next' ? '받기' : list.close ? `${+list.close.slice(5, 7)}월 ${+list.close.slice(8)}일` : '적기'}</span>
      <div><b title="${h(s.title)}">인수인계 장: ${h(s.title)}</b><small>${s.role === 'next' ? `${h(s.keeper)} 선생님이 ${s.written ? '남긴 글입니다' : '아직 적지 않았습니다'}` : s.status === 'writing' ? '적는 중입니다. 마치면 [다 적었습니다]를 누르세요' : '다음 분께 알려 줄 것을 적어 주세요'}</small></div>
      <div class="ui-row-actions"><button type="button" data-ho-open="${h(s.id)}">${s.role === 'next' ? '열기' : '적기'}</button></div></li>`).join('')}</ul>${all.length > 4 ? `<button type="button" class="ui-link" data-ho-duties>인수인계 장 모두 보기 (${all.length}개)</button>` : ''}` : '';
  }

  // ---------------------------------------------------------------- 업무분장 화면에 붙는 것
  function fill() {
    const top = el('hoTop'); if (!top) return;
    document.querySelectorAll('[data-ho-duty]').forEach(s => {
      const have = list?.sheets.filter(x => x.duty === s.dataset.hoDuty && (x.written || x.role === 'own')) || [];
      s.innerHTML = have.map(x => `<button type="button" class="ui-link ho-link" data-ho-open="${h(x.id)}">인수인계 장${x.title === x.dutyTitle ? '' : `: ${h(x.title)}`}</button>`).join('');
    });
    top.innerHTML = list ? (list.uid ? mineBox() : '') + (list.admin ? adminBox() : '') : '';
  }
  const sheetRow = (s, more = '') => `<li class="ui-row">${s.role === 'next' ? `<span class="ui-pill warn">받을 장</span>` : s.role === 'past' ? '<span class="ui-pill">넘겨줌</span>' : pill(s)}<div><b>${h(s.title)}</b><small>${h([s.role === 'next' ? `${s.keeper} 선생님이 ${s.written ? '적음' : '아직 적지 않음'}` : s.duty ? (s.dutyTitle === s.title ? '' : `업무 「${s.dutyTitle}」`) : '받을 업무가 정해지지 않음',
    s.role !== 'next' && s.duty && s.holder !== s.keeper ? `지금 담당 ${s.holder || '미정'}` : ''].filter(Boolean).join(' · ') || (s.written ? '다음 해에 고쳐 쓸 수 있습니다' : '아직 적은 것이 없습니다'))}</small></div><div class="ui-row-actions">${more}<button type="button" data-ho-open="${h(s.id)}">${s.role === 'own' ? (s.written ? '고치기' : '적기') : '열기'}</button></div></li>`;
  function mineBox() {
    const mine = list.sheets.filter(s => s.role !== 'admin'), bare = list.mine.filter(id => !list.sheets.some(s => s.duty === id));
    const titles = id => window.CampusStaff?.duty?.(id) || '내 업무';
    if (!mine.length && !bare.length) return '';
    return `<section class="ui-section"><h2>내 인수인계 장</h2><p>다음에 이 일을 맡을 분께 알려 줄 것을 적어 둡니다. 나와 다음 담당, 관리자만 봅니다. 맡은 업무 안에 여러 가지 일이 있으면 장을 나눠 적으세요. 업무가 다르게 나뉘어도 장마다 맞는 분께 갑니다.</p>
      <ul class="ui-rows">${mine.map(s => sheetRow(s, s.role === 'own' && list.mine.includes(s.duty) ? `<button type="button" data-ho-add="${h(s.duty)}" data-more="1">장 더하기</button>` : '')).join('')}${bare.map(id => `<li class="ui-row"><span class="ui-pill">아직</span><div><b>${h(titles(id))}</b><small>아직 적은 것이 없습니다</small></div><div class="ui-row-actions"><button type="button" data-ho-add="${h(id)}">적기</button></div></li>`).join('')}</ul></section>`;
  }
  function adminBox() {
    const d = list.days, all = list.sheets, count = k => all.filter(s => s.status === k).length, lost = all.filter(s => !s.duty), late = all.filter(s => s.asked && s.status !== 'done');
    const steps = [[d.ask, '업무를 맡은 모두에게 적어 달라고 알림', d.asked], [d.close, '적기 마감. 사흘 전에 아직 안 적은 분께 다시 알림'], [d.give, '새 담당에게 받을 장을 알림. 준비해 둔 다음 업무분장도 이날 적용']];
    return `<section class="ui-section"><h2>인수인계<span class="ui-fill"></span><button type="button" data-ho="days">날짜 바꾸기</button><button type="button" data-ho="next">다음 업무분장</button></h2>
      ${d.offer ? `<div class="ui-note ho-offer"><b>이번 겨울에는 저절로 알리지 않습니다.</b> 12월 15일이 지난 뒤에 처음 켜서 첫 알림이 ${h(long(d.ask))}로 잡혀 있습니다. 이번 2월 인수인계에 쓰려면 날짜를 정해 주세요. 정하기 전에는 아무에게도 알리지 않습니다.<div class="ui-actions"><button type="button" class="primary" data-ho="offer">이번 겨울 날짜 정하기</button><button type="button" data-ho="skip">이번에는 쓰지 않기</button></div></div>` : ''}
      ${d.on ? `<ul class="ui-rows ho-days">${steps.map(([day, text, sent]) => `<li class="ui-row wide"><div><b>${h(long(day))}</b><small>${text}${sent ? ' (보냄)' : ''}</small></div></li>`).join('')}</ul>` : '<p>해마다 보내는 알림을 꺼 두었습니다. [날짜 바꾸기]에서 켤 수 있습니다.</p>'}
      ${d.silent ? '<p class="ui-note bad">「사용할 기능」에서 기한 알림을 꺼 두어 선생님 PC에는 뜨지 않고 이 화면에만 보입니다.</p>' : ''}
      ${all.length ? `<div class="ui-bar"><span>다 적음 ${count('done') + count('taken')} · 적는 중 ${count('writing')} · 아직 ${count('asked')}</span>${list.late ? `<button type="button" data-ho="remind">마치지 않은 ${list.late}명에게 다시 알리기</button>` : ''}${list.untold && !d.asked ? `<button type="button" data-ho="tell">새 담당에게 지금 알리기 (${list.untold}개)</button>` : ''}</div>` : ''}
      ${lost.length ? `<p><b>업무가 없어져 갈 곳을 잃은 장이 ${lost.length}개 있습니다.</b> 열어서 보낼 업무를 골라 주세요.</p><ul class="ui-rows">${lost.map(s => sheetRow(s)).join('')}</ul>` : ''}
      ${late.length ? `<details><summary>아직 다 적지 않은 장 ${late.length}개</summary><ul class="ui-rows">${late.map(s => `<li class="ui-row">${pill(s)}<div><b>${h(s.title)}</b><small>${h(s.keeper)} 선생님${s.here ? '' : ' (재직 중 아님)'}</small></div></li>`).join('')}</ul></details>` : ''}</section>`;
  }

  // ---------------------------------------------------------------- 장 하나
  const area = (k, v, max, tip) => `<textarea data-t="${k}" rows="${k === 'tips' ? 5 : 2}" maxlength="${max}" aria-label="${tip}">${h(v)}</textarea>`;
  const line = (part, r = {}) => `<li class="ho-line ho-${part}">${COLS[part].map(([k, name, max]) => (k === 'when' ? `<select data-c="when" aria-label="언제">${x.when.map(w => `<option ${w === (r.when || x.when[0]) ? 'selected' : ''}>${w}</option>`).join('')}</select>`
    : `<input data-c="${k}" maxlength="${max}" placeholder="${name}" aria-label="${name}" autocomplete="off" value="${h(r[k])}">`)).join('')}<button type="button" class="ui-danger" data-ho="cut" aria-label="이 줄 지우기">지우기</button></li>`;
  const lines = part => `<ul class="ho-lines" data-part="${part}">${(x.body[part].length ? x.body[part] : [{}]).map(r => line(part, r)).join('')}</ul><div class="ui-bar"><button type="button" data-ho="row" data-part="${part}">줄 추가</button>${helpers(part)}</div>`;
  function helpers(part) {
    if (part !== 'left' && part !== 'year') return '';
    const dues = x.deadlines.filter(d => part === 'year' || !d.over);
    return `${part === 'year' ? `<select data-ho-example aria-label="보기에서 가져오기"><option value="">보기에서 가져오기</option>${[...x.examples.keys()].sort((a, b) => x.examples[b].fits - x.examples[a].fits).map(i => `<option value="${i}">${h(x.examples[i].title)}${x.examples[i].fits ? ' (이 업무와 비슷함)' : ''}</option>`).join('')}</select>` : ''}
      ${dues.length ? `<select data-ho-due="${part}" aria-label="내 기한 알림에서 가져오기"><option value="">내 기한 알림에서 가져오기</option>${dues.map((d, i) => `<option value="${x.deadlines.indexOf(d)}">${h(d.day)} ${h(d.title)}</option>`).join('')}</select>` : ''}`;
  }
  const shown = b => PARTS.map(([k, name], n) => `<section class="ho-part"><h2>${n + 1}. ${name}</h2>${typeof b[k] === 'string' ? (b[k] ? `<p class="ho-text">${h(b[k])}</p>` : '<p class="ui-empty">적지 않았습니다.</p>')
    : b[k].length ? `<div class="ui-scroll"><table class="ui-table"><thead><tr>${COLS[k].map(c => `<th>${c[1]}</th>`).join('')}</tr></thead><tbody>${b[k].map(r => `<tr>${COLS[k].map(c => `<td>${h(r[c[0]])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>` : '<p class="ui-empty">적지 않았습니다.</p>'}</section>`).join('');
  const by = () => [x.writer && `${x.writer} 선생님이 적음`, x.saved && nice(x.saved), x.dutyTitle && x.dutyTitle !== x.title ? `업무 「${x.dutyTitle}」` : '', x.duty ? `지금 담당 ${x.holder || '미정'}` : '받을 업무가 정해지지 않음'].filter(Boolean).join(' · ');
  function draw() {
    const own = x.role === 'own', move = own || x.role === 'admin';
    el('hoSheet').innerHTML = `<div class="ui-head"><div><h1 id="hoTitle">${own ? '인수인계 장' : h(x.title)}</h1><p>${h(by())}${x.role !== 'own' && x.extension ? ` · 내선 ${h(x.extension)}` : ''}</p></div><div class="ui-actions"><button type="button" data-ho="print">인쇄</button><button type="button" data-ho="xlsx">엑셀</button><button type="button" data-ho="close">닫기</button></div></div>
      <p class="ui-status" id="hoSay" role="status"></p>
      ${x.role === 'next' ? `<div class="ui-bar ho-take"><span>${x.written ? '읽고 나서 [잘 받았습니다]를 누르면 적은 분께 알리고, 그때부터 내가 고쳐 쓸 수 있습니다.' : `${h(x.keeper)} 선생님이 아직 적지 않았습니다. 받아서 내가 적을 수도 있습니다.`}${x.written && x.status === 'writing' ? ' 아직 적는 중인 장입니다.' : ''}</span><button type="button" class="primary" data-ho="take">잘 받았습니다</button></div>` : ''}
      ${own ? `<label class="ui-field">장 이름<input id="hoName" maxlength="80" value="${h(x.title)}" autocomplete="off"></label><p class="ui-note">적는 대로 저장됩니다. 비워 둔 칸이 있어도 됩니다. 학생 이름, 비밀번호, 개인 휴대전화 번호는 적지 마세요. 학교의 공식 인계인수서를 대신하지는 않습니다.</p>
        ${PARTS.map(([k, name, tip], n) => `<section class="ho-part"><h2>${n + 1}. ${name}</h2><p class="ui-note">${tip}</p>${k === 'about' ? area(k, x.body[k], 600, name) : k === 'tips' ? area(k, x.body[k], 3000, name) : lines(k)}</section>`).join('')}` : shown(x.body)}
      ${panel ? panelBox() : ''}
      <div class="ui-bar">${own && x.status !== 'done' ? '<button type="button" class="primary" data-ho="done">다 적었습니다</button>' : ''}${move ? `<button type="button" data-ho="panel" data-k="move">다른 업무로 보내기</button><button type="button" data-ho="panel" data-k="split">장 나누기</button><span class="ui-fill"></span><button type="button" class="ui-danger" data-ho="delete">장 지우기</button>` : ''}</div>`;
  }
  const targets = (none) => `<option value="">${none}</option>${x.targets.map(t => `<option value="${h(t.id)}">${h(t.title)}${t.holder ? ` (${h(t.holder)})` : ' (담당 미정)'}</option>`).join('')}`;
  function panelBox() {
    if (panel === 'move') return `<section class="ho-part" id="hoPanel"><h2>다른 업무로 보내기</h2><p>이 일이 다른 업무로 옮겨 가면 장도 그 업무로 보냅니다. 그 업무를 맡은 분이 받게 됩니다.</p><div class="ui-bar"><select id="hoTo" aria-label="보낼 업무">${targets('보낼 업무 고르기')}</select><button type="button" data-ho="move">보내기</button></div></section>`;
    return `<section class="ho-part" id="hoPanel"><h2>장 나누기</h2><p>새 장으로 보낼 줄을 고르세요. 「어떤 일인가요」와 「꼭 하고 싶은 말」은 두 장에 똑같이 남으니 나눈 뒤에 다듬어 주세요.</p>
      ${Object.keys(COLS).filter(k => x.body[k].length).map(k => `<h3>${PARTS.find(p => p[0] === k)[1]}</h3><div class="ui-checks ho-picks">${x.body[k].map((r, i) => `<label><input type="checkbox" data-pick="${k}:${i}">${h(COLS[k].map(c => r[c[0]]).filter(Boolean).join(' · '))}</label>`).join('')}</div>`).join('')}
      <div class="ui-fields"><label class="ui-field">새 장 이름<input id="hoSplitName" maxlength="80" autocomplete="off" placeholder="예: 배움터지킴이"></label><label class="ui-field">새 장을 둘 업무<select id="hoTo">${targets('같은 업무에 두기')}</select></label></div>
      <div class="ui-bar"><button type="button" data-ho="split">나누기</button></div></section>`;
  }
  const tell = (text, bad) => { const s = el('hoSay'); if (s) { s.textContent = text || ''; s.classList.toggle('bad', !!bad); } };
  function read() {
    const box = el('hoSheet'), out = {};
    box.querySelectorAll('[data-t]').forEach(t => { out[t.dataset.t] = t.value; });
    box.querySelectorAll('[data-part].ho-lines').forEach(u => { out[u.dataset.part] = [...u.children].map(li => Object.fromEntries([...li.querySelectorAll('[data-c]')].map(i => [i.dataset.c, i.value]))); });
    return out;
  }
  // 적는 대로 저장합니다. 저장하는 동안 더 적은 것은 이어서 한 번 더 저장하고, 화면은 다시 그리지 않습니다.
  const touch = () => { if (stopped) return; dirty = true; tell('적는 중입니다.'); clearTimeout(timer); timer = setTimeout(() => flush().catch(() => { }), 1200); };
  async function flush(done) {
    clearTimeout(timer);
    if (saving) await saving.catch(() => { });
    if (!x || x.role !== 'own' || (!dirty && !done)) return;
    if (stopped) throw Error('다른 화면에서 이 장을 먼저 고쳤습니다. 닫았다가 다시 열어 확인해 주세요.');
    dirty = false;
    saving = (async () => {
      const name = el('hoName').value.trim();
      try {
        const out = await post('save', { id: x.id, rev: x.rev, body: read(), ...(name ? { title: name } : {}), ...(done ? { done: true } : {}) });
        x = out.sheet; take(out); tell(out.phone ? '저장했습니다. 휴대전화로 보이는 번호가 있습니다. 개인 번호라면 지워 주세요.' : '저장했습니다.', out.phone);
      } catch (e) { dirty = true; if (e.status === 409) stopped = true; tell(e.message, true); throw e; }
    })();
    try { await saving; } finally { saving = null; }
  }
  async function open(id) {
    x = await get('sheet?id=' + encodeURIComponent(id)); start();
  }
  function start() { panel = ''; dirty = stopped = false; draw(); if (!el('hoSheet').open) el('hoSheet').showModal(); el('hoSheet').scrollTop = 0; }
  // 저장하지 못한 것이 있으면 한 번 묻고 닫습니다.
  async function close() {
    try { await flush(); } catch (e) { if (!confirm(`${e.message}\n\n저장하지 못한 내용을 버리고 닫을까요?`)) return; }
    clearTimeout(timer); dirty = false; x = null; el('hoSheet').close();
  }
  async function add(duty, more) {
    const title = more ? prompt('새 장의 이름을 적어 주세요. 예: 배움터지킴이') : '';
    if (more && !title?.trim()) return;
    const out = take(await post('add', { duty, ...(title ? { title } : {}) })); x = out.sheet; start();
  }
  const append = (part, r) => {
    const ul = el('hoSheet').querySelector(`.ho-lines[data-part="${part}"]`), last = ul.lastElementChild;
    if (last && ![...last.querySelectorAll('input')].some(i => i.value.trim())) last.remove();
    ul.insertAdjacentHTML('beforeend', line(part, r)); return ul.lastElementChild;
  };

  el('hoSheet').addEventListener('input', e => { if (e.target.matches('[data-t],[data-c],#hoName')) touch(); });
  el('hoSheet').addEventListener('cancel', e => { e.preventDefault(); close(); });
  el('hoSheet').addEventListener('change', e => {
    const t = e.target;
    if (t.matches('[data-ho-example]') && t.value) { x.examples[+t.value].rows.forEach(r => append('year', r)); t.value = ''; touch(); }
    if (t.matches('[data-ho-due]') && t.value) { const d = x.deadlines[+t.value]; append(t.dataset.hoDue, t.dataset.hoDue === 'left' ? { what: d.title, until: d.day } : { when: d.month, what: d.title }); t.value = ''; touch(); }
  });
  el('hoSheet').addEventListener('click', e => {
    const b = e.target.closest('[data-ho]'); if (!b) return;
    const what = b.dataset.ho, again = text => { panel = ''; dirty = false; draw(); tell(text); el('hoSheet').scrollTop = 0; };
    if (what === 'close') close();
    else if (what === 'row') { if (b.closest('section').querySelectorAll('.ho-line').length >= 40) return tell('한 칸에 40줄까지 적을 수 있습니다.', true); const ul = b.closest('section').querySelector('.ho-lines'); ul.insertAdjacentHTML('beforeend', line(b.dataset.part)); ul.lastElementChild.querySelector('input,select').focus(); }
    else if (what === 'cut') { const ul = b.closest('ul'); b.closest('li').remove(); if (!ul.children.length) ul.insertAdjacentHTML('beforeend', line(ul.dataset.part)); touch(); }
    else if (what === 'print') act(async () => { await flush(); window.print(); }, 'hoSay');
    else if (what === 'xlsx') act(async () => { await flush(); const a = Object.assign(document.createElement('a'), { href: '/api/handover/export.xlsx?id=' + x.id, download: '' }); body.append(a); a.click(); a.remove(); }, 'hoSay');
    else if (what === 'done') act(async () => { await flush(true); again('다 적었습니다. 고칠 것이 생기면 언제든 다시 고칠 수 있습니다.'); }, 'hoSay');
    else if (what === 'take') act(async () => { if (x.status === 'writing' && !confirm(`${x.keeper} 선생님이 아직 적는 중입니다. 지금 받으면 그 선생님은 더 고칠 수 없습니다. 받을까요?`)) return; const out = take(await post('take', { id: x.id })); x = out.sheet; again('잘 받았습니다. 이제 이 장을 고쳐 쓸 수 있습니다.'); }, 'hoSay');
    else if (what === 'panel') act(async () => { await flush(); if (b.dataset.k === 'split' && !Object.keys(COLS).some(k => x.body[k].length)) throw Error('아직 나눌 줄이 없습니다. 할 일이나 자료를 적은 뒤에 나눠 주세요.'); panel = panel === b.dataset.k ? '' : b.dataset.k; draw(); el('hoPanel')?.scrollIntoView({ block: 'nearest' }); }, 'hoSay');
    else if (what === 'move') act(async () => { const to = el('hoTo'); if (!to.value) throw Error('보낼 업무를 고르세요.'); const name = to.selectedOptions[0].text, out = take(await post('move', { id: x.id, rev: x.rev, to: to.value })); x = out.sheet; if (!x) { el('hoSheet').close(); return toast(`${name}으로 보냈습니다.`); } again(`「${name}」 업무로 보냈습니다.`); }, 'hoSay');
    else if (what === 'split') act(async () => {
      const rows = {}; el('hoPanel').querySelectorAll('[data-pick]:checked').forEach(i => { const [k, n] = i.dataset.pick.split(':'); (rows[k] ||= []).push(+n); });
      const out = take(await post('split', { id: x.id, rev: x.rev, title: el('hoSplitName').value, rows, ...(el('hoTo').value ? { to: el('hoTo').value } : {}) })); x = out.sheet; again('장을 나눴습니다. 지금 보이는 것이 새 장입니다.');
    }, 'hoSay');
    else if (what === 'delete' && confirm(`「${x.title}」 인수인계 장을 지울까요? 되돌릴 수 없습니다.`)) act(async () => { clearTimeout(timer); if (saving) await saving.catch(() => { }); take(await post('delete', { id: x.id, rev: x.rev })); dirty = false; x = null; el('hoSheet').close(); toast('장을 지웠습니다.'); }, 'hoSay');
  });
  window.addEventListener('beforeunload', e => { if (dirty) { flush().catch(() => { }); e.preventDefault(); } });

  // ---------------------------------------------------------------- 관리자: 날짜
  function days(offer) {
    const d = { ...list.days, ...offer };
    el('hoDays').innerHTML = `<form class="ui-form"><div class="ui-head"><div><h1 id="hdTitle">인수인계 날짜</h1><p>${offer ? '가까운 날짜를 넣어 두었습니다. 학교에 맞게 고친 뒤 저장하세요. 저장하면 첫 날짜의 아침 8시에 업무를 맡은 모두에게 알립니다. 다음 해부터는 12월 15일에 알립니다.' : d.once ? '이번에 알린 뒤, 다음 해부터는 12월 15일에 알립니다.' : '한 번 정해 두면 해마다 같은 날에 알립니다.'}</p></div></div>
      <div class="ui-checks"><label><input type="checkbox" id="hdOn" ${d.on ? 'checked' : ''}>해마다 알리기</label></div>
      <label class="ui-field">적어 달라고 알릴 날${d.asked ? ' <small>올해는 이미 보냈습니다</small>' : ''}<input type="date" id="hdAsk" value="${d.ask}" ${d.asked ? 'disabled' : ''} required></label>
      <label class="ui-field">적기 마감 <small>사흘 전에 아직인 분께 다시 알립니다</small><input type="date" id="hdClose" value="${d.close}" required></label>
      <label class="ui-field">새 담당에게 알릴 날 <small>준비해 둔 다음 업무분장도 이날 적용됩니다</small><input type="date" id="hdGive" value="${d.give}" required></label>
      <p class="ui-status bad" id="hdSay" role="status"></p><div class="ui-actions"><button type="button" id="hdCancel">취소</button><button class="primary">저장</button></div></form>`;
    el('hdCancel').onclick = () => el('hoDays').close();
    el('hoDays').querySelector('form').onsubmit = e => { e.preventDefault(); act(async () => { take(await post('days', { on: el('hdOn').checked, ask: el('hdAsk').value, close: el('hdClose').value, give: el('hdGive').value })); el('hoDays').close(); toast('저장했습니다.'); }, 'hdSay'); };
    el('hoDays').showModal();
  }

  // ---------------------------------------------------------------- 관리자: 다음 업무분장
  const KIND = { new: ['accent', '새 업무'], join: ['accent', '합침'], cut: ['accent', '나눔'], name: ['', '이름 바뀜'], who: ['', '담당 바뀜'] };
  function drawNext(text, bad) {
    const n = next, d = el('hoNext'), at = d.scrollTop;
    d.innerHTML = `<div class="ui-head"><div><h1 id="hnTitle">다음 업무분장</h1><p>올해 것과 견주어 바뀐 업무만 보여 줍니다. 인수인계 장은 일을 따라 새 담당에게 갑니다.</p></div><button type="button" data-hn="close">닫기</button></div>
      <p class="ui-status ${bad ? 'bad' : ''}" id="hnSay" role="status">${h(text)}</p>
      ${n.ready ? nextView(n) : `<ol class="ho-steps"><li><b>올해 업무분장을 엑셀로 받습니다.</b> 지금 업무 ${n.now}개가 들어 있습니다.<div class="ui-bar"><a class="ui-button" href="/api/handover/next.xlsx" download>엑셀로 받기</a></div></li>
        <li><b>내년에 맞게 고칩니다.</b> 업무를 나누면 줄을 복사하고 「올해 업무」 칸은 그대로 둡니다. 합치면 「올해 업무」에 두 이름을 ; 으로 이어 적습니다.</li>
        <li><b>고친 파일을 올립니다.</b> 올려도 바로 바뀌지 않고, 바뀐 것만 먼저 보여 줍니다.<div class="ui-drop" data-kind="엑셀"><label class="ui-field">파일 선택<input type="file" id="hnFile" accept=".xlsx"></label></div></li></ol>`}`;
    d.scrollTop = at;
  }
  function nextView(n) {
    const pick = (r) => `<select data-hn-who="${r.key}" aria-label="${h(r.title)} 담당"><option value="">${r.unknown ? `미정 (${h(r.unknown)})` : '미정'}</option>${n.people.map(p => `<option value="${h(p.id)}" ${p.id === r.staffId ? 'selected' : ''}>${h([p.name, p.dept].filter(Boolean).join(' · '))}</option>`).join('')}</select>`;
    const from = r => r.was.length ? r.was.map(w => `<span class="ho-was">${h(w.title)} <small>${h(w.holder || '미정')}</small><button type="button" class="ui-link" data-hn="unwas" data-key="${r.key}" data-id="${h(w.id)}" aria-label="${h(w.title)} 빼기">빼기</button></span>`).join('') : '<span class="ui-note">없음</span>';
    return `<p>${n.auto ? `<b>${h(long(n.auto))} 아침 8시에 저절로 바뀝니다.</b> 그때까지 관리자에게만 보입니다.` : '<b>저절로 바뀌지 않습니다.</b> 새 담당에게 알릴 날이 반년 넘게 남았거나 알림을 꺼 두었습니다. [날짜 바꾸기]에서 날을 당기거나, 확인한 뒤 [지금 바꾸기]를 누르세요.'} 올해 ${n.now}개, 다음 ${n.next}개이고 ${n.same}개는 그대로입니다.</p>
      <h2>바뀐 업무 ${n.changed.length}개</h2>${n.changed.length ? `<ul class="ui-rows">${n.changed.map(r => `<li class="ui-row ho-change"><span class="ui-pill ${KIND[r.kind][0]}">${KIND[r.kind][1]}</span><div><b>${h(r.title)}</b>
        <div class="ho-from"><small>올해 업무</small>${from(r)}<select data-hn-was="${r.key}" aria-label="${h(r.title)}의 올해 업무 더하기"><option value="">더하기</option>${n.old.filter(o => !r.was.some(w => w.id === o.id)).map(o => `<option value="${h(o.id)}">${h(o.title)}</option>`).join('')}</select></div>
        ${r.guess ? `<p class="ui-note bad">이름이 비슷해 짐작으로 이었습니다. <button type="button" class="ui-link" data-hn="agree" data-key="${r.key}">맞습니다</button></p>` : ''}${r.lost.length ? `<p class="ui-note bad">올해 업무에서 찾지 못한 이름: ${r.lost.map(h).join(', ')}</p>` : ''}${r.unknown ? `<p class="ui-note bad">「${h(r.unknown)}」 선생님을 명렬에서 한 분으로 정하지 못했습니다. 담당을 고르거나, 새로 오시는 분이면 명렬에 올린 뒤 저절로 이어집니다.</p>` : ''}</div>
        <div class="ui-row-actions">${pick(r)}</div></li>`).join('')}</ul>` : '<p class="ui-empty">바뀐 업무가 없습니다.</p>'}
      ${n.sheets.length ? `<h2>장을 보낼 업무</h2><p>업무가 나뉘거나 없어져 확인할 장입니다. 나머지 장은 업무를 따라 저절로 갑니다.</p><ul class="ui-rows">${n.sheets.map(s => `<li class="ui-row ho-change"><span class="ui-pill ${s.to && s.sure ? '' : 'warn'}">${!s.to ? '고르기' : s.sure ? '정함' : '짐작함'}</span><div><b>${h(s.title)}</b><small>${h(s.writer)} 선생님 · 올해 「${h(s.from)}」</small></div>
        <div class="ui-row-actions"><select data-hn-sheet="${h(s.id)}" aria-label="${h(s.title)} 장을 보낼 업무"><option value="">정하지 않음</option>${n.rows.map(r => `<option value="${r.key}" ${r.key === s.to ? 'selected' : ''}>${h(r.title)} (${h(r.holder || '미정')})</option>`).join('')}</select></div></li>`).join('')}</ul>` : ''}
      ${n.gone.length ? `<h2>없어지는 업무 ${n.gone.length}개</h2><p>${n.gone.map(g => h(g.title + (g.holder ? ` (${g.holder})` : ''))).join(', ')}</p>` : ''}
      <div class="ui-bar"><button type="button" class="primary" data-hn="apply">지금 바꾸기</button><label class="ho-check"><input type="checkbox" id="hnTell">받을 장이 있다고 새 담당에게도 바로 알리기</label><span class="ui-fill"></span><button type="button" class="ui-danger" data-hn="drop">버리고 다시 올리기</button></div>`;
  }
  const change = (data, text = '') => act(async () => { take(await post('next-set', data)); drawNext(text); }, 'hnSay');
  el('hoNext').addEventListener('change', e => {
    const t = e.target, row = k => next.changed.find(r => r.key === k);
    if (t.id === 'hnFile' && t.files[0]) act(async () => { try { take(await post('next-upload', { file: await window.CampusUI.readFile(t.files[0]) })); drawNext('올렸습니다. 바뀐 것을 확인해 주세요.'); } finally { t.value = ''; } }, 'hnSay');
    else if (t.dataset.hnWho) change({ key: t.dataset.hnWho, staffId: t.value });
    else if (t.dataset.hnWas && t.value) change({ key: t.dataset.hnWas, was: [...row(t.dataset.hnWas).was.map(w => w.id), t.value] });
    else if (t.dataset.hnSheet) change({ sheet: t.dataset.hnSheet, to: t.value });
  });
  el('hoNext').addEventListener('click', e => {
    const b = e.target.closest('[data-hn]'); if (!b) return;
    const what = b.dataset.hn, row = next.changed?.find(r => r.key === b.dataset.key);
    if (what === 'close') el('hoNext').close();
    else if (what === 'agree') change({ key: row.key, was: row.was.map(w => w.id) });
    else if (what === 'unwas') change({ key: row.key, was: row.was.map(w => w.id).filter(id => id !== b.dataset.id) });
    else if (what === 'drop' && confirm('준비한 다음 업무분장을 버릴까요? 지금 업무분장은 그대로입니다.')) act(async () => { take(await post('next-drop')); drawNext('버렸습니다.'); }, 'hnSay');
    else if (what === 'apply') {
      const open = next.sheets.filter(s => !s.to).length;
      if (!confirm(`지금 업무분장을 다음 업무분장으로 바꿀까요?${next.gone.length ? `\n업무 ${next.gone.length}개가 없어집니다.` : ''}${open ? `\n보낼 곳을 정하지 않은 장이 ${open}개 있습니다. 바꾼 뒤에도 정할 수 있습니다.` : ''}`)) return;
      const tell = el('hnTell').checked;
      act(async () => { const out = take(await post('next-apply', { tell })); el('hoNext').close(); await window.CampusStaff.reload(); toast(`업무분장을 바꿨습니다.${out.told ? ` ${out.told}명에게 알렸습니다.` : ''}`); }, 'hnSay');
    }
  });

  // ---------------------------------------------------------------- 여러 화면의 단추
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-ho-open],[data-ho-add],[data-ho-ask],[data-ho-duties],#hoTop [data-ho]'); if (!b) return;
    const d = b.dataset;
    if (d.hoOpen) act(() => open(d.hoOpen));
    else if (d.hoAdd) act(() => add(d.hoAdd, !!d.more));
    else if (d.hoAsk) act(async () => { const out = take(await post('request', { staffId: d.hoAsk })); toast(out.told ? '인수인계 장을 적어 달라고 알렸습니다.' : '이미 다 적은 분이라 다시 알리지 않았습니다.'); });
    else if ('hoDuties' in d) window.CampusStaff.open('duties');
    else if (d.ho === 'days') days();
    else if (d.ho === 'offer') days(list.days.offer);
    else if (d.ho === 'skip') act(async () => { const { on, ask, close, give } = list.days; take(await post('days', { on, ask, close, give })); toast(`${long(ask)}에 처음 알립니다. [날짜 바꾸기]에서 언제든 당길 수 있습니다.`); });
    else if (d.ho === 'next') act(async () => { next = await get('next'); drawNext(''); el('hoNext').showModal(); });
    else if (d.ho === 'remind') act(async () => { const out = take(await post('remind')); toast(`${out.told}명에게 다시 알렸습니다.`); });
    else if (d.ho === 'tell' && confirm('담당이 바뀐 분들께 받을 인수인계 장이 있다고 지금 알릴까요?')) act(async () => { const out = take(await post('tell')); toast(`${out.told}명에게 알렸습니다.`); });
  });

  // ---------------------------------------------------------------- 인쇄(A4 세로)
  const endPrint = () => { el('pxPrint')?.remove(); el('pxPage')?.remove(); body.classList.remove('px-printing'); };
  window.addEventListener('beforeprint', () => {
    if (!x || !el('hoSheet').open) return;
    endPrint();
    document.head.insertAdjacentHTML('beforeend', '<style id="pxPage">@page{size:A4 portrait;margin:14mm}</style>');
    body.insertAdjacentHTML('beforeend', `<div id="pxPrint" class="ho-print"><h1>${h(x.title)} 인수인계</h1><p>${h(by())}</p>${shown(x.body)}</div>`);
    body.classList.add('px-printing');
  });
  window.addEventListener('afterprint', endPrint);

  let admin = body.classList.contains('is-admin');      // 관리자 로그인은 교직원 확인보다 늦게 끝날 수 있습니다
  new MutationObserver(() => { const now = body.classList.contains('is-admin'); if (now !== admin) { admin = now; load(); } }).observe(body, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('campus-staff-session', load);
  window.addEventListener('campus-staff-changed', load);
  window.addEventListener('campus-staff-logout', () => { list = x = next = null; dirty = false; clearTimeout(timer); ['hoSheet', 'hoNext', 'hoDays'].forEach(id => el(id).open && el(id).close()); fill(); });
  return { home, fill, reload: load, first: () => (list?.days?.offer ? long(list.days.ask) : '') };
})();
