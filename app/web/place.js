'use strict';
// 끌어서 배치: 입체 3D에서 CCTV·정보화기기·프린터를 목록이나 지도에서 끌어 놓습니다. 저장 전까지 서버 자료는 바뀌지 않습니다.
// 자리 계산(벽·구석·천장에 붙이기)은 map3d.js, 저장은 app.js의 commit과 devices-map.js의 saveSpots를 씁니다.
(() => {
  const el = id => document.getElementById(id), h = s => esc(String(s ?? '')), round = v => Math.round(v * 100) / 100, M = () => window.Map3D, D = () => window.CampusDeviceMap;
  const MOUNTS = { ceiling: '천장', wall: '벽', corner: '구석', pole: '기둥(실외)' };
  const TIP = { cctv: '번호를 지도로 끌어 놓으세요. 벽을 가리키면 벽에, 모서리면 구석에, 바닥이면 그 위 천장에 붙습니다.', device: '기기를 지도로 끌어 놓으세요. 놓은 실의 이름과 층이 함께 바뀝니다.' };
  let S = null, busy = false, drag = null;   // S = { before, moved: Map(키 → 위치), undo: [], tab, how, sel, armed }
  const pins = document.createElement('div'); pins.id = 'pins3d'; el('labels3d').after(pins);
  const panel = document.createElement('section'); panel.id = 'placePanel'; panel.hidden = true; panel.setAttribute('aria-label', '끌어서 배치');
  panel.innerHTML = `<div class="pl-head"><strong>끌어서 배치</strong><div class="pl-tabs"><button type="button" data-pl-tab="cctv">CCTV</button><button type="button" data-pl-tab="device">정보화기기·프린터</button></div></div>
<p id="plTip"></p><div class="pl-find"><input id="plSearch" type="search" placeholder="번호·이름·실 검색" aria-label="배치할 기록 검색"><label><input id="plAll" type="checkbox"> 배치된 것도</label></div>
<ul id="plList"></ul><div id="plDetail" hidden></div><p id="plStatus" role="status"></p><div class="pl-foot"><button type="button" id="plUndo">되돌리기</button><button type="button" id="plCancel">취소</button><button type="button" class="primary" id="plSave">저장</button></div>`;
  el('stage3d').append(panel);
  const start = document.createElement('button'); start.type = 'button'; start.id = 'placeStart'; start.textContent = '끌어서 배치'; start.dataset.adminOnly = ''; document.querySelector('.edit-tools').prepend(start);

  const devices = () => D().items().map(d => { const key = `${d.type}|${d.id}`; return { ...d, key, ...S.moved.get(key) }; });
  const isPlaced = d => typeof d.x === 'number' && typeof d.y === 'number' && typeof d.f === 'number';
  const say = (text, bad) => { el('plStatus').textContent = text || ''; el('plStatus').classList.toggle('bad', !!bad); };
  const whereCam = c => c.x === null ? '미배치' : [NAMES[c.b] || '', floorName(c.f), MOUNTS[c.mount] || ''].filter(Boolean).join(' ');
  const camChanged = () => { const old = new Map(S.before.cameras.map(c => [c.id, JSON.stringify(c)])); return cameras.filter(c => old.get(c.id) !== JSON.stringify(c)); };
  const count = () => camChanged().length + S.moved.size;
  const remember = () => { S.undo.push({ cameras: clone(cameras), moved: new Map(S.moved) }); if (S.undo.length > 50) S.undo.shift(); };

  async function begin() {
    if (S || busy || !requireEditor()) return; if (editBusy()) return toast('현재 편집을 먼저 저장하거나 취소하세요.');
    if (!M() || !M().active) return toast('끌어서 배치는 입체 3D에서 할 수 있습니다.');
    busy = true; try { await D().reload(); } catch { toast('기기 목록을 읽지 못했습니다. CCTV만 배치할 수 있습니다.'); } busy = false;
    for (const [id, v] of [['search', ''], ['monitorFilter', 'all'], ['positionFilter', 'all'], ['statusFilter', 'all']]) el(id).value = v;
    el('markers').checked = true; S = { before: snapshot(), moved: new Map(), undo: [], tab: document.body.classList.contains('no-cctv') ? 'device' : 'cctv', how: 'auto', sel: null, armed: false };
    panel.hidden = false; document.querySelector('.viewer').classList.add('placing-on'); start.disabled = true; M().setPlacing(hook); M().refit(); say(floor === 'all' && !M().getExplode() ? '실내에 놓으려면 층을 고르거나 「보기 설정」의 「층 벌리기」를 켜세요.' : ''); refresh();
  }
  function end() { S = null; pins._shape = ''; drag?.stop(); panel.hidden = true; pins.innerHTML = ''; document.querySelector('.viewer').classList.remove('placing-on'); start.disabled = false; M().setPlacing(null); M().refit(); render(); }
  function cancel() { if (count() && !confirm(`저장하지 않은 배치 ${count()}건을 버릴까요?`)) return; const before = S.before; restoreSnapshot(before); end(); }
  async function save() {
    if (!S || busy || !count() || !requireEditor()) return; busy = true; paintFoot(); const cams = camChanged().length, total = count();
    try {
      if (S.moved.size) { say('기기 위치를 저장하는 중…'); await D().saveSpots([...S.moved], key => S.moved.delete(key)); }
    } catch (e) { busy = false; S.undo = []; say(`기기 위치를 저장하지 못했습니다: ${e.message}`, true); return refresh(); }
    // 한 번에 저장합니다. 실패하면 app.js가 편집본을 보존하고 다시 저장할 수 있게 합니다.
    const next = clone(cameras), before = S.before; busy = false; restoreSnapshot(before); end();
    if (cams) await commit(next, `CCTV·기기 ${total}건의 위치를 저장했습니다.`); else toast(`기기 ${total}건의 위치를 저장했습니다.`);
  }

  // ---------------------------------------------------------------- 자리 바꾸기
  function putCam(id, hit, live) {
    const i = cameras.findIndex(c => c.id === id), c = cameras[i]; if (!c) return;
    const at = D().hitTest(hit.x, hit.z, hit.f), next = { ...c, b: at.b, f: hit.f, x: round(hit.x), y: round(hit.z), mount: hit.mount, positionStatus: '사용자 확인', updatedAt: live ? c.updatedAt : new Date().toISOString() };
    // 벽·구석에 새로 붙으면 실 안쪽을 보게 돌립니다. 같은 벽을 따라 옮길 때는 정해 둔 방향을 지킵니다.
    if (hit.angle !== null && hit.angle !== undefined && (drag?.face !== hit.angle || c.angle === null)) next.angle = hit.angle; else next.angle ??= 0;
    if (drag) drag.face = hit.angle; next.fov ??= 70; next.range ??= 6; cameras[i] = next;
  }
  function putDev(key, hit) { const at = D().hitTest(hit.x, hit.z, hit.f); S.moved.set(key, { f: hit.f, x: round(hit.x), y: round(hit.z), b: at.b, room: at.room || '', roomId: at.roomId || '' }); }
  const put = (id, hit, live) => S.tab === 'cctv' ? putCam(id, hit, live) : putDev(id, hit);
  function unplace() {
    if (!S.sel) return; remember();
    if (S.tab === 'cctv') cameras = cameras.map(c => { if (c.id !== S.sel) return c; const { mount, ...rest } = c; return { ...rest, x: null, y: null, positionStatus: '미배치', updatedAt: new Date().toISOString() }; });
    else S.moved.set(S.sel, { x: null, y: null, roomId: '' });
    say('지도에서 뺐습니다. 기록은 그대로 있습니다.'); refresh();
  }
  const why = hit => hit?.blocked ? (S.tab === 'cctv' ? '공중 통로 바깥벽에는 붙일 수 없습니다.' : '건물 안에 놓으려면 층을 고르거나 「보기 설정」의 「층 벌리기」를 켜세요.') : floor === 'all' && !M().getExplode() ? '놓을 수 없는 자리입니다. 실내는 층을 고르거나 「보기 설정」의 「층 벌리기」를 켜세요.' : '지금 보이는 층의 건물 안에 놓으세요.';

  // ---------------------------------------------------------------- 끌기
  function grab(e, id, fromPin) {
    if (busy || drag || e.button) return; e.preventDefault(); const kind = S.tab === 'cctv' ? 'cctv' : 'device', was = { cameras: clone(cameras), moved: new Map(S.moved) }, x0 = e.clientX, y0 = e.clientY; let moved = false, off = [0, 0], last = null;
    // 이미 놓인 표시를 잡으면 표시와 그 바닥 자리의 화면 거리만큼 비켜 재어, 잡는 순간 튀지 않게 합니다.
    if (fromPin) {
      const c = kind === 'cctv' && cameras.find(c => c.id === id), p = c ? M().camPoint(c) : M().devPoint(devices().find(d => d.key === id)), a = p && M().toScreen([p.x, p.y, p.z]);
      const b = p && (c && (c.mount === 'wall' || c.mount === 'corner') ? a : M().toScreen([p.x, c ? p.ground : p.y - .6, p.z])), box = el('gl3d').getBoundingClientRect(); if (a && b) off = [box.left + b[0] - x0, box.top + b[1] - y0];
    }
    const ghost = document.createElement('div'); ghost.className = 'pl-ghost'; ghost.textContent = labelOf(id); document.body.append(ghost); S.sel = id; S.armed = false;
    const move = ev => {
      if (ev.pointerId !== e.pointerId) return; if (!moved && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 4) return; moved = true;
      const over = document.elementFromPoint(ev.clientX, ev.clientY), onMap = el('stage3d').contains(over) && !panel.contains(over);
      last = onMap ? M().placeHit(ev.clientX + off[0], ev.clientY + off[1], kind, S.how) : null; const ok = last && !last.blocked;
      ghost.style.transform = `translate(${ev.clientX + 12}px,${ev.clientY + 12}px)`; ghost.hidden = !!ok; ghost.classList.toggle('no', onMap && !ok);
      if (ok) { put(id, last, true); say(kind === 'cctv' ? `${MOUNTS[last.mount]}에 붙입니다.` : whereDev(id)); } else { cameras = clone(was.cameras); S.moved = new Map(was.moved); say(onMap ? why(last) : ''); }
      M().redraw();
    };
    const stop = (ev, cancelled) => {
      if (ev && ev.pointerId !== e.pointerId) return; document.removeEventListener('pointermove', move); document.removeEventListener('pointerup', up); document.removeEventListener('pointercancel', gone); document.removeEventListener('keydown', key, true); ghost.remove();
      const ok = moved && last && !last.blocked && !cancelled, final = ok && { cameras, moved: S?.moved }; if (!S) { drag = null; return; }
      cameras = was.cameras; S.moved = was.moved; if (ok) { remember(); cameras = final.cameras.map(c => kind === 'cctv' && c.id === id ? { ...c, updatedAt: new Date().toISOString() } : c); S.moved = final.moved; }
      drag = null; if (!moved && !cancelled) { S.armed = !fromPin; if (S.armed) say('지도에서 놓을 자리를 누르세요.'); } else if (!ok && !cancelled) say(last || el('stage3d').contains(document.elementFromPoint(ev.clientX, ev.clientY)) ? why(last) : '', true);
      refresh();
    };
    const up = ev => stop(ev), gone = ev => stop(ev, true), key = ev => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); say('끌기를 취소했습니다.'); stop(null, true); } };
    drag = { stop: () => stop(null, true), face: kind === 'cctv' ? faceOf(id) : null }; document.addEventListener('pointermove', move); document.addEventListener('pointerup', up); document.addEventListener('pointercancel', gone); document.addEventListener('keydown', key, true);
  }
  // 지금 붙어 있는 벽의 안쪽 방향(같은 벽을 따라 옮기는지 알기 위해)
  function faceOf(id) { const c = cameras.find(c => c.id === id); if (!c || !['wall', 'corner'].includes(c.mount)) return undefined; const p = M().camPoint(c), s = M().toScreen([p.x, p.y, p.z]), box = el('gl3d').getBoundingClientRect(), hit = s && M().placeHit(box.left + s[0], box.top + s[1], 'cctv', c.mount); return hit?.angle; }
  function aim(e) {
    const c = cameras.find(c => c.id === S.sel); if (!c || drag) return; e.preventDefault(); remember(); const h0 = M().camPoint(c).ground;
    const move = ev => { const p = M().floorHit(ev.clientX, ev.clientY, h0); if (!p) return; const i = cameras.findIndex(o => o.id === c.id), dx = p.x - c.x, dy = p.z - c.y, len = Math.hypot(dx, dy); if (len < .3) return; cameras[i] = { ...cameras[i], angle: Math.round((Math.atan2(dx, -dy) * 180 / Math.PI + 360) % 360) % 360, range: Math.max(1, Math.min(25, Math.round(len * 2) / 2)), updatedAt: new Date().toISOString() }; M().redraw(); };
    const stop = () => { document.removeEventListener('pointermove', move); document.removeEventListener('pointerup', stop); document.removeEventListener('pointercancel', stop); drag = null; if (S) refresh(); };
    drag = { stop }; document.addEventListener('pointermove', move); document.addEventListener('pointerup', stop); document.addEventListener('pointercancel', stop);
  }

  // ---------------------------------------------------------------- 그리기
  const labelOf = id => { if (S.tab === 'cctv') { const c = cameras.find(c => c.id === id); return `${c.number}번 ${c.name}`; } const d = devices().find(d => d.key === id); return d.name; };
  const whereDev = key => { const d = devices().find(d => d.key === key); return isPlaced(d) ? D().where(d) + (d.b === 'outside' ? '(실외)' : '') : d.room ? `미배치 · 기록된 장소 ${D().where(d)}` : '미배치'; };
  function rows() {
    const q = el('plSearch').value.trim().toLowerCase(), all = el('plAll').checked, seen = (placed, id) => all || !placed || id === S.sel;
    const list = S.tab === 'cctv' ? cameras.map(c => ({ id: c.id, mark: String(c.number), name: c.name, place: whereCam(c), placed: c.x !== null })) : devices().map(d => ({ id: d.key, mark: '', icon: D().iconOf(d), name: d.name + (d.qty > 1 ? ` ${d.qty}대` : ''), place: whereDev(d.key), placed: isPlaced(d) }));
    const hits = list.filter(r => seen(r.placed || S.moved.has(r.id), r.id) && (!q || `${r.mark} ${r.name} ${r.place}`.toLowerCase().includes(q))).sort((a, b) => a.placed - b.placed);
    return { hits, total: list.length, left: list.filter(r => !r.placed).length };
  }
  function refresh() {
    if (!S) return; const { hits, total, left } = rows(), shown = hits.slice(0, 200);
    panel.querySelectorAll('[data-pl-tab]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.plTab === S.tab))); el('plTip').textContent = TIP[S.tab];
    setHtml(el('plList'), shown.map(r => `<li><button type="button" data-pl="${h(r.id)}" aria-pressed="${r.id === S.sel}" class="${r.placed ? 'on' : ''}"><i>${r.icon ? `<img src="${h(r.icon)}" alt="">` : h(r.mark)}</i><span>${h(r.name)}<small>${h(r.place)}</small></span><b aria-hidden="true">⠿</b></button></li>`).join('') + (hits.length > 200 ? `<li class="pl-none">외 ${hits.length - 200}건은 검색해서 찾으세요.</li>` : '') || `<li class="pl-none">${!total ? '등록된 기록이 없습니다. 먼저 등록하세요.' : !left && !el('plAll').checked ? '모두 배치했습니다. 옮기려면 층을 고른 뒤 지도의 표시를 끌거나 「배치된 것도」를 켜세요.' : '맞는 기록이 없습니다.'}</li>`);
    detail(); paintFoot(); M().setPlacing(hook); render();
  }
  function detail() {
    const box = el('plDetail'), c = S.tab === 'cctv' && cameras.find(c => c.id === S.sel), d = S.tab === 'device' && S.sel && devices().find(d => d.key === S.sel); box.hidden = !(c || d); if (box.hidden) return;
    const out = c && (c.f === 0 || c.f === ROOF);
    setHtml(box, `<strong>${h(labelOf(S.sel))}</strong><small>${h(c ? whereCam(c) : whereDev(S.sel))}</small>` + (c ? `<div class="pl-how" role="group" aria-label="붙이는 곳">${Object.entries({ auto: '자동', ceiling: '천장', wall: '벽', corner: '구석' }).map(([k, v]) => `<button type="button" data-pl-how="${k}" aria-pressed="${S.how === k}">${v}</button>`).join('')}</div>` + (c.x === null ? '' : [['angle', '방향', 0, 359, 1, '°'], ['fov', '촬영 폭', 10, 170, 5, '°'], ['range', '거리', 1, 25, .5, '']].map(([k, t, a, b, s, u]) => `<label>${t}<input type="range" data-pl-set="${k}" min="${a}" max="${b}" step="${s}" value="${c[k] ?? (k === 'fov' ? 70 : k === 'range' ? 6 : 0)}"><output>${c[k] ?? ''}${u}</output></label>`).join('') + (out ? '<small>실외·옥상은 바깥벽이나 기둥에 붙습니다.</small>' : '')) : '') + ((c ? c.x !== null : isPlaced(d)) ? '<button type="button" data-pl-off>지도에서 빼기</button>' : ''));
  }
  function paintFoot() { const n = S ? count() : 0; el('plSave').textContent = n ? `저장 (${n}건)` : '저장'; el('plSave').disabled = !n || busy; el('plUndo').disabled = !S?.undo.length || busy; el('plCancel').disabled = busy; }
  // 지도 위 표시. 화면을 그릴 때마다 자리만 옮기고, 목록이 바뀐 때에만 새로 만듭니다.
  const hook = {
    get selected() { return S?.tab === 'cctv' ? S.sel : null; },
    frame() {
      if (!S) return; const list = [];
      if (S.tab === 'cctv') for (const c of M().visibleCameras()) { if (!M().devPoint(c)) continue; const p = M().camPoint(c), s = M().toScreen([p.x, p.y, p.z]); if (s) list.push({ id: c.id, text: c.number, s, c: cameraColor(c, false), title: `${c.number}번 ${c.name}` }); if (c.id === S.sel && s) { const a = (c.angle || 0) * Math.PI / 180, t = M().toScreen([p.x + (c.range ?? 6) * Math.sin(a), p.ground, p.z - (c.range ?? 6) * Math.cos(a)]); if (t) list.push({ aim: true, text: '◎', s: t, title: '끌어서 방향과 거리 바꾸기' }); } }
      else for (const d of devices()) { if (!isPlaced(d) || !belongsToBuilding(d.b || 'unknown', selectedBuilding())) continue; const p = M().devPoint(d), s = p && M().toScreen([p.x, p.y, p.z]); if (s && list.length < 400) list.push({ id: d.key, text: '', icon: D().iconOf(d), s, c: '#0f766e', title: d.name }); }
      const shape = list.map(p => `${p.aim ? 'aim' : p.id}|${p.text}${p.icon || ''}|${p.c}|${p.id === S.sel}`).join('\n');
      if (shape !== pins._shape) { pins._shape = shape; pins.innerHTML = list.map(p => p.aim ? `<button type="button" class="pl-aim" data-pl-aim title="${p.title}" aria-label="${p.title}">${p.text}</button>` : `<button type="button" class="pl-pin${p.id === S.sel ? ' sel' : ''}" data-pl-pin="${h(p.id)}" style="background:${h(p.c)}" title="${h(p.title)}" aria-label="${h(p.title)}">${p.icon ? `<img src="${h(p.icon)}" alt="">` : h(p.text)}</button>`).join(''); }
      list.forEach((p, i) => { const n = pins.children[i]; if (n) { n.style.left = p.s[0] + 'px'; n.style.top = p.s[1] - (p.aim ? 0 : 24) + 'px'; } });
    },
    // 목록에서 고른 뒤 지도를 누르면 그 자리에 놓습니다(끌기가 어려운 화면용).
    tap(x, y) {
      if (!S?.armed || !S.sel) return false; const hit = M().placeHit(x, y, S.tab === 'cctv' ? 'cctv' : 'device', S.how); if (!hit || hit.blocked) { say(why(hit), true); return true; }
      remember(); put(S.sel, hit); S.armed = false; say(S.tab === 'cctv' ? `${MOUNTS[hit.mount]}에 붙였습니다.` : whereDev(S.sel)); refresh(); return true;
    }
  };

  // ---------------------------------------------------------------- 누르기
  start.onclick = begin; el('plCancel').onclick = cancel; el('plSave').onclick = save;
  el('plUndo').onclick = () => { const u = S?.undo.pop(); if (!u) return; cameras = u.cameras; S.moved = u.moved; say('한 단계 되돌렸습니다.'); refresh(); };
  el('plSearch').oninput = el('plAll').onchange = () => refresh();
  panel.addEventListener('pointerdown', e => { const b = e.target.closest('[data-pl]'); if (b && (e.pointerType === 'mouse' || e.target.closest('b'))) grab(e, b.dataset.pl, false); });
  panel.addEventListener('click', e => {
    const t = e.target.closest('button'); if (!t || !S) return;
    if (t.dataset.plTab) { S.tab = t.dataset.plTab; S.sel = null; S.armed = false; say(''); return refresh(); }
    // 마우스는 pointerup에서 이미 골랐습니다. 손가락·키보드는 여기서 고릅니다.
    if (t.dataset.pl) { if (S.sel !== t.dataset.pl || !S.armed) { S.sel = t.dataset.pl; S.armed = true; say('지도에서 놓을 자리를 누르세요.'); refresh(); } return; }
    if (t.dataset.plHow) { S.how = t.dataset.plHow; remount(); return refresh(); }
    if ('plOff' in t.dataset) unplace();
  });
  // 이미 놓은 CCTV는 붙이는 곳을 바꾸면 같은 실 안에서 바로 옮겨 붙입니다.
  function remount() {
    const c = cameras.find(c => c.id === S.sel); if (!c || c.x === null || c.f === 0 || c.f === ROOF || S.how === 'auto') return; const at = D().hitTest(c.x, c.y, c.f), part = [...BLDGS, ...CONNS].find(b => b.id === at.b && !b.deleted && c.x >= b.x && c.x <= b.x + b.w && c.y >= b.y && c.y <= b.y + b.d); if (!part) return;
    const h = part.pieces ? pieceAt(part, c.x, c.y) : part, r = roomsFor(interiorPartId(part), c.f).find(r => r.id === at.roomId), q = r ? { x: part.x + part.w * r.x / 100, z: part.y + part.d * r.y / 100, w: part.w * r.w / 100, d: part.d * r.d / 100 } : { x: h.x, z: h.y, w: h.w, d: h.d };
    const outer = s => ({ n: q.z - h.y, s: h.y + h.d - q.z - q.d, w: q.x - h.x, e: h.x + h.w - q.x - q.w })[s.side] < .25; remember(); putCam(c.id, { f: c.f, ...M().snapMount(q, { x: c.x, z: c.y }, S.how, outer) }); say(`${MOUNTS[S.how]}으로 옮겨 붙였습니다.`);
  }
  let sliding = false;
  panel.addEventListener('input', e => { const k = e.target.dataset?.plSet; if (!k) return; if (!sliding) { remember(); sliding = true; } const i = cameras.findIndex(c => c.id === S.sel); if (i < 0) return; cameras[i] = { ...cameras[i], [k]: +e.target.value, updatedAt: new Date().toISOString() }; e.target.nextElementSibling.textContent = e.target.value + (k === 'range' ? '' : '°'); M().redraw(); paintFoot(); });
  panel.addEventListener('change', e => { if (e.target.dataset?.plSet) { sliding = false; refresh(); } });
  pins.addEventListener('pointerdown', e => { if (e.target.closest('[data-pl-aim]')) return aim(e); const b = e.target.closest('[data-pl-pin]'); if (b) grab(e, b.dataset.plPin, true); });
  pins.addEventListener('click', e => { const b = e.target.closest('[data-pl-pin]'); if (b && S && S.sel !== b.dataset.plPin) { S.sel = b.dataset.plPin; refresh(); } });
  // 배치하는 동안에는 자료를 바꾸거나 화면 방식을 바꾸는 다른 버튼을 막습니다.
  const BLOCK = '#view2,#view3,#editLayout,#editInterior,#editSite,#undo,#add,#import,#export,#recallCamera,#planNav,#assetNav,#printerNav,#clearFilters,#room3dPlan,.list-section button';
  document.addEventListener('click', e => { if (S && e.target.closest?.(BLOCK)) { e.preventDefault(); e.stopPropagation(); toast('끌어서 배치를 먼저 저장하거나 취소하세요.'); } }, true);
  window.addEventListener('beforeunload', e => { if (S && count()) e.preventDefault(); });
  window.CampusPlace = { get active() { return !!S; }, begin };
})();
