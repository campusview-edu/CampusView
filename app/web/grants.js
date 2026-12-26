// 학교 설정 › 권한: 시간표 만들기·관리, CCTV 위치 보기를 부장교사·부서·직위·개인에게 줍니다. 판정은 서버(grants.py)가 합니다.
(() => {
  'use strict';
  const { h, el } = window.CampusUI, menu = el('setMenu'), body = el('settingsDialog')?.querySelector('.hm-set-body');
  if (!menu || !body) return;
  menu.querySelector('[data-sec=features]').insertAdjacentHTML('afterend', '<button type="button" data-sec="grants">권한</button>');
  body.insertAdjacentHTML('beforeend', `<section data-sec="grants" hidden><h3>권한</h3>
    <p class="hm-lead">관리자가 아닌 선생님에게 맡길 일을 정합니다. 부서나 직위로 주면 명렬에서 부서·직위가 바뀔 때 권한도 저절로 바뀝니다. 권한을 받은 선생님은 교직원 로그인을 해야 쓸 수 있습니다.</p>
    <p id="grMsg" role="status"></p><div id="grBox"></div></section>`);
  const box = el('grBox'), msg = (t, bad) => { el('grMsg').textContent = t || ''; el('grMsg').classList.toggle('st-error', !!bad); };
  const post = (url, data) => window.CampusAPI.request(url, { method: 'POST', headers: { 'X-CSRF-Token': authState.csrfToken }, body: JSON.stringify(data) });
  const CCTV = { staff: '지금은 로그인한 교직원 모두가 봅니다.', all: '지금은 로그인하지 않아도 누구나 봅니다.', admin: '지금은 관리자만 봅니다.', off: 'CCTV 기능을 쓰지 않고 있습니다.' };
  let info = null;

  const option = (type, who, text, given) => (given.some(r => r.type === type && r.who === who) ? '' : `<option value="${h(type + ':' + who)}">${h(text)}</option>`);
  function chooser(c) {
    const groups = [['묶음', option('head', '', `부장교사 모두 (직위에 「부장」, ${info.heads}명)`, c.rules)],
      ['부서', info.depts.map(d => option('dept', d, d, c.rules)).join('')], ['직위', info.positions.map(d => option('position', d, d, c.rules)).join('')],
      ['개인', info.staff.map(p => option('person', p.id, p.name + (p.note ? ` (${p.note})` : ''), c.rules)).join('')]];
    return `<select data-gr-add="${c.id}" aria-label="${h(c.name)} 권한 줄 사람"><option value="">권한 줄 부서·직위·선생님 고르기</option>${groups.map(([t, o]) => (o ? `<optgroup label="${t}">${o}</optgroup>` : '')).join('')}</select>`;
  }
  function card(c) {
    const waits = c.id === 'cctv' && info.cctv !== 'picked';
    return `<div class="gr-cap"><h4>${h(c.name)}</h4><p class="hm-lead">${h(c.note)}</p>
      ${waits ? `<div class="ui-bar"><span>${CCTV[info.cctv]}</span><button type="button" data-gr-cctv="picked">고른 사람만 보게 바꾸기</button></div>` : `
      <ul class="gr-who">${c.rules.map((r, i) => `<li>${h(r.label)}${r.count ? r.type === 'person' ? '' : ` <small>${r.count}명</small>` : ` <small class="st-lock">${r.type === 'person' ? '지금 재직 중이 아님' : '해당하는 분 없음'}</small>`}<button type="button" data-gr-del="${c.id}:${i}" aria-label="${h(r.label)} 권한 빼기">✕</button></li>`).join('') || '<li class="none">관리자만 할 수 있습니다</li>'}</ul>
      ${chooser(c)}
      ${c.rules.length ? `<details><summary>지금 권한이 있는 선생님 ${c.people.length}명</summary><p>${h(c.people.join(', ')) || '해당하는 선생님이 없습니다.'}</p></details>` : ''}
      ${c.id === 'cctv' ? '<button type="button" data-gr-cctv="staff">교직원 모두 보게 되돌리기</button>' : ''}`}</div>`;
  }
  const draw = () => {
    box.innerHTML = (info.realStaff ? '' : '<div class="ui-bar"><span>아직 우리 학교 명렬이 없어 가상의 샘플 선생님만 보입니다. 명렬을 먼저 올려 주세요.</span><button type="button" data-gr-list>교직원 명렬 올리기</button></div>') + info.caps.map(card).join('');
  };
  async function load() {
    msg(''); box.textContent = '불러오는 중…';
    try { info = await window.CampusAPI.request('/api/grants'); draw(); } catch (e) { box.textContent = ''; msg(e.message, true); }
  }
  async function save(cap, rules) {
    msg('저장하는 중…');
    try { info = await post('/api/grants', { cap, rules }); msg('저장했습니다. 그 선생님이 화면을 새로 열면 바뀝니다.'); } catch (e) { msg(e.message, true); }
    draw();
  }
  const cap = id => info.caps.find(c => c.id === id), plain = c => c.rules.map(({ type, who }) => ({ type, who }));
  box.addEventListener('change', e => {
    const id = e.target.dataset.grAdd, v = e.target.value; if (!id || !v) return;
    save(id, [...plain(cap(id)), { type: v.slice(0, v.indexOf(':')), who: v.slice(v.indexOf(':') + 1) }]);
  });
  box.addEventListener('click', async e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.grDel) { const [id, i] = b.dataset.grDel.split(':'); save(id, plain(cap(id)).filter((_, n) => n !== +i)); }
    else if ('grList' in b.dataset) { el('settingsDialog').close(); window.CampusStaff.open('admin'); }
    else if (b.dataset.grCctv) {
      try { await post('/api/features', { features: { cctv: b.dataset.grCctv } }); await window.CampusHome.reloadFeatures(); await load(); msg('저장했습니다.'); } catch (err) { msg(err.message, true); }
    }
  });
  menu.addEventListener('click', e => { if (e.target.closest('[data-sec=grants]')) load(); });
  window.CampusGrants = { open: async () => { await window.CampusHome.openSettings('grants'); await load(); } };
})();
