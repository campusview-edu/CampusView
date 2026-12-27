'use strict';
// 체험 학교 표시줄. 체험 중에는 서버가 이 브라우저에만 있는 가상 학교를 보여 줍니다(app/server/demo.py).
// - 화면 맨 위에 늘 「체험 학교」라고 알리고, 역할 바꾸기·해 볼 일·되돌리기·끝내기를 둡니다.
// - 다른 탭에서 체험을 시작하거나 끝내면 이 화면도 곧바로 새로 엽니다(두 학교의 자료가 한 화면에 섞이지 않게).
(function () {
  const now = () => /(?:^|; )campusview_mode=trial(?:;|$)/.test(document.cookie);
  const on = now(), real = window.fetch.bind(window);
  let moving = false;
  const restart = to => { if (moving) return; moving = true; to ? location.replace(to) : location.reload(); };
  const never = new Promise(() => { });
  window.fetch = async (...a) => {
    if (moving || now() !== on) { restart(); return never; }
    const r = await real(...a);
    if (r.status === 410 && on) { restart('/'); return never; }
    return r;
  };
  setInterval(() => { if (now() !== on) restart(); }, 1000);

  // (app.js에 history라는 변수가 있어 window.history로 부릅니다.)
  // 주소만 바꾸고 새로 엽니다(#만 다른 주소로 옮기면 화면이 다시 열리지 않습니다).
  const go = to => { moving = true; window.history.replaceState(null, '', to); location.reload(); };
  async function post(path, data) {
    const r = await real(path, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(body.error || '서버에 연결하지 못했습니다.');
    return body;
  }
  // 시간표에서 고른 이름처럼 이 브라우저에 남는 값은 다른 학교로 가져가지 않습니다.
  const forget = () => { try { localStorage.removeItem('campusTimetableMe'); } catch { } };
  async function enter(role, fresh) { await post('/api/trial/enter', { role, fresh: !!fresh }); forget(); go('/#home'); }
  async function leave(to = '/') { await post('/api/trial/leave', {}); forget(); go(to); }
  window.CampusTrial = { on, enter, leave };
  if (!on) return;

  const ROLES = [['teacher', '선생님', '과학 교사 강바다(가상)'], ['officer', '시간표 담당', '교무기획부장 김가람(가상)'], ['admin', '관리자', '학교 설정과 자료 올리기'], ['guest', '로그인 전', '복도 화면이나 손님이 보는 모습']];
  const nav = id => () => document.getElementById(id)?.click();
  const tt = tab => async () => { await window.CampusTimetable.open(tab); };
  // 역할마다 해 볼 일: [제목, 설명, 여는 화면]
  const TASKS = {
    teacher: [
      ['새 학년에 챙길 것 보기', '담임, 새로 온 분처럼 나에게 해당하는 것만 나옵니다. 「올해 연수」에서 남은 연수도 봅니다.', () => window.CampusStaff.open('onboarding')],
      ['받은 수업 교체 요청에 답하기', '다른 선생님이 보낸 요청이 와 있습니다. 수락해 보세요.', tt('swap')],
      ['내 시간표 보기', '학급과 다른 선생님 시간표도 탭으로 바꿔 봅니다.', tt('me')],
      ['기한 하나 만들기', '마감과 받을 선생님을 고르면 때맞춰 알려 줍니다.', nav('remindersNav')],
      ['특별실 예약하기', '음악실이나 체육관의 빈 교시를 눌러 예약해 보세요.', () => { window.CampusBookings.open(); }],
      ['고장 신고하기', '안 되는 기기를 골라 증상을 적어 보세요. 신고한 뒤의 진행 상황은 홈에 나옵니다.', () => { window.CampusFaults.report(); }],
      ['기기 빌리기', '보관 중인 공용 노트북을 며칠 빌려 보세요. 남은 대수는 날짜마다 다릅니다.', () => { window.CampusLoans.borrow(); }],
      ['내 시험 감독 보기', '확정된 감독 배정표에서 내가 맡은 고사실과 시간을 봅니다.', () => { window.CampusProctor.open(); }],
      ['당번 바꾸기 부탁에 답하기', '급식 지도 당번을 맞바꾸자는 부탁이 와 있습니다. 내 당번을 눌러 부탁할 수도 있습니다.', () => { window.CampusDuties.open(); }],
      ['결석 한도 보기', '내 과목마다 학생이 몇 시간까지 결석할 수 있는지 봅니다.', () => { window.CampusMinimum.open(); }],
      ['낼 자료 내기', '전달사항을 읽고 확인하고, 희망 순위를 고르고, 엑셀 양식을 받아 채워 올려 보세요.', () => { window.CampusCollect.open('inbox'); }],
      ['시간표 직접 짜 보기', '강바다 선생님 부서는 시간표를 만들 수 있게 허락받았습니다.', nav('makerNav')],
      ['지도에서 교실 열어 보기', '층을 고르고 교실을 누르면 안쪽 모습이 보입니다.', nav('sceneNav')],
      ['프린터 찾기', '가까운 프린터를 고르면 연결 파일을 받습니다.', nav('printerNav')],
    ],
    officer: [
      ['교체 요청 승인하기', '두 선생님이 합의한 교체를 확인하고 승인합니다.', tt('swap')],
      ['보강 추천 순서 바꾸기', '「교체 설정」에서 보강할 선생님을 어떤 순서로 보여 줄지 위아래로 옮겨 봅니다.', tt('swap')],
      ['시간표 만들기', '[지금 시간표에서 불러오기]을 누르면 시수표가 채워지고, 바로 만들어 볼 수 있습니다.', nav('makerNav')],
      ['편제표로 시수표 채우기', '예시 편제표를 받아 그대로 올려 보세요. 2학기로 바꾸면 택3 선택 과목이 나옵니다.', () => { window.CampusMaker.open('cur'); }],
      ['시험 감독 배정하기', '「2차 지필평가」를 열고 [감독 배정하기]를 눌러 보세요. 이름을 누르면 다른 선생님으로 바꿀 수 있습니다.', () => { window.CampusProctor.open(); }],
      ['당번표 만들기', '「급식 지도」를 열어 이름을 바꿔 보거나, [새 당번표]로 교문 지도를 나눠 보세요.', () => { window.CampusDuties.open(); }],
      ['최성보 챙길 날 정하기', '「챙길 날」에서 날짜와 받을 분을 바꿔 보세요.', () => { window.CampusMinimum.open(); }],
      ['교사별 시수 점검', '고르게 나뉘었는지 표로 봅니다.', nav('hoursNav')],
      ['걷은 답 확인하기', '누가 냈는지 보고, 받은 답을 엑셀 하나로 내려받습니다.', () => { window.CampusCollect.open('made'); }],
      ['전 교직원에게 기한 알리기', '이미 하나 만들어 두었습니다. 누가 끝냈는지 볼 수 있습니다.', nav('remindersNav')],
    ],
    admin: [
      ['학교 시작하기 순서 보기', '실제로 시작할 때 거치는 단계와 필요한 파일을 미리 봅니다.', () => window.CampusSetup.open()],
      ['새 학년 안내 만들기', '「올해 연수」에서 누가 남았는지 보고, 체크리스트에서 [안내 책자 인쇄]를 눌러 보세요.', () => window.CampusStaff.open('courses')],
      ['교직원 명렬 올려 보기', '가상 명렬 파일을 받아 그대로 올려 보세요.', () => window.CampusStaff.open('admin')],
      ['지도에 기기 끌어다 놓기', '[편집 모드]를 켜고 CCTV와 기기를 옮겨 봅니다.', nav('sceneNav')],
      ['권한 나눠 주기', '부장교사, 부서, 한 사람에게 할 수 있는 일을 정합니다.', () => window.CampusGrants.open()],
      ['고장 난 기기 처리하기', '확인할 것에 모인 기기를 열어 상태를 바꿉니다.', nav('adminNav')],
    ],
    guest: [
      ['한 번에 찾기', '홈의 검색 칸에 「과학실」이나 「강바다」를 넣어 보세요.', nav('homeNav')],
      ['학교 지도 돌려 보기', '끌면 돌아가고 휠로 확대합니다.', nav('sceneNav')],
      ['선생님으로 바꾸기', '로그인하면 내 수업과 기한이 보입니다.', () => enter('teacher').catch(fail)],
    ],
  };
  const fail = e => (typeof toast === 'function' ? toast(e.message) : alert(e.message));
  const bar = document.createElement('div');
  bar.className = 'trial-bar'; bar.setAttribute('role', 'region'); bar.setAttribute('aria-label', '체험 학교');
  bar.innerHTML = `<p><b>체험 학교</b> <span>모두 지어낸 자료입니다. 마음껏 바꿔도 우리 학교에는 반영되지 않습니다.</span></p>
    <label>역할 <select id="trialRole">${ROLES.map(([v, t]) => `<option value="${v}">${t}</option>`).join('')}</select></label>
    <button type="button" data-t="tasks" aria-expanded="false">해 볼 일</button><button type="button" data-t="fresh">처음으로 되돌리기</button><button type="button" class="primary" data-t="leave">체험 끝내기</button>
    <div class="trial-tasks" hidden></div>`;
  document.body.prepend(bar); document.body.classList.add('in-trial');
  const list = bar.querySelector('.trial-tasks'), pick = bar.querySelector('#trialRole'), toggle = bar.querySelector('[data-t=tasks]');
  let role = 'teacher';
  const show = open => { list.hidden = !open; toggle.setAttribute('aria-expanded', String(open)); };
  function paint() {
    pick.value = role;
    list.innerHTML = `<p>${ROLES.find(r => r[0] === role)[2]}</p><ul class="ui-rows">${TASKS[role].map(([t, d], i) => `<li class="ui-row wide"><div><b>${t}</b><small>${d}</small></div><button type="button" data-task="${i}">해 보기</button></li>`).join('')}</ul>`;
  }
  real('/api/trial/state', { credentials: 'same-origin' }).then(r => r.json()).then(s => { if (s.role) role = s.role; paint(); let first = false; try { first = !sessionStorage.getItem('trial-' + role); sessionStorage.setItem('trial-' + role, '1'); } catch { } if (first) show(true); }).catch(paint);
  pick.onchange = () => enter(pick.value).catch(fail);
  bar.onclick = async e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.task) { show(false); return TASKS[role][+b.dataset.task][2](); }
    try {
      if (b.dataset.t === 'tasks') show(list.hidden);
      if (b.dataset.t === 'fresh') await enter(role, true);
      if (b.dataset.t === 'leave') await leave();
    } catch (err) { fail(err); }
  };
  document.addEventListener('click', e => { if (!list.hidden && !bar.contains(e.target)) show(false); });
})();
