'use strict';
// 지도 위 정보화기기·프린터·보관 장소 표시, 정보화기기 현황 창, 실 배치도(선생님 자리).
// app.js의 전역 함수(draw, project, elevation, roomsFor …)를 읽기만 하고, draw() 뒤에 표시층을 덧그립니다.
(function () {
  // 지도 표시용 장비 배지(app/web/props/icons/device/). 종류와 이름으로 고릅니다. dev_box는 보관만 하는 자리에 앞세웁니다.
  const BADGE_TITLE = { dev_printer: '프린터', dev_server: '서버', dev_switch: '네트워크 스위치', dev_ap: '무선 AP', dev_cctv: 'CCTV·녹화기', dev_pc: '컴퓨터', dev_tablet: '태블릿·단말기', dev_board: '전자칠판·TV', dev_projector: '프로젝터', dev_charger: '충전 보관함', dev_etc: '기타', dev_box: '보관 장소' };
  function badgeOf(d) {
    const name = `${d.name || ''} ${d.model || ''}`;
    if (d.kind === '프린터') return 'dev_printer';
    if (/서버|server|NAS|스토리지/i.test(name)) return 'dev_server';
    if (/CCTV|NVR|DVR|녹화기|감시/i.test(name)) return 'dev_cctv';
    if (d.kind === '네트워크 장비') return /(^|[^a-z])AP([^a-z]|$)|무선|와이파이|wi-?fi/i.test(name) ? 'dev_ap' : 'dev_switch';
    if (['데스크톱', '노트북', '모니터'].includes(d.kind)) return 'dev_pc';
    return { '태블릿·단말기': 'dev_tablet', '전자칠판·TV': 'dev_board', '프로젝터': 'dev_projector', '충전 보관함': 'dev_charger' }[d.kind] || 'dev_etc';
  }
  const toneOf = status => ({ '고장': 'bad', '점검 필요': 'warn' }[status] || '');
  const badgeHref = b => `/props/icons/device/${b}.svg`;
  let printers = [], assets = [], kinds = [], statuses = [], seatRooms = {}, furnRooms = {}, furnKinds = {}, furnHidden = true, asked = 0, applied = 0, outdated = 0, busy = false, editing = null, focusKey = null, picking = null, down = null;
  const admin = () => typeof authState !== 'undefined' && !!authState.authenticated;
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const el = id => document.getElementById(id);
  const note = text => (typeof toast === 'function' ? toast(text) : alert(text));
  const bname = id => (typeof NAMES === 'object' && NAMES[id]) || id || '';
  const fname = f => f === null || f === undefined || f === '' ? '' : floorName(f);
  const where = d => [bname(d.b), fname(d.f), d.room].filter(Boolean).join(' ') || '위치 미지정';
  const placed = d => typeof d.x === 'number' && typeof d.y === 'number' && typeof d.f === 'number';
  const session = () => !!(window.CampusPlace?.active || draft || layoutSession || interiorSession || siteSession);
  const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), v => v.toString(36).padStart(2, '0')).join('').slice(0, 12);
  const parts = () => [...BLDGS, ...CONNS].filter(b => !b.deleted);

  async function api(path, data) {
    const res = await fetch('/api/devices' + path, {
      method: data === undefined ? 'GET' : 'POST', credentials: 'same-origin',
      headers: data === undefined ? {} : { 'Content-Type': 'application/json', 'X-CSRF-Token': authState.csrfToken },
      body: data === undefined ? undefined : JSON.stringify(data)
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw Error(body.error || '서버 요청에 실패했습니다.');
    return body;
  }
  async function act(dialog, fn) {
    if (busy) return; busy = true; dialog.classList.add('dv-busy');
    try { await fn(); } catch (e) { say(dialog, e.message, true); } finally { busy = false; dialog.classList.remove('dv-busy'); }
  }
  function say(dialog, text, error) { const s = dialog.querySelector('[role=status]'); if (s) { s.textContent = text || ''; s.classList.toggle('dv-error', !!error); } }
  async function load() {
    const turn = ++asked;
    const [p, a, s, f] = await Promise.all([api('/printers'), api('/assets'), api('/seats'), api('/furniture')]);
    if (turn <= outdated) return load();   // 저장하기 전에 보낸 요청이면 다시 받습니다
    if (turn < applied) return;   // 로그인 전에 보낸 요청의 답이 늦게 와서 새 자료를 덮지 않게
    applied = turn; furnHidden = f.camerasHidden;
    printers = p.printers; assets = a.assets; kinds = a.kinds; statuses = a.statuses; seatRooms = s.rooms; furnRooms = f.rooms; furnKinds = f.kinds;
    fillSeatNames(); redraw(); share();
  }
  function redraw() { if (typeof draw === 'function') draw(); }
  let preview = null;   // 「기물 놓기」가 저장 전에 입체 3D에 보여 주는 가구
  // 입체 3D(map3d.js)가 가구 배치와 장비 배지를 읽어 그립니다. 자료가 바뀌면 다시 그리게 알립니다.
  function share() {
    window.CampusFurniture = { rooms: preview || furnRooms, kinds: furnKinds };
    window.Map3D?.sync();
  }

  // ---------------------------------------------------------------- geometry
  function unproject(px, py, z) {
    const o = project(0, 0, z), a = project(1, 0, z), c = project(0, 1, z);
    const ax = a[0] - o[0], ay = a[1] - o[1], cx = c[0] - o[0], cy = c[1] - o[1], det = ax * cy - ay * cx, dx = px - o[0], dy = py - o[1];
    return { x: (dx * cy - dy * cx) / det, y: (ax * dy - ay * dx) / det };
  }
  const inside = (r, x, y) => x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.d;
  // 여러 조각으로 된 건물은 칠한 자리만 건물 안입니다.
  const insidePart = (p, x, y) => p.pieces ? footprint(p).some(r => inside(r, x, y)) : inside(p, x, y);
  function roomRect(part, room) { return { x: part.x + part.w * room.x / 100, y: part.y + part.d * room.y / 100, w: part.w * room.w / 100, d: part.d * room.d / 100 }; }
  function rooms(part, f) { try { return roomsFor(interiorPartId(part), f).filter(r => r.type !== 'door'); } catch { return []; } }
  function hitTest(x, y, f) {
    if (f === 0) return { b: 'outside' };
    const hits = parts().filter(p => insidePart(p, x, y) && (f === ROOF || f < 0 && bfOf(p) >= -f || p.fs.includes(f))).sort((a, b) => !!a.fill === !!b.fill ? 0 : a.fill ? -1 : 1);
    for (const p of hits) {
      const room = rooms(p, f).find(r => inside(roomRect(p, r), x, y));
      if (room) return { b: p.id, roomId: room.id, room: room.name };
    }
    return hits.length ? { b: hits[0].id } : { b: 'outside' };
  }
  function findRoom(b, f, roomId) {
    for (const p of parts().filter(p => p.id === b)) { const r = rooms(p, f).find(r => r.id === roomId); if (r) return { part: p, room: r }; }
    return null;
  }
  const z = (b, f, lift = 0) => mode === 2 ? 0 : elevation({ b, f }) + lift;
  const roomKey = (part, f, room) => `${interiorPartId(part)}|${f}|${room.id}`;
  function roomFromKey(key) {
    const [pid, f, rid] = key.split('|'), part = interiorPart(pid), room = part && !part.deleted && rooms(part, +f).find(r => r.id === rid);
    return room ? { part, f: +f, room } : null;
  }

  // ---------------------------------------------------------------- map layer
  function items() {
    return [...printers.map(p => ({ ...p, kind: '프린터', qty: 1, type: 'printer' })), ...assets.map(a => ({ ...a, type: 'asset' }))];
  }
  // 끌어서 배치(place.js)가 바꾼 위치를 저장합니다. 그 사이 다른 사람이 고친 내용을 덮어쓰지 않게 최신 기록을 다시 읽어 위치만 바꿉니다.
  async function saveSpots(moved, done) {
    await load();
    for (const [key, spot] of moved) {
      const [type, id] = key.split('|'), old = (type === 'printer' ? printers : assets).find(d => d.id === id); if (!old) { done(key); continue; }
      const res = await api(type === 'printer' ? '/printers' : '/assets', { ...old, ...spot });
      if (type === 'printer') printers = res.printers; else assets = res.assets; done(key);
    }
    redraw(); share();
  }
  // ---------------------------------------------------------------- 「기물 놓기」(place.js)
  const copy = v => JSON.parse(JSON.stringify(v));
  // 지도 위 점이 어느 실 안인지. 실 밖이면 null입니다.
  function roomAt(x, y, f) {
    if (f === 0) return null;
    const hit = hitTest(x, y, f); if (!hit.roomId) return null;
    for (const part of parts().filter(p => p.id === hit.b)) { const room = rooms(part, f).find(r => r.id === hit.roomId && inside(roomRect(part, r), x, y)); if (room) return { key: roomKey(part, f, room), b: part.id, f, name: room.name, rect: roomRect(part, room) }; }
    return null;
  }
  function roomInfo(key) { const r = roomFromKey(key); return r && { key, b: r.part.id, f: r.f, name: r.room.name, rect: roomRect(r.part, r.room) }; }
  // 가구를 저장합니다. 그 사이 다른 사람이 놓은 것을 지우지 않게 최신 배치를 다시 읽어, 이번에 바꾼 것만 얹습니다.
  // 모든 실에 넣고 고친 것을 먼저 저장한 뒤 뺍니다. 중간에 실패해도 실을 옮기던 가구가 사라지지 않습니다.
  async function saveFurniture(changes, done) {
    await load();
    for (const step of ['put', 'drop']) for (const [room, change] of changes) {
      const list = change[step]; if (!list.length) continue;
      let items = copy(furnRooms[room] || []);
      if (step === 'drop') items = items.filter(i => !list.includes(i.id));
      else for (const item of list) { const at = items.findIndex(i => i.id === item.id); if (at < 0) items.push(item); else items[at] = item; }
      const saved = await api('/furniture', { room, cameras: furnHidden ? 'hidden' : 'full', items: items.map(({ id, kind, x, y, w, d, rot }) => ({ id, kind, x, y, w, d, rot })) });
      furnRooms = saved.rooms; furnHidden = saved.camerasHidden; outdated = asked; done(room, step);
    }
    share();
  }
  // 새 기기를 대장에 올립니다. 관리번호(프린터는 IP)가 같은 기록이 있으면 새로 만들지 않고 그 기록을 돌려줍니다.
  const flat = s => String(s ?? '').replace(/\s+/g, '').toLowerCase();
  async function register(type, data) {
    await load();
    const twin = type === 'printer' ? printers.find(p => p.ip === data.ip) : data.mgmtNo && assets.find(a => flat(a.mgmtNo) === flat(data.mgmtNo));
    if (twin) return { key: `${type}|${twin.id}`, existed: true };
    const saved = await api(type === 'printer' ? '/printers' : '/assets', type === 'printer' ? data : { ...data, unique: true });
    if (type === 'printer') printers = saved.printers; else assets = saved.assets;
    outdated = asked; redraw(); share();
    return { key: `${type}|${saved.id}`, existed: false };
  }
  const waitingPcs = () => api('/pcs').then(r => r.waiting.length, () => 0);
  function shown(d) {
    if (!placed(d)) return false;
    if (floor === 'all' ? d.f < 0 : floor !== String(d.f)) return false;
    return belongsToBuilding(d.b || 'unknown', selectedBuilding());
  }
  function groupKey(d) { return d.roomId ? `${d.b}|${d.f}|${d.roomId}` : `${d.b}|${d.f}|@${Math.round(d.x / 2)},${Math.round(d.y / 2)}`; }
  function groups(list) {
    const map = new Map();
    for (const d of list) { const k = groupKey(d); if (!map.has(k)) map.set(k, []); map.get(k).push(d); }
    return [...map].map(([key, list]) => ({ key, list, x: list.reduce((n, d) => n + d.x, 0) / list.length, y: list.reduce((n, d) => n + d.y, 0) / list.length, b: list[0].b, f: list[0].f }));
  }
  function summary(list) {
    const count = new Map();
    for (const d of list) {
      const badge = badgeOf(d), it = count.get(badge) || { badge, title: BADGE_TITLE[badge], n: 0 };
      it.n += d.qty; count.set(badge, it);
    }
    return [...count.values()].sort((a, b) => b.n - a.n);
  }
  function layer() {
    let out = '';
    if (el('dvLayerToggle').checked) {
      for (const g of groups(items().filter(shown))) {
        const p = project(g.x, g.y, z(g.b, g.f, 2)), storage = g.list.every(d => d.status === '보관');
        const parts = summary(g.list), top = p[1] - 32, slots = [];
        let x = 6;
        if (storage) { slots.push({ x, badge: 'dev_box' }); x += 20; }
        for (const it of parts.slice(0, 3)) {
          slots.push({ x, badge: it.badge }); x += 19;
          slots.push({ x, text: String(it.n) }); x += String(it.n).length * 6.6 + 6;
        }
        if (parts.length > 3) { slots.push({ x, text: '…' }); x += 12; }
        const width = x + 2, left = p[0] - width / 2;
        const inner = slots.map(s => s.badge ? `<image href="${badgeHref(s.badge)}" x="${left + s.x}" y="${top + 3}" width="17" height="17" pointer-events="none"/>`
          : `<text x="${left + s.x}" y="${top + 16}" font-size="11" font-weight="600" fill="#1f2937" pointer-events="none">${h(s.text)}</text>`).join('');
        const title = `${where(g.list[0])}\n` + g.list.slice(0, 12).map(d => `${d.kind} · ${d.name}${d.qty > 1 ? ` ${d.qty}대` : ''} · ${d.status}`).join('\n') + (g.list.length > 12 ? `\n외 ${g.list.length - 12}건` : '');
        const focused = focusKey === g.key;
        out += `<g data-dv-group="${h(g.key)}" style="cursor:pointer" role="button" tabindex="0" aria-label="${h(title)}"><title>${h(title)}</title>
          ${focused ? `<circle cx="${p[0]}" cy="${p[1]}" r="22" fill="none" stroke="#f59e0b" stroke-width="4"><animate attributeName="r" values="12;30;12" dur="1.4s" repeatCount="indefinite"/></circle>` : ''}
          <line x1="${p[0]}" y1="${p[1]}" x2="${p[0]}" y2="${top + 23}" stroke="${storage ? '#b45309' : '#0f766e'}" stroke-width="1.5"/>
          <circle cx="${p[0]}" cy="${p[1]}" r="3" fill="${storage ? '#b45309' : '#0f766e'}"/>
          <rect x="${left}" y="${top}" width="${width}" height="23" rx="6" fill="${storage ? '#fef3c7' : 'white'}" stroke="${storage ? '#b45309' : '#0f766e'}" stroke-width="${focused ? 3 : 1.5}"/>${inner}</g>`;
      }
    }
    if (el('seatLayerToggle').checked && isFloorValue(floor) && +floor !== ROOF) {
      const f = +floor;
      for (const [key, seats] of Object.entries(seatRooms)) {
        const r = roomFromKey(key);
        if (!r || r.f !== f || !belongsToBuilding(r.part.id, selectedBuilding())) continue;
        const rect = roomRect(r.part, r.room);
        for (const s of seats) {
          const x = rect.x + rect.w * (s.x + s.w / 2) / 100, y = rect.y + rect.d * (s.y + s.d / 2) / 100, p = project(x, y, z(r.part.id, f, -1));
          out += `<g data-dv-seat="${h(s.id)}" data-dv-room="${h(key)}" style="cursor:pointer"><title>${h((s.name || '빈 자리') + (s.note ? ' · ' + s.note : '') + ' · ' + r.room.name)}</title>
            <circle cx="${p[0]}" cy="${p[1]}" r="4" fill="${s.name ? '#7c3aed' : '#c4b5fd'}" stroke="white" stroke-width="1"/>
            ${s.name && el('labels').checked ? `<text x="${p[0]}" y="${p[1] - 6}" text-anchor="middle" font-size="8" fill="#4c1d95" pointer-events="none">${h(s.name)}</text>` : ''}</g>`;
        }
      }
    }
    return out;
  }
  function overlay() {
    if (session() || !el('dvLayerToggle')) return;
    el('scene').insertAdjacentHTML('beforeend', `<g id="dvLayer">${layer()}</g>`);
  }
  const baseDraw = window.draw;
  window.draw = function () { baseDraw.apply(this, arguments); try { overlay(); } catch (e) { console.error(e); } };

  // ---------------------------------------------------------------- map clicks
  const scene = el('scene');
  scene.addEventListener('pointerdown', e => { down = { x: e.clientX, y: e.clientY, target: e.target }; }, true);
  scene.addEventListener('click', e => {
    const start = down; down = null;
    if (!start || Math.hypot(e.clientX - start.x, e.clientY - start.y) > 5) return;
    const t = start.target;
    if (picking) { e.stopPropagation(); e.preventDefault(); return pickAt(e); }
    if (session()) return;
    const g = t.closest?.('[data-dv-group]');
    if (g) { e.stopPropagation(); return openSpot(g.dataset.dvGroup); }
    const s = t.closest?.('[data-dv-seat]');
    if (s) { e.stopPropagation(); return openRoom(s.dataset.dvRoom, s.dataset.dvSeat); }
    const r = t.closest?.('[data-room]');
    if (r && !t.closest('[data-camera]') && el('seatLayerToggle').checked && r.dataset.roomFloor !== String(ROOF)) {
      const part = interiorPart(r.dataset.roomBuilding), f = +r.dataset.roomFloor, room = part && rooms(part, f).find(x => x.id === r.dataset.room);
      if (room) { e.stopPropagation(); openRoom(roomKey(part, f, room)); }
    }
  }, true);
  scene.addEventListener('keydown', e => {
    const g = e.target.closest?.('[data-dv-group]');
    if (g && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); openSpot(g.dataset.dvGroup); }
  });

  // ---------------------------------------------------------------- pick a point
  function pick(label, f) {
    if (picking) picking.resolve(null);
    useSvgMap();   // 위치 클릭은 2D·3D 구조도에서 받습니다
    if (typeof f === 'number' && floor !== String(f) && !session()) selectFloor(String(f));
    document.querySelector('.viewer')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    el('dvPickText').textContent = `'${label || '기기'}' 위치를 지도에서 클릭하세요. 층은 왼쪽 층 버튼으로 바꿀 수 있습니다.`;
    el('dvPickBar').hidden = false;
    return new Promise(resolve => { picking = { resolve }; });
  }
  function endPick(value) { const p = picking; picking = null; el('dvPickBar').hidden = true; p?.resolve(value); }
  function pickAt(e) {
    if (!isFloorValue(floor)) return note('먼저 왼쪽 [층 선택]이나 층별 레이어에서 한 층을 고르세요.');
    const f = +floor, sp = screenPoint(e);
    let pt = unproject(sp.x, sp.y, z('', f, 2));
    // 옥상 높이는 건물마다 다르므로, 건물별 옥상 높이로 역투영해 발자국 안에 떨어지는 가장 높은 건물을 고릅니다.
    if (f === ROOF) { const c = parts().map(p => ({ p, q: unproject(sp.x, sp.y, z(p.id, f, 2)) })).filter(c => insidePart(c.p, c.q.x, c.q.y)).sort((a, b) => Math.max(...b.p.fs) - Math.max(...a.p.fs))[0]; if (c) pt = c.q; }
    const hit = hitTest(pt.x, pt.y, f);
    endPick({ f, x: Math.round(pt.x * 100) / 100, y: Math.round(pt.y * 100) / 100, ...hit });
  }

  // ---------------------------------------------------------------- markup
  const css = `
  #asWaiting th,#asWaiting td:first-child,#asWaiting td:last-child{white-space:nowrap} #asWaiting select{min-width:112px} #asWaiting input{width:150px}
  #assetDialog,#roomPlanDialog{width:min(1100px,96vw);max-width:none;max-height:94vh}
  #dvSpot{width:min(560px,94vw)}
  .dvx .dv-bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}
  .dvx .dv-bar input,.dvx .dv-bar select{display:inline-block;width:auto;margin:0;padding:6px 8px}
  .dvx table{width:100%;border-collapse:collapse;font-size:13px}
  .dvx th,.dvx td{border-bottom:1px solid var(--line,#e2e8f0);padding:7px 6px;text-align:left;vertical-align:middle}
  .dvx th{background:#f5f7fb;position:sticky;top:0}
  .dvx .dv-scroll{max-height:44vh;overflow:auto;border:1px solid var(--line,#e2e8f0);border-radius:8px}
  .dvx fieldset{border:1px solid var(--line,#e2e8f0);border-radius:8px;margin:12px 0;padding:10px 12px}
  .dvx fieldset label{display:inline-grid;gap:4px;margin:4px 10px 4px 0;font-size:12px;vertical-align:top}
  .dvx fieldset input,.dvx fieldset select{margin:0;padding:6px 8px}
  .dvx .dv-muted{color:var(--muted);font-size:12px}
  .dvx .dv-error{color:#b33333}
  .dvx.dv-busy{cursor:progress}.dvx.dv-busy button{pointer-events:none;opacity:.6}
  .dvx td button,.dvx td a{padding:4px 8px;font-size:12px}
  #rpSvg{width:100%;height:auto;max-height:60vh;background:#f8fafc;border:1px solid var(--line,#e2e8f0);border-radius:8px;touch-action:none;user-select:none}
  #rpSvg [data-seat]{cursor:pointer}
  body.is-admin #rpSvg [data-seat]{cursor:move}
  #dvPickBar{position:absolute;top:12px;left:50%;transform:translateX(-50%);z-index:5;display:flex;gap:10px;align-items:center;background:#fff7e6;border:2px solid #f59e0b;border-radius:10px;padding:8px 14px;font-size:13px;box-shadow:0 6px 20px #0002}
  #dvPickBar[hidden]{display:none}
  .dv-loc{display:inline-flex!important;gap:6px;align-items:center;grid-auto-flow:column}
  .dv-loc output{font-size:12px;color:#334155;min-width:120px}`;
  document.head.insertAdjacentHTML('beforeend', `<style>${css}</style>`);

  const nav = document.createElement('button');
  nav.className = 'nav'; nav.id = 'assetNav'; nav.textContent = '정보화기기·보관';
  (el('printerNav') || el('planNav') || el('cameraNav')).after(nav);
  el('numbers').closest('label').insertAdjacentHTML('afterend', `
    <label class="toggle"><span>정보화기기·프린터</span><input id="dvLayerToggle" type="checkbox" checked></label>
    <label class="toggle"><span>선생님 자리</span><input id="seatLayerToggle" type="checkbox" checked></label>`);
  // 메뉴가 길어도 지도와 함께 보이게, 지도 바로 위 줄에 둡니다.
  document.querySelector('.map-state').insertAdjacentHTML('beforeend', '<label class="map-seat">자리 찾기<input id="seatSearch" type="search" list="seatNames" maxlength="40" placeholder="선생님 이름 입력 후 Enter"></label><datalist id="seatNames"></datalist>');
  document.querySelector('.canvas-wrap').insertAdjacentHTML('beforeend', `<div id="dvPickBar" hidden><span id="dvPickText"></span><button id="dvPickCancel">취소</button></div>`);

  document.body.insertAdjacentHTML('beforeend', `
  <dialog id="assetDialog" class="dvx" aria-labelledby="assetTitle">
   <div class="modal-title"><h2 id="assetTitle">정보화기기·보관 현황</h2><button class="close" aria-label="닫기">✕</button></div>
   <p class="dv-muted">컴퓨터·노트북·태블릿 같은 기기를 위치와 함께 기록합니다. 창고·보관함에 여러 대를 모아 두었다면 한 줄에 <b>수량</b>을 적고 상태를 <b>보관</b>으로 두세요. 지도에서는 상자 그림이 함께 보입니다.</p>
   <fieldset id="asWaiting" hidden></fieldset>
   <div class="dv-chips" id="asChips"></div>
   <div class="dv-bar">
    <input id="asSearch" aria-label="기기 찾기" placeholder="이름·모델·사용자·위치 검색" size="22">
    <select id="asKindFilter" aria-label="종류"></select><select id="asStatusFilter" aria-label="상태"></select><select id="asBuildingFilter" aria-label="건물"></select>
    <span id="asCount" class="dv-muted"></span>
    <span style="flex:1"></span>
    <button data-admin-only class="primary" id="asAdd">기기 등록</button>
   </div>
   <div class="dv-bar dv-files" data-admin-only>
    <button class="ui-link" id="asXlsxDown">엑셀 양식 내려받기</button>
    <button class="ui-link" id="asXlsxOpen">엑셀 올리기</button>
    <button class="ui-link" id="asLedgerDown">관리대장 내려받기</button>
   </div>
   <p role="status"></p>
   <fieldset id="asXlsx" hidden><legend>엑셀로 정보화기기 목록 올리기</legend>
    <p class="dv-muted">[엑셀 양식 내려받기]로 받은 파일이나 학교의 <b>정보시스템 관리대장</b>(관리번호·도입일자·품명·IP·규격·운영장소·사용자… 열)을 그대로 올릴 수 있습니다. 시스템번호나 <b>관리번호</b>가 같은 기기는 수정하고, 없으면 새로 등록합니다. 빈 칸은 기존 값을 그대로 둡니다. 실 이름(운영장소)이 지도의 실 이름과 같으면 지도 위치도 자동으로 잡힙니다.</p>
    <div class="ui-drop" data-kind="엑셀(.xlsx)"><input id="asXlsxFile" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"></div>
    <button id="asXlsxClose">닫기</button>
    <div id="asXlsxOut"></div>
   </fieldset>
   <fieldset id="asForm" hidden><legend id="asFormTitle">기기 등록</legend>
    <label>종류*<select id="asKind"></select></label>
    <label>이름<input id="asName" maxlength="60" placeholder="예: 3학년 1반 교사용 PC"></label>
    <label>수량<input id="asQty" type="number" inputmode="numeric" min="1" max="9999" step="1" value="1" style="width:90px"></label>
    <label>상태<select id="asStatus"></select></label>
    <label>사용자·담당<input id="asOwner" maxlength="60" placeholder="예: 홍길동 선생님"></label>
    <label>관리번호<input id="asMgmt" maxlength="60" placeholder="예: PC-2023-01"></label>
    <label>도입일자<input id="asAcquired" maxlength="10" placeholder="2023-03-08 또는 2023" style="width:150px"></label>
    <label>분류<input id="asCategory" maxlength="20" style="width:80px"></label><br>
    <label>모델<input id="asModel" maxlength="120"></label>
    <label>PC 이름<input id="asHost" maxlength="60"></label>
    <label>윈도우<input id="asOs" maxlength="60"></label>
    <label>규격<input id="asSpec" maxlength="120" placeholder="예: i5/8GB/256GB"></label>
    <label>IP 주소<input id="asIp" maxlength="45" placeholder="10.1.2.30" style="width:140px"></label>
    <label>시리얼<input id="asSerial" maxlength="300" placeholder="여러 개면 쉼표로"></label><br>
    <label>건물<select id="asB"></select></label>
    <label>층<select id="asF"><option value="">-</option>${floorOptionsHtml()}</select></label>
    <label>실 이름<input id="asRoom" maxlength="60" placeholder="예: 2층 창고"></label>
    <label class="dv-loc">지도 위치 <output id="asLoc"></output><button type="button" id="asPick">지도에서 지정</button><button type="button" id="asUnpick">지우기</button></label>
    <label style="display:grid;width:100%">메모<input id="asNote" maxlength="300"></label>
    <div class="dv-bar"><button class="primary" id="asSave">저장</button><button id="asCancel">취소</button><button id="asDelete">삭제</button></div>
    <details id="asHistoryBox" hidden><summary>변경 이력 (사용자·위치·상태가 언제 바뀌었는지)</summary><div class="dv-scroll" style="max-height:24vh"><table><thead><tr><th>날짜</th><th>바꾼 사람</th><th>구분</th><th>바뀐 내용</th></tr></thead><tbody id="asHistory"></tbody></table></div></details>
   </fieldset>
   <div class="dv-scroll"><table><thead><tr><th>종류</th><th>이름</th><th>수량</th><th>위치</th><th>사용자·담당</th><th>상태</th><th></th></tr></thead><tbody id="asRows"></tbody></table></div>
  </dialog>
  <dialog id="dvSpot" class="dvx" aria-labelledby="spotTitle">
   <div class="modal-title"><h2 id="spotTitle">이 위치의 기기</h2><button class="close" aria-label="닫기">✕</button></div>
   <p role="status"></p>
   <div class="dv-scroll"><table><tbody id="spotRows"></tbody></table></div>
   <div class="dv-bar"><button id="spotRoom">실 배치도·선생님 자리 보기</button></div>
  </dialog>
  <dialog id="roomPlanDialog" class="dvx" aria-labelledby="rpTitle">
   <div class="modal-title"><h2 id="rpTitle">실 배치도</h2><button class="close" aria-label="닫기">✕</button></div>
   <p class="dv-muted" id="rpHelp"></p>
   <div class="dv-bar" data-admin-only>
    <button id="rpAdd">자리 추가</button>
    <span>가구</span><select id="rpKind" aria-label="추가할 가구"></select><button id="rpFAdd">가구 추가</button>
    <span>격자로 추가</span><input id="rpRows" type="number" inputmode="numeric" min="1" max="20" value="2" style="width:60px"> 줄 × <input id="rpCols" type="number" inputmode="numeric" min="1" max="20" value="4" style="width:60px"> 칸 <button id="rpGrid">추가</button>
    <span style="flex:1"></span><button class="primary" id="rpSave">저장</button>
   </div>
   <p role="status"></p>
   <svg id="rpSvg" aria-label="실 배치도"></svg>
   <fieldset id="rpFurnForm" hidden data-admin-only><legend>선택한 가구</legend>
    <label>폭 m<input id="rpFW" type="number" inputmode="decimal" min="0.1" step="0.1" style="width:80px"></label>
    <label>깊이 m<input id="rpFD" type="number" inputmode="decimal" min="0.1" step="0.1" style="width:80px"></label>
    <div class="dv-bar"><button id="rpFRot">↻ 90° 돌리기</button><button id="rpFDel">가구 삭제</button></div>
   </fieldset>
   <fieldset id="rpSeatForm" hidden data-admin-only><legend>선택한 자리</legend>
    <label>선생님 이름<input id="rpName" maxlength="40" placeholder="비워 두면 빈 자리"></label>
    <label>메모<input id="rpNote" maxlength="80" placeholder="예: 3학년 부장, 내선 123"></label>
    <label>폭 %<input id="rpW" type="number" inputmode="decimal" min="1" max="100" step="0.5" style="width:80px"></label>
    <label>깊이 %<input id="rpD" type="number" inputmode="decimal" min="1" max="100" step="0.5" style="width:80px"></label>
    <div class="dv-bar"><button id="rpDelete">자리 삭제</button></div>
   </fieldset>
   <div class="dv-scroll"><table><thead><tr><th>자리</th><th>메모</th><th>이 실의 기기</th></tr></thead><tbody id="rpRowsList"></tbody></table></div>
  </dialog>`);
  for (const d of ['assetDialog', 'dvSpot']) el(d).querySelector('.close').onclick = () => el(d).close();

  // ---------------------------------------------------------------- asset list
  const buildingIds = () => [...new Set(parts().map(b => b.id))].concat(['outside']);
  function fillSelects() {
    const opts = buildingIds().map(id => `<option value="${h(id)}">${h(bname(id))}</option>`).join('');
    const keep = { k: el('asKindFilter').value, s: el('asStatusFilter').value, b: el('asBuildingFilter').value };
    el('asKindFilter').innerHTML = '<option value="">전체 종류</option>' + kinds.map(k => `<option>${h(k)}</option>`).join('');
    el('asStatusFilter').innerHTML = '<option value="">전체 상태</option>' + statuses.map(k => `<option>${h(k)}</option>`).join('');
    el('asBuildingFilter').innerHTML = '<option value="">전체 건물</option>' + opts;
    el('asKindFilter').value = keep.k; el('asStatusFilter').value = keep.s; el('asBuildingFilter').value = keep.b;
    el('asKind').innerHTML = kinds.map(k => `<option>${h(k)}</option>`).join('');
    el('asStatus').innerHTML = statuses.map(k => `<option>${h(k)}</option>`).join('');
    el('asB').innerHTML = '<option value="">-</option>' + opts;
  }
  // 기기가 천 줄이 넘는 학교에서는 글자를 칠 때마다 표를 다 그리느라 멈칫합니다. 앞쪽만 그리고 나머지는 누르면 보여 줍니다.
  const SOME = 200, order = new Intl.Collator('ko').compare; let allRows = false;
  function drawAssets() {
    const q = el('asSearch').value.trim().toLowerCase(), k = el('asKindFilter').value, s = el('asStatusFilter').value, b = el('asBuildingFilter').value;
    const list = assets.filter(a => (!k || a.kind === k) && (!s || a.status === s) && (!b || a.b === b)
      && (!q || [a.name, a.model, a.owner, a.serial, a.mgmtNo, a.ip, a.spec, a.host, a.os, where(a), a.note].join(' ').toLowerCase().includes(q)))
      .map(a => [a, where(a)]).sort(([x, xw], [y, yw]) => order(x.kind, y.kind) || order(xw, yw) || order(x.name, y.name)).map(([a]) => a);
    const part = allRows ? list : list.slice(0, SOME), rest = list.length - part.length;
    const total = list.reduce((n, a) => n + a.qty, 0);
    el('asCount').textContent = `${list.length}줄 · ${total}대`;
    const byKind = {};
    for (const a of assets) { const v = byKind[a.kind] ??= { all: 0, store: 0 }; v.all += a.qty; if (a.status === '보관') v.store += a.qty; }
    el('asChips').innerHTML = Object.entries(byKind).map(([kk, v]) => `<span>${h(kk)} <b>${v.all}</b>${v.store ? ` (보관 ${v.store})` : ''}</span>`).join('') || '<span>등록된 기기가 없습니다</span>';
    el('asRows').innerHTML = list.length ? part.map(a => `<tr>
      <td>${h(a.kind)}</td>
      <td><b>${h(a.name)}</b>${a.mgmtNo ? `<br><span class="dv-muted">${h(a.mgmtNo)}</span>` : ''}${a.model || a.acquired ? `<br><span class="dv-muted">${h([a.model, a.acquired && a.acquired + ' 도입'].filter(Boolean).join(' · '))}</span>` : ''}${a.note ? `<br><span class="dv-muted">${h(a.note)}</span>` : ''}</td>
      <td data-l="수량">${a.qty}</td><td data-l="위치">${h(where(a))}${a.ip ? `<br><span class="dv-muted">${h(a.ip)}</span>` : ''}</td><td data-l="사용자">${h(a.owner)}</td>
      <td data-l="상태"><span class="dv-pill ${toneOf(a.status)}">${h(a.status)}</span></td>
      <td>${placed(a) ? `<button data-locate="${h(a.id)}">지도</button>` : ''} ${window.CampusFaults?.usable() ? `<button type="button" data-fx-report="${h(a.id)}">고장 신고</button>` : ''} ${admin() ? `<button data-edit="${h(a.id)}">수정</button>` : ''}</td></tr>`).join('') + (rest > 0 ? `<tr><td colspan="7"><button type="button" data-all-rows>나머지 ${rest}줄 보기</button></td></tr>` : '')
      : `<tr><td colspan="7" class="dv-muted">${assets.length ? '조건에 맞는 기기가 없습니다.' : '등록된 기기가 없습니다. 관리자로 로그인한 뒤 [기기 등록]을 누르세요.'}</td></tr>`;
  }
  el('asRows').onclick = e => {
    if (e.target.closest('[data-all-rows]')) { allRows = true; drawAssets(); allRows = false; return; }
    const l = e.target.closest('[data-locate]'); if (l) { el('assetDialog').close(); return locate(assets.find(a => a.id === l.dataset.locate)); }
    const ed = e.target.closest('[data-edit]'); if (ed) openAsset(assets.find(a => a.id === ed.dataset.edit));
  };
  for (const id of ['asSearch', 'asKindFilter', 'asStatusFilter', 'asBuildingFilter']) el(id).oninput = drawAssets;

  // ---------------------------------------------------------------- 선생님이 트레이 앱에서 등록한 PC(pcs.py): 관리대장에서 못 찾은 것만 여기서 확인합니다
  let waiting = [];
  function drawWaiting() {
    const box = el('asWaiting'), show = admin() && waiting.length > 0;
    box.hidden = !show; if (!show) { box.innerHTML = ''; return; }
    box.innerHTML = `<legend>확인할 PC 등록 ${waiting.length}대</legend>
      <p class="dv-muted">선생님이 알림 프로그램에서 등록했지만 관리대장과 바로 맞지 않은 PC입니다. [등록]하면 PC 정보가 관리대장에 들어갑니다.</p>
      <div class="dv-scroll"><table><thead><tr><th>선생님</th><th>PC</th><th>있는 곳</th><th>확인할 이유</th><th>관리번호</th><th>종류</th><th></th></tr></thead><tbody>${waiting.map(w => {
        const i = w.info, laptop = /book|laptop|gram|노트북|그램|^\d\dZ/i.test(i.model);
        return `<tr data-pc="${h(w.id)}"><td>${h(w.by || '(명렬에 없음)')}</td><td><b>${h(i.name)}</b><br><span class="dv-muted">${h([`${i.maker} ${i.model}`.trim(), i.serial, i.os, i.ip].filter(Boolean).join(' · '))}</span></td>
          <td>${h([w.place.b && bname(w.place.b), w.place.f === null ? '' : fname(w.place.f), w.place.room].filter(Boolean).join(' '))}</td><td>${h(w.reason)}</td>
          <td><input aria-label="관리번호" maxlength="60" value="${h(w.mgmtNo)}"></td>
          <td><select aria-label="종류"><option>데스크톱</option><option ${laptop ? 'selected' : ''}>노트북</option></select></td>
          <td><button data-pc-do="accept" class="primary">등록</button> <button data-pc-do="drop">지우기</button></td></tr>`;
      }).join('')}</tbody></table></div>`;
  }
  async function loadWaiting() {
    waiting = admin() ? (await api('/pcs')).waiting : [];
    drawWaiting();
  }
  el('asWaiting').onclick = e => {
    const b = e.target.closest('[data-pc-do]'); if (!b) return;
    const row = b.closest('[data-pc]'), w = waiting.find(x => x.id === row.dataset.pc), dlg = el('assetDialog');
    act(dlg, async () => {
      if (b.dataset.pcDo === 'drop') {
        if (!confirm(`${w.by || '이름 모를'} 선생님이 등록한 「${w.info.name}」을(를) 지울까요?\n관리대장은 바뀌지 않고, 선생님은 다시 등록할 수 있습니다.`)) return;
        waiting = (await api('/pcs/drop', { id: w.id })).waiting; drawWaiting(); return say(dlg, '지웠습니다.');
      }
      const mgmtNo = row.querySelector('input').value.trim(), kind = row.querySelector('select').value;
      const same = assets.find(a => a.mgmtNo && a.mgmtNo.replace(/\s/g, '').toLowerCase() === mgmtNo.replace(/\s/g, '').toLowerCase());
      const turns = same && !['데스크톱', '노트북'].includes(same.kind) ? `\n종류도 ${same.kind}에서 ${kind}(으)로 바뀝니다.` : '';
      if (same && !confirm(`관리번호 ${mgmtNo}의 기록이 이미 있습니다.\n\n지금 기록: ${[same.kind, same.name, same.model, same.serial, same.owner, where(same)].filter(Boolean).join(' · ')}\n\n이 기록의 모델·일련번호·위치를 새 PC 정보로 바꿀까요?${turns}`)) return;
      const out = await api('/pcs/accept', { id: w.id, mgmtNo, kind, replace: !!same });
      waiting = out.waiting; assets = out.assets; drawWaiting(); drawAssets(); redraw(); say(dlg, '관리대장에 등록했습니다.');
    });
  };

  let asLoc = null;
  function showLoc() { el('asLoc').textContent = asLoc ? `${fname(asLoc.f)} (${asLoc.x}, ${asLoc.y})` : '지정 안 됨'; el('asUnpick').hidden = !asLoc; }
  const asFields = { kind: 'asKind', name: 'asName', status: 'asStatus', owner: 'asOwner', model: 'asModel', serial: 'asSerial', b: 'asB', room: 'asRoom', note: 'asNote',
    mgmtNo: 'asMgmt', acquired: 'asAcquired', ip: 'asIp', spec: 'asSpec', category: 'asCategory', host: 'asHost', os: 'asOs' };
  const FIELD_NAMES = { kind: '종류', name: '이름', qty: '수량', status: '상태', owner: '사용자', mgmtNo: '관리번호', acquired: '도입일자', model: '모델', spec: '규격',
    serial: '시리얼', ip: 'IP', host: 'PC 이름', os: '윈도우', b: '건물', f: '층', room: '실', category: '분류', note: '메모', map: '지도' };
  const histValue = (k, v) => v === null || v === undefined || v === '' ? '(없음)' : k === 'b' ? bname(v) : k === 'f' ? fname(v) : String(v);
  const localTime = iso => { const d = new Date(iso); if (isNaN(d)) return iso; const p = n => String(n).padStart(2, '0'); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; };
  async function showHistory(a) {
    el('asHistoryBox').hidden = !a; el('asHistory').innerHTML = '';
    if (!a) return;
    const list = (await api(`/assets/${a.id}/history`)).history;
    el('asHistory').innerHTML = list.length ? list.map(e => `<tr><td>${h(localTime(e.at))}</td><td>${h(e.by)}</td><td>${h(e.action)}</td><td>${
      Object.entries(e.changes).map(([k, [o, n]]) => k === 'map' ? h(n) : e.action === '등록' ? `${h(FIELD_NAMES[k] || k)}: ${h(histValue(k, n))}` : e.action === '삭제' ? `${h(FIELD_NAMES[k] || k)}: ${h(histValue(k, o))}`
        : `${h(FIELD_NAMES[k] || k)}: ${h(histValue(k, o))} → <b>${h(histValue(k, n))}</b>`).join('<br>')}</td></tr>`).join('')
      : '<tr><td colspan="4" class="dv-muted">기록된 변경이 없습니다(1.2.1 이전에 등록한 기기는 이후 변경부터 기록됩니다).</td></tr>';
  }
  function openAsset(a) {
    editing = a || null; el('asForm').hidden = false; el('asFormTitle').textContent = a ? '기기 수정' : '기기 등록'; el('asDelete').hidden = !a;
    for (const [k, id] of Object.entries(asFields)) el(id).value = a?.[k] ?? (k === 'status' ? '사용' : k === 'kind' ? kinds[0] : '');
    el('asQty').value = a?.qty ?? 1; el('asF').value = a?.f ?? '';
    asLoc = a && placed(a) ? { f: a.f, x: a.x, y: a.y, roomId: a.roomId } : null; showLoc();
    el('asForm').scrollIntoView({ block: 'nearest' }); el('asKind').focus();
    showHistory(a).catch(() => { el('asHistoryBox').hidden = true; });
  }
  el('asAdd').onclick = () => { el('asXlsx').hidden = true; openAsset(); };
  el('asCancel').onclick = () => { el('asForm').hidden = true; editing = null; };
  el('asUnpick').onclick = () => { asLoc = null; showLoc(); };
  el('asPick').onclick = async () => {
    el('assetDialog').close();
    const r = await pick(el('asName').value || el('asKind').value, el('asF').value === '' ? undefined : +el('asF').value);
    el('assetDialog').showModal();
    if (!r) return;
    asLoc = { f: r.f, x: r.x, y: r.y, roomId: r.roomId || '' }; el('asF').value = r.f; el('asB').value = r.b;
    if (r.room) el('asRoom').value = r.room;
    showLoc();
  };
  el('asSave').onclick = () => act(el('assetDialog'), async () => {
    const data = { qty: Math.round(+el('asQty').value || 0), f: el('asF').value === '' ? null : +el('asF').value };
    for (const [k, id] of Object.entries(asFields)) data[k] = el(id).value.trim();
    if (asLoc && asLoc.f === data.f) Object.assign(data, { x: asLoc.x, y: asLoc.y, roomId: asLoc.roomId || '' });
    else if (asLoc) return say(el('assetDialog'), '층을 바꿨다면 지도 위치도 다시 지정하거나 지우세요.', true);
    if (editing) data.id = editing.id;
    assets = (await api('/assets', data)).assets; el('asForm').hidden = true; editing = null; drawAssets(); redraw(); say(el('assetDialog'), '저장했습니다.');
  });
  el('asDelete').onclick = () => act(el('assetDialog'), async () => {
    if (!editing || !confirm(`'${editing.name}' 기록을 삭제할까요?`)) return;
    assets = (await api('/assets/delete', { id: editing.id })).assets; el('asForm').hidden = true; editing = null; drawAssets(); redraw(); say(el('assetDialog'), '삭제했습니다.');
  });
  nav.onclick = () => { el('assetDialog').showModal(); say(el('assetDialog'), ''); el('asForm').hidden = el('asXlsx').hidden = true; act(el('assetDialog'), async () => { await Promise.all([load(), loadWaiting()]); fillSelects(); drawWaiting(); drawAssets(); }); };

  // ---------------------------------------------------------------- asset Excel
  const AS_COLS = [['id', '시스템번호(지우지 마세요)', 18], ['kind', '종류*', 14], ['name', '이름', 24], ['qty', '수량', 7], ['status', '상태', 10],
    ['owner', '사용자·담당', 16], ['mgmtNo', '관리번호', 26], ['acquired', '도입일자', 12], ['model', '모델', 22], ['spec', '규격', 22], ['ip', 'IP', 15],
    ['serial', '시리얼', 22], ['b', '건물', 14], ['f', '층', 8], ['room', '실 이름', 16], ['category', '분류', 8], ['note', '메모', 30], ['host', 'PC 이름', 18], ['os', '윈도우', 26]];
  const AS_LIST_COL = k => AS_COLS.findIndex(c => c[0] === k);
  const norm = s => String(s ?? '').replace(/[\s*·()]/g, '').toLowerCase();
  const AS_ALIASES = {
    id: ['시스템번호지우지마세요', '시스템번호', '관리번호지우지마세요', 'id'], kind: ['종류', '기기종류', '기기유형', '구분', '품목', '품명'], name: ['이름', '기기명', '장비명'],
    qty: ['수량', '대수', '개수'], status: ['상태'], owner: ['사용자담당', '사용자', '담당', '담당자', '사용자명'], model: ['모델', '모델명', '기종'],
    serial: ['시리얼자산번호', '시리얼', '시리얼번호', '일련번호', 's/n'], b: ['건물', '동', '건물명'], f: ['층'],
    room: ['실이름', '실', '장소', '위치', '설치장소', '보관장소', '운영장소', '사용장소'], note: ['메모', '비고'],
    mgmtNo: ['관리번호', '컴퓨터라벨번호', '라벨번호', '자산번호', '물품번호'], acquired: ['도입일자', '도입일', '구입일', '구입일자', '취득일자', '컴퓨터구입년도', '구입년도', '도입년도'],
    ip: ['ip', 'ip주소', 'ipaddress'], spec: ['규격', '사양'], category: ['분류'], host: ['pc이름', '컴퓨터이름'], os: ['윈도우', '윈도우버전', '운영체제', 'os']
  };
  const KIND_WORDS = [['데스크톱', ['데스크톱', '데스크탑', 'pc', '컴퓨터', '본체', 'desktop', '교단선진화용컴퓨터', '데스크톱pc', '데스크탑pc', '일체형pc', '올인원pc']], ['노트북', ['노트북', '랩탑', '크롬북', 'laptop', 'notebook']],
    ['태블릿·단말기', ['태블릿단말기', '태블릿', '태블릿pc', '스마트기기', '단말기', '패드', '아이패드', '갤럭시탭', 'tablet']], ['모니터', ['모니터', 'monitor']],
    ['전자칠판·TV', ['전자칠판tv', '전자칠판', 'tv', '티비', '텔레비전']], ['프로젝터', ['프로젝터', '빔프로젝터', '빔']],
    ['네트워크 장비', ['네트워크장비', '네트워크', '스위치', '허브', '공유기', 'ap', '무선ap']], ['충전 보관함', ['충전보관함', '충전함', '보관함', '충전카트']], ['기타', ['기타']]];
  const STATUS_WORDS = { 정상: '사용', 사용중: '사용', 운영: '사용', 운용: '사용', 사용: '사용', 고장: '고장', 수리: '점검 필요', 점검: '점검 필요', 점검필요: '점검 필요', 보관: '보관', 대기: '보관', 미사용: '보관', 폐기: '폐기 예정', 폐기예정: '폐기 예정', 불용: '폐기 예정' };
  const parseStatus = v => { const s = norm(v); return !s ? undefined : statuses.find(x => norm(x) === s) ?? STATUS_WORDS[s] ?? null; };
  // 20230308, 2023.3.8, 2023-03-08, 2023년, 엑셀 날짜 숫자 → 2023-03-08 / 2023
  function parseDate(v) {
    const s = String(v ?? '').trim(); if (!s) return undefined;
    const p2 = n => String(n).padStart(2, '0'), ok = (y, m, d) => y >= 1980 && y <= 2100 && (!m || m >= 1 && m <= 12) && (!d || d >= 1 && d <= 31);
    let m;
    if ((m = s.match(/^(\d{4})(\d{2})(\d{2})$/)) && ok(+m[1], +m[2], +m[3])) return `${m[1]}-${m[2]}-${m[3]}`;
    if ((m = s.match(/^(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*(?:[.\-/월]\s*(\d{1,2})\s*일?)?\.?\s*$/)) && ok(+m[1], +m[2], m[3] && +m[3])) return m[1] + '-' + p2(m[2]) + (m[3] ? '-' + p2(m[3]) : '');
    if ((m = s.match(/^(\d{4})\s*년?$/)) && ok(+m[1])) return m[1];
    if (/^\d{5}(\.0+)?$/.test(s) && +s > 29000 && +s < 73000) return new Date(Date.UTC(1899, 11, 30) + Math.floor(+s) * 864e5).toISOString().slice(0, 10);
    return null;
  }
  function parseIp(v) {
    const s = String(v ?? '').trim(); if (!s || /^(없음|-|미지정|dhcp|해당없음|x)$/i.test(s)) return undefined;
    return /^(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}$/.test(s) ? s : null;
  }
  // 건물·층 없이 실 이름만 있으면(관리대장의 운영장소) 지도 전체에서 그 이름의 실이 하나뿐일 때 그 곳으로 정합니다.
  function findRoomAnywhere(name) {
    if (!name) return null;
    const hits = [];
    for (const p of parts()) for (const f of [...basementList(p), ...p.fs, ROOF]) for (const r of rooms(p, f)) if (norm(r.name) === norm(name)) hits.push({ b: p.id, f });
    const uniq = [...new Map(hits.map(x => [x.b + '|' + x.f, x])).values()];
    return uniq.length === 1 ? uniq[0] : uniq.length ? 'many' : null;
  }
  function parseKind(v) { const s = norm(v); if (!s) return undefined; return KIND_WORDS.find(([, w]) => w.includes(s))?.[0] ?? null; }
  const parseFloor = floorFromText;   // app.js: 지하·지상(서버 floorLimits까지), 옥상, 실외
  function parseBuilding(v) {
    const s = norm(v); if (!s) return undefined;
    return buildingIds().find(id => norm(id) === s || norm(bname(id)) === s || norm(bname(id)).replace(/동$/, '') === s.replace(/동$/, '')) ?? null;
  }
  // 실 이름이 지도와 같으면 그 실 가운데(여러 줄이면 조금씩 비켜서)에 놓습니다.
  function placeByRoom(b, f, name, n) {
    if (!b || typeof f !== 'number' || !name) return null;
    for (const p of parts().filter(p => p.id === b)) {
      const room = rooms(p, f).find(r => norm(r.name) === norm(name));
      if (!room) continue;
      const rect = roomRect(p, room), off = (n % 5 - 2) * Math.min(rect.w, rect.d) * .12;
      return { x: Math.round((rect.x + rect.w / 2 + off) * 100) / 100, y: Math.round((rect.y + rect.d / 2) * 100) / 100, roomId: room.id };
    }
    return null;
  }
  async function download(path, body, filename) {
    const res = await fetch('/api/devices' + path, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': authState.csrfToken }, body: JSON.stringify(body) });
    if (!res.ok) throw Error((await res.json().catch(() => ({}))).error || '파일을 만들지 못했습니다.');
    const url = URL.createObjectURL(await res.blob()), a = document.createElement('a');
    a.href = url; a.download = filename; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
  el('asXlsxDown').onclick = () => act(el('assetDialog'), async () => {
    const list = assets.slice().sort((x, y) => x.kind.localeCompare(y.kind, 'ko') || where(x).localeCompare(where(y), 'ko'));
    const rows = [AS_COLS.map(c => c[1]), ...list.map(a => AS_COLS.map(([k]) => k === 'b' ? bname(a.b) : k === 'f' ? floorText(a.f) : k === 'qty' ? a.qty : a[k] ?? ''))];
    const guide = [['정보화기기 목록 작성 안내'], [''],
      ['1. 「정보화기기」 시트에 한 줄에 한 기기(또는 같은 곳에 모아 둔 같은 기기 묶음)를 적습니다. 종류는 꼭 적어야 합니다.'],
      ['2. 창고·보관함에 모아 둔 기기는 한 줄에 수량을 적고 상태를 「보관」으로 고릅니다. 예) 노트북 · 수량 30 · 보관 · 2층 창고'],
      ['3. 종류·상태·건물·층은 칸을 누르면 나오는 목록에서 고릅니다. 층은 ' + floorRangeText() + ', 옥상, 실외로 적습니다.'],
      ['4. 시스템번호 칸은 현황판이 붙인 번호입니다. 지우거나 고치지 마세요. 새로 추가하는 줄은 비워 둡니다. 관리번호는 학교 관리대장의 번호를 적습니다.'],
      ['5. 시스템번호나 관리번호가 같은 줄은 그 기기를 수정합니다. 빈 칸은 기존 값을 유지합니다. 목록에서 지운 줄은 삭제되지 않으니 삭제는 화면에서 하세요. 도입일자는 2023-03-08, 20230308, 2023 모두 됩니다.'],
      ['6. 실 이름을 지도(실내 편집)의 실 이름과 똑같이 적으면 지도 위치가 자동으로 잡힙니다. 다르면 나중에 [지도에서 지정]으로 고칩니다.'],
      ['7. 다 적었으면 「Excel 통합 문서(*.xlsx)」로 저장하고 [엑셀 올리기]로 올립니다.'], [''],
      ['※ 기기 목록과 사용자 이름은 학교 내부 자료입니다. 외부로 보내거나 인터넷에 올리지 마세요.']];
    await download('/xlsx/template', { sheets: [
      { name: '정보화기기', rows, widths: AS_COLS.map(c => c[2]), lists: { [AS_LIST_COL('kind')]: kinds, [AS_LIST_COL('status')]: statuses, [AS_LIST_COL('b')]: buildingIds().map(bname), [AS_LIST_COL('f')]: FLOOR_CHOICES.map(floorText) } },
      { name: '작성 안내', rows: guide, widths: [110], header: false }] }, `정보화기기_목록_${campusTime(new Date().toISOString(), 10)}.xlsx`);
    say(el('assetDialog'), `엑셀 양식을 내려받았습니다(현재 ${assets.length}줄 포함). 고친 뒤 [엑셀 올리기]로 올리세요.`);
  });
  // 학교 「정보시스템 관리대장」 형식으로 내보내기(새로 등록한 기기도 자동 포함)
  el('asLedgerDown').onclick = () => act(el('assetDialog'), async () => {
    await load();
    const today = new Date(), ymd = `${today.getFullYear()}${String(today.getMonth() + 1).padStart(2, '0')}${String(today.getDate()).padStart(2, '0')}`;
    const ledgerDate = v => (v || '').replace(/-/g, '');
    const place = a => a.room || where(a);
    const list = assets.slice()
      .sort((x, y) => (x.mgmtNo || '\uffff').localeCompare(y.mgmtNo || '\uffff', 'ko', { numeric: true }) || x.kind.localeCompare(y.kind, 'ko') || where(x).localeCompare(where(y), 'ko'));
    const head = ['연번', '작성일', '관리번호', '도입일자', '품명', 'IP', '규격', '운영장소', '사용자', '상태', '비고', '분류'];
    const main = [head, ...list.map((a, i) => [i + 1, ymd, a.mgmtNo || '', ledgerDate(a.acquired), a.kind, a.ip || '없음', a.spec || a.model || '', place(a), a.owner || '', a.status,
      [a.qty > 1 ? `수량 ${a.qty}대` : '', a.note].filter(Boolean).join(' / '), a.category || ''])];
    const ipNum = ip => ip.split('.').reduce((n, p) => n * 256 + +p, 0);
    const withIp = [...assets.filter(a => a.ip).map(a => [a.mgmtNo || a.name, a.kind, a.ip, (a.acquired || '').slice(0, 4), [place(a), a.owner, a.note].filter(Boolean).join(' / '), ymd, a.category || '']),
      ...printers.filter(p => p.ip).map(p => [p.name, '프린터', p.ip, '', [where(p), p.model, p.note].filter(Boolean).join(' / '), ymd, ''])]
      .sort((x, y) => ipNum(x[2]) - ipNum(y[2]));
    await download('/xlsx/template', { sheets: [
      { name: '정보시스템 관리대장', rows: main, widths: [6, 10, 28, 10, 10, 14, 24, 16, 12, 8, 30, 6] },
      { name: 'ip정렬대장', rows: [['컴퓨터라벨번호', '기기유형', 'IP', '컴퓨터 구입년도', '비고', '확인날짜', '분류'], ...withIp], widths: [28, 10, 15, 10, 36, 10, 6] }] },
      `정보시스템_관리대장_${ymd}.xlsx`);
    say(el('assetDialog'), `관리대장을 내려받았습니다(기기 ${list.length}줄, IP ${withIp.length}개). 구글 시트에는 [파일 → 가져오기]로 올릴 수 있습니다.`);
  });
  el('asXlsxOpen').onclick = () => { el('asForm').hidden = true; el('asXlsx').hidden = false; el('asXlsxOut').innerHTML = ''; el('asXlsxFile').value = ''; };
  el('asXlsxClose').onclick = () => { el('asXlsx').hidden = true; };
  el('asXlsxFile').onchange = () => act(el('assetDialog'), async () => {
    const file = el('asXlsxFile').files[0]; if (!file) return;
    if (file.size > 5 * 1024 * 1024) throw Error('엑셀 파일은 5MB 이하만 올릴 수 있습니다.');
    const b64 = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = () => no(Error('파일을 읽지 못했습니다.')); r.readAsDataURL(file); });
    const rows = (await api('/xlsx/parse', { file: b64 })).rows;
    const hi = rows.slice(0, 10).findIndex(r => r.some(c => AS_ALIASES.kind.includes(norm(c))));
    if (hi < 0) throw Error('머리글 줄(종류·품명·기기유형)을 찾지 못했습니다. 내려받은 양식이나 관리대장을 사용하세요.');
    const map = {};
    rows[hi].forEach((c, i) => { const k = Object.keys(AS_ALIASES).find(k => AS_ALIASES[k].includes(norm(c))); if (k && !(k in map)) map[k] = i; });
    const byId = new Map(assets.map(a => [a.id, a])), seen = new Set(), checked = [], perRoom = {};
    rows.slice(hi + 1).forEach((r, n) => {
      const get = k => map[k] === undefined ? '' : String(r[map[k]] ?? '').trim();
      if (Object.keys(map).every(k => !get(k))) return;
      const item = {}, warn = [], line = hi + n + 2;
      let error = '', mapNote0 = '';
      const id = get('id').toLowerCase(), mg = get('mgmtNo');
      let old = id ? byId.get(id) : null;
      if (id && !old) warn.push('시스템번호가 현재 목록에 없어 관리번호로 찾거나 새로 등록');
      if (!old && mg) { const same = assets.filter(a => a.mgmtNo === mg); if (same.length === 1) { old = same[0]; mapNote0 = '관리번호로 찾음'; } else if (same.length > 1) warn.push('같은 관리번호가 여러 개라 새로 등록'); }
      if (old) { if (seen.has(old.id)) error = '엑셀 안에서 같은 기기가 두 번 나옴'; seen.add(old.id); item.id = old.id; }
      for (const k of ['name', 'owner', 'model', 'serial', 'room', 'note', 'spec', 'category', 'mgmtNo', 'host', 'os']) { const v = get(k); if (v) item[k] = v; }
      const st = parseStatus(get('status')); if (st) item.status = st; else if (st === null) warn.push(`상태 '${get('status')}'을(를) 알 수 없어 ${old ? '기존 값' : '「사용」'} 유지`);
      const ac = parseDate(get('acquired')); if (ac) item.acquired = ac; else if (ac === null) warn.push(`도입일자 '${get('acquired')}'을(를) 알 수 없어 비워 둠`);
      const ip = parseIp(get('ip')); if (ip) item.ip = ip; else if (ip === null) warn.push(`IP '${get('ip')}'이(가) 올바르지 않아 비워 둠`);
      const kind = /^(프린터|복합기|레이저프린터|잉크젯프린터|printer)$/.test(norm(get('kind'))) ? (error = '프린터는 [프린터] 화면에서 관리합니다(이 줄은 제외)', undefined) : parseKind(get('kind'));
      if (kind) item.kind = kind; else if (kind === null) error ||= `종류 '${get('kind')}'을(를) 알 수 없음`; else if (!old) error ||= '종류가 비어 있음';
      if (get('qty')) { const q = Number(get('qty').replace(/[,대개]/g, '')); if (Number.isInteger(q) && q >= 1 && q <= 9999) item.qty = q; else error ||= `수량 '${get('qty')}'이(가) 올바르지 않음`; }
      const b = parseBuilding(get('b')); if (b) item.b = b; else if (b === null) warn.push(`건물 '${get('b')}'을(를) 찾지 못해 비워 둠`);
      const f = parseFloor(get('f')); if (f !== undefined && f !== null) item.f = f; else if (f === null) warn.push(`층 '${get('f')}'을(를) 알 수 없어 비워 둠`);
      for (const [k, max] of [['name', 60], ['owner', 60], ['model', 120], ['serial', 300], ['room', 60], ['note', 300], ['spec', 120], ['category', 20], ['mgmtNo', 60], ['host', 60], ['os', 60]]) if ((item[k] || '').length > max) error ||= `${FIELD_NAMES[k] || k}이(가) ${max}자보다 김`;
      // 관리대장처럼 건물·층 칸이 없으면 실 이름으로 건물·층을 찾습니다.
      if (item.room && item.b === undefined && item.f === undefined && !(old && old.room === item.room && old.b)) {
        const hit = findRoomAnywhere(item.room);
        if (hit && hit !== 'many') { item.b = hit.b; item.f = hit.f; }
        else if (hit === 'many') warn.push(`'${item.room}' 실이 여러 층에 있어 건물·층은 직접 지정 필요`);
        else warn.push(`'${item.room}' 실을 지도에서 찾지 못함 — 나중에 [지도에서 지정]`);
      }
      // 지도 위치: 새 기기이거나 장소가 바뀌었으면 실 이름으로 자동 배치
      const fin = { b: item.b ?? old?.b, f: item.f ?? old?.f, room: item.room ?? old?.room };
      const moved = old && ['b', 'f', 'room'].some(k => k in item && item[k] !== old[k]);
      let mapNote = [mapNote0, old && placed(old) && !moved ? '지도 위치 유지' : ''].filter(Boolean).join(', ');
      if (!error && (!old || moved || !placed(old))) {
        const k = `${fin.b}|${fin.f}|${norm(fin.room)}`, pos = placeByRoom(fin.b, fin.f, fin.room, perRoom[k] = (perRoom[k] ?? -1) + 1);
        if (pos) { Object.assign(item, pos); mapNote = [mapNote0, '지도 위치 자동'].filter(Boolean).join(', '); }
        else if (fin.room && typeof fin.f === 'number') mapNote = '지도에서 실을 찾지 못함';
      }
      const twin = !old && !error && assets.some(a => a.kind === item.kind && a.name === (item.name || item.kind) && a.b === (item.b ?? '') && a.f === (item.f ?? null) && a.room === (item.room ?? ''));
      if (twin) warn.push('종류·이름·위치가 같은 기기가 이미 있음');
      checked.push({ line, item, warn, error, twin, mapNote, fin, kind: error ? '오류' : old ? '수정' : '신규' });
    });
    if (!checked.length) throw Error('엑셀에 기기 줄이 없습니다.');
    const good = checked.filter(c => !c.error), cnt = k => checked.filter(c => c.kind === k).length, twins = good.filter(c => c.twin).length;
    el('asXlsxOut').innerHTML = `<p>신규 <b>${cnt('신규')}</b>줄 · 수정 <b>${cnt('수정')}</b>줄 · 오류 <b class="${cnt('오류') ? 'dv-error' : ''}">${cnt('오류')}</b>줄 (오류 줄은 제외하고 반영합니다)</p>
     <div class="dv-scroll" style="max-height:30vh"><table><thead><tr><th>줄</th><th>구분</th><th>종류</th><th>이름</th><th>수량</th><th>위치</th><th>확인</th></tr></thead><tbody>${
      checked.map(c => `<tr><td>${c.line}</td><td>${c.kind === '오류' ? '<span class="dv-error">오류</span>' : h(c.kind)}</td><td>${h(c.item.kind ?? byId.get(c.item.id)?.kind)}</td><td>${h(c.item.name)}</td><td>${h(c.item.qty)}</td>
       <td>${h([bname(c.fin.b), floorText(c.fin.f), c.fin.room].filter(Boolean).join(' '))}</td><td class="${c.error ? 'dv-error' : 'dv-muted'}">${h(c.error || [c.mapNote, ...c.warn].filter(Boolean).join(', '))}</td></tr>`).join('')
    }</tbody></table></div>
     ${twins ? `<div class="ui-checks"><label><input type="checkbox" id="asSkipTwin" checked> 이미 있는 기기와 종류·이름·위치가 같은 ${twins}줄은 넣지 않기</label></div><p class="dv-muted">같은 파일을 두 번 올려도 목록이 두 배가 되지 않게 합니다. 정말 한 대 더 있는 기기면 표시를 끄세요.</p>` : ''}
     <div class="dv-bar"><button class="primary" id="asXlsxApply"></button></div>`;
    const chosen = () => el('asSkipTwin')?.checked ? good.filter(c => !c.twin) : good;
    const count = () => { const n = chosen().length; el('asXlsxApply').textContent = n ? `${n}줄 반영하기` : '반영할 줄이 없습니다'; el('asXlsxApply').disabled = !n; };
    count(); if (twins) el('asSkipTwin').onchange = count;
    el('asXlsxApply').onclick = () => act(el('assetDialog'), async () => {
      const r = await api('/assets/import', { items: chosen().map(c => c.item) });
      assets = r.assets; drawAssets(); redraw(); el('asXlsx').hidden = true;
      say(el('assetDialog'), `엑셀을 반영했습니다. 새로 ${r.added}줄, 수정 ${r.updated}줄` + (r.skipped.length ? `, 제외 ${r.skipped.length}줄: ${r.skipped.join(' / ')}` : '.')
        + (r.added ? ' 더 고칠 때는 양식을 다시 내려받아 쓰세요(새 줄에 시스템번호가 붙습니다).' : ''), r.skipped.length > 0);
    });
  });

  // ---------------------------------------------------------------- locate / spot
  function locate(d) {
    if (!d || !placed(d)) return;
    if (session()) return note('현재 편집을 먼저 저장하거나 취소해 주세요.');
    if (!belongsToBuilding(d.b || 'unknown', selectedBuilding())) el('building').value = 'all';
    useSvgMap();   // 위치 강조 표시는 2D·3D 구조도에 있습니다
    focusKey = groupKey(d); if (floor !== String(d.f)) selectFloor(String(d.f)); else redraw();
    document.querySelector('.viewer')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    clearTimeout(locate.t); locate.t = setTimeout(() => { focusKey = null; redraw(); }, 6000);
  }
  let spotRoomKey = null;
  // rooms.js가 씁니다: 지도의 모든 실, 그 실에 놓인 기기, 지도에서 그 실 보기.
  function roomList() {
    const out = [];
    for (const part of parts()) for (const f of [...basementList(part), ...part.fs]) for (const r of rooms(part, f)) if (r.name) out.push({ key: roomKey(part, f, r), name: r.name, type: r.type, building: bname(part.id), f });
    return [...new Map(out.map(r => [r.key, r])).values()];
  }
  const inRoom = r => { const rect = roomRect(r.part, r.room); return items().filter(d => placed(d) && d.f === r.f && (d.roomId ? d.roomId === r.room.id && d.b === r.part.id : inside(rect, d.x, d.y))); };
  const devicesIn = key => { const r = roomFromKey(key); return r ? inRoom(r) : []; };
  function showRoom(key) {
    const r = roomFromKey(key); if (!r) return;
    if (session()) return note('현재 편집을 먼저 저장하거나 취소해 주세요.');
    window.CampusHome.show('map');
    if (!belongsToBuilding(r.part.id, selectedBuilding())) el('building').value = 'all';
    if (floor !== String(r.f)) selectFloor(String(r.f));
    if (window.Map3D?.active) window.Map3D.enterRoom(key); else openRoom(key);
    document.querySelector('.viewer')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  function openSpot(key) {
    const list = items().filter(d => placed(d) && groupKey(d) === key);
    if (!list.length) return;
    el('spotTitle').textContent = where(list[0]);
    el('spotRows').innerHTML = list.map(d => `<tr><td>${h(d.kind)}</td><td><b>${h(d.name)}</b>${d.qty > 1 ? ` · ${d.qty}대` : ''}${d.owner ? `<br><span class="dv-muted">${h(d.owner)}</span>` : ''}${d.ip ? `<br><span class="dv-muted">${h(d.ip)}</span>` : ''}</td>
      <td><span class="dv-pill ${toneOf(d.status)}">${h(d.status)}</span></td>
      <td>${d.type === 'printer' ? `<a class="ui-button dv-connect" href="/api/devices/printers/${h(d.id)}/connect.cmd" download data-connect>연결하기</a>` : ''}
       ${admin() ? `<button data-spot-edit="${d.type}:${h(d.id)}">수정</button>` : ''}</td></tr>`).join('');
    const found = list[0].roomId && findRoom(list[0].b, list[0].f, list[0].roomId);
    spotRoomKey = found ? roomKey(found.part, list[0].f, found.room) : null;
    el('spotRoom').hidden = !spotRoomKey; say(el('dvSpot'), ''); el('dvSpot').showModal();
  }
  el('spotRows').onclick = e => {
    if (e.target.closest('[data-connect]')) return say(el('dvSpot'), '연결 파일을 내려받았습니다. 파일을 열고 권한 확인 창에서 [예]를 누르세요.');
    const ed = e.target.closest('[data-spot-edit]'); if (!ed) return;
    const [type, id] = ed.dataset.spotEdit.split(':'); el('dvSpot').close();
    if (type === 'printer') return window.CampusPrinters?.open(id);
    nav.onclick(); setTimeout(() => openAsset(assets.find(a => a.id === id)), 0);
  };
  el('spotRoom').onclick = () => { el('dvSpot').close(); openRoom(spotRoomKey); };

  // ---------------------------------------------------------------- room plan & seats
  let rp = null; // {key, part, f, room, seats, selected, dirty, W, H}
  const PAD = 16;
  function openRoom(key, seatId) {
    const r = roomFromKey(key);
    if (!r) return note('실 정보를 찾지 못했습니다. 실내 편집에서 실이 바뀌었는지 확인하세요.');
    const rect = roomRect(r.part, r.room), sx = rect.w * 7.3, sy = rect.d * 6.6, s = Math.min(900 / sx, 520 / sy);
    // 복도처럼 길쭉한 실도 자리를 놓을 수 있게 짧은 쪽을 최소 크기로 늘립니다(비율은 다소 달라짐).
    rp = { key, ...r, rect, seats: JSON.parse(JSON.stringify(seatRooms[key] || [])), furn: JSON.parse(JSON.stringify(furnRooms[key] || [])), camerasHidden: furnHidden, fsel: null, selected: seatId || null, dirty: false, W: Math.max(320, sx * s), H: Math.max(220, sy * s) };
    el('rpTitle').textContent = `${bname(r.part.id)} ${floorName(r.f)} · ${r.room.name}`;
    el('rpHelp').textContent = admin() ? '자리와 가구를 끌어 옮기고, 자리는 클릭해 선생님 이름을 적은 뒤 [저장]을 누르세요. 위쪽이 북쪽입니다.' : '위쪽이 북쪽입니다. 자리를 누르면 이름과 메모를 볼 수 있습니다.';
    say(el('roomPlanDialog'), seatId ? `'${rp.seats.find(s => s.id === seatId)?.name || ''}' 자리를 표시했습니다.` : '');
    if (!el('rpKind').options.length) fillKinds();
    drawRoom(); el('roomPlanDialog').showModal();
  }
  const roomDevices = () => inRoom(rp);
  function drawRoom() {
    const { W, H } = rp, svg = el('rpSvg');
    svg.setAttribute('viewBox', `0 0 ${W + PAD * 2} ${H + PAD * 2}`);
    let out = `<rect x="${PAD}" y="${PAD}" width="${W}" height="${H}" fill="white" stroke="#64748b" stroke-width="2"/>`;
    for (const f of rp.furn) {
      const x = PAD + W * f.x / 100, y = PAD + H * f.y / 100, w = W * f.w / 100, d = H * f.d / 100, sel = f.id === rp.fsel;
      out += `<g data-furn="${h(f.id)}" transform="rotate(${f.rot} ${x + w / 2} ${y + d / 2})"><title>${h(furnKinds[f.kind]?.name || f.kind)}</title><image href="/props/icons/top/${h(f.kind)}.svg" x="${x}" y="${y}" width="${w}" height="${d}" preserveAspectRatio="none"/>${sel ? `<rect x="${x}" y="${y}" width="${w}" height="${d}" fill="none" stroke="#f59e0b" stroke-width="2.5" stroke-dasharray="5 3"/>` : ''}</g>`;
    }
    for (const s of rp.seats) {
      const x = PAD + W * s.x / 100, y = PAD + H * s.y / 100, w = W * s.w / 100, d = H * s.d / 100, sel = s.id === rp.selected;
      const fs = Math.max(8, Math.min(14, w / Math.max(3, Array.from(s.name || '빈 자리').length) * 1.1, d / 2.6));
      out += `<g data-seat="${h(s.id)}"><title>${h((s.name || '빈 자리') + (s.note ? ' · ' + s.note : ''))}</title>
        <rect x="${x}" y="${y}" width="${w}" height="${d}" rx="4" fill="${s.name ? '#ede9fe' : '#f8fafc'}" stroke="${sel ? '#f59e0b' : '#7c3aed'}" stroke-width="${sel ? 3 : 1.2}" ${s.name ? '' : 'stroke-dasharray="4 3"'}/>
        <text x="${x + w / 2}" y="${y + d / 2 + (s.note ? -1 : fs * .35)}" text-anchor="middle" font-size="${fs}" font-weight="600" fill="${s.name ? '#3b0764' : '#94a3b8'}" pointer-events="none">${h(s.name || '빈 자리')}</text>
        ${s.note ? `<text x="${x + w / 2}" y="${y + d / 2 + fs}" text-anchor="middle" font-size="${fs * .75}" fill="#6b7280" pointer-events="none">${h(s.note)}</text>` : ''}</g>`;
    }
    const devs = roomDevices();
    for (const d of devs) {
      const x = PAD + W * Math.max(0, Math.min(1, (d.x - rp.rect.x) / rp.rect.w)), y = PAD + H * Math.max(0, Math.min(1, (d.y - rp.rect.y) / rp.rect.d));
      out += `<g pointer-events="visible"><title>${h(`${d.kind} · ${d.name}${d.qty > 1 ? ` ${d.qty}대` : ''} · ${d.status}`)}</title><circle cx="${x}" cy="${y}" r="11" fill="${d.status === '보관' ? '#fef3c7' : '#ccfbf1'}" stroke="#0f766e"/><image href="${badgeHref(badgeOf(d))}" x="${x - 9}" y="${y - 9}" width="18" height="18" pointer-events="none"/></g>`;
    }
    out += `<text x="${PAD + W / 2}" y="${PAD - 4}" text-anchor="middle" font-size="10" fill="#64748b">N · 북</text>`;
    svg.innerHTML = out;
    const fs = rp.furn.find(f => f.id === rp.fsel);
    el('rpFurnForm').hidden = !fs || !admin();
    if (fs) { el('rpFW').value = Math.round(fs.w * rp.rect.w) / 100; el('rpFD').value = Math.round(fs.d * rp.rect.d) / 100; }
    const sel = rp.seats.find(s => s.id === rp.selected);
    el('rpSeatForm').hidden = !sel || !admin();
    if (sel) { el('rpName').value = sel.name; el('rpNote').value = sel.note; el('rpW').value = sel.w; el('rpD').value = sel.d; }
    // 교직원 마스터와 연결된 자리면 staff.js가 선생님 카드(내선·업무분장·담당 교실)를 보여 줍니다.
    window.CampusStaff?.seatPanel(el('roomPlanDialog'), sel || null, admin(), () => { rp.dirty = true; drawRoom(); });
    const devText = devs.map(d => `${h(d.name)}${d.qty > 1 ? ` ${d.qty}대` : ''}`).join(', ');
    el('rpRowsList').innerHTML = rp.seats.length || devs.length
      ? rp.seats.slice().sort((a, b) => a.y - b.y || a.x - b.x).map((s, i) => `<tr><td>${h(s.name || '빈 자리')}</td><td>${h(s.note)}</td><td>${i === 0 ? devText : ''}</td></tr>`).join('') || `<tr><td colspan="2" class="dv-muted">등록된 자리가 없습니다.</td><td>${devText}</td></tr>`
      : `<tr><td colspan="3" class="dv-muted">등록된 자리와 기기가 없습니다.${admin() ? ' [자리 추가]나 [격자로 추가]를 누르세요.' : ''}</td></tr>`;
  }
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  function svgPoint(e) { const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(el('rpSvg').getScreenCTM().inverse()); return { x: (p.x - PAD) / rp.W * 100, y: (p.y - PAD) / rp.H * 100 }; }
  function defaultSize() { return { w: clamp(78 / rp.W * 100, 3, 40), d: clamp(46 / rp.H * 100, 3, 40) }; }
  let seatDrag = null;
  el('rpSvg').onpointerdown = e => {
    const g = e.target.closest('[data-seat]'), fg = g ? null : e.target.closest('[data-furn]');
    rp.selected = g ? g.dataset.seat : null; rp.fsel = fg ? fg.dataset.furn : null;
    const it = g ? rp.seats.find(s => s.id === g.dataset.seat) : fg ? rp.furn.find(f => f.id === fg.dataset.furn) : null;
    if (it && admin()) { const p = svgPoint(e); seatDrag = { s: it, dx: p.x - it.x, dy: p.y - it.y }; el('rpSvg').setPointerCapture(e.pointerId); }
    drawRoom();
  };
  el('rpSvg').onpointermove = e => {
    if (!seatDrag) return;
    const p = svgPoint(e), s = seatDrag.s;
    s.x = Math.round(clamp(p.x - seatDrag.dx, 0, 100 - s.w) * 100) / 100; s.y = Math.round(clamp(p.y - seatDrag.dy, 0, 100 - s.d) * 100) / 100;
    rp.dirty = true; drawRoom();
  };
  el('rpSvg').onpointerup = el('rpSvg').onpointercancel = () => { seatDrag = null; };
  const selSeat = () => rp.seats.find(s => s.id === rp.selected);
  el('rpName').oninput = () => { const s = selSeat(); if (s) { s.name = el('rpName').value; rp.dirty = true; drawRoom(); el('rpName').focus(); } };
  el('rpNote').oninput = () => { const s = selSeat(); if (s) { s.note = el('rpNote').value; rp.dirty = true; drawRoom(); el('rpNote').focus(); } };
  for (const [id, k] of [['rpW', 'w'], ['rpD', 'd']]) el(id).onchange = () => {
    const s = selSeat(); if (!s) return; s[k] = clamp(+el(id).value || s[k], 1, 100); s[k === 'w' ? 'x' : 'y'] = clamp(s[k === 'w' ? 'x' : 'y'], 0, 100 - s[k]); rp.dirty = true; drawRoom();
  };
  el('rpDelete').onclick = () => { rp.seats = rp.seats.filter(s => s.id !== rp.selected); rp.selected = null; rp.dirty = true; drawRoom(); };
  el('rpAdd').onclick = () => {
    if (rp.seats.length >= 200) return say(el('roomPlanDialog'), '한 실에 200자리까지 둘 수 있습니다.', true);
    const { w, d } = defaultSize(), n = rp.seats.length % 10;
    const s = { id: newId(), name: '', note: '', w, d, x: clamp(50 - w / 2 + n * 2, 0, 100 - w), y: clamp(50 - d / 2 + n * 2, 0, 100 - d) };
    rp.seats.push(s); rp.selected = s.id; rp.dirty = true; drawRoom(); el('rpName').focus();
  };
  el('rpGrid').onclick = () => {
    const R = clamp(Math.round(+el('rpRows').value || 1), 1, 20), C = clamp(Math.round(+el('rpCols').value || 1), 1, 20);
    if (rp.seats.length + R * C > 200) return say(el('roomPlanDialog'), '한 실에 200자리까지 둘 수 있습니다.', true);
    const cw = 84 / C, cd = 84 / R;
    for (let i = 0; i < R; i++) for (let j = 0; j < C; j++)
      rp.seats.push({ id: newId(), name: '', note: '', x: Math.round((8 + j * cw + cw * .08) * 100) / 100, y: Math.round((8 + i * cd + cd * .12) * 100) / 100, w: Math.round(cw * .84 * 100) / 100, d: Math.round(cd * .7 * 100) / 100 });
    rp.dirty = true; rp.selected = null; drawRoom(); say(el('roomPlanDialog'), `${R * C}자리를 추가했습니다. 자리를 눌러 이름을 적으세요.`);
  };
  const LINKED = { cctv: 'cctv', printer_mfp: 'printer', printer_small: 'printer', wifi_ap: 'ap' };
  const fillKinds = () => { el('rpKind').innerHTML = Object.entries(furnKinds).map(([k, v]) => `<option value="${h(k)}">${h(v.name)}${LINKED[k] ? ' → 기물 놓기에서' : ''}</option>`).join(''); };
  const selFurn = () => rp.furn.find(f => f.id === rp.fsel);
  el('rpFAdd').onclick = () => {
    if (!el('rpKind').options.length) fillKinds();
    if (rp.furn.length >= 300) return say(el('roomPlanDialog'), '한 실에 가구 300개까지 둘 수 있습니다.', true);
    const k = el('rpKind').value, spec = furnKinds[k]; if (!spec) return;
    if (LINKED[k]) {
      if (rp.dirty) return say(el('roomPlanDialog'), `${spec.name}은(는) 대장에 함께 남도록 지도의 [기물 놓기]에서 놓습니다. 먼저 [저장]을 누른 뒤 다시 눌러 주세요.`, true);
      el('roomPlanDialog').close(); window.CampusHome?.show('map'); return window.CampusPlace?.begin(LINKED[k]);
    }
    const w = clamp(spec.w / rp.rect.w * 100, 1, 100), d = clamp(spec.d / rp.rect.d * 100, 1, 100), n = rp.furn.length % 8;
    const f = { id: newId(), kind: k, w: Math.round(w * 100) / 100, d: Math.round(d * 100) / 100, rot: 0, x: clamp(50 - w / 2 + n * 2, 0, 100 - w), y: clamp(50 - d / 2 + n * 2, 0, 100 - d) };
    rp.furn.push(f); rp.fsel = f.id; rp.selected = null; rp.dirty = true; drawRoom();
  };
  for (const [id, k, side] of [['rpFW', 'w', 'w'], ['rpFD', 'd', 'd']]) el(id).onchange = () => {
    const f = selFurn(); if (!f) return; f[k] = Math.round(clamp((+el(id).value || 0.1) / rp.rect[side] * 100, 0.5, 100) * 100) / 100;
    f[k === 'w' ? 'x' : 'y'] = clamp(f[k === 'w' ? 'x' : 'y'], 0, 100 - f[k]); rp.dirty = true; drawRoom();
  };
  el('rpFRot').onclick = () => { const f = selFurn(); if (f) { f.rot = (f.rot + 90) % 360; rp.dirty = true; drawRoom(); } };
  el('rpFDel').onclick = () => { rp.furn = rp.furn.filter(f => f.id !== rp.fsel); rp.fsel = null; rp.dirty = true; drawRoom(); };
  el('rpSave').onclick = () => act(el('roomPlanDialog'), async () => {
    // cameras: 이 창을 열 때 CCTV를 받았는지. 받지 못한 채 저장하면 서버가 원래 CCTV를 남깁니다.
    const saved = await api('/furniture', { room: rp.key, cameras: rp.camerasHidden ? 'hidden' : 'full', items: rp.furn.map(({ id, kind, x, y, w, d, rot }) => ({ id, kind, x, y, w, d, rot })) });
    furnRooms = saved.rooms; furnHidden = saved.camerasHidden; outdated = asked;
    // 가려진 채 열었던 창은 남겨진 CCTV를 받아 둡니다.
    if (rp.camerasHidden && !saved.camerasHidden) { rp.furn = JSON.parse(JSON.stringify(furnRooms[rp.key] || [])); rp.camerasHidden = false; drawRoom(); }
    seatRooms = (await api('/seats', { room: rp.key, seats: rp.seats.map(({ id, name, note, x, y, w, d, staffId }) => ({ id, name: name.trim(), note: note.trim(), x, y, w, d, ...(staffId ? { staffId } : {}) })) })).rooms;
    outdated = asked; rp.dirty = false; fillSeatNames(); redraw(); share(); say(el('roomPlanDialog'), '자리와 가구 배치를 저장했습니다.');
  });
  el('roomPlanDialog').querySelector('.close').onclick = () => { if (rp?.dirty && admin() && !confirm('저장하지 않은 자리 변경이 있습니다. 닫을까요?')) return; el('roomPlanDialog').close(); };
  el('roomPlanDialog').addEventListener('cancel', e => { if (rp?.dirty && admin() && !confirm('저장하지 않은 자리 변경이 있습니다. 닫을까요?')) e.preventDefault(); });

  // ---------------------------------------------------------------- seat search
  function fillSeatNames() {
    const names = new Set(); for (const seats of Object.values(seatRooms)) for (const s of seats) if (s.name) names.add(s.name);
    el('seatNames').innerHTML = [...names].sort((a, b) => a.localeCompare(b, 'ko')).map(n => `<option value="${h(n)}">`).join('');
  }
  function findStaffSeat(staffId, name) {
    for (const [key, seats] of Object.entries(seatRooms)) for (const s of seats) if (staffId && s.staffId === staffId && roomFromKey(key)) {
      const r = roomFromKey(key);
      if (!session()) { if (!belongsToBuilding(r.part.id, selectedBuilding())) el('building').value = 'all'; el('seatLayerToggle').checked = true; if (floor !== String(r.f)) selectFloor(String(r.f)); }
      return openRoom(key, s.id);
    }
    return findSeat(name || '');
  }
  function findSeat(q) {
    q = q.trim().toLowerCase(); if (!q) return;
    const hits = [];
    for (const [key, seats] of Object.entries(seatRooms)) for (const s of seats) if (s.name && (s.name.toLowerCase().includes(q) || s.note.toLowerCase().includes(q))) hits.push({ key, s, exact: s.name.toLowerCase() === q });
    hits.sort((a, b) => b.exact - a.exact);
    const hit = hits.find(x => roomFromKey(x.key));
    if (!hit) return note(`실 배치도에 '${q}' 자리가 없습니다. 내선과 근무 장소는 홈에서 이름으로 찾아보세요.`);
    const r = roomFromKey(hit.key);
    if (!session()) { if (!belongsToBuilding(r.part.id, selectedBuilding())) el('building').value = 'all'; el('seatLayerToggle').checked = true; if (floor !== String(r.f)) selectFloor(String(r.f)); }
    openRoom(hit.key, hit.s.id);
    if (hits.length > 1) say(el('roomPlanDialog'), `${hits.length}곳이 검색되어 첫 번째를 표시했습니다: ` + hits.slice(0, 5).map(x => x.s.name).join(', '));
  }
  el('seatSearch').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); findSeat(el('seatSearch').value); } });
  el('seatSearch').addEventListener('change', () => { if (el('seatNames').querySelector(`option[value="${CSS.escape(el('seatSearch').value)}"]`)) findSeat(el('seatSearch').value); });
  el('dvLayerToggle').onchange = el('seatLayerToggle').onchange = () => { redraw(); window.Map3D?.sync(); };
  el('dvPickCancel').onclick = () => endPick(null);
  document.addEventListener('keydown', e => { if (picking && e.key === 'Escape') endPick(null); });

  window.addEventListener('campus-devices-changed', () => { load().catch(() => {}); });
  // 로그인·로그아웃하면 볼 수 있는 것(CCTV, 사용자 이름 등)이 달라지므로 다시 받습니다.
  const signedAs = () => `${document.body.classList.contains('is-admin')}|${document.body.classList.contains('has-staff')}`;
  let signed = signedAs();
  new MutationObserver(() => { const now = signedAs(); if (now !== signed) { signed = now; load().catch(() => {}); } })
    .observe(document.body, { attributes: true, attributeFilter: ['class'] });
  // 입체 3D가 장비 배지를 그릴 때 쓰는 목록: 지도에 놓인 기기를 실·위치별로 묶고 배지별 대수를 셉니다.
  function badgeGroups() {
    if (!el('dvLayerToggle').checked) return [];
    return groups(items().filter(placed)).map(g => ({ key: g.key, x: g.x, y: g.y, b: g.b, f: g.f, storage: g.list.every(d => d.status === '보관'), title: where(g.list[0]),
      parts: summary(g.list).map(it => ({ badge: it.badge, href: badgeHref(it.badge), title: it.title, n: it.n })) }));
  }
  window.CampusDeviceMap = { items, hitTest, roomAt, roomInfo, saveFurniture, register, waitingPcs, furniture: () => ({ rooms: copy(furnRooms), kinds: furnKinds }), preview: rooms => { preview = rooms; share(); }, saveSpots, where, iconOf: d => badgeHref(badgeOf(d)), pick, locate, reload: load, findStaffSeat, badgeGroups, openSpot, openRoom, badgeOf, roomList, devicesIn, showRoom };
  load().catch(e => console.warn('기기 정보를 불러오지 못했습니다:', e.message));
})();
