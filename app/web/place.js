'use strict';
// 기물 놓기: 입체 3D에서 CCTV·PC·프린터·무선AP·가구를 골라 지도를 눌러 놓고, 끌어 옮기고, 지웁니다. 저장 전까지 지도 위 위치는 바뀌지 않습니다.
// 새 대장을 만들지 않습니다: CCTV는 지도 자료(cameras), 기기는 정보화기기·프린터 대장, 가구는 실 배치(furniture)에 그대로 저장합니다.
// 자리 계산(벽·구석·천장에 붙이기)은 map3d.js, 부채꼴 손잡이 계산은 app.js, 저장은 app.js의 commit과 devices-map.js를 씁니다.
// 저장이 다른 창의 저장과 겹쳤을 때: 최신 CCTV(latest)에 내가 바꾼 것(mine - base)만 얹습니다. 둘 다 고친 것은 clash, 그 사이 지워진 것은 gone에 적습니다.
function mergeCameras(base, latest, mine) {
  const PLACE = ['b', 'f', 'x', 'y', 'mount', 'positionStatus', 'angle'], differ = (a, b) => JSON.stringify(a) !== JSON.stringify(b);
  const old = new Map(base.map(c => [c.id, c])), list = latest.map(c => ({ ...c })), clash = [], gone = [];
  for (const c of mine) {
    const was = old.get(c.id), i = list.findIndex(o => o.id === c.id);
    if (was && !differ(was, c)) continue;
    if (!was) {
      if (i >= 0) continue;
      const taken = list.some(o => o.number === c.number), number = taken ? Math.max(0, ...list.map(o => o.number)) + 1 : c.number;
      list.push({ ...c, number, name: taken && c.name === `CCTV ${c.number}` ? `CCTV ${number}` : c.name }); continue;
    }
    if (i < 0) { gone.push(c.name); continue; }
    let keys = [...new Set([...Object.keys(was), ...Object.keys(c)])].filter(k => differ(was[k], c[k]));
    if (keys.some(k => PLACE.includes(k))) keys = [...new Set([...keys, ...PLACE])];   // 자리는 섞지 않고 통째로 옮깁니다
    const theirs = list[i], next = { ...theirs };
    if (keys.some(k => k !== 'updatedAt' && differ(theirs[k], was[k]) && differ(theirs[k], c[k]))) clash.push(theirs.name);
    for (const k of keys) if (c[k] === undefined) delete next[k]; else next[k] = c[k];
    list[i] = next;
  }
  return { list, clash, gone };
}
(() => {
  const el = id => document.getElementById(id), h = s => esc(String(s ?? '')), round = v => Math.round(v * 100) / 100, M = () => window.Map3D, D = () => window.CampusDeviceMap;
  const MOUNTS = { ceiling: '천장', wall: '벽', corner: '구석', pole: '기둥(실외)' };
  const TABS = { cctv: 'CCTV', pc: 'PC', printer: '프린터', ap: '무선AP', etc: '기타 기기', furn: '가구' };
  const TIP = {
    cctv: '목록에서 고른 뒤 지도를 누르세요(끌어 놓아도 됩니다). 벽을 누르면 벽에, 모서리면 구석에, 바닥이면 그 위 천장에 붙습니다. 놓은 뒤 둥근 손잡이로 방향·시야각·거리를 바꿉니다.',
    device: '아직 위치 없는 기기를 고른 뒤 지도를 누르세요(끌어 놓아도 됩니다). 놓은 실의 이름과 층이 함께 바뀝니다. 놓은 표시는 끌어 옮깁니다.',
    furn: '가구를 고른 뒤 지도의 실 바닥을 누르세요. 놓은 표시를 끌면 옮기고, 누르면 돌리거나 지울 수 있습니다. 층을 골라야 놓을 수 있습니다.'
  };
  // 가구 그림 가운데 실제 CCTV·기기와 겹치는 것은 새로 놓을 때 해당 탭으로 안내합니다. 이미 저장한 가구는 그대로 보이고 옮기거나 지울 수 있습니다.
  const LINKED = { cctv: 'cctv', printer_mfp: 'printer', printer_small: 'printer', wifi_ap: 'ap' };
  const PC = ['데스크톱', '노트북'];
  let S = null, busy = false, drag = null;   // S = { before, moved, furnBefore, furn, kinds, added, undo, tab, how, sel, armed, kind, adding }
  const pins = document.createElement('div'); pins.id = 'pins3d'; el('labels3d').after(pins);
  const panel = document.createElement('section'); panel.id = 'placePanel'; panel.hidden = true; panel.setAttribute('aria-label', '기물 놓기');
  panel.innerHTML = `<div class="pl-head"><strong>기물 놓기</strong><div class="pl-tabs">${Object.entries(TABS).map(([k, v]) => `<button type="button" data-pl-tab="${k}">${v}</button>`).join('')}</div></div>
<p id="plTip"></p><div id="plDetail" hidden></div><div class="pl-find"><input id="plSearch" type="search" placeholder="번호·이름·실·관리번호 검색" aria-label="배치할 기록 검색"><label><input id="plAll" type="checkbox"> 놓은 것도</label></div>
<button type="button" id="plNew"></button><form id="plForm" hidden></form><p id="plWaiting" hidden></p><p id="plCount"></p>
<ul id="plList"></ul><div class="pl-bottom"><p id="plStatus" role="status"></p><div class="pl-foot"><button type="button" id="plUndo">되돌리기</button><button type="button" id="plCancel">취소</button><button type="button" class="primary" id="plSave">저장</button></div></div>`;
  el('stage3d').append(panel);
  const start = document.createElement('button'); start.type = 'button'; start.id = 'placeStart'; start.textContent = '기물 놓기'; start.dataset.adminOnly = ''; document.querySelector('.edit-tools').prepend(start);

  const copy = v => JSON.parse(JSON.stringify(v));
  const tabOfDevice = d => d.type === 'printer' ? 'printer' : PC.includes(d.kind) ? 'pc' : D().badgeOf(d) === 'dev_ap' ? 'ap' : 'etc';
  const isDeviceTab = () => !['cctv', 'furn'].includes(S.tab);
  const devices = () => D().items().map(d => { const key = `${d.type}|${d.id}`; return { ...d, key, ...S.moved.get(key) }; });
  const isPlaced = d => typeof d.x === 'number' && typeof d.y === 'number' && typeof d.f === 'number';
  const say = (text, bad) => { el('plStatus').textContent = text || ''; el('plStatus').classList.toggle('bad', !!bad); };
  const whereCam = c => c.x === null ? '미배치' : [NAMES[c.b] || '', floorName(c.f), MOUNTS[c.mount] || ''].filter(Boolean).join(' ');
  const camChanged = () => { const old = new Map(S.before.cameras.map(c => [c.id, JSON.stringify(c)])); return cameras.filter(c => !(S.added.has(c.id) && c.x === null) && old.get(c.id) !== JSON.stringify(c)); };

  // ---------------------------------------------------------------- 가구
  // 고른 값은 「실 키~가구 번호」입니다. 가구 번호에는 ~가 없습니다.
  const furnAt = sel => { if (!sel) return null; const i = sel.lastIndexOf('~'), room = sel.slice(0, i), item = (S.furn[room] || []).find(f => f.id === sel.slice(i + 1)); return item ? { room, item } : null; };
  const furnName = kind => S.kinds[kind]?.name || kind;
  function furnPoint(room, item) {
    const info = D().roomInfo(room); if (!info) return null;
    return { x: info.rect.x + info.rect.w * (item.x + item.w / 2) / 100, y: info.rect.y + info.rect.d * (item.y + item.d / 2) / 100, f: info.f, b: info.b };
  }
  // 저장한 것과 달라진 가구: 실마다 넣거나 고칠 것(put)과 뺄 것(drop).
  function furnChanges() {
    const out = [];
    for (const room of new Set([...Object.keys(S.furnBefore), ...Object.keys(S.furn)])) {
      const old = new Map((S.furnBefore[room] || []).map(f => [f.id, JSON.stringify(f)])), now = S.furn[room] || [], ids = new Set(now.map(f => f.id));
      const put = now.filter(f => old.get(f.id) !== JSON.stringify(f)), drop = [...old.keys()].filter(id => !ids.has(id));
      if (put.length || drop.length) out.push([room, { put, drop }]);
    }
    return out;
  }
  const furnCount = () => new Set(furnChanges().flatMap(([, c]) => [...c.put.map(f => f.id), ...c.drop])).size;
  // 가리킨 자리(hit)의 실에 가구를 놓습니다. 크기는 m로 지키고 실 안에 다 들어오게 맞춥니다. 실 밖이면 false.
  function putFurn(sel, hit, kind) {
    const at = D().roomAt(hit.x, hit.z, hit.f); if (!at) return false;
    const old = furnAt(sel), k = old ? old.item.kind : kind, spec = S.kinds[k]; if (!spec) return false;
    let wm = spec.w, dm = spec.d;
    if (old) { const from = D().roomInfo(old.room); if (from) { wm = from.rect.w * old.item.w / 100; dm = from.rect.d * old.item.d / 100; } }
    const same = old && old.room === at.key, fit = v => Math.max(.5, Math.min(100, v)), w = same ? old.item.w : round(fit(wm / at.rect.w * 100)), d = same ? old.item.d : round(fit(dm / at.rect.d * 100));
    const x = round(Math.max(0, Math.min(100 - w, (hit.x - at.rect.x) / at.rect.w * 100 - w / 2))), y = round(Math.max(0, Math.min(100 - d, (hit.z - at.rect.y) / at.rect.d * 100 - d / 2)));
    const list = S.furn[at.key] || [];
    if (!same && list.length >= 300) return false;   // 다른 실에서 옮겨 오는 것도 셉니다
    const item = { id: old ? old.item.id : makeId().toLowerCase().replace(/[^0-9a-z]/g, '').slice(-24), kind: k, x, y, w, d, rot: old ? old.item.rot : 0 };
    if (same) S.furn[at.key] = list.map(f => f.id === item.id ? item : f);
    else { if (old) S.furn[old.room] = S.furn[old.room].filter(f => f.id !== item.id); S.furn[at.key] = [...list, item]; }
    S.sel = `${at.key}~${item.id}`; return true;
  }

  const count = () => camChanged().length + S.moved.size + furnCount();
  const remember = () => { S.undo.push({ cameras: clone(cameras), moved: new Map(S.moved), furn: copy(S.furn), added: new Set(S.added) }); if (S.undo.length > 50) S.undo.shift(); };
  const preview = () => D().preview(S.furn);
  const hidden = tab => { const c = document.body.classList; return tab === 'cctv' ? c.contains('no-cctv') || camerasHidden : tab === 'printer' ? c.contains('no-printers') : tab !== 'furn' && c.contains('no-assets'); };

  async function begin(tab) {
    if (S || busy || !requireEditor()) return; if (editBusy()) return toast('현재 편집을 먼저 저장하거나 취소하세요.');
    busy = true;   // 여는 동안 다시 눌러도 편집이 두 번 시작되지 않게
    try {
      if (M() && !M().active) { el('view3d').click(); await new Promise(r => setTimeout(r, 400)); }
      if (!M() || !M().active) return toast('기물 놓기는 입체 3D에서 합니다. 이 PC에서 입체 3D를 쓸 수 없으면 [CCTV 등록]·[정보화기기]·[프린터]와 실 배치도를 이용하세요.');
      try { await D().reload(); } catch { return toast('기기·가구 목록을 읽지 못했습니다. 잠시 뒤 다시 눌러 주세요.'); }
    } finally { busy = false; }
    for (const [id, v] of [['search', ''], ['monitorFilter', 'all'], ['positionFilter', 'all'], ['statusFilter', 'all']]) el(id).value = v;
    el('markers').checked = true;
    const data = D().furniture(), first = tab && !hidden(tab) ? tab : Object.keys(TABS).find(k => !hidden(k));
    S = { before: snapshot(), moved: new Map(), furnBefore: copy(data.rooms), furn: copy(data.rooms), kinds: data.kinds, added: new Set(), undo: [], tab: first, how: 'auto', sel: null, armed: false, kind: null, adding: false, waiting: 0 };
    el('plSearch').value = ''; el('plAll').checked = false; el('plForm').hidden = true;
    panel.hidden = false; document.querySelector('.viewer').classList.add('placing-on'); pressed(true); M().setPlacing(hook); M().refit(); document.querySelector(innerHeight > 700 ? '.viewer' : '.viewer .canvas-wrap').scrollIntoView({ block: 'start' }); say(floor === 'all' && !M().getExplode() ? '실내에 놓으려면 층을 고르거나 「보기 설정」의 「층 벌리기」를 켜세요.' : ''); refresh();
    D().waitingPcs().then(n => { if (S) { S.waiting = n; refresh(); } });
  }
  // 위 도구줄에서 지금 하는 일(기물 놓기)이 고른 것으로 보이게 합니다.
  function pressed(on) { start.classList.toggle('primary', on); start.setAttribute('aria-pressed', String(on)); el('add').classList.toggle('primary', !on); }
  function end() { S = null; pins._shape = ''; drag?.stop(); panel.hidden = true; pins.innerHTML = ''; document.querySelector('.viewer').classList.remove('placing-on'); pressed(false); D().preview(null); M().setPlacing(null); M().refit(); render(); }
  function cancel() { if (count() && !confirm(`저장하지 않은 배치 ${count()}건을 버릴까요?`)) return; const before = S.before; restoreSnapshot(before); end(); }
  // 저장하는 동안에는 패널과 지도 표시를 눌러도 바뀌지 않습니다.
  function hold(on) { busy = on; panel.inert = on; pins.inert = on; paintFoot(); }
  // 편집 화면은 모두 저장한 뒤에만 닫습니다. 어떤 실패에서도 아직 저장하지 않은 것은 남아 다시 [저장]할 수 있습니다.
  async function save() {
    if (!S || busy || !count() || !requireEditor()) return; hold(true); const cams = camChanged().length, total = count(), done = `${total}건의 배치를 저장했습니다.`;
    try {
      if (S.moved.size) { say('기기 위치를 저장하는 중…'); await D().saveSpots([...S.moved], key => S.moved.delete(key)); }
      const changes = furnChanges();
      if (changes.length) {
        say('가구 배치를 저장하는 중…');
        await D().saveFurniture(changes, (room, step) => {
          const change = changes.find(c => c[0] === room)[1], ids = new Set(step === 'put' ? change.put.map(f => f.id) : change.drop), kept = (S.furnBefore[room] || []).filter(f => !ids.has(f.id));
          S.furnBefore[room] = step === 'put' ? [...kept, ...copy(change.put)] : kept;
          if (step === 'put') S.furnBefore[room].sort((a, b) => (S.furn[room] || []).findIndex(f => f.id === a.id) - (S.furn[room] || []).findIndex(f => f.id === b.id));
        });
      }
    } catch (e) { hold(false); S.undo = []; preview(); refresh(); return say(`저장하지 못했습니다: ${e.message} 아직 저장하지 않은 것은 그대로 있으니 다시 [저장]을 눌러 주세요.`, true); }
    if (!cams) { hold(false); restoreSnapshot(S.before); end(); return toast(done); }
    // CCTV는 한 번에 저장합니다. commit은 지금 지도를 되돌리기 기준으로 삼으므로 시작 전 지도로 잠깐 바꿨다가, 부른 직후 편집본을 되돌려 놓습니다.
    say('CCTV를 저장하는 중…'); const edited = clone(cameras), next = edited.filter(c => !(S.added.has(c.id) && c.x === null)); let ok = false, message = '', status = 0;
    try { restoreSnapshot(S.before); const job = commit(next, done); cameras = clone(edited); ok = await job; } catch (e) { message = e.message; }
    if (ok) { hold(false); return end(); }
    // 실패: app.js가 보존한 편집본 대신 이 화면이 계속 들고 있습니다(그대로 두면 다시 저장할 수 없습니다).
    if (pendingSave) { message = pendingSave.error || message; status = pendingSave.status; pendingSave = null; }
    cameras = edited; connectionMessage = ''; syncAccessUI(); S.undo = [];
    el('toast').style.display = 'none';   // 안내는 패널 안에 씁니다. 말풍선이 [저장]을 가리지 않게 닫습니다
    let text = `저장하지 못했습니다: ${message || '서버 자료를 확인하는 중이었습니다.'} 편집한 내용은 그대로 있으니 다시 [저장]을 눌러 주세요.`;
    if (status === 401) text = '로그인이 끝났습니다. 편집한 내용은 그대로 있습니다. 「관리자 메뉴」에서 다시 로그인한 뒤 [저장]을 눌러 주세요.';
    if (status === 409) text = await rebase();
    hold(false); preview(); refresh(); say(text, true);
  }
  // 다른 창에서 먼저 저장했으면 최신 자료를 받고 내가 바꾼 것만 다시 얹습니다. 저장은 확인한 뒤 다시 누릅니다.
  async function rebase() {
    try {
      const latest = await window.CampusAPI.state(undefined, camerasHidden);
      if (!latest || latest.camerasHidden) throw Error('CCTV 자료를 받지 못했습니다.');
      const mine = cameras.filter(c => !(S.added.has(c.id) && c.x === null)), unplaced = cameras.filter(c => S.added.has(c.id) && c.x === null), base = S.before.cameras;
      acceptServerState(latest); history = []; S.before = snapshot(); const out = mergeCameras(base, cameras, mine); cameras = [...out.list, ...unplaced];
      if (!cameras.some(c => c.id === S.sel) && S.tab === 'cctv') S.sel = null;
      return '다른 창에서 먼저 저장해, 최신 자료를 받고 이번에 바꾼 CCTV만 다시 얹었습니다.' + (out.clash.length ? ` 그쪽에서도 고친 CCTV(${out.clash.join(', ')})는 다시 저장하면 내 것으로 바뀝니다.` : '') + (out.gone.length ? ` 그 사이 삭제된 CCTV(${out.gone.join(', ')})는 뺐습니다.` : '') + ' 확인한 뒤 [저장]을 눌러 주세요.';
    } catch (e) { return `다른 창에서 먼저 저장했는데 최신 자료를 받지 못했습니다: ${e.message} 편집한 내용은 그대로 있으니 잠시 뒤 [저장]을 눌러 주세요.`; }
  }

  // ---------------------------------------------------------------- 자리 바꾸기
  // 부지 끝 외벽 바깥에 붙이면 저장 범위(-100~200)를 살짝 넘을 수 있어 안으로 맞춥니다.
  const onSite = v => Math.max(-100, Math.min(200, round(v)));
  function putCam(id, hit, live) {
    const i = cameras.findIndex(c => c.id === id), c = cameras[i]; if (!c) return false;
    const at = D().hitTest(hit.x, hit.z, hit.f); if (hit.f < 0 && at.b === 'outside') return false;   // 건물 밖 지하는 저장할 수 없습니다
    const next = { ...c, b: at.b, f: hit.f, x: onSite(hit.x), y: onSite(hit.z), mount: hit.mount, positionStatus: '사용자 확인', updatedAt: live ? c.updatedAt : new Date().toISOString() };
    // 벽·구석에 새로 붙으면 실 안쪽을 보게 돌립니다. 같은 벽을 따라 옮길 때는 정해 둔 방향을 지킵니다.
    if (hit.angle !== null && hit.angle !== undefined) { if (drag?.face !== hit.angle || c.angle === null) next.angle = hit.angle; }
    else next.angle = drag?.angle0 ?? next.angle ?? 0;   // 끌다가 지나친 벽의 방향은 남기지 않습니다
    if (drag) drag.face = hit.angle; next.fov ??= 70; next.range ??= 6; cameras[i] = next; return true;
  }
  function putDev(key, hit) { const at = D().hitTest(hit.x, hit.z, hit.f); S.moved.set(key, { f: hit.f, x: round(hit.x), y: round(hit.z), b: at.b, ...(at.room ? { room: at.room } : {}), roomId: at.roomId || '' }); return true; }   // 실 구획이 없는 자리면 대장의 운영장소는 그대로 둡니다(2D 위치 지정과 같음)
  // 놓았으면 true. 가구는 실 안에만 놓습니다.
  function put(id, hit, live) {
    if (S.tab === 'furn') return putFurn(id, hit, S.kind);
    return S.tab === 'cctv' ? putCam(id, hit, live) : putDev(id, hit);
  }
  const placedSel = () => !S.sel ? false : S.tab === 'cctv' ? cameras.some(c => c.id === S.sel && c.x !== null) : S.tab === 'furn' ? !!furnAt(S.sel) : devices().some(d => d.key === S.sel && isPlaced(d));
  // 「지도에서 지우기」는 위치만 지웁니다. CCTV·기기의 대장 기록은 남습니다. 저장 전에 새로 만든 CCTV는 놓지 않으면 기록도 만들지 않습니다.
  function unplace() {
    if (!placedSel()) return; remember();
    if (S.tab === 'furn') { const at = furnAt(S.sel); S.furn[at.room] = S.furn[at.room].filter(f => f !== at.item); S.sel = null; preview(); say('가구를 지웠습니다.'); }
    else if (S.tab === 'cctv' && S.added.has(S.sel)) { cameras = cameras.filter(c => c.id !== S.sel); S.added.delete(S.sel); S.sel = null; say('새로 만들던 CCTV를 뺐습니다.'); }
    else {
      if (S.tab === 'cctv') cameras = cameras.map(c => { if (c.id !== S.sel) return c; const { mount, ...rest } = c; return { ...rest, x: null, y: null, positionStatus: '미배치', updatedAt: new Date().toISOString() }; });
      else S.moved.set(S.sel, { x: null, y: null, roomId: '' });
      say('지도에서 지웠습니다. 대장 기록은 그대로 있어 목록에서 다시 놓을 수 있습니다.');
    }
    S.armed = false; refresh();
  }
  const roomFull = hit => { if (S.tab !== 'furn' || !hit) return false; const at = D().roomAt(hit.x, hit.z, hit.f); return !!at && (S.furn[at.key] || []).length >= 300; };
  const why = hit => roomFull(hit) ? '이 실에는 가구를 더 놓을 수 없습니다(300개까지).' : hit?.blocked ? (hit.gap && S.tab === 'cctv' ? '뚫린 면에는 붙일 벽이 없습니다. 실 안에 놓으려면 층을 고르세요.' : S.tab === 'cctv' ? '공중 통로 바깥벽에는 붙일 수 없습니다.' : '건물 안에 놓으려면 층을 고르거나 「보기 설정」의 「층 벌리기」를 켜세요.') : floor === 'all' && !M().getExplode() ? '놓을 수 없는 자리입니다. 실내는 층을 고르거나 「보기 설정」의 「층 벌리기」를 켜세요.' : S.tab === 'furn' ? '가구는 지금 보이는 층의 실 바닥 위에 놓으세요.' : '지금 보이는 층의 건물 안에 놓으세요.';
  const placedSay = hit => S.tab === 'cctv' ? `${MOUNTS[hit.mount]}에 붙였습니다.` : S.tab === 'furn' ? furnSay() : whereDev(S.sel);
  function furnSay() { const at = furnAt(S.sel), info = at && D().roomInfo(at.room); return info ? `${info.name}에 놓았습니다.${S.furn[at.room].length === 1 && !(S.furnBefore[at.room] || []).length ? ' 이 실은 자동으로 채운 책상 대신 놓은 가구만 그립니다.' : ''}` : ''; }

  // ---------------------------------------------------------------- 끌기
  function grab(e, id, fromPin) {
    if (busy || drag || e.button) return; e.preventDefault(); const tab = S.tab, kind = tab === 'cctv' ? 'cctv' : 'device', was = { cameras: clone(cameras), moved: new Map(S.moved), furn: copy(S.furn) }, x0 = e.clientX, y0 = e.clientY; let moved = false, off = [0, 0], last = null;
    // 목록의 가구 그림을 끌면 새 가구입니다.
    const fresh = tab === 'furn' && !fromPin; if (fresh) S.kind = id;
    // 이미 놓인 표시를 잡으면 표시와 그 바닥 자리의 화면 거리만큼 비켜 재어, 잡는 순간 튀지 않게 합니다.
    if (fromPin) {
      let c = null, p = null;
      if (tab === 'cctv') { c = cameras.find(c => c.id === id); p = c && M().camPoint(c); }
      else if (tab === 'furn') { const at = furnAt(id), spot = at && furnPoint(at.room, at.item); p = spot && M().devPoint(spot); }
      else p = M().devPoint(devices().find(d => d.key === id));
      const a = p && M().toScreen([p.x, p.y, p.z]), b = p && (c && (c.mount === 'wall' || c.mount === 'corner') ? a : M().toScreen([p.x, c ? p.ground : p.y - .6, p.z])), box = el('gl3d').getBoundingClientRect(); if (a && b) off = [box.left + b[0] - x0, box.top + b[1] - y0];
    }
    const ghost = document.createElement('div'); ghost.className = 'pl-ghost'; ghost.textContent = fresh ? furnName(id) : labelOf(id); ghost.hidden = true; document.body.append(ghost); if (!fresh) S.sel = id; S.armed = false;
    const reset = () => { cameras = clone(was.cameras); S.moved = new Map(was.moved); S.furn = copy(was.furn); };
    const move = ev => {
      if (ev.pointerId !== e.pointerId) return; if (!moved && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 4) return; moved = true;
      const over = document.elementFromPoint(ev.clientX, ev.clientY), onMap = el('stage3d').contains(over) && !panel.contains(over);
      last = onMap ? M().placeHit(ev.clientX + off[0], ev.clientY + off[1], kind, S.how) : null; let ok = !!last && !last.blocked;
      if (tab === 'furn') { S.furn = copy(was.furn); S.sel = fresh ? null : id; if (ok) ok = putFurn(S.sel, last, S.kind); }
      else if (ok) ok = put(id, last, true); else reset();
      ghost.style.transform = `translate(${ev.clientX + 12}px,${ev.clientY + 12}px)`; ghost.hidden = ok && tab !== 'furn'; ghost.classList.toggle('no', onMap && !ok);
      if (ok) say(tab === 'cctv' ? `${MOUNTS[last.mount]}에 붙입니다.` : tab === 'furn' ? `${D().roomAt(last.x, last.z, last.f).name}에 놓습니다.` : whereDev(id)); else say(onMap ? why(last) : '');
      if (last) last.ok = ok; M().redraw();
    };
    const stop = (ev, cancelled) => {
      if (ev && ev.pointerId !== e.pointerId) return; document.removeEventListener('pointermove', move); document.removeEventListener('pointerup', up); document.removeEventListener('pointercancel', gone); document.removeEventListener('keydown', key, true); ghost.remove();
      if (!S) { drag = null; return; }
      const ok = moved && !!last?.ok && !cancelled, final = ok && { cameras, moved: S.moved, furn: S.furn, sel: S.sel };
      reset();
      if (ok) {
        remember(); cameras = final.cameras.map(c => tab === 'cctv' && c.id === id ? { ...c, updatedAt: new Date().toISOString() } : c); S.moved = final.moved; S.furn = final.furn; S.sel = final.sel;
      } else if (tab === 'furn') S.sel = fresh ? null : id;
      drag = null; if (tab === 'furn') preview();
      if (!moved && !cancelled) { S.armed = !fromPin; if (S.armed) say('지도에서 놓을 자리를 누르세요.'); } else if (!ok && !cancelled) say(last || el('stage3d').contains(document.elementFromPoint(ev.clientX, ev.clientY)) ? why(last) : '', true);
      refresh();
    };
    const up = ev => stop(ev), gone = ev => stop(ev, true), key = ev => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); say('끌기를 취소했습니다.'); stop(null, true); } };
    drag = { stop: () => stop(null, true), face: tab === 'cctv' ? faceOf(id) : null, angle0: tab === 'cctv' ? cameras.find(c => c.id === id)?.angle : null }; document.addEventListener('pointermove', move); document.addEventListener('pointerup', up); document.addEventListener('pointercancel', gone); document.addEventListener('keydown', key, true);
  }
  // 지금 붙어 있는 벽의 안쪽 방향(같은 벽을 따라 옮기는지 알기 위해)
  function faceOf(id) { const c = cameras.find(c => c.id === id); if (!c || !['wall', 'corner'].includes(c.mount)) return undefined; const p = M().camPoint(c), s = M().toScreen([p.x, p.y, p.z]), box = el('gl3d').getBoundingClientRect(), hit = s && M().placeHit(box.left + s[0], box.top + s[1], 'cctv', c.mount); return hit?.angle; }
  // 부채꼴 손잡이: 방향(⟳), 시야각(양옆), 감시 거리(바깥 점).
  function turn(e, handle) {
    const c = cameras.find(c => c.id === S.sel); if (!c || drag || busy || e.button) return; e.preventDefault();
    const h0 = M().camPoint(c).ground, p0 = M().floorHit(e.clientX, e.clientY, h0); if (!p0) return;
    const from = { angle: c.angle ?? 0, fov: c.fov ?? 70, range: c.range ?? 6 }, was = clone(cameras); let changed = false;
    const move = ev => {
      if (ev.pointerId !== e.pointerId) return;
      const p = M().floorHit(ev.clientX, ev.clientY, h0); if (!p) return;
      const v = aimDrag(handle, from, c, { x: p0.x, y: p0.z }, { x: p.x, y: p.z }), i = cameras.findIndex(o => o.id === c.id); if (!v || i < 0) return;
      cameras[i] = { ...cameras[i], ...v }; changed = Object.entries(v).some(([k, n]) => n !== from[k]); syncSliders(cameras[i]); say(aimSay(cameras[i])); M().redraw();
    };
    const stop = (ev, cancelled) => {
      if (ev && ev.pointerId !== e.pointerId) return; document.removeEventListener('pointermove', move); document.removeEventListener('pointerup', up); document.removeEventListener('pointercancel', gone); document.removeEventListener('keydown', key, true); drag = null; if (!S) return;
      const final = cameras; cameras = was;
      if (changed && !cancelled) { remember(); cameras = final.map(o => o.id === c.id ? { ...o, updatedAt: new Date().toISOString() } : o); }
      refresh();
    };
    const up = ev => stop(ev), gone = ev => stop(ev, true), key = ev => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); stop(null, true); } };
    drag = { stop: () => stop(null, true) }; document.addEventListener('pointermove', move); document.addEventListener('pointerup', up); document.addEventListener('pointercancel', gone); document.addEventListener('keydown', key, true);
  }
  const aimSay = c => `방향 ${Math.round(c.angle ?? 0)}° · 시야각 ${c.fov ?? 70}° · 거리 ${c.range ?? 6}`;

  // ---------------------------------------------------------------- 그리기
  const labelOf = id => {
    if (S.tab === 'cctv') { const c = cameras.find(c => c.id === id); return c ? `${c.number}번 ${c.name}` : ''; }
    if (S.tab === 'furn') { const at = furnAt(id); return at ? furnName(at.item.kind) : ''; }
    return devices().find(d => d.key === id)?.name || '';
  };
  const whereDev = key => { const d = devices().find(d => d.key === key); if (!d) return ''; return isPlaced(d) ? D().where(d) + (d.b === 'outside' ? '(실외)' : '') : d.room ? `미배치 · 기록된 장소 ${D().where(d)}` : '미배치'; };
  function rows() {
    const q = el('plSearch').value.trim().toLowerCase(), all = el('plAll').checked, seen = (placed, id) => all || !placed || id === S.sel;
    const list = S.tab === 'cctv' ? cameras.map(c => ({ id: c.id, mark: String(c.number), name: c.name, place: whereCam(c), find: '', placed: c.x !== null }))
      : devices().filter(d => tabOfDevice(d) === S.tab).map(d => ({ id: d.key, mark: '', icon: D().iconOf(d), name: d.name + (d.qty > 1 ? ` ${d.qty}대` : ''), place: [whereDev(d.key), d.mgmtNo, d.owner].filter(Boolean).join(' · '), find: d.ip || '', placed: isPlaced(d) }));
    const hits = list.filter(r => seen(r.placed || S.moved.has(r.id), r.id) && (!q || `${r.mark} ${r.name} ${r.place} ${r.find}`.toLowerCase().includes(q))).sort((a, b) => a.placed - b.placed);
    return { hits, total: list.length, left: list.filter(r => !r.placed).length };
  }
  function listHtml() {
    if (S.tab === 'furn') {
      const q = el('plSearch').value.trim().toLowerCase();
      const own = Object.entries(S.kinds).filter(([k, v]) => !LINKED[k] && (!q || v.name.toLowerCase().includes(q))).map(([k, v]) => `<li><button type="button" data-pl="${h(k)}" aria-pressed="${S.armed && S.kind === k}"><i><img src="/props/icons/top/${h(k)}.svg" alt=""></i><span>${h(v.name)}</span><b aria-hidden="true">⠿</b></button></li>`).join('');
      const links = [['cctv', 'CCTV', 'cctv'], ['printer', '프린터·복합기', 'printer_mfp'], ['ap', '무선 AP', 'wifi_ap']].filter(([tab]) => !q && !hidden(tab)).map(([tab, name, icon]) => `<li><button type="button" data-pl-go="${tab}"><i><img src="/props/icons/top/${icon}.svg" alt=""></i><span>${name}<small>대장에 함께 남는 「${TABS[tab]}」 탭에서 놓기</small></span></button></li>`).join('');
      return own + links || '<li class="pl-none">맞는 가구가 없습니다.</li>';
    }
    const { hits, total, left } = rows(), shown = hits.slice(0, 200);
    return shown.map(r => `<li><button type="button" data-pl="${h(r.id)}" aria-pressed="${r.id === S.sel}" class="${r.placed ? 'on' : ''}"><i>${r.icon ? `<img src="${h(r.icon)}" alt="">` : h(r.mark)}</i><span>${h(r.name)}<small>${h(r.place)}</small></span><b aria-hidden="true">⠿</b></button></li>`).join('') + (hits.length > 200 ? `<li class="pl-none">외 ${hits.length - 200}건은 검색해서 찾으세요.</li>` : '') || `<li class="pl-none">${!total ? '등록된 기록이 없습니다. 위의 「새로 등록」을 누르세요.' : !left && !el('plAll').checked ? '모두 배치했습니다. 옮기려면 층을 고른 뒤 지도의 표시를 끌거나 「놓은 것도」를 켜세요.' : '맞는 기록이 없습니다.'}</li>`;
  }
  function refresh() {
    if (!S) return;
    panel.querySelectorAll('[data-pl-tab]').forEach(b => { b.setAttribute('aria-pressed', String(b.dataset.plTab === S.tab)); b.hidden = hidden(b.dataset.plTab); });
    el('plTip').textContent = TIP[S.tab === 'cctv' ? 'cctv' : S.tab === 'furn' ? 'furn' : 'device'];
    el('plNew').hidden = S.tab === 'furn' || S.adding; el('plNew').textContent = S.tab === 'cctv' ? '+ 새 CCTV 놓기' : `+ 새 ${TABS[S.tab]} 등록`;
    el('plForm').hidden = !S.adding; el('plAll').parentElement.hidden = S.tab === 'furn';
    el('plSearch').placeholder = S.tab === 'furn' ? '가구 이름 검색' : '번호·이름·실·관리번호 검색';
    const waiting = S.tab === 'pc' && S.waiting; el('plWaiting').hidden = !waiting; if (waiting) el('plWaiting').textContent = `트레이에서 올라와 확인을 기다리는 PC가 ${S.waiting}대 있습니다. 같은 PC를 새로 등록하지 말고 [정보화기기]에서 먼저 확인하세요.`;
    el('plCount').textContent = S.tab === 'furn' ? '' : `아직 위치 없는 ${S.tab === 'cctv' ? 'CCTV' : TABS[S.tab]} ${rows().left}${S.tab === 'cctv' ? '대' : '건'}`;
    setHtml(el('plList'), listHtml());
    detail(); el('plTip').hidden = !el('plDetail').hidden; paintFoot(); M().setPlacing(hook); render();
  }
  const SLIDERS = [['angle', '방향', 0, 359, 1, '°'], ['fov', '시야각', 10, 170, 1, '°'], ['range', '거리', 1, 25, .5, '']];
  const sliderValue = (c, k) => c[k] ?? (k === 'fov' ? 70 : k === 'range' ? 6 : 0);
  function detail() {
    const box = el('plDetail'), c = S.tab === 'cctv' && cameras.find(c => c.id === S.sel), d = isDeviceTab() && S.sel && devices().find(d => d.key === S.sel), f = S.tab === 'furn' && furnAt(S.sel); box.hidden = !(c || d || f); if (box.hidden) return;
    if (f) { const info = D().roomInfo(f.room); return void setHtml(box, `<strong>${h(furnName(f.item.kind))}</strong><small>${h(info ? `${NAMES[info.b] || info.b} ${floorName(info.f)} ${info.name}` : '')}</small><button type="button" data-pl-rot>90° 돌리기</button><button type="button" data-pl-off>이 가구 지우기</button>`); }
    const out = c && (c.f === 0 || c.f === ROOF);
    setHtml(box, `<strong>${h(labelOf(S.sel))}</strong><small>${h(c ? whereCam(c) : whereDev(S.sel))}</small>` + (c ? (S.added.has(c.id) ? `<label>이름<input type="text" data-pl-name maxlength="140" value="${h(c.name)}"></label>` : '') + `<div class="pl-how" role="group" aria-label="붙이는 곳">${Object.entries({ auto: '자동', ceiling: '천장', wall: '벽', corner: '구석' }).map(([k, v]) => `<button type="button" data-pl-how="${k}" aria-pressed="${S.how === k}">${v}</button>`).join('')}</div>` + (c.x === null ? '' : SLIDERS.map(([k, t, a, b, s, u]) => `<label>${t}<input type="range" data-pl-set="${k}" min="${a}" max="${b}" step="${s}" value="${sliderValue(c, k)}"><output>${sliderValue(c, k)}${u}</output></label>`).join('') + (out ? '<small>실외·옥상은 바깥벽이나 기둥에 붙습니다.</small>' : '')) : '') + ((c ? c.x !== null : isPlaced(d)) ? `<button type="button" data-pl-off>지도에서 지우기 (${S.added.has(S.sel) ? '아직 저장 전' : '대장 기록은 남음'})</button>` : ''));
    if (c) syncSliders(c);
  }
  // 손잡이를 끄는 동안 슬라이더와 숫자가 같은 값을 보이게 합니다.
  function syncSliders(c) { for (const [k, , , , , u] of SLIDERS) { const input = panel.querySelector(`[data-pl-set="${k}"]`); if (input) { input.value = sliderValue(c, k); input.nextElementSibling.textContent = sliderValue(c, k) + u; } } }
  function paintFoot() { const n = S ? count() : 0; el('plSave').textContent = n ? `저장 (${n}건)` : '저장'; el('plSave').disabled = !n || busy; el('plUndo').disabled = !S?.undo.length || busy; el('plCancel').disabled = busy; }
  const pinName = { dir: '방향', fovl: '시야각', fovr: '시야각', range: '거리' };
  // 고른 CCTV의 손잡이 자리(화면).
  function handles(c) {
    const p = M().camPoint(c), a = (c.angle || 0) * Math.PI / 180, half = (c.fov ?? 70) * Math.PI / 360, len = c.range ?? 6, at = t => M().toScreen([p.x + len * Math.sin(t), p.ground, p.z - len * Math.cos(t)]);
    const o = M().toScreen([p.x, p.ground, p.z]), t = at(a), l = at(a - half), r = at(a + half);
    return o && t && l && r ? Object.entries(aimSpots(o, t, l, r)).map(([key, s]) => ({ handle: key, s, text: AIM_HANDLES[key][0], title: AIM_HANDLES[key][1] })) : [];
  }
  // 지도 위 표시. 화면을 그릴 때마다 자리만 옮기고, 목록이 바뀐 때에만 새로 만듭니다.
  const hook = {
    get selected() { return S?.tab === 'cctv' ? S.sel : null; },
    frame() {
      if (!S) return; const list = [];
      if (S.tab === 'cctv') for (const c of M().visibleCameras()) { if (!M().devPoint(c)) continue; const p = M().camPoint(c), s = M().toScreen([p.x, p.y, p.z]); if (s) list.push({ id: c.id, text: c.number, s, c: cameraColor(c, false), title: `${c.number}번 ${c.name}` }); if (c.id === S.sel && s) list.push(...handles(c)); }
      else if (S.tab === 'furn') for (const [room, items] of Object.entries(S.furn)) for (const it of items) {
        const spot = furnPoint(room, it); if (!spot || !belongsToBuilding(spot.b, selectedBuilding())) continue;
        const p = M().devPoint(spot), s = p && M().toScreen([p.x, p.y, p.z]); if (s && list.length < 400) list.push({ id: `${room}~${it.id}`, text: '', icon: `/props/icons/top/${it.kind}.svg`, s, c: '#fff', title: furnName(it.kind) });
      }
      else for (const d of devices()) { if (tabOfDevice(d) !== S.tab || !isPlaced(d) || !belongsToBuilding(d.b || 'unknown', selectedBuilding())) continue; const p = M().devPoint(d), s = p && M().toScreen([p.x, p.y, p.z]); if (s && list.length < 400) list.push({ id: d.key, text: '', icon: D().iconOf(d), s, c: '#0f766e', title: d.name }); }
      const shape = list.map(p => `${p.handle || p.id}|${p.text ?? ''}${p.icon || ''}|${p.c || ''}|${p.id === S.sel}`).join('\n');
      if (shape !== pins._shape) { pins._shape = shape; pins.innerHTML = list.map(p => p.handle ? `<button type="button" class="pl-aim" data-pl-h="${p.handle}" title="${p.title}" aria-label="${p.title}">${p.text}<span>${pinName[p.handle]}</span></button>` : `<button type="button" class="pl-pin${p.id === S.sel ? ' sel' : ''}${S.tab === 'furn' ? ' furn' : ''}" data-pl-pin="${h(p.id)}" style="background:${h(p.c)}" title="${h(p.title)}" aria-label="${h(p.title)}">${p.icon ? `<img src="${h(p.icon)}" alt="">` : h(p.text)}</button>`).join(''); }
      list.forEach((p, i) => { const n = pins.children[i]; if (n) { n.style.left = p.s[0] + 'px'; n.style.top = p.s[1] - (p.handle ? 0 : 24) + 'px'; } });
    },
    // 목록에서 고른 뒤 지도를 누르면 그 자리에 놓습니다. 놓지 않는 중에 빈 곳을 누르면 false(실 들여다보기 등 원래 동작).
    tap(x, y) {
      if (busy) return !!S; if (!S?.armed || (S.tab === 'furn' ? !S.kind : !S.sel)) return false; const hit = M().placeHit(x, y, S.tab === 'cctv' ? 'cctv' : 'device', S.how); if (!hit || hit.blocked) { say(why(hit), true); return true; }
      if (S.tab === 'furn' && !D().roomAt(hit.x, hit.z, hit.f)) { say(why(hit), true); return true; }
      remember(); if (!put(S.tab === 'furn' ? null : S.sel, hit)) { S.undo.pop(); say(why(hit), true); return true; }
      S.armed = false; if (S.tab === 'furn') preview(); say(placedSay(hit)); refresh(); return true;
    }
  };

  // ---------------------------------------------------------------- 새로 등록
  function openForm() {
    if (S.tab === 'cctv') {
      remember(); const number = Math.max(0, ...cameras.map(c => c.number)) + 1, id = 'CCTV-' + makeId();
      cameras = [...cameras, { id, number, sourceLocation: '', sourceRow: null, sourceSheet: '사용자 추가', name: `CCTV ${number}`, monitor: '미지정', channel: null, b: 'unknown', f: null, x: null, y: null, angle: null, fov: 70, range: 6, installationType: 'installed', positionStatus: '미배치', status: '미확인', checkedAt: '', note: '', updatedAt: new Date().toISOString() }];
      S.added.add(id); S.sel = id; S.armed = true; say('지도에서 놓을 자리를 누르세요. 놓지 않으면 기록을 만들지 않습니다.'); return refresh();
    }
    const form = el('plForm'), field = (name, label, value = '', extra = '') => `<label>${label}<input name="${name}" value="${h(value)}" ${extra}></label>`;
    const nth = devices().filter(d => tabOfDevice(d) === S.tab).length + 1;
    let html = field('name', '이름', `${S.tab === 'etc' ? '기기' : TABS[S.tab]} ${nth}`, 'maxlength="60" required');
    if (S.tab === 'pc') html += `<label>종류<select name="kind">${PC.map(k => `<option>${k}</option>`).join('')}</select></label>`;
    if (S.tab === 'etc') html += `<label>종류<select name="kind">${['모니터', '태블릿·단말기', '전자칠판·TV', '프로젝터', '네트워크 장비', '충전 보관함', '기타'].map(k => `<option>${k}</option>`).join('')}</select></label>`;
    html += S.tab === 'printer' ? field('ip', 'IP 주소', '', 'maxlength="45" placeholder="예: 10.1.2.30" required') : field('mgmtNo', '관리번호', '', 'maxlength="60" placeholder="라벨에 있으면 적기"');
    form.innerHTML = html + '<small>대장에는 바로 올라갑니다. 지도 위치는 [저장]을 눌러야 남습니다.</small><div class="pl-how"><button type="button" data-pl-formoff>닫기</button><button type="submit" class="primary">등록하고 놓기</button></div>';
    S.adding = true; refresh(); form.querySelector('input').select();
  }
  async function submitForm(e) {
    e.preventDefault(); if (!S || busy || !requireEditor()) return;
    const data = Object.fromEntries([...new FormData(el('plForm'))].map(([k, v]) => [k, String(v).trim()])), tab = S.tab, type = tab === 'printer' ? 'printer' : 'asset';
    if (tab === 'ap') { data.kind = '네트워크 장비'; if (D().badgeOf({ kind: data.kind, name: data.name }) !== 'dev_ap') data.model = '무선 AP'; }
    busy = true; paintFoot(); say('등록하는 중…');
    try {
      const { key, existed } = await D().register(type, data); busy = false; if (!S) return;
      const d = devices().find(d => d.key === key); S.adding = false; if (d) S.tab = tabOfDevice(d);
      S.sel = key; S.armed = true; el('plSearch').value = '';
      say(existed ? `이미 대장에 있는 ${type === 'printer' ? 'IP 주소' : '관리번호'}입니다. 새로 만들지 않고 그 기기(${d?.name || ''})를 골랐습니다. 지도에서 놓을 자리를 누르세요.` : '대장에 등록했습니다. 지도에서 놓을 자리를 누르세요.');
    } catch (err) { busy = false; if (!S) return; say(err.message, true); }
    refresh();
  }

  // ---------------------------------------------------------------- 누르기
  start.onclick = () => begin(); el('plCancel').onclick = cancel; el('plSave').onclick = save; el('plNew').onclick = openForm; el('plForm').onsubmit = submitForm;
  el('plUndo').onclick = () => { const u = S?.undo.pop(); if (!u) return; cameras = u.cameras; S.moved = u.moved; S.furn = u.furn; S.added = u.added; S.armed = false; if (S.tab === 'cctv' && !cameras.some(c => c.id === S.sel) || S.tab === 'furn' && !furnAt(S.sel)) S.sel = null; preview(); say('한 단계 되돌렸습니다.'); refresh(); };
  el('plSearch').oninput = el('plAll').onchange = () => refresh();
  panel.addEventListener('pointerdown', e => { const b = e.target.closest('[data-pl]'); if (b && (e.pointerType === 'mouse' || e.target.closest('b'))) grab(e, b.dataset.pl, false); });
  const pickTab = tab => { S.tab = tab; S.sel = null; S.armed = false; S.kind = null; S.adding = false; el('plSearch').value = ''; say(''); refresh(); };
  panel.addEventListener('click', e => {
    const t = e.target.closest('button'); if (!t || !S) return;
    if (t.dataset.plTab) return pickTab(t.dataset.plTab);
    if (t.dataset.plGo) return pickTab(t.dataset.plGo);
    // 마우스는 pointerup에서 이미 골랐습니다. 손가락·키보드는 여기서 고릅니다.
    if (t.dataset.pl) {
      const same = S.tab === 'furn' ? S.kind === t.dataset.pl : S.sel === t.dataset.pl;
      if (!same || !S.armed) { if (S.tab === 'furn') { S.kind = t.dataset.pl; S.sel = null; } else S.sel = t.dataset.pl; S.armed = true; say('지도에서 놓을 자리를 누르세요.'); refresh(); }
      return;
    }
    if (t.dataset.plHow) { S.how = t.dataset.plHow; remount(); return refresh(); }
    if ('plFormoff' in t.dataset) { S.adding = false; return refresh(); }
    if ('plRot' in t.dataset) { const at = furnAt(S.sel); if (at) { remember(); S.furn[at.room] = S.furn[at.room].map(f => f === at.item ? { ...f, rot: (f.rot + 90) % 360 } : f); preview(); refresh(); } return; }
    if ('plOff' in t.dataset) unplace();
  });
  // 이미 놓은 CCTV는 붙이는 곳을 바꾸면 같은 실 안에서 바로 옮겨 붙입니다.
  function remount() {
    const c = cameras.find(c => c.id === S.sel); if (!c || c.x === null || c.f === 0 || c.f === ROOF || S.how === 'auto') return; const at = D().hitTest(c.x, c.y, c.f), part = [...BLDGS, ...CONNS].find(b => b.id === at.b && !b.deleted && c.x >= b.x && c.x <= b.x + b.w && c.y >= b.y && c.y <= b.y + b.d); if (!part) return;
    const h = part.pieces ? pieceAt(part, c.x, c.y) : part, r = roomsFor(interiorPartId(part), c.f).find(r => r.id === at.roomId), q = r ? { x: part.x + part.w * r.x / 100, z: part.y + part.d * r.y / 100, w: part.w * r.w / 100, d: part.d * r.d / 100, open: r.open } : { x: h.x, z: h.y, w: h.w, d: h.d };
    const outer = s => ({ n: q.z - h.y, s: h.y + h.d - q.z - q.d, w: q.x - h.x, e: h.x + h.w - q.x - q.w })[s.side] < .25; const next = M().snapMount(q, { x: c.x, z: c.y }, S.how, outer); remember(); putCam(c.id, { f: c.f, ...next }); say(next.mount === S.how ? `${MOUNTS[S.how]}으로 옮겨 붙였습니다.` : `뚫린 면이라 ${MOUNTS[S.how]}에 붙일 수 없어 ${MOUNTS[next.mount]}에 붙였습니다.`);
  }
  let sliding = false;
  panel.addEventListener('input', e => {
    const k = e.target.dataset?.plSet, naming = e.target.dataset && 'plName' in e.target.dataset; if (!k && !naming) return;
    const i = cameras.findIndex(c => c.id === S.sel), value = k ? +e.target.value : e.target.value.trim(); if (i < 0 || naming && !value) return;
    if (!sliding) { remember(); sliding = true; }
    cameras[i] = { ...cameras[i], [k || 'name']: value, updatedAt: new Date().toISOString() };
    if (k) { syncSliders(cameras[i]); M().redraw(); } paintFoot();
  });
  panel.addEventListener('change', e => { if (e.target.dataset?.plSet || e.target.dataset && 'plName' in e.target.dataset) { sliding = false; refresh(); } });
  pins.addEventListener('pointerdown', e => { const a = e.target.closest('[data-pl-h]'); if (a) return turn(e, a.dataset.plH); const b = e.target.closest('[data-pl-pin]'); if (b) grab(e, b.dataset.plPin, true); });
  pins.addEventListener('click', e => { const b = e.target.closest('[data-pl-pin]'); if (b && S && S.sel !== b.dataset.plPin) { S.sel = b.dataset.plPin; S.armed = false; refresh(); } });
  // Delete 키는 고른 것을 지도에서 지웁니다. Esc는 놓기를 그만둡니다.
  document.addEventListener('keydown', e => {
    if (!S || drag || busy || document.querySelector('dialog[open]') || e.target.closest?.('input,select,textarea')) return;
    if (e.key === 'Delete' && placedSel()) { e.preventDefault(); unplace(); }
    else if (e.key === 'Escape' && S.armed) { e.preventDefault(); e.stopPropagation(); S.armed = false; say('놓기를 그만뒀습니다.'); refresh(); }
  }, true);
  // 배치하는 동안에는 자료를 바꾸거나 화면 방식을 바꾸는 다른 버튼을 막습니다.
  const BLOCK = '#view2,#view3,#editLayout,#editInterior,#editSite,#undo,#add,#import,#export,#recallCamera,#planNav,#assetNav,#printerNav,#clearFilters,#room3dPlan,.list-section button';
  document.addEventListener('click', e => { if (S && e.target.closest?.(BLOCK)) { e.preventDefault(); e.stopPropagation(); toast('기물 놓기를 먼저 저장하거나 취소하세요.'); } }, true);
  window.addEventListener('beforeunload', e => { if (S && count()) e.preventDefault(); });
  window.CampusPlace = { get active() { return !!S; }, begin };
})();
