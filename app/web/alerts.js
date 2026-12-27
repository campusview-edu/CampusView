'use strict';
// 학사일정 알림(1.2.5): 시험·수능·방학처럼 시간표를 준비해야 할 학사일정을 정한 날짜만큼 미리 알려 줍니다.
// 어떤 일정을(찾을 낱말), 며칠 전에(최대 세 번), 누구에게(시간표 담당·관리자, 고른 선생님) 알릴지는 학교마다 학교 설정에서 정합니다.
// 알림은 홈 화면 맨 위와 「시간표」 메뉴의 빨간 숫자로 보이고, [확인]을 누르면 다음 알림 날까지 숨습니다.
// 관리자는 서버에 NEIS 학교와 인증키를 한 번 연결해 학사일정을 가져올 수 있습니다(가져온 뒤에도 고치거나 지운 일정은 그대로 둡니다).
(function () {
  const el = id => document.getElementById(id);
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const isAdmin = () => typeof authState !== 'undefined' && !!authState.authenticated;
  async function call(path, body) {
    if (window.CampusTimetable?.call) return window.CampusTimetable.call('/api/alerts' + path, body);
    const res = await fetch('/api/alerts' + path, { credentials: 'same-origin', cache: 'no-store' });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw Error(out.error || '서버 요청에 실패했습니다.');
    return out;
  }

  let list = [], count = 0, showAcked = false;

  document.head.insertAdjacentHTML('beforeend', `<style>
  .hm-alerts{border-color:#f0d89a;background:#fffbef}
  .hm-alerts h2{display:flex;gap:8px;align-items:center}.hm-alerts h2 span{flex:1}
  .al-item{display:grid;grid-template-columns:72px 1fr auto;gap:10px;align-items:center;padding:9px 0;border-top:1px solid #f3e6bf}
  .al-item:first-of-type{border-top:0}.al-item.acked{opacity:.6}
  .al-when{font-weight:700;color:#a14b00;text-align:center;border:1px solid #f0c98a;border-radius:8px;padding:4px 0;background:white}
  .al-item small{color:var(--muted)}.al-item .al-btns{display:flex;gap:6px;flex-wrap:wrap}
  .al-set .al-rule{border:1px solid var(--line);border-radius:9px;padding:10px 12px;margin:8px 0;background:white}
  .al-set .al-rule.off{opacity:.65}
  .al-set label{display:inline-grid;gap:4px;margin:4px 12px 8px 0;font-size:12px;vertical-align:top}
  .al-set label.chk{display:inline-flex;align-items:center;gap:6px}
  .al-set input[type=text]{min-width:160px}.al-set .al-people{max-height:160px;overflow:auto;columns:3 160px;font-size:12px;margin:6px 0}
  .al-set .al-people label{display:flex;margin:2px 0}
  .al-set table{border-collapse:collapse;font-size:12px;margin:6px 0;width:100%}.al-set th,.al-set td{border:1px solid var(--line);padding:4px 6px;text-align:left}
  .al-set .al-neis{border:1px solid #c9d6ea;border-radius:9px;padding:10px 12px;margin:14px 0;background:#f7faff}
  .al-sum li{font-size:13px;margin:2px 0}
  </style>`);

  // ---------------------------------------------------------------- 내 알림
  async function refresh() {
    try { const out = await call('/me'); list = out.alerts || []; count = out.count || 0; }
    catch { list = []; count = 0; }
    paint();
  }
  function paint() {
    window.CampusSwaps?.repaint?.();
    const box = el('hmAlerts');
    if (!box) return;
    const shown = list.filter(a => showAcked || !a.acked), acked = list.filter(a => a.acked).length;
    if (!list.length || (!shown.length && !acked)) { box.hidden = true; box.innerHTML = ''; return; }
    box.hidden = false;
    box.innerHTML = `<h2><span>학사일정 알림 <small>${count ? `확인할 것 ${count}건` : '모두 확인했습니다'}</small></span>
        ${acked ? `<button type="button" data-al-toggle>${showAcked ? '확인한 알림 숨기기' : `확인한 알림 ${acked}건 보기`}</button>` : ''}
        ${count > 1 ? '<button type="button" data-al-all>모두 확인</button>' : ''}</h2>
      ${shown.map(a => `<div class="al-item ${a.acked ? 'acked' : ''}"><div class="al-when">${h(a.when)}</div>
        <div><b>${h(a.title)}</b> <small>${h(a.dateText)} · ${h(a.rule)}</small>
          <div><small>${h(a.note)}${a.swaps ? ` 이 기간에 승인된 교체·보강이 ${a.swaps}건 있습니다.` : ''}</small></div></div>
        <div class="al-btns"><button type="button" data-al-week="${h(a.start)}">그 주 시간표</button>${a.acked ? '' : `<button type="button" data-al-ack="${h(a.key)}">확인</button>`}</div></div>`).join('')
      || '<p class="tt-note">확인하지 않은 알림이 없습니다.</p>'}`;
  }
  async function ack(keys) {
    try { const out = await call('/ack', { keys }); list = out.alerts || []; count = out.count || 0; paint(); }
    catch (e) { alert(e.message); }
  }
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-al-ack],[data-al-all],[data-al-week],[data-al-toggle]');
    if (!b || !b.closest('#hmAlerts')) return;
    if (b.dataset.alAck) ack([b.dataset.alAck]);
    else if (b.hasAttribute('data-al-all')) ack(list.filter(a => !a.acked).map(a => a.key));
    else if (b.dataset.alWeek) window.CampusTimetable?.openWeek(b.dataset.alWeek);
    else { showAcked = !showAcked; paint(); }
  });
  window.addEventListener('campus-staff-session', () => refresh());
  window.addEventListener('campus-staff-logout', () => { list = []; count = 0; paint(); });
  // 관리자 로그인·로그아웃은 화면의 is-admin 표시가 바뀌는 것으로 압니다.
  new MutationObserver(() => { const now = document.body.classList.contains('is-admin'); if (now !== lastAdmin) { lastAdmin = now; refresh(); } })
    .observe(document.body, { attributes: true, attributeFilter: ['class'] });
  let lastAdmin = document.body.classList.contains('is-admin');
  setTimeout(refresh, 1800);
  setInterval(() => { if (!document.hidden) refresh(); }, 15 * 60 * 1000);

  // ---------------------------------------------------------------- 알림 규칙(시간표 「관리」 탭과 학교 설정에서 함께 씁니다)
  async function settingsBox(target) {
    target.textContent = '불러오는 중…';
    const info = await call('/manage');
    let rules = info.settings.rules.map(r => ({ ...r }));
    const staffName = Object.fromEntries(info.staff.map(p => [p.id, p.name]));
    const draw = () => {
      target.innerHTML = `<div class="al-set">
        <p class="tt-note">학사일정(「학교 생활 안내」 › 학사일정)의 <b>분류나 제목</b>에 찾을 낱말이 들어 있으면, 정한 날짜에 받는 사람의 CampusView 홈 화면과 「시간표」 메뉴에 알림이 뜹니다.
          한 일정에는 위에서부터 처음 맞는 규칙 하나만 씁니다. 시간표 담당은 학교 설정 › 권한에서 정합니다(지금 ${info.managers.length ? h(info.managers.map(id => staffName[id] || id).join(', ')) : '없음, 관리자만'}).</p>
        <label class="chk"><input type="checkbox" id="alOn" ${info.settings.enabled ? 'checked' : ''}> 학사일정 알림 켜기</label>
        ${rules.map((r, i) => `<div class="al-rule ${r.on ? '' : 'off'}" data-i="${i}">
          <label>규칙 이름<input type="text" data-k="name" maxlength="30" value="${h(r.name)}"></label>
          <label>찾을 낱말(쉼표로)<input type="text" data-k="words" value="${h(r.words.join(', '))}"></label>
          <label>며칠 전에(쉼표로, 3번까지)<input type="text" data-k="days" value="${h(r.days.join(', '))}" style="min-width:90px"></label>
          <label style="min-width:260px">알림 문구<input type="text" data-k="note" maxlength="80" value="${h(r.note)}"></label><br>
          <label class="chk"><input type="checkbox" data-k="managers" ${r.managers ? 'checked' : ''}> 시간표 담당·관리자에게</label>
          <label class="chk"><input type="checkbox" data-k="on" ${r.on ? 'checked' : ''}> 이 규칙 쓰기</label>
          <button type="button" data-up="${i}" ${i ? '' : 'disabled'}>위로</button><button type="button" data-del="${i}">규칙 지우기</button>
          <details><summary class="tt-note">함께 받을 선생님 ${r.staff.length ? `${r.staff.length}명: ${h(r.staff.map(id => staffName[id] || id).join(', '))}` : '(없음)'}</summary>
            <div class="al-people">${info.staff.map(p => `<label><input type="checkbox" data-person="${h(p.id)}" ${r.staff.includes(p.id) ? 'checked' : ''}> ${h(p.name)} <small>${h(p.dept)}</small></label>`).join('')}</div></details></div>`).join('')}
        <div class="tt-bar"><button type="button" id="alAdd">규칙 추가</button><button type="button" class="primary" id="alSave">알림 설정 저장</button>
          <button type="button" id="alReset">기본 규칙으로</button><span id="alMsg" class="tt-note"></span></div>
        <details><summary><b>앞으로의 학사일정과 맞는 규칙</b> <span class="tt-note">${info.upcoming.length}개</span></summary>
          <div class="ui-scroll"><table><thead><tr><th>날짜</th><th>일정</th><th>분류</th><th>규칙</th><th>첫 알림</th></tr></thead><tbody>
          ${info.upcoming.map(u => `<tr><td>${h(u.dateText)}</td><td>${h(u.title)}</td><td>${h(u.category)}</td><td>${u.rule ? h(u.rule) : '<span class="tt-note">알리지 않음</span>'}</td><td>${h(u.firstAlert || '')}</td></tr>`).join('')
            || '<tr><td colspan="5" class="tt-note">앞으로의 학사일정이 없습니다.</td></tr>'}</tbody></table></div></details>
        ${info.neis ? '<div class="al-neis" id="alNeis"></div>' : ''}</div>`;
      if (info.neis) neisBox(target.querySelector('#alNeis'), info, () => settingsBox(target));
    };
    const msg = (text, bad) => { const m = target.querySelector('#alMsg'); if (m) { m.textContent = text; m.classList.toggle('st-error', !!bad); } };
    const read = () => {
      target.querySelectorAll('.al-rule').forEach(box => {
        const r = rules[+box.dataset.i];
        r.name = box.querySelector('[data-k=name]').value.trim();
        r.words = box.querySelector('[data-k=words]').value.split(/[,，·]/).map(x => x.trim()).filter(Boolean);
        r.days = box.querySelector('[data-k=days]').value.split(/[,，\s]+/).filter(Boolean).map(Number);
        r.note = box.querySelector('[data-k=note]').value.trim();
        r.managers = box.querySelector('[data-k=managers]').checked;
        r.on = box.querySelector('[data-k=on]').checked;
        r.staff = [...box.querySelectorAll('[data-person]:checked')].map(i => i.dataset.person);
      });
    };
    target.onclick = async e => {
      const t = e.target;
      if (t.closest('#alNeis')) return;
      if (t.dataset.del !== undefined) { read(); rules.splice(+t.dataset.del, 1); draw(); }
      else if (t.dataset.up !== undefined) { read(); const i = +t.dataset.up; [rules[i - 1], rules[i]] = [rules[i], rules[i - 1]]; draw(); }
      else if (t.id === 'alAdd') { read(); rules.push({ name: '새 규칙', words: [], days: [7], managers: true, staff: [], note: '', on: true }); draw(); }
      else if (t.id === 'alReset') {
        if (!confirm('알림 규칙을 처음 기본 규칙(지필평가·수능·모의고사·방학·휴업일)으로 되돌릴까요?')) return;
        try { await call('/settings', { reset: true }); await settingsBox(target); } catch (err) { msg(err.message, true); }
      } else if (t.id === 'alSave') {
        read();
        try {
          const out = await call('/settings', { settings: { enabled: target.querySelector('#alOn').checked, rules } });
          info.settings = out.settings; info.upcoming = out.upcoming; rules = out.settings.rules.map(r => ({ ...r }));
          draw(); msg('저장했습니다.'); refresh();
        } catch (err) { msg(err.message, true); }
      }
    };
    draw();
  }

  // ---------------------------------------------------------------- NEIS 학사일정 가져오기(관리자)
  function neisBox(box, info, reload) {
    const n = info.neis, school = n.school;
    let token = '';
    box.innerHTML = `<h4 style="margin:0 0 6px">NEIS에서 학사일정 가져오기 <span class="tt-note">관리자만</span></h4>
      <p class="tt-note">NEIS 교육정보 개방 포털의 학사일정을 이 서버가 받아 「학사일정」에 넣습니다. 인증키가 없으면 NEIS가 몇 개만 보내 주므로,
        포털에서 무료 인증키를 받아 넣어 주세요. 인증키는 이 서버에 암호화해 두고 화면에는 다시 보여 주지 않습니다.
        가져온 일정을 고치거나 지우면, 다시 가져와도 고친 그대로 둡니다.</p>
      <p>연결한 학교: ${school ? `<b>${h(school.name)}</b> <span class="tt-note">${h(school.officeName || '')} · ${h(school.office)}·${h(school.code)}</span>` : '<span class="tt-note">아직 없습니다.</span>'}
        · 인증키: ${n.hasKey ? (n.keyReadable === false ? '<span class="st-error">저장되어 있지만 열 수 없습니다. 다시 넣어 주세요.</span>' : '저장됨') : '없음'}
        ${n.lastImport ? ` · 마지막 가져오기 ${h(campusTime(n.lastImport))} (${h((n.lastRange || []).join(' ~ '))})` : ''}</p>
      <div class="tt-bar"><label>학교 이름으로 찾기<input type="text" id="nsName" maxlength="40" placeholder="예: 샘플고등학교" value="${h(school?.name || '')}"></label>
        <button type="button" id="nsFind">NEIS에서 찾기</button></div>
      <div id="nsFound"></div>
      <div class="tt-bar"><label>NEIS 인증키<input type="password" id="nsKey" autocomplete="off" maxlength="64" placeholder="${n.hasKey ? '바꿀 때만 넣기' : '영문·숫자'}"></label>
        <button type="button" id="nsKeySave">인증키 저장</button>${n.hasKey ? '<button type="button" id="nsKeyDel">인증키 지우기</button>' : ''}</div>
      ${school ? `<div class="tt-bar"><label>가져올 기간<input type="date" id="nsFrom" value="${h(n.yearFrom)}"></label><label>까지<input type="date" id="nsTo" value="${h(n.yearTo)}"></label>
        <button type="button" class="primary" id="nsPreview">NEIS에서 가져와 확인하기</button></div><div id="nsSum"></div>` : ''}
      ${school ? `<p class="tt-note">연결한 업무데스크 오르빗은 학교 정보, 학사일정, 급식을 이 서버에서 받으므로 선생님마다 인증키를 넣지 않아도 됩니다.
        ${n.feed ? n.feed.at ? `급식은 ${h(campusTime(n.feed.at))}에 받았습니다.` : '' : '급식은 오르빗이 처음 연결하면 받아 옵니다.'}</p>${n.feed?.error ? `<p class="st-error">급식을 받지 못했습니다. ${h(n.feed.error)}</p>` : ''}` : ''}
      <p id="nsMsg" class="tt-note"></p>`;
    const msg = (text, bad) => { const m = box.querySelector('#nsMsg'); m.textContent = text; m.classList.toggle('st-error', !!bad); };
    const busy = async (btn, fn) => { btn.disabled = true; try { await fn(); } catch (e) { msg(e.message, true); } finally { btn.disabled = false; } };
    let found = [];
    const brief = e => `${h(e.start)}${e.end && e.end !== e.start ? ' ~ ' + h(e.end) : ''} ${h(e.title)} <span class="tt-note">${h(e.category)}</span>`;
    box.onclick = async e => {
      const t = e.target;
      if (t.id === 'nsFind') busy(t, async () => {
        msg('NEIS에서 찾는 중…');
        const out = await call('/neis/search', { name: box.querySelector('#nsName').value.trim(), key: box.querySelector('#nsKey').value.trim() || undefined });
        found = out.schools;
        box.querySelector('#nsFound').innerHTML = found.length ? `<table><tbody>${found.map((s, i) => `<tr><td><b>${h(s.name)}</b> <span class="tt-note">${h(s.kind)}</span></td><td>${h(s.officeName)}</td><td class="tt-note">${h(s.address)}</td>
          <td><button type="button" data-pick="${i}">이 학교로 연결</button></td></tr>`).join('')}</tbody></table>` : '<p class="tt-note">찾은 학교가 없습니다. 학교 이름을 줄여서 찾아 보세요.</p>';
        msg(out.withKey ? '' : '인증키 없이 찾았습니다. 결과가 적으면 인증키를 넣고 다시 찾아 보세요.');
      });
      else if (t.dataset.pick !== undefined) busy(t, async () => {
        const key = box.querySelector('#nsKey').value.trim();
        await call('/neis/connect', { school: found[+t.dataset.pick], ...(key ? { key } : {}) });
        await reload();
      });
      else if (t.id === 'nsKeySave') busy(t, async () => {
        const key = box.querySelector('#nsKey').value.trim();
        if (!key) { msg('인증키를 넣어 주세요.', true); return; }
        await call('/neis/connect', { key }); await reload();
      });
      else if (t.id === 'nsKeyDel') {
        if (!confirm('저장한 NEIS 인증키를 지울까요? 이미 가져온 학사일정은 그대로 둡니다.')) return;
        busy(t, async () => { await call('/neis/connect', { clearKey: true }); await reload(); });
      } else if (t.id === 'nsPreview') busy(t, async () => {
        msg('NEIS에서 받는 중…');
        const out = await call('/neis/preview', { from: box.querySelector('#nsFrom').value, to: box.querySelector('#nsTo').value });
        token = out.token;
        const s = out.summary, sec = (title, rows, note) => rows.length ? `<li><b>${title} ${rows.length}개</b>${note ? ` <span class="tt-note">${note}</span>` : ''}<ul>${rows.slice(0, 40).map(e => `<li>${brief(e)}</li>`).join('')}${rows.length > 40 ? `<li class="tt-note">… 외 ${rows.length - 40}개</li>` : ''}</ul></li>` : '';
        const changes = s.add.length + s.update.length + s.remove.length;
        box.querySelector('#nsSum').innerHTML = `<div class="tt-box ${changes ? 'warn' : 'ok'}"><h4>${h(s.from)} ~ ${h(s.to)}: NEIS 일정 ${s.events}개 ${s.withKey ? '' : '(인증키 없이 받아 일부만 왔을 수 있습니다)'}</h4>
          <ul class="al-sum">${sec('새로 넣을 일정', s.add)}${sec('NEIS에서 바뀌어 고칠 일정', s.update)}${sec('NEIS에서 빠져 지울 일정', s.remove, '전에 NEIS에서 가져왔고 아무도 고치지 않은 일정만 지웁니다.')}
            ${sec('사람이 고쳐서 그대로 둘 일정', s.kept)}${sec('사람이 지워서 다시 넣지 않을 일정', s.deletedByPerson)}
            ${s.same ? `<li class="tt-note">이미 같은 일정 ${s.same}개</li>` : ''}</ul>
          ${changes ? '<div class="tt-bar"><button type="button" class="primary" id="nsApply">이대로 학사일정에 반영</button><span class="tt-note">30분 안에 반영해 주세요.</span></div>' : '<p class="tt-note">바꿀 것이 없습니다.</p>'}</div>`;
        msg('');
      });
      else if (t.id === 'nsApply') busy(t, async () => {
        const out = await call('/neis/apply', { token });
        const r = out.result;
        msg(`반영했습니다: 새 일정 ${r.added}개, 고친 일정 ${r.updated}개, 지운 일정 ${r.removed}개${r.kept ? `, 사람이 고친 일정 ${r.kept}개는 그대로 두었습니다` : ''}.`);
        box.querySelector('#nsSum').innerHTML = '';
        window.dispatchEvent(new Event('campus-staff-changed'));
        refresh();
      });
    };
  }

  // ---------------------------------------------------------------- 학교 설정 › 학사일정 알림
  const setMenu = el('setMenu'), setBody = el('settingsDialog')?.querySelector('.hm-set-body');
  if (setMenu && setBody) {
    setMenu.insertAdjacentHTML('beforeend', '<button type="button" data-sec="alerts">학사일정 알림</button>');
    setBody.insertAdjacentHTML('beforeend', `<section data-sec="alerts" hidden><h3>학사일정 알림</h3>
      <p class="hm-lead">시험·수능·방학처럼 시간표를 준비해야 할 학사일정을 며칠 전에 누구에게 알릴지 정합니다. NEIS에서 학사일정을 가져오는 것도 여기서 합니다.</p><div id="alSchoolSet"></div></section>`);
    setMenu.addEventListener('click', e => { if (e.target.closest('[data-sec="alerts"]')) fillSchool(); });
  }
  function fillSchool() {
    const box = el('alSchoolSet');
    if (box) settingsBox(box).catch(err => { box.textContent = err.message; });
  }
  async function openSettings() {
    await window.CampusHome?.openSettings('alerts');
    fillSchool();
  }

  window.CampusAlerts = { refresh, count: () => count, settingsBox, openSettings };
})();
