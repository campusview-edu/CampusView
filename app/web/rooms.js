'use strict';
// 교실 정보: 지도의 실, 교실 목록, 시간표, 기기를 한 창에서 잇습니다. 검색·지도·교실 목록·시간표 어디서든 같은 창이 열립니다.
// 지도와 교실 목록은 따로 만든 자료라 이름으로 맞춥니다. 짝을 하나로 정하지 못하면 고르게 하고, 짐작해서 잇지 않습니다.
window.CampusRooms = (function () {
  const { h, el } = window.CampusUI, T = () => window.CampusTimetable, D = () => window.CampusDeviceMap;
  const DAYS = '월화수목금토일', cap = f => (f < 0 ? `지하 ${-f}층` : `${f}층`);
  const flat = s => String(s ?? '').replace(/[\s·()]/g, '').toLowerCase();
  // 「1학년 3반」, 「1-3 교실」, 「1-3」을 같은 이름으로 봅니다.
  const classOf = s => { const m = /^(\d{1,2})(?:학년|-)(\d{1,2})(?:반|교실|반교실)?$/.exec(flat(s)); return m ? `${+m[1]}-${+m[2]}` : ''; };
  const keyOf = s => classOf(s) || flat(s);
  const same = (rec, m) => [rec.name, classOf(rec.use) && rec.use].filter(Boolean).some(n => keyOf(n) === keyOf(m.name));
  let list = null, now = null, turn = 0;   // now = { rec, map, many, iso }

  const mapRooms = () => D()?.roomList?.() || [];
  function mapsFor(rec) {
    const hits = mapRooms().filter(m => same(rec, m)); if (hits.length < 2) return hits;
    const near = hits.filter(m => (!rec.building || flat(rec.building) === flat(m.building)) && (!rec.floor || flat(rec.floor) === flat(cap(m.f))));
    return near.length ? near : hits;
  }
  const recordFor = m => { const hits = (list || []).filter(r => same(r, m) && mapsFor(r).some(x => x.key === m.key)); return hits.length === 1 ? hits[0] : null; };
  async function load() { const d = await window.CampusAPI.request('/api/staff/data').catch(() => null); if (d) list = (d.rooms || []).map(r => ({ ...r, manager: (d.staff || []).find(s => s.id === r.managerId)?.name || '' })); list ||= []; }

  document.body.insertAdjacentHTML('beforeend', `<dialog id="roomDialog" class="ui-modal" aria-labelledby="riTitle"><div class="ui-head"><div><h1 id="riTitle"></h1><p id="riWhere"></p></div><button type="button" id="riClose">닫기</button></div><div id="riBody"></div></dialog>`);

  // ref: { key: 지도 실 } 또는 { id: 교실 목록 } 또는 { name }
  async function open(ref) {
    const mine = ++turn; await load(); if (mine !== turn) return;
    let map = ref.key ? mapRooms().find(m => m.key === ref.key) : null, rec = ref.id ? list.find(r => r.id === ref.id) : null, many = [];
    if (map) rec = recordFor(map);
    else {
      rec ||= list.find(r => keyOf(r.name) === keyOf(ref.name)) || null;
      const hits = rec ? mapsFor(rec) : mapRooms().filter(m => keyOf(m.name) === keyOf(ref.name));
      if (hits.length === 1) map = hits[0]; else many = hits;
    }
    if (!rec && !map && !many.length) return;
    now = { rec, map, many, iso: ref.iso || today() };
    if (!el('roomDialog').open) el('roomDialog').showModal();
    await draw();
  }
  const pad = n => String(n).padStart(2, '0'), ymd = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`, today = () => ymd(new Date());
  const move = (iso, n) => { const [y, m, d] = iso.split('-').map(Number); return ymd(new Date(y, m - 1, d + n)); };
  const shown = f => window.CampusHome?.features?.()[f] !== 'off';

  const clash = v => new Set(v.map(x => x.t)).size > 1 && new Set(v.map(x => x.c)).size > 1;
  async function lessons() {
    if (!shown('timetable')) return '';
    const { rec, map, iso } = now, cls = classOf(rec?.name) || classOf(rec?.use) || classOf(map?.name), [y, m, d] = iso.split('-').map(Number);
    let r; try { r = await T().roomDay(rec?.id || '', cls, iso); } catch { r = { state: 'error' }; }
    let say = { error: '시간표를 불러오지 못했습니다.', hidden: '시간표는 교직원 로그인을 하면 보입니다.', none: '확정된 시간표가 아직 없습니다.', off: '수업이 없는 요일입니다.' }[r.state];
    // 예약: 로그인했고 교실 목록에 있는 교실이면, 빈 교시에 예약한 사람이나 [예약] 단추를 보입니다.
    const BK = window.CampusBookings; now.room = null;
    if (rec && !['hidden', 'error'].includes(r.state) && BK?.usable()) { try { const b = await BK.board(rec.id, iso); now.board = b; now.room = b.rooms[0]; } catch { /* 예약 없이 수업만 보입니다 */ } }
    const booked = p => {
      const c = now.room?.cells.find(x => x.p === p), b = c?.booking;
      if (b) return `<div class="ri-book"><span class="ui-pill ${b.clash ? 'bad' : b.waiting ? 'warn' : 'accent'}">${b.clash ? '예약과 겹침' : b.waiting ? '예약 확인 중' : '예약'}</span> ${h(b.name)} · ${h(b.purpose)}${b.mine || b.runs ? ` <button type="button" data-ri-drop="${p}">취소</button>` : ''}</div>`;
      return c && !c.lessons.length && now.room.open && now.board.canBook ? `<button type="button" data-ri-book="${p}">예약</button>` : '';
    };
    // 방과 후 줄과, 토요일·방학처럼 시간표가 비는 날의 줄은 예약표에서 가져옵니다.
    const own = now.room && (now.room.open || now.room.cells.some(c => c.booking)), extra = own ? now.room.cells.map(c => ({ p: c.p, label: c.label, time: c.time, list: c.lessons })) : [];
    if (own && (say || now.board.off)) { say = ''; r = { rows: extra }; } else if (own) r.rows = [...r.rows, ...extra.filter(x => !r.rows.some(y => y.p === x.p))];
    const nothing = !say && !r.rows.some(x => x.list.length);
    const rows = say ? `<p class="ui-note">${say}</p>` : `<table><tbody>${r.rows.map(x => `<tr class="${iso === today() && x.now ? 'on' : ''}"><th>${x.label ? h(x.label) : `${x.p}교시`}${x.time ? ` <small>${h(x.time)}</small>` : ''}</th><td>${x.list.length ? x.list.map(v => `${h(v.c)} ${h(v.s)} <span>${h(v.t)}</span>${v.swp ? ' <small>바뀐 수업</small>' : ''}`).join('<br>') + (clash(x.list) ? '<br><small>다른 반 수업이 겹칩니다</small>' : '') : '<span class="ui-empty">비어 있음</span>'} ${booked(x.p)}</td></tr>`).join('')}</tbody></table>
      ${nothing && !now.room?.open ? '<p class="ui-note">이 교실에 잡힌 수업이 없습니다. 특별실이면 시간표의 「관리 → 과목별 교실」에 과목을 적어야 여기에 나옵니다.</p>' : ''}`;
    const why = own && (now.board.closed ? `예약을 받지 않는 날입니다(${now.board.closed}).` : now.board.off ? `${now.board.off}(학사일정)에는 수업이 없습니다.` : '');
    return `<section data-feature="timetable"><div class="ri-day"><h2>${m}월 ${d}일(${DAYS[(new Date(y, m - 1, d).getDay() + 6) % 7]}) 수업</h2><button type="button" data-ri-day="-1" aria-label="앞날">‹</button><button type="button" data-ri-day="0">오늘</button><button type="button" data-ri-day="1" aria-label="다음 날">›</button></div>${why ? `<p class="ui-note">${h(why)}</p>` : ''}${rows}</section>`;
  }
  function devices() {
    const { map } = now; if (!map || !shown('assets') && !shown('printers')) return '';
    const all = D().devicesIn(map.key).filter(d => shown(d.type === 'printer' ? 'printers' : 'assets'));
    return `<section><h2>기기 <small>${all.length}대</small></h2>${all.length ? `<ul class="ri-list">${all.map(d => `<li><span><b>${h(d.name)}</b> <small>${h([d.kind, d.qty > 1 && d.qty + '대', d.status !== '사용' && d.status].filter(Boolean).join(' · '))}</small></span>${d.type === 'printer' ? `<button type="button" data-ri-print="${h(d.id)}">연결 방법</button>` : ''}${window.CampusFaults?.usable() ? (window.CampusFaults.reported(d.id) && !(d.qty > 1) ? '<span class="ui-pill warn">고장 접수됨</span>' : `<button type="button" data-fx-report="${h(d.id)}">고장 신고</button>`) : ''}</li>`).join('')}</ul>` : '<p class="ui-empty">지도에서 이 실에 놓은 기기가 없습니다.</p>'}</section>`;
  }
  async function draw() {
    const at = now, { rec, map, many } = now, mine = ++turn, table = await lessons(); if (mine !== turn || at !== now) return;
    el('riTitle').textContent = rec?.name || map?.name || many[0].name;
    el('riWhere').textContent = [map ? `${map.building} ${cap(map.f)}` : [rec?.building, rec?.floor].filter(Boolean).join(' '), rec?.kind, rec?.use, rec?.capacity && `정원 ${rec.capacity}명`, rec?.manager && `관리 ${rec.manager} 선생님`].filter(Boolean).join(' · ');
    el('riBody').innerHTML = `<div class="ui-actions ri-go">${map ? '<button type="button" class="primary" data-ri="map">지도에서 보기</button>' : ''}${map && shown('seats') && document.body.matches('.has-staff,.is-admin') ? '<button type="button" data-ri="plan">자리 배치도</button>' : ''}${rec && shown('timetable') ? '<button type="button" data-ri="week">한 주 시간표</button>' : ''}</div>
      ${many.length ? `<p class="ui-status">지도에 같은 이름의 실이 ${many.length}곳 있습니다. 맞는 곳을 고르세요.</p><div class="ui-actions ri-go">${many.map(m => `<button type="button" data-ri-key="${h(m.key)}">${h(m.building)} ${cap(m.f)}</button>`).join('')}</div>` : !map ? '<p class="ui-note">지도에서 같은 이름의 실을 찾지 못했습니다. 지도의 실 이름과 교실 목록의 이름을 같게 적으면 이어집니다.</p>' : ''}
      ${table}${devices()}`;
  }
  const close = () => el('roomDialog').close();
  el('riClose').onclick = close;
  el('riBody').onclick = e => {
    const b = e.target.closest('button'); if (!b || !now) return; const d = b.dataset, { rec, map } = now;
    if (d.riDay !== undefined) { now.iso = +d.riDay ? move(now.iso, +d.riDay) : today(); return void draw(); }
    if (d.riKey) { now.map = mapRooms().find(m => m.key === d.riKey) || null; now.many = []; return void draw(); }
    if (d.riBook) return window.CampusBookings.form(now.room, now.board, +d.riBook);
    if (d.riDrop) return window.CampusBookings.drop(now.room.cells.find(c => c.p === +d.riDrop)?.booking);
    if (d.riPrint) { close(); return window.CampusPrinters?.open(d.riPrint); }
    if (d.ri === 'map') { close(); D().showRoom(map.key); }
    else if (d.ri === 'plan') { close(); D().openRoom(map.key); }
    else if (d.ri === 'week') { close(); T().open('room:' + rec.id); }
  };
  for (const name of ['campus-bookings-changed', 'campus-faults-changed']) window.addEventListener(name, () => { if (el('roomDialog').open && now) draw(); });
  // 다른 화면의 [교실 정보] 단추: data-room-id(교실 목록) 또는 data-room-name
  document.addEventListener('click', e => { const b = e.target.closest('[data-room-id],[data-room-name]'); if (!b) return; e.preventDefault(); open(b.dataset.roomId ? { id: b.dataset.roomId, iso: b.dataset.roomDate } : { name: b.dataset.roomName }); });

  // 통합 검색: 교실 목록과 지도를 합치되, 짝이 맞는 실은 한 번만 보입니다.
  function searchItems(records) {
    const taken = new Set(), out = records.map(r => {
      const maps = mapsFor(r); if (maps.length === 1) taken.add(maps[0].key);
      return { k: '교실·공간', t: r.name, d: [r.building, r.floor, r.use].filter(Boolean).join(' · '), q: [r.name, r.kind, r.building, r.floor, r.use, classOf(r.name), ...maps.map(m => m.name)].join(' '), go: () => open({ id: r.id }) };
    });
    mapRooms().filter(m => !taken.has(m.key) && !['corridor', 'stairs', 'door', 'restroom'].includes(m.type)).forEach(m => out.push({ k: '교실·공간', t: m.name, d: `${m.building} ${cap(m.f)}`, q: [m.name, m.building, cap(m.f), classOf(m.name)].join(' '), go: () => open({ key: m.key }) }));
    return out;
  }
  return { open, searchItems, classOf, use: rows => { list = rows; }, pair: r => mapsFor(r).map(m => m.key), recordFor };
})();
