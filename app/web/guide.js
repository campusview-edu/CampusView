'use strict';
// 화면 길라잡이: 처음 여는 사람에게 실제 화면을 하나씩 짚어 가며 쓰는 법을 보여 줍니다.
// 손님·선생님·관리자마다 순서가 다르고, 꺼 둔 기능이나 지금 화면에 없는 것은 건너뜁니다(학교마다 메뉴가 다릅니다).
// 처음 한 번만 권하고(이 브라우저에 기억), 홈의 [화면 길라잡이]로 언제든 다시 봅니다. 자료를 만들거나 바꾸지 않습니다.
(function () {
  const { h, el } = window.CampusUI, body = document.body;
  const click = id => () => el(id)?.click();
  const home = () => window.CampusHome.show('home');
  const role = () => (body.classList.contains('is-admin') ? 'admin' : body.classList.contains('has-staff') ? 'staff' : 'guest');
  const tab = name => () => document.querySelector(`#ttDialog [data-tab="${name}"]`)?.click();

  // go: 이 단계에서 열 화면, at: 짚을 곳(앞에서부터 보이는 것), t·d: 설명, inside: 앞 단계가 연 화면 안에서만 되는 단계
  const MAP = [
    { go: click('sceneNav'), at: ['#mapSideTools'], t: '건물과 층 고르기', d: '여기에서 건물과 층을 고르면 지도가 그곳으로 맞춰집니다.' },
    { at: ['.viewer'], t: '학교 지도', d: '끌면 돌아가고 휠로 확대합니다. 한 층을 고른 뒤 교실을 누르면 안을 볼 수 있습니다.' },
  ];
  const TOURS = {
    guest: [
      { go: home, at: ['.hm-search'], t: '한 번에 찾기', d: '선생님 이름, 교실, 프린터 이름을 넣으면 바로 찾아 줍니다.' },
      { at: ['.ui-menu', '.sidebar'], t: '메뉴', d: '로그인하지 않아도 볼 수 있는 화면입니다. 학교에서 쓰는 기능만 보입니다.' },
      ...MAP,
      { go: click('printerNav'), at: ['#printerDialog'], t: '프린터 연결', d: '쓸 프린터 줄에서 [연결하기]를 누르면 이 PC에 연결하는 파일을 받습니다.' },
      { go: home, at: ['#staffLoginButton'], t: '선생님이라면 로그인하세요', d: '내 수업, 기한 알림, 연수 이수증은 로그인해야 보입니다. 첫 비밀번호는 학교에서 알려 줍니다.' },
    ],
    staff: [
      { go: home, at: ['.hm-search'], t: '한 번에 찾기', d: '선생님 이름을 넣으면 내선 번호와 자리를, 교실이나 기기 이름을 넣으면 위치를 찾아 줍니다.' },
      { at: ['#hmToday'], t: '오늘 내 수업', d: '승인된 교체까지 반영한 오늘 수업입니다. 확정된 시간표가 있어야 나옵니다.' },
      { at: ['#hmRooms', '[data-link=booking]'], t: '특별실 예약', d: '과학실이나 체육관이 비는 교시를 찾아 예약합니다. 내 예약도 여기 나옵니다.' },
      { at: ['#hmFaults', '[data-link=fault]'], t: '고장 신고', d: '컴퓨터나 전자칠판이 안 되면 여기서 신고합니다. 담당 선생님과 기사님이 적은 내용도 여기 나옵니다.' },
      { at: ['#hmLoans', '[data-link=loan]'], t: '기기 빌리기', d: '보관 중인 노트북이나 태블릿을 날짜를 정해 빌립니다. 돌려준 뒤에는 여기서 [돌려줌]을 누르세요.' },
      { at: ['#hmDeadlines'], t: '할 일', d: '새 소식과 나에게 온 마감입니다. 끝냈으면 [완료]를 누르세요.' },
      { at: ['#hmTidy'], t: '홈 정리', d: '안 보는 칸은 숨기고, 자주 쓰는 바로 가기를 고릅니다. 다른 PC에서 로그인해도 그대로입니다.' },
      { go: click('timetableNav'), at: ['#ttDialog .tt-tabs', '#ttDialog'], t: '시간표', d: '내 시간표, 학급, 다른 선생님 시간표를 탭으로 바꿔 봅니다.' },
      { inside: true, go: tab('swap'), at: ['#ttDialog [data-tab="swap"]'], t: '수업 교체 요청', d: '바꿀 수업을 고르면 가능한 시간을 찾아 줍니다. 상대 선생님이 수락하고 승인되면 두 분 시간표에 반영됩니다.' },
      { go: click('remindersNav'), at: ['#rmDialog .ui-actions', '#rmDialog'], t: '기한 알림 만들기', d: '마감과 받을 선생님을 고르면 다가올 때 알려 줍니다.' },
      { at: ['#rmDialog [data-tab="pc"]'], t: '내 PC에서 알림 받기', d: '알림 프로그램을 한 번 연결해 두면 이 화면을 닫아도 기한과 시간표 변경이 PC 오른쪽 아래에 뜹니다. 학교 PC는 프로그램 메뉴의 [이 PC 등록]으로 관리대장에 올릴 수 있습니다.' },
      { go: click('trainingNav'), at: ['#trDialog'], t: '연수 이수증', d: '이수증 PDF를 올리면 담당 선생님이 한꺼번에 모읍니다.' },
      { go: click('staffNav'), at: ['#staffDialog'], t: '학교 생활 안내', d: '연락처, 업무분장, 업무 가이드와 처음 온 선생님을 위한 체크리스트가 있습니다.' },
      ...MAP,
      { go: click('printerNav'), at: ['#printerDialog'], t: '프린터 연결', d: '쓸 프린터 줄에서 [연결하기]를 누르면 이 PC에 연결하는 파일을 받습니다.' },
      { go: home, at: ['#staffLoginButton'], t: '내 계정', d: '비밀번호 바꾸기와 로그아웃은 여기에 있습니다.' },
    ],
    admin: [
      { go: home, at: ['#setupCard', '#startNav'], t: '학교 시작하기', d: '빈 학교를 채우는 순서입니다. 단계마다 필요한 파일과 예시 파일이 있습니다.' },
      { go: click('adminNav'), at: ['#adTodo'], t: '확인할 것', d: '위치를 정하지 않은 CCTV, 고장 난 기기처럼 지금 손볼 일이 여기에 모입니다.' },
      { at: ['#adQuick'], t: '자주 하는 편집', d: '누르면 해당 화면이 편집할 수 있는 상태로 열립니다.' },
      { go: click('settingsNav'), at: ['#setMenu'], t: '학교 설정', d: '학교 이름, 사용할 기능, 시간표를 볼 수 있는 사람을 정합니다.' },
      { inside: true, go: () => document.querySelector('#setMenu [data-sec="backup"]')?.click(), at: ['#bkBox'], t: '백업', d: '하루에 한 번 저절로 만듭니다. 폴더 전체를 가끔 다른 PC나 USB에도 복사해 두세요.' },
      { go: click('planNav'), at: ['#plan'], t: '학교 지도 만들기', d: '도면을 올리고, 제미나이나 GPT가 준 답변을 붙여 넣으면 건물과 교실의 초안이 됩니다.' },
      { go: click('sceneNav'), at: ['#editModeToggle'], t: '지도 고치기', d: '[편집 모드]를 누르면 구조·실내·부지를 고치는 단추가 나옵니다.' },
      { go: () => { el('sceneNav')?.click(); if (!body.classList.contains('edit-mode')) el('editModeToggle')?.click(); }, at: ['#placeStart'], t: '기물 놓기', d: 'CCTV·PC·프린터·무선AP·가구를 골라 지도를 누르면 놓입니다. 놓은 표시는 끌어 옮기고, CCTV는 둥근 손잡이로 방향과 시야각, 거리를 바꿉니다.' },
      { go: () => window.CampusStaff?.open('admin'), at: ['#staffDialog'], t: '선생님 명단', d: '명렬 엑셀을 올리고 첫 비밀번호를 한 번에 정합니다. 선생님마다 따로 승인할 필요는 없습니다.' },
      { go: click('timetableNav'), at: ['#ttDialog .tt-tabs', '#ttDialog'], t: '시간표 올리기', d: '「관리」 탭에서 NEIS에서 받은 엑셀을 올려 확인한 뒤 확정합니다.' },
    ],
  };
  const NAMES = { guest: '처음 오셨나요?', staff: '선생님, 처음이신가요?', admin: '관리자 화면이 처음이신가요?' };

  // ---------------------------------------------------------------- 봤는지 기억
  const KEY = window.CampusTrial.on ? 'campusview-trial-guide-' : 'campusview-guide-';
  const seen = r => { try { return !!localStorage.getItem(KEY + r); } catch { return true; } };   // 기억할 수 없는 브라우저에는 자꾸 권하지 않습니다
  const remember = r => { try { localStorage.setItem(KEY + r, '1'); } catch { } };

  // ---------------------------------------------------------------- 짚어 가며 보여 주기
  const shown = n => !!n && n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden';
  const target = step => step.at.map(q => document.querySelector(q)).find(shown);
  const wait = ms => new Promise(r => setTimeout(r, ms));
  let run = null;       // { role, steps, i, timer, back }

  async function start(r = role()) {
    if (run) return;
    const blocked = busyText(); if (blocked) return typeof toast === 'function' && toast(blocked);
    offer.hidden = true; remember(r);
    run = { role: r, steps: TOURS[r], i: -1, trail: [], back: document.activeElement };
    layer.hidden = card.hidden = false; body.classList.add('guide-on');
    run.timer = setInterval(place, 120);
    await move(1);
  }
  // 저장하지 않은 편집 중에 화면을 옮기지 않습니다.
  function busyText() {
    if (typeof editBusy === 'function' && editBusy() || window.CampusPlace?.active) return '지금 하던 편집을 저장하거나 취소한 뒤 길라잡이를 시작해 주세요.';
    return '';
  }
  async function move(dir) {
    const me = run; if (!me || me.moving) return;
    me.moving = true;
    try {
      if (dir < 0) { me.trail.pop(); me.i = me.trail.pop() ?? 0; } else me.i++;
      for (; run === me && me.i < me.steps.length; me.i++) {
        // 뒤로 갈 때는 그 단계의 화면을 열어 주는 가장 가까운 앞 단계부터 다시 엽니다.
        for (let k = dir < 0 ? opener(me) : me.i; k <= me.i; k++) if (me.steps[k].go) { me.steps[k].go(); await wait(250); }
        for (let n = 0; n < 8 && run === me && !target(me.steps[me.i]); n++) await wait(150);
        if (target(me.steps[me.i])) break;
        dir = 1;
      }
      if (run !== me) return;
      if (me.i >= me.steps.length) return finish(true);
      me.trail.push(me.i); paint();
    } finally { me.moving = false; }
  }
  function opener(me) { let k = me.i; while (k > 0 && (!me.steps[k].go || me.steps[k].inside)) k--; return k; }
  function paint() {
    const s = run.steps[run.i], last = !run.steps.slice(run.i + 1).length;
    card.innerHTML = `<p class="guide-step">${run.i + 1} / ${run.steps.length}</p><h2 id="guideTitle">${h(s.t)}</h2><p id="guideText">${h(s.d)}</p>
      <div class="ui-bar"><button type="button" class="ui-link" data-g="stop">그만 보기</button><span class="guide-gap"></span>
      ${run.trail.length > 1 ? '<button type="button" data-g="back">이전</button>' : ''}<button type="button" class="primary" data-g="next">${last ? '마치기' : '다음'}</button></div>`;
    const n = target(s), box = n.getBoundingClientRect();
    if (box.top < 0 || box.bottom > innerHeight) Element.prototype.scrollIntoView.call(n, { block: box.height > innerHeight * .6 ? 'start' : 'center' });
    place(); card.querySelector('[data-g="next"]').focus({ preventScroll: true });
  }
  // 짚은 곳이 움직이거나 창 크기가 바뀌어도 따라갑니다. 설명은 짚은 곳을 덮지 않는 자리에 둡니다.
  function place() {
    if (!run || !run.steps[run.i]) return;
    const n = target(run.steps[run.i]); if (!n) { hole.hidden = true; return; }
    const pad = 6, r = n.getBoundingClientRect(), W = innerWidth, H = innerHeight;
    const x = Math.max(4, r.left - pad), y = Math.max(4, r.top - pad), x2 = Math.min(W - 4, r.right + pad), y2 = Math.min(H - 4, r.bottom + pad);
    hole.hidden = x2 <= x || y2 <= y;
    Object.assign(hole.style, { left: x + 'px', top: y + 'px', width: Math.max(0, x2 - x) + 'px', height: Math.max(0, y2 - y) + 'px' });
    const w = card.offsetWidth, t = card.offsetHeight, g = 12, mid = (lo, v, hi) => Math.max(lo, Math.min(v, hi));
    let left = mid(g, x, W - w - g), top;
    if (y2 + g + t <= H) top = y2 + g;
    else if (y - g - t >= 0) top = y - g - t;
    else if (x2 + g + w <= W) { left = x2 + g; top = mid(g, y, H - t - g); }
    else if (x - g - w >= 0) { left = x - g - w; top = mid(g, y, H - t - g); }
    else { left = W - w - g; top = H - t - g; }       // 화면을 다 채우는 것은 오른쪽 아래에 겹쳐 둡니다
    card.style.left = left + 'px'; card.style.top = top + 'px';
  }
  function finish(done) {
    const me = run; if (!me) return;
    run = null; clearInterval(me.timer);
    layer.hidden = card.hidden = true; body.classList.remove('guide-on');
    home(); window.scrollTo(0, 0); me.back?.focus?.({ preventScroll: true });
    if (typeof toast === 'function') toast(done ? '길라잡이를 마쳤습니다. 홈의 [화면 길라잡이]로 다시 볼 수 있습니다.' : '홈의 [화면 길라잡이]로 언제든 다시 볼 수 있습니다.');
  }

  // ---------------------------------------------------------------- 화면
  body.insertAdjacentHTML('beforeend', `<div id="guideLayer" hidden><div id="guideHole"></div></div>
    <div id="guideCard" class="guide-card" role="dialog" aria-modal="true" aria-labelledby="guideTitle" aria-describedby="guideText" hidden></div>
    <div id="guideOffer" class="guide-card" role="region" aria-label="화면 길라잡이" hidden></div>`);
  const layer = el('guideLayer'), hole = el('guideHole'), card = el('guideCard'), offer = el('guideOffer');
  card.onclick = e => { const g = e.target.closest('[data-g]')?.dataset.g; if (g === 'next') move(1); else if (g === 'back') move(-1); else if (g === 'stop') finish(false); };
  document.addEventListener('keydown', e => {
    if (!run) return;
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(false); }
    else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); e.stopPropagation(); if (e.key === 'ArrowRight') move(1); else if (run.trail.length > 1) move(-1); }
    else if (e.key === 'Tab') {       // 가려진 화면으로 초점이 나가지 않게
      const all = [...card.querySelectorAll('button')], at = all.indexOf(document.activeElement);
      e.preventDefault(); all[(at + (e.shiftKey ? all.length - 1 : 1)) % all.length]?.focus();
    }
  }, true);
  document.addEventListener('click', e => { if (e.target.closest('[data-guide]')) start(); });

  // ---------------------------------------------------------------- 처음 한 번 권하기
  // 홈에 있고 다른 창이 없을 때만 오른쪽 아래에 작게 띄웁니다. 화면을 막지 않으므로 복도 화면에서도 그대로 두면 됩니다.
  let offered = '';
  function consider() {
    const r = role(), modal = document.querySelector('dialog[open]:not(.ui-screen)');
    const ok = !run && !window.CampusTrial.on && !seen(r) && !modal && window.CampusHome.view() === 'home' && !window.CampusUI.current()
      && !(typeof authState !== 'undefined' && authState.needsSetup) && !busyText();
    if (!ok) { offer.hidden = true; return; }
    if (offered === r) { offer.hidden = false; return; }
    offered = r; offer.hidden = false;
    offer.innerHTML = `<h2>${h(NAMES[r])}</h2><p>화면을 하나씩 짚어 가며 쓰는 법을 보여 드립니다.</p>
      <div class="ui-bar"><button type="button" class="ui-link" data-o="no">괜찮습니다</button><span class="guide-gap"></span><button type="button" class="primary" data-o="yes">길라잡이 시작</button></div>`;
  }
  offer.onclick = e => { const o = e.target.closest('[data-o]')?.dataset.o; if (o === 'yes') start(); else if (o === 'no') { remember(role()); offer.hidden = true; } };
  setTimeout(() => { consider(); setInterval(consider, 1500); }, 2500);    // 로그인 확인과 사용할 기능을 먼저 받습니다

  window.CampusGuide = { start, active: () => !!run, tours: TOURS };
})();
