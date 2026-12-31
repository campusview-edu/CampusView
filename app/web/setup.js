'use strict';
// 버전 표시와 「학교 시작하기」.
// - 모든 화면 왼쪽 아래와 맨 아래 줄에 설치된 버전을 보여 줍니다(로그인 없이도).
// - 관리자가 아직 없으면 홈 맨 위에서 관리자 계정 만들기를 안내합니다.
// - 「학교 시작하기」 화면은 빈 학교를 채우는 순서를 한 단계씩 보여 줍니다. 단계마다 왜 하는지, 어떤 파일이 필요한지, 어디서 받는지,
//   가상 학교로 채운 예시 파일을 함께 둡니다. 자료가 들어오면 서버가 끝난 단계로 알아봅니다(app/server/setup.py).
// - 단계에서 다른 화면으로 넘어가면 아래쪽에 돌아오는 줄을 띄웁니다.
(function () {
  const el = id => document.getElementById(id);
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const auth = () => (typeof authState !== 'undefined' ? authState : {});
  const api = (path, body) => window.CampusAPI.request(path, body ? { method: 'POST', headers: { 'X-CSRF-Token': auth().csrfToken }, body: JSON.stringify(body) } : {});
  const featureOn = f => (window.CampusHome?.features?.()[f] ?? 'on') !== 'off';
  const settings = name => window.CampusHome?.openSettings?.(name);

  // ---------------------------------------------------------------- 버전
  document.head.insertAdjacentHTML('beforeend', `<style>
  .app-ver{margin:10px 0 0;font-size:12px;color:var(--muted)}.app-ver b{color:#334155;font-weight:600}
  </style>`);
  let version = null;
  async function loadVersion() {
    try {
      const v = await window.CampusAPI.request('/api/version');
      version = v.version || '개발용';
    } catch { version = null; }
    const text = version ? `CampusView ${version}` : 'CampusView';
    const side = document.querySelector('.sidebar-bottom');
    if (side) {
      if (!el('appVersion')) side.insertAdjacentHTML('beforeend', '<p class="app-ver" id="appVersion"></p>');
      el('appVersion').innerHTML = `버전 <b>${h(version || '확인 못 함')}</b>`;
    }
    const foot = document.querySelector('main>footer');
    if (foot && foot.firstChild && foot.firstChild.nodeType === 3) foot.firstChild.textContent = text + ' ';
    const admin = el('adminTitle');
    if (admin && !el('adminVersion')) admin.insertAdjacentHTML('afterend', '<small id="adminVersion" style="color:var(--muted);margin-left:8px"></small>');
    if (el('adminVersion')) el('adminVersion').textContent = version ? `CampusView ${version}` : '';
  }

  // ---------------------------------------------------------------- 단계
  const go = name => () => window.CampusUI.go(name);
  // 화면을 연 뒤, 이 단계에서 쓸 칸이 나타나면 그곳까지 내려가 짚어 줍니다.
  const spot = (fn, id) => () => {
    fn(); let n = 0;
    const t = setInterval(() => { const x = el(id); if (x && x.getClientRects().length) { clearInterval(t); (x.closest('fieldset,.tt-box') || x).scrollIntoView({ block: 'center' }); x.focus({ preventScroll: true }); } else if (++n > 20) clearInterval(t); }, 150);
  };
  const SAMPLE = '/samples/';
  // t 제목, why 하는 까닭, need [준비할 것, 어디서 받는지], sample 예시 파일, blank 빈 양식, open [단추 글, 여는 일], tip 덧붙일 말
  const STEPS = {
    admin: { t: '관리자 계정', why: '학교 설정과 자료 올리기는 관리자만 할 수 있습니다.' },
    brand: { t: '학교 이름과 교표', why: '화면 위쪽, 로그인 창, 지도 아래, 인쇄물에 쓰입니다.', need: [['학교 이름', '예: ○○고등학교'], ['교표 그림(없어도 됨)', '학교 누리집이나 공문 양식에 쓰는 PNG·JPG, 2MB까지']],
      open: ['학교 이름 정하기', () => settings('brand')] },
    features: { t: '사용할 기능', why: '쓰지 않을 기능을 끄면 모든 선생님 메뉴에서 빠집니다. 뒤에 나오는 단계도 줄어듭니다.', need: [['정할 것', '시간표·프린터·정보화기기를 여기서 관리할지, CCTV 위치를 누가 볼지']],
      open: ['사용할 기능 고르기', () => settings('features')], mark: true },
    map: { t: '학교 지도', why: '건물과 교실이 있어야 자리, 프린터, 기기를 지도에 놓을 수 있습니다. 나중에 해도 다른 기능은 쓸 수 있습니다.',
      need: [['층별 안내도나 피난 안내도', '행정실이나 시설 담당 선생님께 있는 PDF 또는 그림'], ['건물마다 층수와 교실 이름', '안내도에 다 있으면 따로 적지 않아도 됩니다']],
      open: ['지도 직접 그리기', () => window.CampusHome.editOn('editLayout')],
      ai: ['도면 그림이 있다면 AI로 초안을 만드는 편이 빠릅니다', '이 프로그램은 그림에서 교실을 스스로 읽지 못합니다. 도면 화면에서 요청 글을 복사해 쓰시던 제미나이·GPT·클로드에 도면과 함께 붙여 넣고, 받은 답을 도로 붙여 넣으면 건물과 교실 초안이 됩니다. API 키를 넣으면 이 화면에서 바로 할 수도 있습니다.', 'AI로 초안 만들기', () => el('planNav').click()] },
    staff: { t: '교직원 명렬', why: '명렬이 있어야 선생님이 로그인하고, 시간표의 이름이 사람과 이어지고, 부서별로 권한을 줄 수 있습니다.',
      need: [['교직원 명렬 엑셀', '교무실에서 쓰는 명렬을 그대로 쓰면 됩니다. 첫 줄에 「이름」이 있고, 부서·직위·담당과목·담임 열이 있으면 더 좋습니다']],
      sample: ['staff.xlsx', '예시 명렬'], blank: ['/api/staff/admin/template.xlsx', '빈 양식'], open: ['명렬 올리기', spot(() => window.CampusStaff.open('admin'), 'stXlsx')], tip: '휴대전화와 생년월일은 서버에서 암호화합니다. 비워 두어도 됩니다.' },
    password: { t: '첫 비밀번호', why: '모든 선생님께 같은 첫 비밀번호 하나만 알려 주면 됩니다. 처음 로그인할 때 각자 자기 비밀번호로 바꾸고, 관리자가 승인할 일은 없습니다.', need: [['8자 이상 비밀번호', '이 단계에서 정합니다']],
      open: ['첫 비밀번호 정하기', spot(() => window.CampusStaff.open('admin'), 'stInitial')] },
    classes: { t: '학년과 학급', why: '학급 수와 학생 수는 학교 현황과 시간표 확인에 쓰입니다.', need: [['학년별 학급 수', '학생 수는 비워 두어도 됩니다']], open: ['학년·학급 적기', () => window.CampusStaff.open('school')] },
    timetable: { t: '시간표', why: '확정하면 선생님마다 오늘 수업이 보이고, 수업 교체를 요청할 수 있습니다.',
      need: [['NEIS 시간표 엑셀', 'NEIS에서 학급별이나 교사별 시간표를 엑셀로 내려받습니다. .xls로 받아지면 엑셀에서 .xlsx로 다시 저장합니다']],
      sample: ['timetable.xlsx', '예시 시간표'], open: ['시간표 올리기', spot(() => window.CampusTimetable.open('manage'), 'ttFile')], tip: '아직 시간표가 없다면 「시간표 만들기」에서 편제표와 시수표로 새로 짤 수 있습니다.', more: ['시간표 만들기', go('maker')] },
    calendar: { t: '학사일정', why: '홈에 다가오는 일정이 보이고, 시험이나 방학이 가까워지면 담당 선생님께 알립니다.', need: [['NEIS 학사일정', '학교를 찾아 이으면 가져옵니다(인터넷이 될 때). 인증키가 없어도 조금씩은 됩니다'], ['또는 직접 적기', '학교 생활 안내의 일정에서 한 건씩 추가']],
      open: ['NEIS에서 가져오기', () => settings('alerts')], more: ['직접 적기', () => window.CampusStaff.open('calendar')] },
    devices: { t: '프린터와 정보화기기', why: '선생님은 가까운 프린터를 찾아 연결하고, 담당자는 고장과 위치를 한눈에 봅니다.',
      need: [['정보화기기 관리대장 엑셀', '정보부에서 쓰는 관리대장을 그대로 올립니다. 품명 열은 꼭 있어야 합니다'], ['프린터 IP 주소', '시계 옆 CampusView 아이콘에서 [다른 PC에서 접속 허용]을 켠 서버에서는 저절로 찾을 수도 있습니다']],
      sample: ['assets.xlsx', '예시 관리대장'], open: ['관리대장 올리기', () => { el('assetNav').click(); el('asXlsxOpen').click(); el('asXlsx').scrollIntoView({ block: 'center' }); }], more: ['프린터 등록', () => el('printerNav').click()], tip: '선생님 PC는 알림 프로그램에서 [이 PC 등록]을 누르면 저절로 쌓입니다.' },
    grants: { t: '일 나누기', why: '시간표 확정, 시간표 만들기, CCTV 위치 보기를 부장교사·부서·한 사람에게 맡깁니다. 관리자 비밀번호를 나눠 쓰지 않아도 됩니다.', need: [['정할 것', '시간표를 맡은 선생님이 누구인지']],
      open: ['권한 정하기', () => window.CampusGrants.open()] },
    lock: { t: '조회 비밀번호', why: '학생이 쓰는 와이파이에서도 주소를 알면 열 수 있습니다. 켜 두면 로그인하거나 조회 비밀번호를 아는 사람만 봅니다.', need: [['8자 이상 비밀번호', '관리자 비밀번호와 다르게 정합니다']], open: ['조회 비밀번호 정하기', () => settings('lock')] },
    lan: { t: '학교망에서 열기', why: '' },
    notice: { t: '선생님께 알리기', why: '아래 글을 메신저나 협의회 자료에 붙여 넣으세요.', mark: true },
  };
  // 해마다 다시 하는 일. 단계 수에는 넣지 않습니다. k 이 단계를 쓰는 학교에서만, t 제목, d 설명, b 단추 글(없으면 「열기」), go 여는 일
  const YEAR = [
    { k: 'staff', t: '명렬 바꾸기', d: '새 명렬을 올리면 부서가 바뀐 분, 새로 온 분, 파일에 없는 분을 나눠 보여 줍니다. 떠나는 분은 날짜를 적어 두면 그날까지 로그인할 수 있고 그날 저절로 빠집니다. 부서와 담임은 올린 날 바로 바뀝니다.', go: STEPS.staff.open[1] },
    { k: 'staff', y: false, t: '업무분장', d: '[다음 업무분장]에 새 표를 올려 바뀐 것만 확인하거나, 떠난 분의 업무를 모아 새 담당자로 바꿉니다. 인수인계 장이 함께 갑니다.', go: () => window.CampusStaff.open('duties') },
    { k: 'password', t: '새로 온 분께 첫 비밀번호', d: '첫 비밀번호는 새로 온 분만 씁니다. 계시던 분은 쓰던 비밀번호 그대로입니다.', go: STEPS.password.open[1] },
    { k: 'classes', t: '학년과 학급', d: '학급 수와 학생 수를 고칩니다.', go: STEPS.classes.open[1] },
    { k: 'calendar', t: '학사일정', d: 'NEIS에서 새 학년도 일정을 가져옵니다.', go: STEPS.calendar.open[1] },
    { k: 'staff', y: false, t: '새 학년 안내', d: '첫 주 체크리스트에 준비 주간 일정과 담임·새로 온 분의 할 일을, 「올해 연수」에 받을 연수와 기한을 적습니다. 안내 책자로 인쇄해 새로 온 분께 드릴 수 있습니다.', go: () => window.CampusStaff.open('onboarding') },
    { k: 'timetable', t: '시간표', d: '명렬을 먼저 바꾼 뒤 새 시간표를 올려야 이름이 사람과 이어집니다. 미리 올려 기준일을 새 학년 첫날로 두면 예약되고, 그날 저절로 바뀝니다. 그때까지는 지금 시간표를 씁니다.', go: STEPS.timetable.open[1] },
    { k: 'grants', t: '일 나누기', d: '시간표와 고장 접수를 맡은 분이 바뀌었는지 봅니다. 부서로 준 권한은 부서를 옮긴 분에게서 저절로 빠지고, 부서 이름이 바뀌면 새 이름으로 다시 줘야 합니다.', go: STEPS.grants.open[1] },
  ];
  STEPS.newyear = { t: '새 학년 준비' };
  const GROUPS = [['기본', ['admin', 'brand', 'features']], ['학교 자료', ['map', 'staff', 'password', 'classes', 'timetable', 'calendar', 'devices']], ['함께 쓰기', ['grants', 'lock', 'lan', 'notice']]];
  const trial = () => window.CampusTrial.on;
  let info = null, at = '';
  const keys = () => info.steps.filter(k => !info.features[k] || featureOn(info.features[k]));
  const next = after => { const all = keys(), i = all.indexOf(after), open = k => !info.done[k] && !info.later[k]; return all.slice(i + 1).find(open) || all.find(open) || ''; };
  const progress = () => { const all = keys(); return [all.filter(k => info.done[k]).length, all.length]; };
  const isLocal = () => {
    const s = String(location.hostname || '').toLowerCase().replace(/^\[|\]$/g, '').replace(/\.$/, '');
    return !s || s === 'localhost' || s.endsWith('.localhost') || s === '::1' || s === '0.0.0.0' || /^127(?:\.\d{1,3}){3}$/.test(s);
  };
  const address = () => (isLocal() ? `http://서버 컴퓨터의 IP 주소:${info.port}` : location.origin);

  const screen = window.CampusUI.addScreen('start', '학교 시작하기', '빈 학교를 채우는 순서입니다. 한 단계씩 하고, 급하지 않은 것은 나중으로 미뤄도 됩니다.', () => { screen.dialog.showModal(); load(); });
  el('startNav').dataset.adminOnly = '';
  screen.body.classList.add('su');
  function lanText() {
    return info.auto.lan
      ? `지금 다른 PC에서도 접속할 수 있게 켜져 있습니다. 다른 PC에서는 ${address()} 로 엽니다.`
      : `지금은 이 컴퓨터에서만 열립니다. 화면 오른쪽 아래 시계 옆 CampusView 아이콘을 눌러 [다른 PC에서 접속 허용]을 켜면 다른 PC에서도 열립니다(한 번 켜면 다음부터도 기억합니다).`;
  }
  const noticeText = () => {
    const name = document.title.replace(/ 현황판$/, '');
    return `[${name} 현황판 안내]\n1. 학교 PC의 브라우저(Edge 등)에서 ${address()} 를 엽니다.\n2. 주소창에 「주의 요함」/「안전하지 않음」이 보여도 학교 안 서버가 http 주소라서 나오는 표시입니다. 「이 사이트는 보안 연결을 지원하지 않습니다」 화면이 나오면 [사이트 계속 방문] 같은 단추를 누릅니다.\n3. 「교직원」에 이름과 첫 비밀번호(따로 안내)를 넣고, 앞으로 쓸 내 비밀번호(8자 이상)를 정하면 끝입니다.\n4. 알림 프로그램(CampusTray.exe)을 받을 때 Edge 경고가 뜨면 경고 옆 … 메뉴에서 [유지], 처음 실행할 때 「Windows의 PC 보호」가 뜨면 [추가 정보] › [실행]을 누릅니다.\n※ 브라우저 버전마다 문구가 다를 수 있습니다. 반드시 학교에서 알려 준 주소일 때만 진행하세요.`;
  };
  function yearly() {
    const rows = YEAR.map((r, i) => [r, i]).filter(([r]) => keys().includes(r.k));
    return `<section class="ui-section su-step" aria-labelledby="suTitle"><h2 id="suTitle">새 학년 준비</h2><p>해마다 2월 말이나 3월 초에 위에서부터 차례로 하면 됩니다. 지도, 프린터, 기기는 그대로 이어 씁니다.</p>
      <ul class="ui-rows">${rows.map(([r, i], n) => `<li class="ui-row wide"><div><b>${n + 1}. ${h(r.t)}</b><small>${h(r.d)}</small>${info.year?.[r.k] && r.y !== false ? `<small><b>${h(info.year[r.k])}</b></small>` : ''}</div><button type="button" data-su-year="${i}" aria-label="${h(r.t)} 열기">열기</button></li>`).join('')}</ul></section>`;
  }
  function detail(k) {
    if (k === 'newyear') return yearly();
    const s = STEPS[k], ok = info.done[k], fact = info.facts[k] || (k === 'timetable' ? info.facts.timetableDraft : '');
    const files = [s.sample && `<a class="ui-button" href="${SAMPLE}${s.sample[0]}" download>${h(s.sample[1])} 받기</a>`, s.blank && `<a class="ui-button" href="${s.blank[0]}" download>${h(s.blank[1])} 받기</a>`].filter(Boolean).join('');
    const on = next(k);
    return `<section class="ui-section su-step" aria-labelledby="suTitle">
      <h2 id="suTitle">${h(s.t)} ${ok ? '<span class="ui-pill good">끝냄</span>' : info.later[k] ? '<span class="ui-pill">나중에</span>' : ''}</h2>
      <p>${h(k === 'lan' ? lanText() : s.why)}</p>
      ${fact ? `<p class="su-now"><b>지금</b> ${h(fact)}</p>` : ''}
      ${s.need ? `<h3>준비할 것</h3><ul class="ui-rows">${s.need.map(([a, b]) => `<li class="ui-row wide"><div><b>${h(a)}</b><small>${h(b)}</small></div></li>`).join('')}</ul>` : ''}
      ${files ? `<div class="ui-bar">${files}</div><p class="ui-note">예시 파일은 지어낸 학교의 자료입니다. 모양을 보는 데 쓰고, 우리 학교에는 올리지 마세요.${trial() ? ' 지금은 체험 중이니 그대로 올려 보셔도 됩니다.' : ''}</p>` : ''}
      ${k === 'notice' ? `${isLocal() ? '<p class="ui-note bad">지금 이 화면은 이 PC 전용 주소(localhost·127.0.0.1)로 열려 있습니다. 다른 PC에서 쓸 주소를 먼저 정해 「서버 컴퓨터의 IP 주소」를 바꿔 보내거나, 「학교 설정 › 접속 주소(서버 이름)」에서 접속 안내문을 복사하세요.</p>' : ''}<textarea id="suNotice" rows="10" readonly aria-label="선생님께 보낼 안내">${h(noticeText())}</textarea><div class="ui-bar"><button type="button" class="primary" data-su-copy>안내 복사하기</button></div>` : ''}
      ${s.ai ? `<div class="ui-ai"><b>${h(s.ai[0])}</b><p>${h(s.ai[1])}</p><button type="button" data-su-ai>${h(s.ai[2])}</button></div>` : ''}
      ${s.tip ? `<p class="ui-note">${h(s.tip)}</p>` : ''}
      ${s.open ? `<div class="ui-bar"><button type="button" class="${ok ? '' : 'primary'}" data-su-open>${h(s.open[0])}</button>${s.more ? `<button type="button" data-su-more>${h(s.more[0])}</button>` : ''}</div>` : ''}
      <div class="ui-bar su-foot">${info.auto[k] ? '' : ok ? '<button type="button" data-su-mark="0">끝냄 표시 지우기</button>' : `<button type="button" data-su-mark="1">다 했습니다</button>${info.later[k] ? '' : '<button type="button" data-su-later>나중에 하기</button>'}`}<span class="ui-fill"></span>
        ${on && on !== k ? `<button type="button" ${ok ? 'class="primary"' : ''} data-su-step="${on}">다음: ${h(STEPS[on].t)}</button>` : ''}</div></section>`;
  }
  function paint() {
    if (!info) return;
    const all = keys(), [done, total] = progress();
    if (at !== 'newyear' && !all.includes(at)) at = next('') || all[all.length - 1];
    const list = GROUPS.map(([g, ks]) => { const mine = ks.filter(k => all.includes(k)); return mine.length ? `<p class="ui-group-title">${g}</p><ol>${mine.map(k => `<li><button type="button" data-su-step="${k}" ${k === at ? 'aria-current="step"' : ''}><span class="su-mark ${info.done[k] ? 'done' : ''}" aria-hidden="true">${info.done[k] ? '✓' : ''}</span>${h(STEPS[k].t)}${info.done[k] ? '<span class="su-sr"> 끝냄</span>' : ''}</button></li>`).join('')}</ol>` : ''; }).join('') + `<p class="ui-group-title">해마다</p><ol><li><button type="button" data-su-step="newyear" ${at === 'newyear' ? 'aria-current="step"' : ''}><span class="su-mark" aria-hidden="true"></span>새 학년 준비</button></li></ol>`;
    screen.body.innerHTML = `<div class="su-side"><p class="su-count"><b>${done}</b> / ${total} 끝냄</p><progress max="${total}" value="${done}" aria-label="끝낸 단계"></progress>${list}</div><div>${done === total ? '<p class="ui-status">모든 단계를 끝냈습니다. 바꿀 것이 있으면 단계를 눌러 다시 열 수 있습니다.</p>' : ''}${detail(at)}</div>`;
  }
  // 단계에서 다른 화면으로 가면 아래쪽에 돌아오는 줄을 띄웁니다.
  document.body.insertAdjacentHTML('beforeend', '<div class="su-back" id="suBack" role="region" aria-label="학교 시작하기" hidden></div>');
  const RETURN = 'campusview-start-step', where = trial() ? RETURN + '-trial' : RETURN;
  const keep = k => { try { k ? sessionStorage.setItem(where, k) : sessionStorage.removeItem(where); } catch { } };
  const kept = () => { try { return sessionStorage.getItem(where) || ''; } catch { return ''; } };
  function back() {
    const k = kept(), box = el('suBack'), show = !!(k && STEPS[k] && info && auth().authenticated && window.CampusUI.current() !== 'start');
    box.hidden = !show; if (!show) return;
    const text = `<span>학교 시작하기 · <b>${h(STEPS[k].t)}</b>${info.done[k] ? ' 끝냄' : ' 하는 중'}</span><button type="button" class="primary" data-b="back">돌아가기</button><button type="button" data-b="close" aria-label="닫기">✕</button>`;
    if (box.dataset.now !== text) { box.dataset.now = text; box.innerHTML = text; }
  }
  el('suBack').onclick = e => { const b = e.target.closest('[data-b]')?.dataset.b; if (!b) return; at = kept() || at; keep(''); back(); if (b === 'back') open(at); };
  const leaveFor = fn => { keep(at); fn(); setTimeout(back, 300); };
  screen.body.onclick = e => {
    const b = e.target.closest('button'); if (!b) return;
    const s = STEPS[at], d = b.dataset;
    if (d.suStep) { at = d.suStep; paint(); if (window.innerWidth < 900) el('suTitle').scrollIntoView({ block: 'start' }); }
    else if (d.suYear) leaveFor(YEAR[+d.suYear].go);
    else if ('suOpen' in d) leaveFor(s.open[1]);
    else if ('suMore' in d) leaveFor(s.more[1]);
    else if ('suAi' in d) leaveFor(s.ai[3]);
    else if (d.suMark) save({ step: at, done: d.suMark === '1' }, d.suMark === '1');
    else if ('suLater' in d) save({ step: at, later: true }, true);
    else if ('suCopy' in d) window.CampusUI.copy(el('suNotice').value).then(ok => { b.textContent = ok ? '복사했습니다' : '직접 골라 복사해 주세요'; });
  };

  // ---------------------------------------------------------------- 홈과 관리 화면의 한 줄
  function card(id, view) {
    if (!el(id)) {
      el(view)?.querySelector('.hm-hero')?.insertAdjacentHTML('afterend', `<section class="hm-card su-card" id="${id}" hidden></section>`);
      if (!el(id)) return null;
      el(id).onclick = e => {
        const b = e.target.closest('button'); if (!b) return;
        if (b.hasAttribute('data-su-admin')) return location.assign('/welcome.html');
        if (b.hasAttribute('data-su-new')) return open('newyear');
        if (b.hasAttribute('data-su-go')) return open(at === 'newyear' ? next('') : '');
        if (b.dataset.suHide) save({ hidden: b.dataset.suHide === '1' });
      };
    }
    return el(id);
  }
  function render() {
    const a = auth(), home = card('setupCard', 'homeView'), adm = card('setupCardAdmin', 'adminView');
    if (!home) return;
    if (a.needsSetup) {
      home.hidden = false;
      home.innerHTML = a.canSetup
        ? '<div><b>아직 관리자가 없습니다</b><p>관리자 계정을 만들면 학교 이름, 명렬, 지도, 시간표를 차례로 넣을 수 있습니다.</p></div><button type="button" class="primary" data-su-admin>우리 학교 시작하기</button>'
        : '<div><b>아직 관리자가 없습니다</b><p>관리자 계정은 현황판을 설치한 서버 컴퓨터에서만 만들 수 있습니다. 그 컴퓨터에서 브라우저로 http://localhost:8766/ 을 여세요.</p></div>';
      if (adm) adm.hidden = true;
      return;
    }
    if (!a.authenticated || !info) { home.hidden = true; if (adm) adm.hidden = true; return; }
    const [done, total] = progress(), on = next('');
    const text = `<div><b>학교 시작하기 ${done}/${total}</b><p>${on ? `다음 단계는 「${h(STEPS[on].t)}」입니다.` : done === total ? '모든 단계를 끝냈습니다.' : '남은 단계는 모두 나중으로 미뤄 두었습니다.'}</p></div>`;
    home.hidden = info.hidden || !on;
    home.innerHTML = `${text}<div class="ui-row-actions"><button type="button" data-su-hide="1">홈에서 숨기기</button><button type="button" class="primary" data-su-go>이어서 하기</button></div>`;
    if (adm) { adm.hidden = false; adm.innerHTML = `${text}<div class="ui-row-actions">${info.hidden && on ? '<button type="button" data-su-hide="0">홈에 다시 보이기</button>' : ''}<button type="button" data-su-new>새 학년 준비</button><button type="button" data-su-go>단계 보기</button></div>`; }
  }
  async function load() {
    if (!auth().authenticated) info = null;
    else try { info = await api('/api/setup-steps'); } catch { info = null; }
    render(); paint(); back();
  }
  const save = (body, onward) => screen.act(async () => { info = await api('/api/setup-steps', body); if (onward) at = next(at) || at; render(); paint(); });
  function open(step) { if (step) at = step; keep(''); el('startNav').click(); }

  // ---------------------------------------------------------------- 학교 설정 › 사용할 기능: 체험 학교를 열어 둘지
  if (!trial()) {
    el('featSave').parentElement.insertAdjacentHTML('beforeend', `<label class="hm-feat" id="trialShownRow" hidden><span><b>체험 학교</b><small>「CampusView 소개」(/welcome.html)에서 누구나 가상 학교를 써 볼 수 있습니다. 우리 학교 자료는 보이지 않습니다. 새로 온 선생님께 연습용으로 알려 주기 좋습니다. 바꾸면 바로 저장됩니다.</small></span><input type="checkbox" id="trialShown"></label>`);
    el('settingsNav').addEventListener('click', async () => {
      try { const s = await api('/api/trial/state'); el('trialShown').checked = s.shown; el('trialShownRow').hidden = false; } catch { /* 체험 자료가 없는 서버 */ }
    });
    el('trialShown').onchange = async e => {
      const box = e.target, want = box.checked;
      try { await api('/api/trial/shown', { shown: want }); el('featMsg').textContent = want ? '체험 학교를 열었습니다.' : '체험 학교를 닫았습니다.'; }
      catch (err) { box.checked = !want; el('featMsg').textContent = err.message; }
    };
  }

  // 로그인·로그아웃, 설정 창을 닫을 때, 다른 화면에서 자료를 올린 뒤에 다시 읽습니다.
  let was = null, greeted = false;
  new MutationObserver(() => { const now = document.body.classList.contains('is-admin'); if (now !== was) { was = now; load(); } })
    .observe(document.body, { attributes: true, attributeFilter: ['class'] });
  for (const id of ['adminDialog', 'settingsDialog', 'staffDialog', 'ttDialog', 'assetDialog', 'printerDialog', 'makerDialog']) el(id)?.addEventListener('close', () => setTimeout(load, 300));
  setInterval(() => { if (auth().needsSetup || !info) render(); back(); }, 2000);
  setInterval(() => { if (kept() && window.CampusUI.current() !== 'start') load(); }, 6000);
  window.CampusSetup = { reload: load, open, version: () => version };
  loadVersion(); setTimeout(load, 500);
})();

// 학교 설정 › 처음부터 다시 만들기(app/server/reset.py). 「지도만」과 「전체」 두 가지입니다.
// 순서: 지워지는 것 확인 → 백업 → 관리자 비밀번호 → 확인 문구. 끝나면 되돌리는 방법을 보여 주고 「학교 시작하기」로 잇습니다.
(function () {
  const el = id => document.getElementById(id);
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const AFTER = 'campusview-after-reset';
  const dialog = el('settingsDialog');
  if (!dialog || window.CampusTrial?.on) return;

  document.head.insertAdjacentHTML('beforeend', `<style>
  #rsBox fieldset{border:1px solid #e2e8f0;border-radius:8px;padding:10px 14px;margin:0 0 14px}#rsBox legend{font-weight:600;padding:0 4px}
  #rsBox .rs-pick{display:flex;gap:8px;align-items:flex-start;margin:8px 0}#rsBox .rs-pick input{width:auto;margin:4px 0 0}#rsBox .rs-pick small{display:block;color:#64748b}
  #rsBox ul.rs-count{columns:2;column-gap:24px;margin:4px 0 10px;padding-left:18px}#rsBox ul.rs-count li{break-inside:avoid}
  #rsBox .rs-danger{margin-top:12px;background:#b91c1c;border-color:#b91c1c;color:#fff}#rsBox .rs-danger:disabled{opacity:.45}
  #rsBox code{word-break:break-all}@media(max-width:700px){#rsBox ul.rs-count{columns:1}}
  </style>`);
  el('setMenu').insertAdjacentHTML('beforeend', '<button data-sec="reset">처음부터 다시 만들기</button>');
  dialog.querySelector('.hm-set-body').insertAdjacentHTML('beforeend', `<section data-sec="reset" hidden><h3>처음부터 다시 만들기</h3><div id="rsBox">
   <div id="rsForm">
    <p class="hm-lead">학교를 다시 만들 때만 씁니다. 지우기 전에 백업을 만들고, 관리자 비밀번호와 확인 문구를 넣어야 지웁니다.</p>
    <fieldset><legend>무엇을 새로 만들까요</legend>
     <label class="rs-pick"><input type="radio" name="rsStage" value="map" checked><span><b>지도만 새로 만들기</b><small>건물·실·통로·외부 시설·CCTV·자리·가구를 지웁니다. 교직원·시간표·대장은 남습니다.</small></span></label>
     <label class="rs-pick"><input type="radio" name="rsStage" value="all"><span><b>전체 처음부터</b><small>교직원·시간표·대장·기록·올린 파일·학교 이름까지 학교 자료를 모두 지웁니다.</small></span></label></fieldset>
    <div id="rsWhat" aria-live="polite"></div>
    <fieldset><legend>1. 백업</legend><button type="button" id="rsBackup">백업 만들기</button><p id="rsBackupMsg" role="status"></p></fieldset>
    <form id="rsRun" autocomplete="off"><fieldset id="rsConfirm" disabled><legend>2. 확인</legend>
     <label>관리자 비밀번호<input type="password" id="rsPass" maxlength="128" autocomplete="current-password" required></label>
     <label>아래 칸에 <b id="rsPhraseText"></b> 를 그대로 입력하세요<input id="rsPhrase" maxlength="40" autocomplete="off" required></label>
     <button class="rs-danger" id="rsGo" disabled></button></fieldset></form>
    <p id="rsMsg" role="alert"></p>
   </div>
   <div id="rsDone" hidden></div>
  </div></section>`);

  const stage = () => dialog.querySelector('input[name=rsStage]:checked').value;
  const LABEL = { map: '지도 지우고 새로 만들기', all: '학교 자료 모두 지우기' };
  let info = null, backed = false, busy = false, done = false;

  // 파일이 많으면 오래 걸리므로 시간 제한을 두지 않습니다.
  async function send(path, body) {
    const response = await fetch(path, { method: body ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store',
      headers: body ? { 'Content-Type': 'application/json', 'X-CSRF-Token': authState.csrfToken } : {}, body: body && JSON.stringify(body) });
    let data; try { data = await response.json(); } catch { throw new Error('서버의 답을 확인하지 못했습니다. 화면을 새로 열어 상태를 확인하세요.'); }
    if (!response.ok) throw new Error(data.error || '요청에 실패했습니다.');
    return data;
  }

  const list = rows => `<ul class="rs-count">${rows.map(r => `<li>${h(r.label)} <b>${h(r.count)}${h(r.unit)}</b></li>`).join('')}</ul>`;
  function paintWhat() {
    const k = stage();
    el('rsPhraseText').textContent = info ? `「${info.phrases[k]}」` : '';
    el('rsGo').textContent = LABEL[k];
    if (!info) return;
    const x = info[k];
    el('rsWhat').innerHTML = `<h4>지워지는 것</h4>${list(x.delete)}` + (k === 'map'
      ? `<h4>남지만 지도 위치와 실 연결만 비워지는 것</h4>${list(x.clear)}<h4>그대로 남는 것</h4>${list(x.keep)}
         <p class="hm-lead">학교 이름과 다른 설정도 남습니다. 새 지도는 빈 「본관」 1동에서 시작하며, 건물을 더하거나 이름을 바꿔 씁니다.</p>`
      : `<p class="hm-lead">그 밖의 운영 기록과 설정(사용할 기능, 권한, NEIS 연결, 기사님 연결 등)도 지워집니다.</p>
         <h4>남는 것</h4><p class="hm-lead">관리자 계정과 지금 이 로그인, 서버 운영 설정(조회 비밀번호·로그인 창, 접속 주소, 업데이트, 이수증 저장 폴더, AI 연결 키), 암호화 키, 백업.
         연결한 선생님 PC의 알림 프로그램은 끊깁니다.</p>`);
  }
  const ready = () => { el('rsGo').disabled = busy || !backed || !info || !el('rsPass').value || el('rsPhrase').value.trim() !== info.phrases[stage()]; };
  function clear() {
    backed = false; el('rsRun').reset(); el('rsConfirm').disabled = true; el('rsBackupMsg').textContent = ''; el('rsMsg').textContent = ''; ready();
  }
  async function load() {
    if (done) return;
    clear(); info = null; el('rsWhat').textContent = '지워지는 것을 세는 중…'; paintWhat();
    try { info = await send('/api/reset'); paintWhat(); } catch (e) { el('rsWhat').textContent = e.message; }
    ready();
  }
  el('setMenu').addEventListener('click', e => { if (e.target.closest('[data-sec="reset"]')) load(); });
  dialog.querySelectorAll('input[name=rsStage]').forEach(r => { r.onchange = () => { el('rsPhrase').value = ''; el('rsMsg').textContent = ''; paintWhat(); ready(); }; });
  el('rsPass').oninput = el('rsPhrase').oninput = ready;

  el('rsBackup').onclick = async () => {
    clear(); el('rsBackup').disabled = true; el('rsBackupMsg').textContent = '백업하는 중…';
    try {
      const b = await send('/api/reset/backup', {});
      backed = true; el('rsConfirm').disabled = false;
      el('rsBackupMsg').innerHTML = `백업했습니다. <code>${h(b.name)}</code> (올린 파일 ${h(b.files)}개 포함)${b.missing ? ` · 저장 폴더에서 찾지 못한 파일 ${h(b.missing)}개는 백업에 없고, 지우지도 않습니다.` : ''}`;
    } catch (e) { el('rsBackupMsg').textContent = e.message; }
    el('rsBackup').disabled = false; ready();
  };

  el('rsRun').onsubmit = async e => {
    e.preventDefault(); ready(); if (el('rsGo').disabled) return;
    busy = true; ready(); el('rsMsg').textContent = '백업을 한 번 더 만들고 지우는 중입니다. 창을 닫지 마세요…';
    try {
      const out = await send('/api/reset/run', { stage: stage(), password: el('rsPass').value, phrase: el('rsPhrase').value });
      done = true; authState.csrfToken = out.csrfToken; show(out);
    } catch (err) { el('rsMsg').textContent = err.message; el('rsPass').value = ''; }
    busy = false; ready();
  };

  function show(out) {
    el('rsForm').hidden = true; el('rsDone').hidden = false;
    if (!dialog.open) dialog.showModal();       // 지우는 동안 창을 닫았어도 백업 위치와 되돌리는 방법은 보여 줍니다.
    el('rsDone').innerHTML = `<h4>${out.stage === 'map' ? '지도를 비웠습니다' : '학교 자료를 모두 지웠습니다'}</h4>
      <p>지우기 직전의 백업: <code id="rsPath">${h(out.backup.path)}</code></p>
      ${out.warnings.map(w => `<p role="alert"><b>확인하세요.</b> ${h(w)}</p>`).join('')}
      <h4>되돌리는 방법</h4><p>${h(out.restore.note)}</p><ol>${out.restore.steps.map(s => `<li>${h(s)}</li>`).join('')}</ol><p class="hm-lead">${h(out.restore.after)}</p>
      <p class="hm-lead">이 안내를 적어 두거나 화면을 찍어 두세요. 열려 있던 다른 창은 다시 로그인해야 합니다.</p>
      <button type="button" class="primary" id="rsNext">학교 시작하기로 이어가기</button>`;
    el('rsDone').scrollIntoView({ block: 'start' });
    el('rsNext').onclick = () => dialog.close();
    // 닫는 방법이 무엇이든 옛 자료를 들고 있는 이 화면은 새로 엽니다.
    dialog.addEventListener('close', () => {
      try { sessionStorage.setItem(AFTER, out.stage); } catch { /* 저장이 막힌 브라우저: 새로 열기만 합니다 */ }
      location.replace(location.pathname);
    }, { once: true });
  }

  let after = ''; try { after = sessionStorage.getItem(AFTER) || ''; sessionStorage.removeItem(AFTER); } catch { }
  if (after) {
    let tries = 0;
    const timer = setInterval(() => {
      if (document.body.classList.contains('is-admin') && window.CampusSetup) { clearInterval(timer); window.CampusSetup.open(after === 'map' ? 'map' : 'brand'); }
      else if (++tries > 100) clearInterval(timer);
    }, 100);
  }
})();
