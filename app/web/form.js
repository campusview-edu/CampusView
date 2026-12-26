'use strict';
// 모든 화면이 함께 쓰는 것들. index.html과 lock.html이 다른 스크립트보다 먼저 부릅니다.
// 1) 누른 단추가 서버에 저장하는 동안 그 단추에 도는 표시를 하고 다시 눌리지 않게 합니다.
// 2) 입력 칸은 적는 동안에는 가만히 두고, 칸을 떠날 때 잘못된 곳을 그 칸 아래에 알립니다.
// 그리고 처음 열 때 자료가 다 올 때까지 화면을 숨겨 두었다가 한 번에 보여 줍니다(style.css의 .booting, 길어도 1.2초).
(function () {
  // ------------------------------------------------------------ 저장 중 표시
  // 누른 뒤 곧바로 시작한 저장만 그 단추의 일로 봅니다. 저장이 이어지면(올리고 나서 반영하기) 끝날 때까지 한 번으로 봅니다.
  const SHOW = 200, LINK = 400;
  let from = null, timer = 0;
  const running = new WeakMap();
  const arm = b => { from = b; clearTimeout(timer); timer = setTimeout(() => { if (!running.get(b)) from = null; }, LINK); };
  const button = e => e.target.closest?.('button');
  const busy = b => b?.getAttribute('aria-busy') === 'true';
  const stop = e => { e.preventDefault(); e.stopImmediatePropagation(); };
  addEventListener('click', e => { const b = button(e); if (busy(b)) return stop(e); from = null; if (b) arm(b); }, true);
  addEventListener('submit', e => { const b = e.submitter || e.target.querySelector('[type=submit]'); if (busy(b)) return stop(e); if (b) arm(b); }, true);
  // ------------------------------------------------------------ 처음 열 때
  // 칸이 하나씩 끼어들면 누르려던 것이 밀려납니다. 부른 자료가 다 오고 조금 조용하면 보여 줍니다.
  let open = 0, quiet = 0;
  const booting = () => document.body.classList.contains('booting');
  const settle = () => { clearTimeout(quiet); if (!open && booting()) quiet = setTimeout(() => document.body.classList.remove('booting'), 60); };
  addEventListener('load', settle);
  const net = window.fetch.bind(window), raw = (url, opt) => {
    if (!booting()) return net(url, opt);
    open++; clearTimeout(quiet); return net(url, opt).finally(() => { open--; if (document.readyState === 'complete') settle(); });
  };
  window.fetch = (url, opt = {}) => {
    const b = from;
    if (!b || (opt.method || 'GET').toUpperCase() === 'GET') return raw(url, opt);
    const n = running.get(b) || 0; running.set(b, n + 1); b.setAttribute('aria-busy', 'true');
    setTimeout(() => { if (busy(b)) b.classList.add('ui-wait'); }, SHOW);
    return raw(url, opt).finally(() => {
      const left = running.get(b) - 1; running.set(b, left); if (left) return;
      b.removeAttribute('aria-busy'); b.classList.remove('ui-wait'); if (from === b) arm(b);
    });
  };

  // ------------------------------------------------------------ 칸을 떠날 때 확인
  let count = 0, down = false, waiting = [];
  function wrong(x) {
    const v = x.validity, twin = x.dataset.same && document.getElementById(x.dataset.same);
    if (v.badInput) return '숫자로 적어 주세요.';
    if (!x.value) return '';                                  // 비워 둔 칸은 저장할 때 알립니다
    if (v.tooShort) return `${x.minLength}자 이상 적어 주세요. 지금 ${x.value.length}자입니다.`;
    if (v.rangeUnderflow) return `${x.min} 이상으로 적어 주세요.`;
    if (v.rangeOverflow) return `${x.max} 이하로 적어 주세요.`;
    if (v.stepMismatch) return Number(x.step || 1) === 1 ? '소수점 없이 적어 주세요.' : `${x.step} 단위로 적어 주세요.`;
    if (v.typeMismatch) return x.type === 'url' ? 'https://로 시작하는 주소를 적어 주세요.' : '주소 모양을 다시 봐 주세요.';
    if (v.patternMismatch) return x.title || '모양을 다시 봐 주세요.';
    return twin && twin.value !== x.value ? '위에 적은 것과 다릅니다.' : '';
  }
  function clear(x) {
    const id = x.dataset.wrong; if (!id) return;
    document.getElementById(id)?.remove(); delete x.dataset.wrong; x.removeAttribute('aria-invalid'); x.removeAttribute('aria-describedby');
  }
  function check(x) {
    if (!x.isConnected || x === document.activeElement || !x.offsetParent) return;
    clear(x); const text = wrong(x); if (!text) return;
    const note = document.createElement('small'); note.className = 'ui-wrong'; note.id = x.dataset.wrong = `uiWrong${++count}`; note.textContent = text;
    note.setAttribute('role', 'status'); x.setAttribute('aria-invalid', 'true'); x.setAttribute('aria-describedby', note.id); x.after(note);
  }
  // 칸을 떠나려고 단추를 누르는 중이면 손을 뗀 뒤에 알립니다. 먼저 알리면 화면이 밀려 엉뚱한 곳이 눌립니다.
  const flush = () => { down = false; setTimeout(() => { const all = waiting; waiting = []; all.forEach(check); }); };
  addEventListener('pointerdown', () => { down = true; }, true);
  for (const t of ['pointerup', 'pointercancel', 'dragend']) addEventListener(t, flush, true);
  addEventListener('focusout', e => { const x = e.target; if (!x.matches?.('input,textarea') || !x.validity || x.readOnly) return; if (down) waiting.push(x); else setTimeout(() => check(x)); }, true);
  addEventListener('input', e => { const x = e.target; if (!x.dataset) return; clear(x); if (x.id) document.querySelectorAll(`[data-same="${CSS.escape(x.id)}"]`).forEach(clear); }, true);
})();
