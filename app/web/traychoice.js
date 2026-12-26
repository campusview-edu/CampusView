'use strict';
// 알림 프로그램을 고르는 두 상자(tray.js가 씁니다). 그림은 각 프로그램의 실제 화면을 본뜬 것이고, 움직임은 ui.css의 .tv-* 가 맡습니다.
// 움직임을 끈 PC에서는 첫 장면이 멈춘 채로 보입니다. 그림 속 이름과 일정은 지어낸 것입니다.
(function () {
  const bars = (x, y, list, cls = 'tv-line') => list.map((w, i) => `<rect class="${cls}" x="${x}" y="${y + i * 13}" width="${w}" height="5" rx="2"/>`).join('');
  const text = (x, y, s, cls = '') => `<text x="${x}" y="${y}" class="${cls}">${s}</text>`;
  const button = (x, y, w, s, on) => `<rect class="${on ? 'tv-on' : 'tv-off'}" x="${x}" y="${y}" width="${w}" height="18" rx="4"/><text x="${x + w / 2}" y="${y + 13}" class="tv-mid${on ? ' tv-white' : ''}">${s}</text>`;
  const cursor = cls => `<g class="${cls}"><path class="tv-cursor" d="M0 0v13l3.4-3 2.2 5 2.4-1-2.2-5h4.6z"/></g>`;

  // 일하던 화면 오른쪽 아래로 알림이 올라오고, [완료]를 누르면 사라지고, 다른 소식이 이어집니다.
  const toast = (cls, head, title, when, act) => `<g class="${cls}"><rect class="tv-toast" x="148" y="62" width="164" height="104" rx="5"/>
    ${text(160, 81, head, 'tv-accent tv-bold')}<rect class="tv-card" x="156" y="89" width="148" height="44" rx="4"/>
    ${text(163, 106, title, 'tv-bold')}${text(163, 123, when, 'tv-accent')}
    ${button(156, 140, 62, act, true)}${button(224, 140, 62, '10분 뒤')}</g>`;
  const tray = `<svg class="tv tv-tray" viewBox="0 0 320 200" role="img" aria-label="일하는 화면 오른쪽 아래로 기한 알림이 올라오고, 완료를 누르면 사라집니다.">
    <rect class="tv-desk" width="320" height="200"/>
    <rect class="tv-win" x="18" y="16" width="214" height="146" rx="5"/><path class="tv-rule" d="M18 34h214"/>${text(28, 29, '수업 자료', 'tv-soft')}
    ${bars(32, 48, [150, 172, 128, 164, 96, 140, 110])}
    <rect class="tv-win" y="178" width="320" height="22"/><circle class="tv-dot" cx="250" cy="189" r="5"/><circle class="tv-ring" cx="250" cy="189" r="5"/>${text(266, 193, '오전 8:00', 'tv-soft')}
    ${toast('tv-a', '다가온 기한 1개', '수행평가 점수 제출', '3일 전', '완료')}
    ${toast('tv-b', '새 알림 1개', '시간표가 바뀌었습니다', '내일 3교시', '확인')}
    ${cursor('tv-hand')}</svg>`;

  // 오르빗: 오늘 할 일에 학교 알림이 들어오고 → 달력에 함께 보이고 → (AI 기능) 문서 초안이 써집니다.
  const row = (y, title, tag, cls = '') => `<g class="${cls}"><rect class="tv-box" x="74" y="${y}" width="12" height="12" rx="3"/>${text(94, y + 10, title)}<text x="298" y="${y + 10}" class="tv-end ${tag === '학교 알림' ? 'tv-accent tv-bold' : 'tv-soft'}">${tag}</text></g>`;
  const cells = [0, 1, 2].map(r => [0, 1, 2, 3, 4].map(c => `<rect class="tv-cell" x="${70 + c * 47}" y="${62 + r * 38}" width="44" height="35" rx="3"/>`).join('')).join('');
  const orbit = `<svg class="tv tv-orbit" viewBox="0 0 320 200" role="img" aria-label="오르빗의 오늘 할 일에 학교 알림이 함께 나오고, 달력에서도 보이고, AI 기능으로 문서 초안을 만듭니다.">
    <rect class="tv-desk" width="320" height="200"/><rect class="tv-win" x="8" y="10" width="304" height="180" rx="6"/><path class="tv-rule" d="M58 10v180"/>
    <rect class="tv-pick" x="13" y="34" width="40" height="24" rx="4"/>
    ${text(33, 50, '오늘', 'tv-mid')}${text(33, 82, '달력', 'tv-mid')}${text(33, 114, '문서', 'tv-mid')}
    <g class="tv-s1">${text(72, 38, '오늘 할 일', 'tv-bold tv-big')}${row(56, '학급 게시물 바꾸기', '내 업무')}${row(84, '동아리 계획 회의', '달력')}
      <g class="tv-new"><rect class="tv-glow" x="66" y="106" width="238" height="28" rx="4"/>${row(114, '수행평가 점수 제출', '학교 알림')}<path class="tv-check" d="M76.5 120l3 3 5-6"/></g></g>
    <g class="tv-s2">${text(72, 38, '달력', 'tv-bold tv-big')}${cells}
      <g class="tv-pop1"><rect class="tv-tag" x="119" y="76" width="85" height="17" rx="3"/>${text(124, 89, '정기시험', '')}</g>
      <g class="tv-pop2"><rect class="tv-on" x="166" y="114" width="138" height="17" rx="3"/>${text(171, 127, '학교 · 점수 제출', 'tv-white')}</g>
      <g class="tv-pop3"><rect class="tv-tag" x="72" y="152" width="85" height="17" rx="3"/>${text(77, 165, '동아리 회의', '')}</g></g>
    <g class="tv-s3">${text(72, 38, '문서 만들기', 'tv-bold tv-big')}<rect class="tv-key" x="196" y="24" width="106" height="20" rx="10"/>${text(249, 38, 'AI · API 키 필요', 'tv-mid tv-warn')}
      <rect class="tv-card" x="70" y="54" width="234" height="124" rx="4"/>${text(82, 74, '동아리 운영 계획(초안)', 'tv-bold')}
      ${bars(82, 88, [190, 204, 150, 198, 176, 120], 'tv-line tv-type')}</g></svg>`;

  const box = (id, svg, name, sub, list, cost) => `<section class="tray-app" data-app="${id}" aria-labelledby="ta-${id}"><div class="tray-view">${svg}</div>
    <h3 id="ta-${id}">${name}</h3><p>${sub}</p><ul>${list.map(x => `<li>${x}</li>`).join('')}</ul>
    <dl class="tray-cost">${cost}</dl><button type="button" class="primary">${id === 'orbit' ? '오르빗' : 'CampusView 알림'}으로 받기</button></section>`;
  window.CampusTrayChoice = `<div class="tray-apps">
    ${box('tray', tray, 'CampusView 알림', '알림만 간단히 받고 싶을 때. 처음이라면 이쪽을 권합니다.',
      ['기한, 내 수업 변경, 수업 전 알림을 화면 오른쪽 아래에 띄움', '기한 만들어 보내기, 이수증 내기와 취합', '내 PC를 정보화기기 목록에 등록'],
      '<dt>비용</dt><dd><b>모두 무료</b>, API 키 없음</dd><dt>인터넷</dt><dd>필요 없음(학교 안에서만)</dd>')}
    ${box('orbit', orbit, '업무데스크 오르빗', '일정, 업무, 문서까지 한곳에서 관리하고 싶을 때.',
      ['학교 알림이 내 할 일과 달력에 함께 나옴', '시간표, 업무 기록, 다음 담당자에게 넘길 인수인계 파일', '공문 정리와 문서 초안 같은 AI 기능(선택)'],
      '<dt>비용</dt><dd>프로그램은 무료. <b class="tray-paid">AI 기능은 본인의 API 키로 쓰는 부분 유료</b>입니다. 쓴 만큼의 요금은 키를 만든 선생님에게 나옵니다. 한도 안에서 무료인 키도 있습니다.</dd><dt>인터넷</dt><dd>내려받기, AI, 나이스 일정 받기 등에 필요</dd>')}
   </div>
   <p class="ui-note">하나만 고르세요. 둘 다 연결하면 같은 알림이 두 번 옵니다. 나중에 바꿀 수 있습니다. <button type="button" class="ui-link" data-tray="still">그림 멈추기</button></p>`;
})();
