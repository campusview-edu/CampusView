'use strict';
// 학교별 설정(school.js의 window.CAMPUS_SCHOOL)을 화면 문구에 반영합니다.
document.addEventListener('DOMContentLoaded', () => {
  const s = window.CAMPUS_SCHOOL || {};
  const name = s.name || '학교';
  const set = (id, value) => { const el = document.getElementById(id); if (el && value) el.textContent = value; };
  document.title = name + ' CCTV 설치 현황';
  const logo = document.querySelector('.school-logo');
  if (logo) logo.alt = name + ' 로고';
  const scene = document.getElementById('scene');
  if (scene) scene.setAttribute('aria-label', name + ' 건물 및 CCTV 구조도');
  const plan = document.querySelector('#plan img');
  if (plan) plan.alt = s.planAlt || name + ' 층별 학교안내도';
  set('schoolCaption', name);
  set('asOf', s.asOf);
  set('totalNote', s.totalNote);
  set('footerNote', s.footerNote);
  set('planNote', s.planNote);
  const sources = document.getElementById('schoolSources');
  if (sources) sources.innerHTML = s.sourcesHtml || '<p>학교별 자료 기준을 school.js의 sourcesHtml에 적어 주세요.</p>';
});
