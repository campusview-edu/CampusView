'use strict';
// 프린터·정보화기기 현황: 목록, 등록·수정, 네트워크 자동 찾기, PC 정보 붙여넣기, [연결하기] 스크립트 내려받기.
// 원본 화면 파일(index.html, app.js)은 건드리지 않고 이 파일이 메뉴와 창을 직접 만듭니다.
(function () {
  let printers = [], statuses = [], editing = null, scanResult = [], busy = false;
  const admin = () => typeof authState !== 'undefined' && !!authState.authenticated;
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const el = id => document.getElementById(id);
  const say = (text, error) => { const s = el('dvStatus'); s.textContent = text || ''; s.classList.toggle('dv-error', !!error); };
  const buildings = () => { try { return [...BLDGS, ...CONNS.filter((c, i, a) => a.findIndex(x => x.id === c.id) === i)].filter(b => !b.deleted).map(b => b.id).concat(['outside']); } catch { return []; } };
  const bname = id => (typeof NAMES === 'object' && NAMES[id]) || id || '';
  const fname = f => f === null || f === undefined || f === '' ? '' : (typeof floorName === 'function' ? floorName(f) : f + '층');
  const where = p => [bname(p.b), fname(p.f), p.room].filter(Boolean).join(' ') || '위치 미지정';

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
  async function act(fn) { if (busy) return; busy = true; el('printerDialog').classList.add('dv-busy'); try { await fn(); } catch (e) { say(e.message, true); } finally { busy = false; el('printerDialog').classList.remove('dv-busy'); } }

  // ---------- markup ----------
  const css = `
  #printerDialog{width:min(1100px,96vw);max-height:92vh}
  #printerDialog .dv-bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}
  #printerDialog .dv-bar input,#printerDialog .dv-bar select{padding:6px 8px}
  #printerDialog table{width:100%;border-collapse:collapse;font-size:13px}
  #printerDialog th,#printerDialog td{border-bottom:1px solid var(--line,#e2e8f0);padding:7px 6px;text-align:left;vertical-align:middle}
  #printerDialog th{background:#f5f7fb;position:sticky;top:0}
  #printerDialog .dv-scroll{max-height:46vh;overflow:auto;border:1px solid var(--line,#e2e8f0);border-radius:8px}
  #printerDialog .dv-connect{background:#2563eb;color:#fff;border:0;border-radius:6px;padding:6px 10px;text-decoration:none;white-space:nowrap;font-weight:600}
  #printerDialog fieldset{border:1px solid var(--line,#e2e8f0);border-radius:8px;margin:12px 0;padding:10px 12px}
  #printerDialog fieldset label{display:inline-grid;gap:4px;margin:4px 10px 4px 0;font-size:12px}
  #printerDialog .dv-muted{color:#78879b;font-size:12px}
  #printerDialog .dv-error{color:#b33333}
  #printerDialog.dv-busy{cursor:progress}
  #printerDialog.dv-busy button{pointer-events:none;opacity:.6}
  #printerDialog .dv-pill{display:inline-block;border-radius:10px;padding:1px 8px;font-size:11px;background:#eef2f7}
  #printerDialog textarea{width:100%;min-height:90px;font:12px monospace}`;
  document.head.insertAdjacentHTML('beforeend', `<style>${css}</style>`);

  const nav = document.createElement('button');
  nav.className = 'nav'; nav.id = 'printerNav'; nav.textContent = '⎙　프린터';
  (el('planNav') || el('cameraNav')).after(nav);

  document.body.insertAdjacentHTML('beforeend', `
  <dialog id="printerDialog"><div class="modal-title"><h2>프린터 현황</h2><button class="close" aria-label="닫기">✕</button></div>
   <p class="dv-muted">[연결하기]를 누르면 연결 파일(.cmd)이 내려받아집니다. 파일을 실행하고 권한 확인 창에서 [예]를 누르면 이 PC에 프린터가 추가됩니다.</p>
   <div class="dv-bar">
    <input id="dvSearch" type="search" placeholder="이름·모델·위치·IP 검색" aria-label="프린터 검색">
    <select id="dvBuilding" aria-label="건물 필터"><option value="">전체 건물</option></select>
    <span id="dvCount" class="dv-muted"></span>
    <span style="flex:1"></span>
    <button data-admin-only id="dvAdd">＋ 프린터 등록</button>
    <button data-admin-only id="dvScanOpen">⌕ 네트워크에서 찾기</button>
    <button data-admin-only id="dvPasteOpen">⇩ PC 정보 붙여넣기</button>
    <button data-admin-only id="dvXlsxDown">▦ 엑셀 양식 내려받기</button>
    <button data-admin-only id="dvXlsxOpen">⇧ 엑셀 올리기</button>
   </div>
   <p id="dvStatus" role="status"></p>
   <fieldset id="dvXlsx" hidden><legend>엑셀로 프린터 목록 올리기</legend>
    <p class="dv-muted">[엑셀 양식 내려받기]로 받은 파일(현재 목록이 들어 있음)을 고쳐서 올립니다. IP 주소가 같은 프린터는 엑셀 내용으로 수정되고, <b>빈 칸은 기존 값을 그대로 둡니다.</b> 엑셀에서 지운 줄의 프린터는 삭제되지 않습니다.</p>
    <input id="dvXlsxFile" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet">
    <button id="dvXlsxClose">닫기</button>
    <div id="dvXlsxOut"></div>
   </fieldset>
   <fieldset id="dvForm" hidden><legend id="dvFormTitle">프린터 등록</legend>
    <label>이름*<input id="dvName" maxlength="60" placeholder="예: 3층 교무실 흑백"></label>
    <label>모델<input id="dvModel" maxlength="120" placeholder="예: Samsung SL-M4080FX"></label>
    <label>IP 주소*<input id="dvIp" maxlength="45" placeholder="10.1.2.30"></label>
    <label>건물<select id="dvB"></select></label>
    <label>층<select id="dvF"><option value="">-</option><option value="-1">지하</option><option value="1">1층</option><option value="2">2층</option><option value="3">3층</option><option value="4">4층</option><option value="5">옥상</option><option value="0">실외</option></select></label>
    <label>실 이름<input id="dvRoom" maxlength="60" placeholder="예: 교무실"></label>
    <label class="dv-loc">지도 위치 <output id="dvLoc"></output><button type="button" id="dvPick">📍 지도에서 지정</button><button type="button" id="dvUnpick">지우기</button></label>
    <label>상태<select id="dvState"></select></label>
    <label>Windows 드라이버 이름<input id="dvDriver" maxlength="120" placeholder="예: Samsung Universal Print Driver 3"></label>
    <label>드라이버 INF 경로(선택)<input id="dvInf" maxlength="260" placeholder="\\\\서버\\drivers\\samsung\\x.inf"></label>
    <label>시리얼<input id="dvSerial" maxlength="60"></label>
    <label>MAC<input id="dvMac" maxlength="17"></label>
    <label style="display:grid;width:100%">메모<input id="dvNote" maxlength="300"></label>
    <label><span><input id="dvIpp" type="checkbox"> IPP(드라이버 없이 연결) 지원</span></label>
    <div class="dv-bar"><button class="primary" id="dvSave">저장</button><button id="dvCancel">취소</button><button id="dvDelete">삭제</button></div>
    <p class="dv-muted">드라이버 이름은 이미 연결된 PC의 [프린터 속성 → 고급 → 드라이버]에 나오는 이름 그대로 적습니다. 비워 두면 Windows 기본 IPP 드라이버로 연결을 시도합니다.</p>
   </fieldset>
   <fieldset id="dvScan" hidden><legend>네트워크에서 프린터 찾기</legend>
    <p class="dv-muted">서버 PC에서 지정한 범위의 주소에 프린터 포트(9100·631·515)와 SNMP로 모델·시리얼·토너를 확인합니다. <b>학교 정보화 담당자(또는 교육청) 승인 후 사용하세요.</b> 위치는 자동으로 알 수 없으므로 등록 뒤 직접 지정합니다.</p>
    <label>주소 범위<input id="dvTargets" size="34" placeholder="10.1.2.0/24 또는 10.1.2.10-10.1.2.80"></label>
    <label>SNMP 커뮤니티<input id="dvCommunity" size="10" value="public"></label>
    <button class="primary" id="dvScanRun">찾기 시작</button> <button id="dvScanClose">닫기</button>
    <div id="dvScanOut"></div>
   </fieldset>
   <fieldset id="dvPaste" hidden><legend>PC에 연결된 프린터 정보 가져오기</legend>
    <p class="dv-muted">네트워크 스캔 없이 모으는 방법입니다. ① 프린터가 이미 연결된 PC에서 <a id="dvCollect" href="/api/devices/collect.cmd" download>수집 파일</a>을 내려받아 실행 → ② 이 칸에 Ctrl+V → ③ [가져오기]. 드라이버 이름까지 함께 들어와 [연결하기]가 더 잘 됩니다.</p>
    <textarea id="dvPasteText" placeholder='[{"name":"교무실복사기","ip":"10.1.2.30","driver":"..."}]'></textarea>
    <div class="dv-bar"><button class="primary" id="dvPasteRun">가져오기</button><button id="dvPasteClose">닫기</button></div>
   </fieldset>
   <div class="dv-scroll"><table><thead><tr><th>이름</th><th>모델</th><th>위치</th><th>IP</th><th>상태</th><th></th></tr></thead><tbody id="dvRows"></tbody></table></div>
  </dialog>`);
  el('printerDialog').querySelector('.close').onclick = () => el('printerDialog').close();

  // ---------- list ----------
  function draw() {
    const q = el('dvSearch').value.trim().toLowerCase(), b = el('dvBuilding').value;
    const list = printers.filter(p => (!b || p.b === b) && (!q || [p.name, p.model, where(p), p.ip, p.note].join(' ').toLowerCase().includes(q)))
      .sort((x, y) => where(x).localeCompare(where(y), 'ko') || x.name.localeCompare(y.name, 'ko'));
    el('dvCount').textContent = `${list.length} / ${printers.length}대`;
    el('dvRows').innerHTML = list.length ? list.map(p => `<tr>
      <td><b>${h(p.name)}</b>${p.note ? `<br><span class="dv-muted">${h(p.note)}</span>` : ''}</td>
      <td>${h(p.model)}${p.driver ? `<br><span class="dv-muted">드라이버: ${h(p.driver)}</span>` : ''}</td>
      <td>${h(where(p))}</td><td>${p.ip ? h(p.ip) : '<span class="dv-muted" title="관리자만 볼 수 있습니다">비공개</span>'}</td><td><span class="dv-pill">${h(p.status)}</span></td>
      <td><a class="dv-connect" href="/api/devices/printers/${h(p.id)}/connect.cmd" download data-connect="${h(p.id)}">연결하기</a>
       ${typeof p.x === 'number' && window.CampusDeviceMap ? `<button data-locate="${h(p.id)}">지도</button>` : ''}
       ${admin() ? `<button data-edit="${h(p.id)}">수정</button>` : ''}</td></tr>`).join('')
      : `<tr><td colspan="6" class="dv-muted">${printers.length ? '조건에 맞는 프린터가 없습니다.' : '등록된 프린터가 없습니다. 관리자 메뉴에서 로그인한 뒤 등록하거나 찾아 주세요.'}</td></tr>`;
  }
  el('dvRows').onclick = e => {
    const c = e.target.closest('[data-connect]');
    if (c) return say('연결 파일을 내려받았습니다. 브라우저 아래쪽(또는 다운로드 폴더)에서 파일을 열고, 권한 확인 창에서 [예]를 누르세요. "흔히 다운로드되지 않는 파일" 경고가 나오면 [유지]를 누릅니다.');
    const lo = e.target.closest('[data-locate]');
    if (lo) { el('printerDialog').close(); return window.CampusDeviceMap.locate(printers.find(p => p.id === lo.dataset.locate)); }
    const ed = e.target.closest('[data-edit]');
    if (ed) openForm(printers.find(p => p.id === ed.dataset.edit));
  };
  el('dvSearch').oninput = draw; el('dvBuilding').onchange = draw;

  const changed = () => window.dispatchEvent(new Event('campus-devices-changed'));
  async function load() { const r = await api('/printers'); printers = r.printers; statuses = r.statuses; fillSelects(); draw(); }
  function fillSelects() {
    const opts = buildings().map(id => `<option value="${h(id)}">${h(bname(id))}</option>`).join('');
    const keep = el('dvBuilding').value;
    el('dvBuilding').innerHTML = '<option value="">전체 건물</option>' + opts; el('dvBuilding').value = keep;
    el('dvB').innerHTML = '<option value="">-</option>' + opts;
    el('dvState').innerHTML = statuses.map(s => `<option>${h(s)}</option>`).join('');
  }

  // ---------- form ----------
  const formFields = { name: 'dvName', model: 'dvModel', ip: 'dvIp', b: 'dvB', room: 'dvRoom', status: 'dvState', driver: 'dvDriver', driverInf: 'dvInf', serial: 'dvSerial', mac: 'dvMac', note: 'dvNote' };
  function openForm(p) {
    editing = p || null; ['dvScan', 'dvPaste', 'dvXlsx'].forEach(id => el(id).hidden = true);
    el('dvForm').hidden = false; el('dvFormTitle').textContent = p ? '프린터 수정' : '프린터 등록'; el('dvDelete').hidden = !p;
    for (const [k, id] of Object.entries(formFields)) el(id).value = p?.[k] ?? (k === 'status' ? '사용' : '');
    el('dvF').value = p?.f ?? ''; el('dvIpp').checked = !!p?.ipp; el('dvName').focus();
    loc = p && typeof p.x === 'number' ? { f: p.f, x: p.x, y: p.y, roomId: p.roomId || '' } : null; showLoc();
  }
  let loc = null;
  function showLoc() { el('dvLoc').textContent = loc ? `${fname(loc.f)} (${loc.x}, ${loc.y})` : '지정 안 됨'; el('dvUnpick').hidden = !loc; el('dvPick').hidden = !window.CampusDeviceMap; }
  el('dvUnpick').onclick = () => { loc = null; showLoc(); };
  el('dvPick').onclick = async () => {
    el('printerDialog').close();
    const r = await window.CampusDeviceMap.pick(el('dvName').value || '프린터', el('dvF').value === '' ? undefined : +el('dvF').value);
    el('printerDialog').showModal();
    if (!r) return;
    loc = { f: r.f, x: r.x, y: r.y, roomId: r.roomId || '' }; el('dvF').value = r.f; el('dvB').value = r.b;
    if (r.room) el('dvRoom').value = r.room;
    showLoc();
  };
  el('dvAdd').onclick = () => openForm();
  el('dvCancel').onclick = () => { el('dvForm').hidden = true; editing = null; };
  el('dvSave').onclick = () => act(async () => {
    const data = { ipp: el('dvIpp').checked, f: el('dvF').value === '' ? null : +el('dvF').value };
    for (const [k, id] of Object.entries(formFields)) data[k] = el(id).value.trim();
    if (loc && loc.f === data.f) Object.assign(data, { x: loc.x, y: loc.y, roomId: loc.roomId });
    else if (loc) return say('층을 바꿨다면 지도 위치도 다시 지정하거나 지우세요.', true);
    if (editing) data.id = editing.id;
    printers = (await api('/printers', data)).printers; el('dvForm').hidden = true; editing = null; draw(); changed(); say('저장했습니다.');
  });
  el('dvDelete').onclick = () => act(async () => {
    if (!editing || !confirm(`'${editing.name}' 프린터를 목록에서 삭제할까요?`)) return;
    printers = (await api('/printers/delete', { id: editing.id })).printers; el('dvForm').hidden = true; editing = null; draw(); changed(); say('삭제했습니다.');
  });

  // ---------- scan ----------
  el('dvScanOpen').onclick = () => act(async () => {
    el('dvForm').hidden = el('dvPaste').hidden = el('dvXlsx').hidden = true; el('dvScan').hidden = false;
    if (!el('dvTargets').value) {
      // 서버 PC의 대역 + 이미 등록된 프린터들의 대역(프린터는 다른 대역에 있는 경우가 많음)
      const nets = new Set((await api('/networks')).networks);
      printers.filter(p => p.ip).forEach(p => nets.add(p.ip.split('.').slice(0, 3).join('.') + '.0/24'));
      el('dvTargets').value = [...nets].join(', ');
    }
  });
  el('dvScanClose').onclick = () => { el('dvScan').hidden = true; };
  el('dvScanRun').onclick = () => act(async () => {
    say('찾는 중입니다… (/24 범위는 보통 10~30초)');
    const r = await api('/scan', { targets: el('dvTargets').value, community: el('dvCommunity').value.trim() || 'public' });
    const known = new Set(printers.map(p => p.ip));
    scanResult = r.found;
    say(`${r.scanned}개 주소 중 프린터 ${r.found.length}대를 찾았습니다.`);
    el('dvScanOut').innerHTML = r.found.length ? `<table><thead><tr><th><input type="checkbox" id="dvAll" checked aria-label="전체 선택"></th><th>IP</th><th>모델</th><th>장치 이름</th><th>시리얼</th><th>토너</th><th>방식</th><th></th></tr></thead><tbody>${
      r.found.map((f, i) => `<tr><td><input type="checkbox" data-pick="${i}" ${known.has(f.ip) ? '' : 'checked'}></td><td>${h(f.ip)}</td><td>${h(f.model) || '<span class="dv-muted">확인 안 됨</span>'}</td><td>${h(f.name)}</td><td>${h(f.serial)}</td><td>${f.toner == null ? '' : h(f.toner) + '%'}</td><td>${f.ipp ? 'IPP ' : ''}${f.ports.includes(9100) ? 'RAW ' : ''}${f.snmp ? 'SNMP' : ''}</td><td>${known.has(f.ip) ? '<span class="dv-pill">등록됨</span>' : ''}</td></tr>`).join('')
    }</tbody></table><div class="dv-bar"><button class="primary" id="dvImport">선택 항목 등록·갱신</button><span class="dv-muted">이미 등록된 프린터는 빈 칸(모델·시리얼 등)만 채웁니다.</span></div>` : '';
    if (el('dvAll')) el('dvAll').onchange = e => document.querySelectorAll('[data-pick]').forEach(c => c.checked = e.target.checked);
    if (el('dvImport')) el('dvImport').onclick = () => act(async () => {
      const items = [...document.querySelectorAll('[data-pick]:checked')].map(c => scanResult[+c.dataset.pick]).map(f => ({
        name: f.name || `${f.maker || '프린터'} ${f.ip.split('.').pop()}`, ip: f.ip, model: f.model, maker: f.maker, serial: f.serial, mac: f.mac || '', ipp: f.ipp,
        note: f.sysLocation ? '장치에 적힌 위치: ' + f.sysLocation : ''
      }));
      if (!items.length) return say('등록할 항목을 선택하세요.', true);
      const r2 = await api('/printers/import', { items }); printers = r2.printers; draw(); changed();
      say(`새로 ${r2.added}대 등록, ${r2.updated}대 갱신했습니다. 위치(건물·층·실)를 [수정]에서 지정해 주세요.`);
    });
  });

  // ---------- paste from PC ----------
  el('dvPasteOpen').onclick = () => { el('dvForm').hidden = el('dvScan').hidden = el('dvXlsx').hidden = true; el('dvPaste').hidden = false; el('dvPasteText').focus(); };
  el('dvPasteClose').onclick = () => { el('dvPaste').hidden = true; };
  el('dvPasteRun').onclick = () => act(async () => {
    let list;
    try { list = JSON.parse(el('dvPasteText').value.trim()); } catch { throw Error('붙여넣은 내용이 수집 파일의 결과가 아닙니다.'); }
    list = (Array.isArray(list) ? list : [list]).filter(x => x && x.ip && x.name);
    if (!list.length) throw Error('가져올 프린터가 없습니다.');
    const items = list.map(x => ({ name: String(x.name).slice(0, 60), ip: String(x.ip), driver: String(x.driver || '').slice(0, 120), note: x.location ? String(x.location).slice(0, 300) : (x.pc ? '수집 PC: ' + String(x.pc).slice(0, 40) : '') }));
    const r = await api('/printers/import', { items }); printers = r.printers; draw(); changed(); el('dvPasteText').value = '';
    say(`새로 ${r.added}대 등록, ${r.updated}대 갱신했습니다.` + (r.skipped.length ? ` 제외 ${r.skipped.length}대: ${r.skipped.join(" / ")}` : ""), r.skipped.length > 0);
  });

  // ---------- Excel ----------
  const COLS = [['name', '이름*', 20], ['ip', 'IP 주소*', 16], ['model', '모델', 26], ['b', '건물', 14], ['f', '층', 8], ['room', '실 이름', 16],
    ['status', '상태', 11], ['driver', '드라이버 이름', 32], ['driverInf', '드라이버 INF 경로(선택)', 36], ['serial', '시리얼', 16], ['mac', 'MAC', 18], ['note', '메모', 32]];
  const ALIASES = {
    name: ['이름', '프린터이름', '프린터명', '장비명', '기기명', 'name'], ip: ['ip주소', 'ip', '아이피', 'ipaddress'], model: ['모델', '모델명', '기종'],
    b: ['건물', '동', '건물명'], f: ['층'], room: ['실이름', '실', '설치장소', '설치위치', '위치', '장소'], status: ['상태'],
    driver: ['드라이버이름', '드라이버', '드라이버명'], driverInf: ['드라이버inf경로', '드라이버inf경로(선택)', 'inf', 'inf경로', '드라이버경로'],
    serial: ['시리얼', '시리얼번호', '일련번호', 's/n'], mac: ['mac', 'mac주소', '맥주소'], note: ['메모', '비고']
  };
  const norm = s => String(s ?? '').replace(/[\s*]/g, '').toLowerCase();
  const FLOOR_TEXT = { '-1': '지하', '0': '실외', '5': '옥상' };
  const floorText = f => f === null || f === undefined ? '' : FLOOR_TEXT[f] || f + '층';
  function parseFloor(v) {
    const s = norm(v); if (!s) return undefined;
    if (/^(지하|지하1층|b1|b1f|-1)$/.test(s)) return -1;
    if (/^(옥상|rf|5)$/.test(s)) return 5;
    if (/^(실외|외부|0)$/.test(s)) return 0;
    const m = s.match(/^([1-4])(층|f)?$/); return m ? +m[1] : null;
  }
  function parseBuilding(v) {
    const s = norm(v); if (!s) return undefined;
    const ids = buildings();
    return ids.find(id => norm(id) === s || norm(bname(id)) === s || norm(bname(id)).replace(/동$/, '') === s.replace(/동$/, '')) ?? null;
  }

  el('dvXlsxDown').onclick = () => act(async () => {
    const bnames = buildings().map(bname);
    const rows = [COLS.map(c => c[1]), ...printers.slice().sort((x, y) => where(x).localeCompare(where(y), 'ko'))
      .map(p => COLS.map(([k]) => k === 'b' ? bname(p.b) : k === 'f' ? floorText(p.f) : p[k] ?? ''))];
    const guide = [['프린터 목록 작성 안내'], [''],
      ['1. 「프린터」 시트에 한 줄에 한 대씩 적습니다. 이름과 IP 주소는 꼭 적어야 합니다.'],
      ['2. 건물·층·상태는 칸을 누르면 나오는 목록에서 고릅니다. 층은 지하, 1층~4층, 옥상, 실외로 적습니다.'],
      ['3. 드라이버 이름은 이미 연결된 PC의 [프린터 속성 → 고급 → 드라이버]에 나오는 이름을 그대로 적습니다.'],
      ['   비워 두면 Windows 기본 IPP 드라이버로 연결을 시도합니다(최근 기종은 대부분 가능).'],
      ['4. 드라이버 INF 경로(선택): 드라이버가 없는 PC에서 자동 설치할 때 쓸 공유 폴더 경로입니다. 예) \\\\서버\\drivers\\canon\\CNP60MA64.INF'],
      ['5. IP 주소가 같은 줄은 기존 프린터를 수정합니다. 빈 칸은 기존 값을 유지합니다. 목록에서 지운 줄은 삭제되지 않으니 삭제는 화면에서 하세요.'],
      ['6. 다 적었으면 「Excel 통합 문서(*.xlsx)」로 저장하고 현황판의 [엑셀 올리기]로 올립니다.'], [''],
      ['※ 프린터 IP 목록은 학교 내부 자료입니다. 외부로 보내거나 인터넷에 올리지 마세요.']];
    const res = await fetch('/api/devices/xlsx/template', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': authState.csrfToken },
      body: JSON.stringify({ sheets: [
        { name: '프린터', rows, widths: COLS.map(c => c[2]), lists: { 3: bnames, 4: ['지하', '1층', '2층', '3층', '4층', '옥상', '실외'], 6: statuses } },
        { name: '작성 안내', rows: guide, widths: [110], header: false }] })
    });
    if (!res.ok) throw Error((await res.json().catch(() => ({}))).error || '양식을 만들지 못했습니다.');
    const url = URL.createObjectURL(await res.blob()), a = document.createElement('a');
    a.href = url; a.download = `프린터_목록_${new Date().toISOString().slice(0, 10)}.xlsx`; document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    say(`엑셀 양식을 내려받았습니다(현재 ${printers.length}대 포함). 고친 뒤 [엑셀 올리기]로 올리세요.`);
  });
  el('dvXlsxOpen').onclick = () => { ['dvForm', 'dvScan', 'dvPaste'].forEach(id => el(id).hidden = true); el('dvXlsx').hidden = false; el('dvXlsxOut').innerHTML = ''; el('dvXlsxFile').value = ''; };
  el('dvXlsxClose').onclick = () => { el('dvXlsx').hidden = true; };
  el('dvXlsxFile').onchange = () => act(async () => {
    const file = el('dvXlsxFile').files[0]; if (!file) return;
    if (file.size > 5 * 1024 * 1024) throw Error('엑셀 파일은 5MB 이하만 올릴 수 있습니다.');
    const b64 = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = () => no(Error('파일을 읽지 못했습니다.')); r.readAsDataURL(file); });
    const rows = (await api('/xlsx/parse', { file: b64 })).rows;
    // 머리글 줄 찾기(처음 10줄 안에서 '이름'과 'IP'가 있는 줄) → 열 이름으로 위치를 맞춤
    const hi = rows.slice(0, 10).findIndex(r => r.some(c => ALIASES.name.includes(norm(c))) && r.some(c => ALIASES.ip.includes(norm(c))));
    if (hi < 0) throw Error('머리글 줄(이름, IP 주소)을 찾지 못했습니다. 내려받은 양식을 사용하세요.');
    const map = {};
    rows[hi].forEach((c, i) => { const k = Object.keys(ALIASES).find(k => ALIASES[k].includes(norm(c))); if (k && !(k in map)) map[k] = i; });
    const byIp = new Map(printers.map(p => [p.ip, p])), seen = new Set(), checked = [];
    rows.slice(hi + 1).forEach((r, n) => {
      const get = k => map[k] === undefined ? '' : String(r[map[k]] ?? '').trim();
      if (Object.keys(map).every(k => !get(k))) return;            // 빈 줄
      const item = {}, warn = [], line = hi + n + 2;
      for (const k of ['name', 'ip', 'model', 'room', 'status', 'driver', 'driverInf', 'serial', 'mac', 'note']) { const v = get(k); if (v) item[k] = v; }
      const b = parseBuilding(get('b')); if (b) item.b = b; else if (b === null) warn.push(`건물 '${get('b')}'을(를) 찾지 못해 비워 둠`);
      const f = parseFloor(get('f')); if (f !== undefined && f !== null) item.f = f; else if (f === null) warn.push(`층 '${get('f')}'을(를) 알 수 없어 비워 둠`);
      if (item.status && !statuses.includes(item.status)) { warn.push(`상태 '${item.status}' 대신 기존 값 유지`); delete item.status; }
      let error = '';
      if (!item.name) error = '이름이 비어 있음';
      else if (!/^\d{1,3}(\.\d{1,3}){3}$/.test(item.ip || '') || item.ip.split('.').some(x => +x > 255)) error = `IP 주소 '${item.ip || ''}'이(가) 올바르지 않음`;
      else if (seen.has(item.ip)) error = '엑셀 안에서 IP 주소가 중복됨';
      if (item.ip) seen.add(item.ip);
      checked.push({ line, item, warn, error, kind: error ? '오류' : byIp.has(item.ip) ? '수정' : '신규' });
    });
    if (!checked.length) throw Error('엑셀에 프린터 줄이 없습니다.');
    const good = checked.filter(c => !c.error), cnt = k => checked.filter(c => c.kind === k).length;
    el('dvXlsxOut').innerHTML = `<p>신규 <b>${cnt('신규')}</b>대 · 수정 <b>${cnt('수정')}</b>대 · 오류 <b class="${cnt('오류') ? 'dv-error' : ''}">${cnt('오류')}</b>줄 (오류 줄은 제외하고 반영합니다)</p>
     <div class="dv-scroll" style="max-height:30vh"><table><thead><tr><th>줄</th><th>구분</th><th>이름</th><th>IP</th><th>위치</th><th>확인</th></tr></thead><tbody>${
      checked.map(c => `<tr><td>${c.line}</td><td>${c.kind === '오류' ? '<span class="dv-error">오류</span>' : h(c.kind)}</td><td>${h(c.item.name)}</td><td>${h(c.item.ip)}</td><td>${h([bname(c.item.b), floorText(c.item.f), c.item.room].filter(Boolean).join(' '))}</td><td class="${c.error ? 'dv-error' : 'dv-muted'}">${h(c.error || c.warn.join(', '))}</td></tr>`).join('')
    }</tbody></table></div>
     <div class="dv-bar"><button class="primary" id="dvXlsxApply" ${good.length ? '' : 'disabled'}>${good.length}대 반영하기</button></div>`;
    el('dvXlsxApply').onclick = () => act(async () => {
      const r = await api('/printers/import', { items: good.map(c => c.item), mode: 'overwrite' });
      printers = r.printers; draw(); changed(); el('dvXlsx').hidden = true;
      say(`엑셀을 반영했습니다. 새로 ${r.added}대, 수정 ${r.updated}대` + (r.skipped.length ? `, 제외 ${r.skipped.length}대: ${r.skipped.join(' / ')}` : '.'), r.skipped.length > 0);
    });
  });

  nav.onclick = () => { el('printerDialog').showModal(); say(''); act(load); };
  window.CampusPrinters = { open: id => { el('printerDialog').showModal(); say(''); act(async () => { await load(); const p = printers.find(p => p.id === id); if (p) openForm(p); }); } };
})();
