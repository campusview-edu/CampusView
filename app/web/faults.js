'use strict';
// 기기 고장 접수: 신고 창, 접수 목록(담당 선생님은 전체), 홈의 「고장 신고」, 학교 설정의 「기사님 연결」.
// 기사님 쪽 화면은 학교 밖(구글)에 있습니다. 그 페이지는 서버의 relay.py가 만듭니다.
window.CampusFaults = (function () {
  const { h, el, call } = window.CampusUI, body = document.body, D = () => window.CampusDeviceMap;
  const post = (p, d) => call('/api/faults/' + p, d);
  const signed = () => body.matches('.has-staff,.is-admin'), usable = () => signed() && window.CampusHome?.features?.().faults !== 'off';
  const flash = text => (typeof toast === 'function' ? toast(text) : alert(text));
  const nice = iso => { const d = new Date(iso.length === 10 ? iso + 'T00:00' : iso); return `${d.getMonth() + 1}월 ${d.getDate()}일(${'일월화수목금토'[d.getDay()]})`; };
  const PILL = { 접수: 'warn', 완료: 'good', '수리 불가': 'bad' };
  let data = { tickets: [], reported: {}, statuses: [], kinds: [] }, shown = '', filter = 'open';

  body.insertAdjacentHTML('beforeend', `
  <dialog id="fxList" class="ui-modal" aria-labelledby="flTitle"><div class="ui-head"><div><h1 id="flTitle">기기 고장 접수</h1><p id="flLead"></p></div><div class="ui-actions"><button type="button" id="flBack" hidden>목록</button><button type="button" id="flClose">닫기</button></div></div><p class="ui-status" id="flSay" role="status"></p><div id="flBody"></div></dialog>
  <dialog id="fxForm" class="ui-modal" aria-labelledby="ffTitle"><div class="ui-head"><div><h1 id="ffTitle">고장 신고</h1><p id="ffWhich"></p></div></div>
    <form class="ui-form" id="ffForm"><div id="ffPick"><label class="ui-field">어떤 기기인가요<input id="ffSearch" autocomplete="off" placeholder="교실, 기기 이름, 관리번호로 찾기"></label><ul class="ri-list" id="ffFound"></ul>
        <details id="ffOther"><summary>목록에 없는 기기예요</summary><div class="ui-fields"><label class="ui-field">종류<select id="ffKind"></select></label><label class="ui-field">기기가 있는 곳<input id="ffPlace" maxlength="100" placeholder="예: 본관 2층 2-3 교실"></label></div></details></div>
      <label class="ui-field">어떻게 안 되나요<textarea id="ffWhat" rows="3" maxlength="500" required placeholder="예: 전원은 켜지는데 화면이 나오지 않습니다."></textarea><small id="ffNote"></small></label>
      <label class="ui-field" id="ffLock" hidden>컴퓨터 비밀번호는 어떻게 할까요<select id="ffAccess"></select><small>비밀번호 자체는 어디에도 적지 마세요.</small></label>
      <p class="ui-status" id="ffSay" role="status"></p><div class="ui-actions"><button type="button" id="ffCancel">취소</button><button class="primary" id="ffSend">신고하기</button></div></form></dialog>`);
  function note(id, text, bad) { el(id).textContent = text || ''; el(id).classList.toggle('bad', !!bad); }
  function got(next) { data = next; card(); if (el('fxList').open) draw(); window.dispatchEvent(new CustomEvent('campus-faults-changed')); }
  async function load() { got(await call('/api/faults/list')); }

  // ---------------------------------------------------------------- 신고
  let target = null;
  const all = () => ['assets', 'printers'].flatMap(k => (window.CampusHome?.features?.()[k] === 'off' ? [] : D()?.items().filter(d => (d.type === 'printer') === (k === 'printers'))));
  async function report(id) {
    if (!usable()) return;
    if (!data.kinds.length) { try { await load(); } catch (e) { return alert(e.message); } }
    el('ffKind').innerHTML = '<option value="">고르세요</option>' + data.kinds.map(k => `<option>${h(k)}</option>`).join('');
    el('ffAccess').innerHTML = '<option value="">고르세요</option>' + Object.entries(data.access || {}).map(([k, t]) => `<option value="${h(k)}">${h(t)}</option>`).join('');
    for (const i of ['ffSearch', 'ffWhat', 'ffPlace']) el(i).value = ''; el('ffOther').open = false; note('ffSay', '');
    el('ffNote').textContent = data.linked ? '기사님에게도 전달될 수 있습니다. 학생 이름이나 비밀번호는 적지 마세요.' : '학생 이름이나 비밀번호는 적지 마세요.';
    choose(all().find(d => d.id === id) || null); find(); el('fxForm').showModal(); el(target ? 'ffWhat' : 'ffSearch').focus();
  }
  function choose(d) { target = d; el('ffPick').hidden = !!d; el('ffWhich').innerHTML = d ? `${h(d.name)} · ${h(D().where(d))} <button type="button" id="ffChange">다른 기기</button>` : ''; lock(); }
  const lock = () => { const on = (data.locked || []).includes(target ? target.kind : el('ffKind').value); el('ffLock').hidden = !on; el('ffAccess').required = on; };
  el('ffKind').onchange = lock;
  function find() {
    const q = el('ffSearch').value.replace(/\s/g, '').toLowerCase();
    const hits = q ? all().filter(d => [d.name, d.kind, d.mgmtNo, D().where(d)].join(' ').replace(/\s/g, '').toLowerCase().includes(q)) : [];
    el('ffFound').innerHTML = hits.slice(0, 6).map(d => `<li><span><b>${h(d.name)}</b> <small>${h([D().where(d), d.mgmtNo].filter(Boolean).join(' · '))}</small></span>${data.reported[d.id] && !(d.qty > 1) ? `<span class="ui-pill warn">${h(data.reported[d.id])}</span>` : `<button type="button" data-ff="${h(d.id)}">고르기</button>`}</li>`).join('') + (hits.length > 6 ? `<li><small>외 ${hits.length - 6}대. 더 자세히 적어 주세요.</small></li>` : q && !hits.length ? '<li><small>찾는 기기가 없습니다. 아래 「목록에 없는 기기예요」로 신고하세요.</small></li>' : '');
  }
  el('ffSearch').oninput = find;
  el('ffSearch').onkeydown = e => { if (e.key === 'Enter') e.preventDefault(); };
  el('fxForm').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; if (b.dataset.ff) { choose(all().find(d => d.id === b.dataset.ff)); el('ffWhat').focus(); } else if (b.id === 'ffChange') { choose(null); el('ffSearch').focus(); } else if (b.id === 'ffCancel') el('fxForm').close(); });
  el('ffForm').onsubmit = async e => {
    e.preventDefault();
    if (!target && !(el('ffKind').value && el('ffPlace').value.trim())) return note('ffSay', '기기를 고르거나, 목록에 없는 기기의 종류와 있는 곳을 적어 주세요.', true);
    el('ffSend').disabled = true;
    try {
      const out = await post('report', { ...(target ? { target: target.id } : { kind: el('ffKind').value, place: el('ffPlace').value }), what: el('ffWhat').value, access: el('ffLock').hidden ? '' : el('ffAccess').value });
      el('fxForm').close(); got(out); D()?.reload?.(); flash('신고했습니다. 진행 상황은 홈의 「고장 신고」에 나옵니다.');
    } catch (err) { note('ffSay', err.message, true); } finally { el('ffSend').disabled = false; }
  };

  // ---------------------------------------------------------------- 목록과 접수 한 건
  const pill = t => `<span class="ui-pill ${PILL[t.status] || 'accent'}">${h(t.status)}</span>`;
  function draw() {
    const t = data.tickets.find(x => x.id === shown); el('flBack').hidden = !t;
    el('flTitle').textContent = t ? `접수 ${t.no}번` : '기기 고장 접수'; el('flLead').textContent = t ? '' : data.runs ? '우리 학교의 고장 신고를 모두 봅니다.' : '내가 신고한 기기입니다.';
    if (t) return one(t);
    const rows = data.tickets.filter(x => filter === 'all' || x.open === (filter === 'open')), n = data.tickets.filter(x => x.open).length;
    el('flBody').innerHTML = `<div class="ui-actions ri-go"><button type="button" class="primary" data-fx="new">고장 신고하기</button>${[['open', `진행 중 ${n}`], ['done', `끝남 ${data.tickets.length - n}`]].map(([k, l]) => `<button type="button" data-fx-filter="${k}" aria-pressed="${filter === k}">${l}</button>`).join('')}${data.runs && data.linked ? '<button type="button" data-fx="sync">기사님 소식 가져오기</button>' : ''}</div>
      ${data.runs && data.linked && data.sync ? `<p class="ui-note ${data.sync.error ? 'fx-bad' : ''}">${data.sync.error ? `기사님 연결에 문제가 있습니다. ${h(data.sync.error)}` : `기사님 페이지와 ${new Date(data.sync.at).toLocaleTimeString('ko-KR', { hour: 'numeric', minute: '2-digit' })}에 맞췄습니다.`}</p>` : ''}
      ${rows.length ? `<ul class="ri-list fx-list">${rows.map(x => `<li><button type="button" class="fx-row" data-fx-one="${h(x.id)}"><span><b>${h(x.place || '위치 미지정')} ${h(x.name)}</b><small>${h(x.what)}</small><small>${nice(x.at)}${data.runs ? ` · ${h(x.by)}` : ''}${x.techName ? ` · ${h(x.techName)}` : ''}${x.visit && x.open ? ` · ${nice(x.visit)} 방문` : ''}</small></span>${pill(x)}</button></li>`).join('')}</ul>` : `<p class="ui-empty">${filter === 'open' ? '진행 중인 접수가 없습니다.' : '끝난 접수가 없습니다.'}</p>`}`;
  }
  function one(t) {
    const line = n => `<li><div><b>${h(n.name)}</b>${n.side === 'tech' ? ' <span class="ui-pill">기사님</span>' : ''} <small>${nice(n.at)} ${n.at.slice(11, 16)}${n.status ? ` · ${h(n.status)}` : ''}${n.visit ? ` · ${nice(n.visit)} 방문` : ''}</small>${n.text ? `<p class="fx-text">${h(n.text)}</p>` : ''}</div></li>`;
    el('flBody').innerHTML = `<div class="fx-head"><h2>${h(t.place || '위치 미지정')} ${h(t.name)}</h2>${pill(t)}</div><p class="ui-note">${h([t.kind !== t.name && t.kind, t.model, t.mgmt].filter(Boolean).join(' · '))}</p><p class="fx-what fx-text">${h(t.what)}</p>
      <p class="ui-note">${nice(t.at)} ${h(t.by)} 신고${t.access ? ` · 비밀번호: ${h(t.access)}` : ''}${t.techName ? ` · ${h(t.techName)} 담당` : ''}${t.visit && t.open ? ` · ${nice(t.visit)} 방문 예정` : ''}</p>${t.notes.length ? `<ul class="ri-list">${t.notes.map(line).join('')}</ul>` : ''}
      ${data.runs ? `<form class="ui-form" data-fx-form><div class="ui-fields"><label class="ui-field">진행 상태<select name="status"><option value="">그대로 두기</option>${data.statuses.filter(s => s !== t.status).map(s => `<option>${h(s)}</option>`).join('')}</select></label><label class="ui-field">방문할 날<input type="date" name="visit"></label></div>
        <label class="ui-field">적을 내용<textarea name="text" rows="2" maxlength="500" placeholder="${t.tech && data.linked ? '기사님에게도 보입니다' : '신고한 선생님에게 보입니다'}"></textarea></label>
        ${data.techs.length ? `<label class="ui-field">기사님<select name="tech"><option value="">맡기지 않음 (학교 안에서 처리)</option>${data.techs.map(x => `<option value="${h(x.id)}" ${x.id === t.tech ? 'selected' : ''}>${h(x.name)}</option>`).join('')}</select></label>` : ''}
        <div class="ui-actions"><button type="button" data-fx="copy">문자로 보낼 내용 복사</button><button class="primary">저장</button></div></form>`
      : `<form class="ui-form" data-fx-form><label class="ui-field">덧붙일 내용<textarea name="text" rows="2" maxlength="500"></textarea></label><div class="ui-actions">${t.open ? '<button type="button" data-fx-status="취소">신고 취소</button>' : '<button type="button" data-fx-status="접수">아직 안 돼요. 다시 신고</button>'}<button class="primary">덧붙이기</button></div></form>`}`;
  }
  const act = async (fn, done) => { note('flSay', ''); try { got(await fn()); if (done) note('flSay', done); D()?.reload?.(); } catch (e) { note('flSay', e.message, true); } };
  const sms = t => [`[기기 고장] 접수 ${t.no}번`, `위치: ${t.place || '미지정'}`, `기기: ${[t.kind, t.model, t.mgmt].filter(Boolean).join(' / ')}`, `증상: ${t.what}`, `신청자: ${t.by}`, t.access && `비밀번호: ${t.access}`, data.contact && `연락: ${data.contact}`].filter(Boolean).join('\n');
  async function copy(text, done, say) { try { await navigator.clipboard.writeText(text); say(done); } catch { prompt('아래 내용을 복사하세요(Ctrl+C).', text); } }
  el('fxList').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return; const t = data.tickets.find(x => x.id === shown);
    if (b.id === 'flClose') el('fxList').close();
    else if (b.id === 'flBack') { shown = ''; note('flSay', ''); draw(); }
    else if (b.dataset.fxOne) { shown = b.dataset.fxOne; note('flSay', ''); draw(); }
    else if (b.dataset.fxFilter) { filter = b.dataset.fxFilter; draw(); }
    else if (b.dataset.fxStatus) act(() => post('note', { id: t.id, status: b.dataset.fxStatus, text: el('flBody').querySelector('[name=text]').value }), b.dataset.fxStatus === '취소' ? '신고를 취소했습니다.' : '다시 신고했습니다.');
    else if (b.dataset.fx === 'new') report();
    else if (b.dataset.fx === 'sync') { b.disabled = true; note('flSay', '기사님 페이지에 묻는 중…'); act(() => post('sync', {})); }
    else if (b.dataset.fx === 'copy') copy(sms(t), '복사했습니다. 문자나 메신저에 붙여 넣으세요.', x => note('flSay', x));
  });
  el('fxList').addEventListener('submit', e => {
    e.preventDefault(); const f = e.target, t = data.tickets.find(x => x.id === shown), v = k => f.elements[k]?.value || '';
    act(async () => {
      let out = data; const moved = f.elements.tech && v('tech') !== t.tech;
      if (v('status') || v('visit') || v('text').trim()) out = await post('note', { id: t.id, status: v('status'), visit: v('visit'), text: v('text') });
      else if (!moved) throw new Error('바꾼 내용이 없습니다.');
      if (moved) out = await post('assign', { id: t.id, tech: v('tech') });
      return out;
    }, '저장했습니다.');
  });
  async function open(id) { if (!usable()) return; shown = id || ''; note('flSay', ''); try { await load(); } catch (e) { return alert(e.message); } if (!el('fxList').open) el('fxList').showModal(); draw(); }

  // ---------------------------------------------------------------- 홈
  const box = document.createElement('section'); box.className = 'hm-card'; box.id = 'hmFaults'; box.dataset.feature = 'faults'; box.hidden = true; el('hmRooms').after(box);
  function card() {
    const live = data.tickets.filter(t => t.open);
    box.innerHTML = `<h2>고장 신고${data.runs && live.length ? `<small>진행 중 ${live.length}건</small>` : ''}</h2>${data.runs && data.linked && data.sync?.error ? '<p class="ui-status bad">기사님 연결에 문제가 있습니다. 접수 목록에서 까닭을 확인하세요.</p>' : ''}${live.length ? `<ul class="hm-lessons">${live.slice(0, 4).map(t => `<li>${pill(t)}<span><b>${h(t.place || '')}</b> ${h(t.name)}<small class="bk-when">${h(t.notes.filter(n => n.text).pop()?.text || t.what)}</small></span><button type="button" data-fx-open="${h(t.id)}">보기</button></li>`).join('')}</ul>` : `<p class="hm-empty">${data.runs ? '진행 중인 접수가 없습니다.' : '신고한 기기가 없습니다.'}</p>`}
      <div class="ui-actions ri-go"><button type="button" data-fx-report>고장 신고하기</button><button type="button" data-fx-open="">접수 목록</button></div>`;
  }
  async function refresh() { box.hidden = !usable(); if (box.hidden) return; try { await load(); } catch { box.hidden = true; } }
  document.addEventListener('click', e => { const r = e.target.closest('[data-fx-report]'), o = e.target.closest('[data-fx-open]'); if (r) report(r.dataset.fxReport); else if (o) open(o.dataset.fxOpen); });
  let was = '';
  const watch = () => { const now = `${signed()}|${body.classList.contains('is-admin')}|${body.classList.contains('no-faults')}`; if (now === was) return; was = now; if (!signed()) { data = { tickets: [], reported: {}, statuses: [], kinds: [] }; el('fxList').close(); el('fxForm').close(); } refresh(); };
  new MutationObserver(watch).observe(body, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('campus-staff-session', refresh);
  setTimeout(watch, 1500); setInterval(() => { if (!document.hidden && !el('fxList').open) refresh(); }, 5 * 60 * 1000);

  // ---------------------------------------------------------------- 학교 설정 › 기사님 연결
  el('setMenu').insertAdjacentHTML('beforeend', '<button type="button" data-sec="faults" data-feature="faults">고장 접수·기사님</button>');
  el('settingsDialog').querySelector('.hm-set-body').insertAdjacentHTML('beforeend', `<section data-sec="faults" hidden><h3>고장 접수·기사님</h3>
    <p class="hm-lead">선생님이 신고한 고장을 학교 밖의 기사님이 자기 휴대폰에서 보고, 처리 내용을 적어 보냅니다. 연결하지 않아도 학교 안의 접수는 그대로 쓸 수 있습니다.</p><p class="ui-status" id="fsSay" role="status"></p><div id="fsBox"></div></section>`);
  el('setMenu').addEventListener('click', e => { if (e.target.closest('[data-sec=faults]')) { editing = ''; settings(() => call('/api/faults/settings')); } });
  let S = null, editing = '';
  async function settings(fn, done) { note('fsSay', done === undefined ? '' : '처리하는 중…'); try { S = await fn(); drawSettings(); note('fsSay', done || ''); } catch (e) { note('fsSay', e.message, true); } }
  function techForm(x) {
    return `<form class="ui-form fx-tech" data-fs-form="${h(x?.id || '')}"><div class="ui-fields"><label class="ui-field">이름이나 업체<input name="name" maxlength="30" required value="${h(x?.name || '')}"></label><label class="ui-field">메일 <small>새 접수를 알릴 때만 씀. 비워도 됩니다</small><input name="email" type="email" maxlength="200" value="${h(x?.email || '')}"></label></div>
      <fieldset><legend>맡는 기기</legend><div class="bk-rooms">${S.kinds.map(k => `<label><input type="checkbox" name="kinds" value="${h(k)}" ${!x || x.kinds.includes(k) ? 'checked' : ''}> ${h(k)}</label>`).join('')}</div><p class="ui-note">고른 기기의 새 신고는 이 기사님에게 바로 갑니다.</p></fieldset><div class="ui-actions"><button type="button" data-fs="stop">취소</button><button class="primary">기사님 저장</button></div></form>`;
  }
  function drawSettings() {
    const on = !!S.url;
    el('fsBox').innerHTML = `<h4>1. 기사님</h4>${S.techs.length ? `<ul class="ri-list">${S.techs.map(x => (editing === x.id ? `<li>${techForm(x)}</li>` : `<li><span><b>${h(x.name)}</b> <small>${h(x.kinds.length === S.kinds.length ? '모든 기기' : x.kinds.join(', ') || '맡는 기기 없음')}</small></span><span class="ui-actions">${x.link ? `<button type="button" data-fs-link="${h(x.id)}">링크 복사</button><button type="button" data-fs-renew="${h(x.id)}">새 링크</button>` : ''}<button type="button" data-fs-edit="${h(x.id)}">고치기</button><button type="button" data-fs-remove="${h(x.id)}">빼기</button></span></li>`)).join('')}</ul>` : '<p class="ui-empty">등록한 기사님이 없습니다.</p>'}
      ${editing === 'new' ? techForm() : '<button type="button" data-fs="new">＋ 기사님 추가</button>'}
      <h4>2. 학교 밖으로 연결</h4>${S.trial ? '<p class="ui-note">체험 학교에서는 밖으로 연결하지 않습니다. 우리 학교에서 관리자로 로그인하면 여기서 연결합니다.</p>' : on ? `<p>${S.sync?.error ? `<span class="ui-pill bad">문제 있음</span> ${h(S.sync.error)}` : `<span class="ui-pill good">연결됨</span> ${S.sync ? `${nice(S.sync.at)} ${S.sync.at.slice(11, 16)}에 마지막으로 맞췄습니다. 1분마다 맞춥니다.` : ''}`}</p>
        <p class="ui-note">기사님마다 [링크 복사]를 눌러 문자나 메신저로 보내세요. 설치 없이 링크만 열면 됩니다. 링크를 잃어버렸으면 [새 링크]를 누르세요. 앞의 링크는 막힙니다.</p>${S.sync?.old ? '<p class="ui-status bad">구글에 붙여 넣은 코드가 이전 버전입니다. [코드 다시 복사]로 프로젝트의 글을 바꾸고 저장한 뒤, 「배포 → 배포 관리」에서 연필 단추를 눌러 버전을 「새 버전」으로 골라 배포하세요. 주소와 기사님 링크는 그대로입니다.</p>' : ''}<div class="ui-actions ri-go"><button type="button" data-fs="code">코드 다시 복사</button><button type="button" data-fs="unlink">연결 끊기</button></div>` : `
        <p>학교 서버를 밖에 열지 않으려고, 학교 구글 계정에 작은 우편함을 하나 둡니다. 서버가 1분마다 우편함에 접수를 넣고 기사님의 답을 꺼내 옵니다. 돈은 들지 않습니다.</p>
        <ol class="fx-steps"><li><button type="button" data-fs="code">코드 복사</button> 를 누릅니다. 우리 학교 열쇠가 든 코드이니 다른 사람에게 보내지 마세요.</li>
          <li>학교 공용 구글 계정으로 <a href="https://script.google.com/home/projects/create" target="_blank" rel="noopener noreferrer">구글 Apps Script 새 프로젝트</a>를 열고, 있던 글을 모두 지운 뒤 붙여 넣고 저장합니다.</li>
          <li>오른쪽 위 「배포 → 새 배포」에서 유형을 「웹 앱」으로 고릅니다. 「다음 사용자 인증 정보로 실행」은 <b>나</b>, 「액세스 권한이 있는 사용자」는 <b>모든 사용자</b>로 둡니다. 「Google 계정이 있는 모든 사용자」를 고르면 연결되지 않습니다.</li>
          <li>「배포」를 누르고 권한을 허용합니다. 확인되지 않은 앱이라는 화면이 나오면 「고급」을 눌러 이어서 합니다. 방금 직접 만든 프로젝트라서 나오는 화면입니다. 메일 보내기 권한은 기사님에게 새 접수를 알릴 때만 씁니다.</li><li>마지막에 나오는 웹 앱 주소를 붙여 넣습니다.</li></ol>
        <form class="ui-form" data-fs-url><label class="ui-field">웹 앱 주소<input name="url" type="url" required placeholder="https://script.google.com/macros/s/…/exec"></label><div class="ui-actions"><button class="primary">연결 확인</button></div></form>`}
      <details><summary>학교 밖으로 나가는 내용</summary><p>기사님에게 맡긴 접수의 번호, 위치, 기기 종류·이름·모델·관리번호, 증상, 신청자 이름, 비밀번호를 어떻게 할지, 주고받은 글과 날짜, 학교 이름과 아래 연락처입니다. 그 밖의 교직원 명단, IP 주소, 일련번호, CCTV, 지도는 보내지 않습니다. 증상과 글은 적은 그대로 나갑니다. 끝난 접수는 14일 뒤 우편함에서 지웁니다.</p></details>
      <h4>3. 기사님이 전화할 곳</h4><form class="ui-form" data-fs-contact><label class="ui-field">연락처 <small>비워도 됩니다</small><input name="contact" maxlength="60" value="${h(S.contact)}" placeholder="예: 정보부 내선 123"></label><div class="ui-actions"><button>연락처 저장</button></div></form>`;
  }
  el('fsBox').addEventListener('click', async e => {
    const b = e.target.closest('button'); if (!b || b.type === 'submit') return; const d = b.dataset, x = id => S.techs.find(t => t.id === id), say = t => note('fsSay', t);
    if (d.fs === 'new') { editing = 'new'; drawSettings(); } else if (d.fs === 'stop') { editing = ''; drawSettings(); }
    else if (d.fsEdit) { editing = d.fsEdit; drawSettings(); }
    else if (d.fsLink) copy(x(d.fsLink).link, `${x(d.fsLink).name}님의 링크를 복사했습니다. 이분에게만 보내세요.`, say);
    else if (d.fsRenew) { if (confirm(`${x(d.fsRenew).name}님의 링크를 새로 만들까요? 앞에 보낸 링크는 1분쯤 뒤부터 열리지 않습니다.`)) settings(() => post('tech', { do: 'renew', id: d.fsRenew }), '새 링크를 만들었습니다. [링크 복사]로 다시 보내 주세요.'); }
    else if (d.fsRemove) { if (confirm(`${x(d.fsRemove).name}님을 뺄까요? 링크가 막히고, 맡긴 접수는 학교 담당자에게 돌아옵니다.`)) settings(() => post('tech', { do: 'remove', id: d.fsRemove }), '뺐습니다.'); }
    else if (d.fs === 'code') { try { const out = await post('code', {}); copy(out.code, '코드를 복사했습니다. Apps Script에 붙여 넣으세요.', say); } catch (err) { note('fsSay', err.message, true); } }
    else if (d.fs === 'unlink' && confirm('기사님 연결을 끊을까요? 우편함의 접수를 지우고 모든 기사님의 링크가 막힙니다. 학교 안의 접수 기록은 남습니다.')) settings(() => post('unlink', {}), '연결을 끊었습니다. 구글의 프로젝트도 지우면 깨끗하게 정리됩니다.').then(() => { if (S?.leftThere) note('fsSay', `연결은 끊었지만 구글에 남은 접수를 지우지 못했습니다. 구글에서 그 프로젝트를 직접 지워 주세요. (${S.leftThere})`, true); });
  });
  el('fsBox').addEventListener('submit', e => {
    e.preventDefault(); const f = e.target, v = k => f.elements[k].value;
    if ('fsUrl' in f.dataset) settings(() => post('link', { url: v('url') }), '연결했습니다. 이제 기사님에게 링크를 보내세요.');
    else if ('fsContact' in f.dataset) settings(() => post('contact', { contact: v('contact') }), '저장했습니다.');
    else settings(async () => { const out = await post('tech', { do: 'save', id: f.dataset.fsForm, name: v('name'), email: v('email'), kinds: [...f.querySelectorAll('[name=kinds]:checked')].map(i => i.value) }); editing = ''; return out; }, '저장했습니다.');
  });
  return { open, report, usable, reported: id => data.reported[id] || '' };
})();
