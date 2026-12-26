'use strict';
// 화면 틀: 왼쪽 메뉴 묶음·아이콘, 기능 화면 전환, 새 화면이 함께 쓰는 작은 도구(규약은 docs/UI-GUIDE.md).
// 예전에는 시간표·프린터 같은 큰 기능이 지도 위에 창으로 떴습니다. 이제 그 창을 본문 자리에 그대로 펼칩니다.
// 각 기능의 코드는 여전히 showModal()·close()를 부르고, 여기서 그 두 동작만 「화면 열기·닫기」로 바꿉니다.
(function () {
  const el = id => document.getElementById(id);
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const body = document.body;

  // 주소(#이름) → [창, 메뉴 단추]
  const SCREENS = {
    reminders: ['rmDialog', 'remindersNav'], training: ['trDialog', 'trainingNav'], collect: ['clDialog', 'collectNav'], timetable: ['ttDialog', 'timetableNav'], hours: ['hoursDialog', 'hoursNav'], minimum: ['mnDialog', 'minimumNav'], maker: ['makerDialog', 'makerNav'], proctor: ['pxDialog', 'proctorNav'], duties: ['duDialog', 'dutiesNav'],
    staff: ['staffDialog', 'staffNav'], plan: ['plan', 'planNav'], printers: ['printerDialog', 'printerNav'], assets: ['assetDialog', 'assetNav'],
    start: ['startDialog', 'startNav'], sources: ['sources', 'sourceNav'], settings: ['settingsDialog', 'settingsNav'],
  };
  const GROUPS = [
    ['', ['homeNav']],
    ['내 업무', ['remindersNav', 'trainingNav', 'collectNav', 'timetableNav', 'hoursNav', 'minimumNav', 'makerNav', 'proctorNav', 'dutiesNav']],
    ['학교', ['staffNav', 'sceneNav', 'planNav']],
    ['기기', ['printerNav', 'assetNav', 'cameraNav']],
    ['관리', ['startNav', 'adminNav', 'settingsNav', 'sourceNav']],
  ];
  const LABELS = { homeNav: '홈', sceneNav: '학교 지도', planNav: '학교 도면 원본', sourceNav: '자료 기준', cameraNav: 'CCTV 목록', adminNav: '관리 화면', settingsNav: '학교 설정',
    staffNav: '학교 생활 안내', printerNav: '프린터', assetNav: '정보화기기', timetableNav: '시간표' };
  const ICONS = {
    homeNav: '<path d="M4 11l8-7 8 7v9h-5v-6H9v6H4z"/>',
    remindersNav: '<path d="M6 16V11a6 6 0 0112 0v5l2 2H4zM10 21h4"/>',
    trainingNav: '<path d="M6 3h9l4 4v14H6zM9 13l2 2 4-4"/>',
    collectNav: '<path d="M4 13v7h16v-7M4 13h5l1 3h4l1-3h5M12 3v8M8.500 7.500L12 11l3.500-3.500"/>',
    timetableNav: '<path d="M4 5h16v15H4zM4 10h16M9 10v10M15 10v10M8 3v4M16 3v4"/>',
    hoursNav: '<path d="M4 20V4M4 20h16M8 16v-5M12.500 16V7M17 16v-8"/>',
    minimumNav: '<path d="M4 4h16v16H4zM8 12l3 3 5-6"/>',
    makerNav: '<path d="M4 5h7v6H4zM13 5h7v6h-7zM4 13h7v6H4zM16.500 13v6M13.500 16h6"/>',
    dutiesNav: '<path d="M5 5h14v15H5zM5 10h14M9 3v4M15 3v4"/><path d="M9 14h3l3 3"/>',
    proctorNav: '<path d="M4 5h16v11H4zM4 10h16M12 5v11"/><path d="M8 20l2 2 4-4"/>',
    staffNav: '<path d="M5 4h11l3 3v13H5zM9 10h6M9 14h6"/>',
    sceneNav: '<path d="M4 7l5-2 6 2 5-2v12l-5 2-6-2-5 2zM9 5v12M15 7v12"/>',
    planNav: '<path d="M4 4h16v16H4zM4 13h8M12 4v16M12 9h8"/>',
    printerNav: '<path d="M7 9V4h10v5M7 17H4V9h16v8h-3M7 14h10v6H7z"/>',
    assetNav: '<path d="M5 5h14v10H5zM3 19h18"/>',
    cameraNav: '<path d="M4 8h11v8H4zM15 11l5-3v8l-5-3"/>',
    startNav: '<path d="M6 21V4M6 4h11l-2 4 2 4H6"/>',
    adminNav: '<path d="M5 12l4 4L19 6"/>',
    settingsNav: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    sourceNav: '<circle cx="12" cy="12" r="8"/><path d="M12 11v5M12 8v.1"/>',
  };
  const icon = id => ICONS[id] ? `<svg class="ui-icon" viewBox="0 0 24 24" aria-hidden="true">${ICONS[id]}</svg>` : '';

  // ---------------------------------------------------------------- 메뉴
  const badges = {};
  function label(id, text) {
    const b = el(id); if (!b) return;
    if (text) LABELS[id] = text;
    const n = badges[id];
    b.innerHTML = `${icon(id)}<span class="ui-label">${h(LABELS[id] || b.textContent)}</span>${n?.count ? `<span class="ui-count" title="${h(n.tip)}">${n.count}</span>` : ''}`;
  }
  // 확인할 것이 있을 때 메뉴 오른쪽에 붙는 숫자입니다.
  function badge(id, count, tip) {
    if (badges[id]?.count === count && badges[id]?.tip === tip) return;
    badges[id] = { count, tip }; if (ready) label(id);
  }
  function groupMenu() {
    const side = document.querySelector('.sidebar');
    side.querySelector('.nav-title')?.remove();
    side.querySelectorAll(':scope > .section-title').forEach(x => x.remove());
    const box = document.createElement('nav'); box.className = 'ui-menu'; box.setAttribute('aria-label', '메뉴');
    GROUPS.forEach(([title, ids]) => {
      const g = document.createElement('div'); g.className = 'ui-group';
      if (title) g.innerHTML = `<p class="ui-group-title">${title}</p>`;
      ids.map(el).filter(Boolean).forEach(b => g.append(b));
      if (g.querySelector('.nav')) box.append(g);
    });
    side.prepend(box);
    // 휴대폰에서는 메뉴가 한 줄로 흐르므로, 전체를 한눈에 펼치는 단추를 앞에 둡니다.
    const all = document.createElement('button'); all.type = 'button'; all.id = 'navAll'; all.textContent = '전체 메뉴'; all.setAttribute('aria-expanded', 'false');
    const spread = on => { side.classList.toggle('nav-open', on); all.setAttribute('aria-expanded', String(on)); all.textContent = on ? '메뉴 접기' : '전체 메뉴'; };
    all.onclick = () => spread(!side.classList.contains('nav-open'));
    box.addEventListener('click', e => { if (e.target.closest('.nav')) { spread(false); reveal(); } });
    side.prepend(all);
    Object.keys(LABELS).forEach(id => label(id));          // 문서에 붙은 뒤라야 단추를 찾을 수 있습니다
  }
  // 한 줄로 흐르는 메뉴(휴대폰)에서 지금 화면의 단추가 보이게 밉니다.
  function reveal() {
    const b = document.querySelector('.ui-menu .nav.active'), box = b?.closest('.ui-menu');
    if (box && box.scrollWidth > box.clientWidth) box.scrollLeft += b.getBoundingClientRect().left - box.getBoundingClientRect().left - (box.clientWidth - b.offsetWidth) / 2;
  }
  // 쓰는 메뉴가 하나도 없는 묶음은 제목까지 숨깁니다.
  function tidy() {
    document.querySelectorAll('.ui-group').forEach(g => {
      g.hidden = false;
      g.hidden = ![...g.querySelectorAll('.nav')].some(b => getComputedStyle(b).display !== 'none');
    });
  }

  // ---------------------------------------------------------------- 기능 화면
  let current = '', ready = false, pending = '';
  const native = HTMLDialogElement.prototype;
  const dialog = name => el(SCREENS[name][0]);
  function mark() {
    const id = current ? SCREENS[current][1] : '';
    if (!id) return window.CampusHome?.mark();
    document.querySelectorAll('.sidebar .nav').forEach(b => b.classList.toggle('active', b.id === id)); reveal();
  }
  function enter(name) {
    const was = current; current = name;
    if (was && was !== name) native.close.call(dialog(was));
    body.classList.add('ui-screen-on');
    const d = dialog(name);
    if (!d.open) {
      native.show.call(d); window.scrollTo(0, 0);
      // 손가락으로 쓰는 기기에서는 브라우저가 첫 칸을 골라 자판을 올리지 않게 합니다.
      if (matchMedia('(pointer:coarse)').matches && d.contains(document.activeElement)) document.activeElement.blur();
    }
    if (location.hash !== '#' + name) window.history.pushState(null, '', '#' + name);
    mark();
  }
  // 홈·지도·관리 화면으로 갈 때 열린 기능 화면을 접습니다.
  function leave() {
    const was = current; current = '';
    body.classList.remove('ui-screen-on');
    if (was && dialog(was).open) native.close.call(dialog(was));
  }
  function adopt(name) {
    const d = dialog(name); if (!d) return;
    d.classList.add('ui-screen'); d.setAttribute('role', 'region');
    document.querySelector('main > footer').before(d);
    d.showModal = d.show = () => enter(name);
    // 기능이 스스로 창을 닫으면(예: 프린터 위치를 지도에서 보기) 그 아래 있던 화면으로 돌아갑니다.
    d.addEventListener('close', () => { if (current === name && !d.open) window.CampusHome?.show(window.CampusHome.view()); });
  }
  function go(name) {
    if (!ready) { pending = name; return; }
    if (current === name) return;
    const b = el(SCREENS[name][1]);
    if (b && getComputedStyle(b).display !== 'none') b.click(); else window.CampusHome?.show('home');
  }

  // ---------------------------------------------------------------- 새 화면이 함께 쓰는 것
  // 메뉴 단추와 빈 화면을 만듭니다. 머리에는 제목·한 줄 설명·오른쪽 단추 자리가 있습니다.
  function addScreen(name, title, lead, open) {
    const [id, navId] = SCREENS[name];
    LABELS[navId] = title;
    const nav = document.createElement('button');
    nav.className = 'nav'; nav.id = navId; nav.textContent = title; nav.onclick = open;
    el('sceneNav').after(nav);
    body.insertAdjacentHTML('beforeend', `<dialog id="${id}" aria-label="${h(title)}"><div class="ui-head"><div><h1>${h(title)}</h1>${lead ? `<p>${lead}</p>` : ''}</div><div class="ui-actions"></div></div>
      <p class="ui-status" role="status"></p><div class="ui-body"></div></dialog>`);
    const d = el(id);
    const say = (text, bad) => { const s = d.querySelector('.ui-status'); s.textContent = text || ''; s.classList.toggle('bad', !!bad); };
    let busy = false;
    // 한 번에 한 가지 요청만 보내고, 실패하면 화면 위쪽에 까닭을 보여 줍니다.
    const act = async fn => {
      if (busy) return; busy = true; d.classList.add('ui-busy'); say('');
      try { return await fn(); } catch (e) { say(e.message, true); } finally { busy = false; d.classList.remove('ui-busy'); }
    };
    return { dialog: d, actions: d.querySelector('.ui-actions'), body: d.querySelector('.ui-body'), say, act, isOpen: () => d.open };
  }
  const call = (url, data) => window.CampusTimetable.call(url, data);
  const isAdmin = () => typeof authState !== 'undefined' && !!authState.authenticated;
  function readFile(file) {
    return new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = () => no(Error('파일을 읽을 수 없습니다.')); r.readAsDataURL(file); });
  }

  // ---------------------------------------------------------------- 파일 끌어다 놓기
  // 파일을 올리는 곳은 모두 .ui-drop 상자에 <input type="file">을 넣습니다. 끌어다 놓으면 [파일 선택]으로 고른 것과 똑같이 처리됩니다.
  const DROP = '.ui-drop';
  const withFiles = e => [...(e.dataTransfer?.types || [])].includes('Files');
  // 창이 떠 있으면 그 창 안의 상자만 받습니다.
  const dropZones = () => {
    const top = [...document.querySelectorAll('dialog:modal')].pop() || document;
    return [...top.querySelectorAll(DROP)].filter(z => z.getClientRects().length && z.querySelector('input[type=file]:not(:disabled)'));
  };
  const zoneAt = e => { const all = dropZones(), z = e.target.closest?.(DROP); return all.includes(z) ? z : all.length === 1 ? all[0] : null; };
  const accepts = (file, accept) => !accept || accept.split(',').map(s => s.trim().toLowerCase()).some(a => (a[0] === '.' ? file.name.toLowerCase().endsWith(a) : a.endsWith('/*') ? file.type.startsWith(a.slice(0, -1)) : file.type === a));
  let dragEnd = 0;
  const dropPaint = on => document.querySelectorAll(DROP).forEach(z => { z.classList.toggle('ready', !!on && on.all.includes(z)); z.classList.toggle('over', !!on && on.zone === z); });
  window.addEventListener('dragover', e => {
    if (!withFiles(e)) return;
    e.preventDefault();                       // 받지 않는 곳에 놓아도 브라우저가 그 파일을 열어 화면을 떠나지 않게
    const zone = zoneAt(e); e.dataTransfer.dropEffect = zone ? 'copy' : 'none';
    dropPaint({ all: dropZones(), zone }); clearTimeout(dragEnd); dragEnd = setTimeout(dropPaint, 300);
  });
  window.addEventListener('drop', e => {
    if (!withFiles(e)) return;
    e.preventDefault(); clearTimeout(dragEnd); dropPaint();
    const zone = zoneAt(e), files = e.dataTransfer.files; if (!zone) return;
    const input = zone.querySelector('input[type=file]');
    if (files.length !== 1) return toast('파일을 하나씩 놓아 주세요.');
    if (!accepts(files[0], input.accept)) return toast(`여기에는 ${zone.dataset.kind} 파일만 올릴 수 있습니다: ${files[0].name}`);
    input.files = files;
    input.dispatchEvent(new Event('change', { bubbles: true }));
  });

  // 등록 칸은 <form>이 아니라 Enter가 듣지 않았습니다. 한글을 조합하는 중의 Enter는 글자를 맺는 것이라 저장하지 않습니다.
  document.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.isComposing || e.repeat || !e.target.matches?.('input:not([type=checkbox],[type=file],[type=button])')) return;
    e.target.closest('#stForm,#asForm,#dvForm')?.querySelector('#stSave,#asSave,#dvSave')?.click();
  });

  // 학교망 주소(http)에서는 navigator.clipboard를 쓸 수 없어 안 보이는 칸으로 복사합니다. 되었는지를 돌려줍니다.
  async function copy(text) {
    const t = Object.assign(document.createElement('textarea'), { value: text }), back = document.activeElement;
    t.style.cssText = 'position:fixed;top:0;left:0;opacity:0';
    (document.querySelector('dialog:modal') || document.body).append(t); t.select();
    let ok = false; try { ok = document.execCommand('copy'); } catch { /* 아래에서 알림 */ }
    t.remove(); back?.focus?.({ preventScroll: true });
    return ok;
  }
  window.CampusUI = { copy, h, el, icon, badge, tidy, addScreen, call, isAdmin, readFile, has: name => name in SCREENS, go, leave, mark, current: () => current, reveal };

  document.addEventListener('DOMContentLoaded', () => {
    groupMenu();
    Object.keys(SCREENS).forEach(adopt);
    ready = true;
    tidy(); mark();
    // 로그인·사용할 기능에 따라 body 표시가 바뀌면 메뉴 묶음을 다시 맞춥니다.
    let seen = body.className;
    new MutationObserver(() => { const now = body.className; if (now !== seen) { seen = now; tidy(); } }).observe(body, { attributes: true, attributeFilter: ['class'] });
    if (pending) setTimeout(() => go(pending), 700);     // 관리자 확인과 사용할 기능을 먼저 받습니다
  });
})();
