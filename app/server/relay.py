"""The outside half of 기기 고장 접수: a small Google Apps Script the school puts in its own Google account.

The CampusView server stays inside the school network. It only calls out to this script; nothing outside can call in.
The script keeps the open tickets the server gave it, shows them to a repair technician who holds a personal link, and
keeps what the technician wrote until the server has fetched it. script(key) returns the text to paste, page included.

What each side may do: the server proves itself with a key only it and the script hold. A technician's link carries a long
random token; the script stores only its SHA-256, so the script's storage alone opens nothing.
"""
import json

VERSION = 2          # raise it whenever CODE or PAGE changes: the settings then ask for the new code

CODE = r'''// CampusView 기사님 연결 (학교 구글 계정의 Apps Script에 붙여 넣는 코드)
// 이 코드에는 우리 학교 서버의 연결 열쇠가 들어 있습니다. 다른 사람에게 보내지 마세요.
const KEY = __KEY__;
const VERSION = __VERSION__;
const PAGE = __PAGE__;
const STATUSES = ['방문 예정', '수리 중', '부품 대기', '완료', '수리 불가'];
const MAX_WAITING = 60;   // 학교가 아직 가져가지 않은 기록의 최대 수

const props = () => PropertiesService.getScriptProperties();
const hex = bytes => bytes.map(b => ('0' + (b & 255).toString(16)).slice(-2)).join('');
const sha = text => hex(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, String(text), Utilities.Charset.UTF_8));
const json = data => ContentService.createTextOutput(JSON.stringify(data)).setMimeType(ContentService.MimeType.JSON);

function locked(work) {
  const lock = LockService.getScriptLock(); lock.waitLock(20000);
  try { return work(); } finally { lock.releaseLock(); }
}
function parts(all, prefix) {
  return Object.keys(all).filter(k => k.indexOf(prefix) === 0).map(k => JSON.parse(all[k]));
}

// 기사님이 링크를 열었을 때
function doGet() {
  return HtmlService.createHtmlOutput(PAGE).setTitle('기기 고장 접수').addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

// 학교 서버가 부를 때
function doPost(e) {
  let ask;
  try { ask = JSON.parse(e.postData.contents); } catch (err) { return json({ ok: false, error: 'format' }); }
  if (!ask || sha(ask.key) !== sha(KEY)) return json({ ok: false, error: 'key' });
  return json(locked(() => {
    const store = props(), all = store.getProperties();
    if (Array.isArray(ask.ack)) ask.ack.forEach(id => { const k = 'n:' + id; if (k in all) { store.deleteProperty(k); delete all[k]; } });
    if (ask.state) {
      const next = { techs: JSON.stringify(ask.state.techs), hash: ask.state.hash, school: String(ask.state.school || '') };
      ask.state.tickets.forEach(t => { next['t:' + t.id] = JSON.stringify(t); });
      Object.keys(all).filter(k => k.indexOf('t:') === 0 && !(k in next)).forEach(k => store.deleteProperty(k));
      store.setProperties(next);
      Object.keys(all).filter(k => k.indexOf('t:') === 0).forEach(k => delete all[k]);
      Object.assign(all, next);
    }
    // 새 접수 메일: 학교가 등록한 기사님 주소로만 보냅니다.
    const known = JSON.parse(all.techs || '[]').map(t => t.email).filter(Boolean), mailed = [];
    (ask.mail || []).forEach(m => {
      if (known.indexOf(m.to) < 0) return;
      try { MailApp.sendEmail(m.to, m.subject, m.body); mailed.push(m.id); } catch (err) { /* 하루 한도를 넘으면 다음에 다시 */ }
    });
    return { ok: true, version: VERSION, hash: all.hash || '', notes: parts(all, 'n:'), mailed: mailed };
  }));
}

function who(all, token) {
  if (typeof token !== 'string' || token.length < 30 || token.length > 100) return null;
  const mine = sha(token);
  return JSON.parse(all.techs || '[]').filter(t => t.hash === mine)[0] || null;
}
function show(all, tech) {
  const waiting = parts(all, 'n:').sort((a, b) => a.at - b.at);
  const tickets = parts(all, 't:').filter(t => t.tech === tech.id).map(t => {
    waiting.filter(n => n.ticket === t.id && n.tech === tech.id).forEach(n => {
      t.notes.push({ at: n.at, side: 'tech', name: tech.name, text: n.text, status: n.status, visit: n.visit, waiting: true });
      if (n.status) t.status = n.status;
      if (n.visit) t.visit = n.visit;
    });
    return t;
  });
  return { ok: true, school: all.school || '', name: tech.name, statuses: STATUSES, tickets: tickets };
}

// 기사님 화면이 부르는 두 가지
function load(token) {
  const all = props().getProperties(), tech = who(all, token);
  return tech ? show(all, tech) : { ok: false };
}
function write(token, note) {
  return locked(() => {
    const store = props(), all = store.getProperties(), tech = who(all, token);
    if (!tech) return { ok: false };
    const ticket = all['t:' + (note && note.ticket)] ? JSON.parse(all['t:' + note.ticket]) : null;
    if (!ticket || ticket.tech !== tech.id) return { ok: false, error: '이 접수는 더 볼 수 없습니다. 새로 고쳐 주세요.' };
    const text = String(note.text || '').trim().slice(0, 500), status = STATUSES.indexOf(note.status) < 0 ? '' : note.status;
    const visit = /^\d{4}-\d\d-\d\d$/.test(note.visit || '') ? note.visit : '';
    if (!text && !status && !visit) return { ok: false, error: '적은 내용이 없습니다.' };
    if (parts(all, 'n:').length >= MAX_WAITING) return { ok: false, error: '학교 서버가 기록을 아직 가져가지 못했습니다. 학교에 전화해 주세요.' };
    const n = { id: Utilities.getUuid(), ticket: ticket.id, tech: tech.id, at: Date.now(), text: text, status: status, visit: visit };
    store.setProperty('n:' + n.id, JSON.stringify(n));
    all['n:' + n.id] = JSON.stringify(n);
    return show(all, tech);
  });
}
'''

PAGE = r'''<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><base target="_top"><style>
*{box-sizing:border-box}body{margin:0;background:#f1f5f9;color:#0f172a;font:16px/1.5 -apple-system,"Malgun Gothic","Apple SD Gothic Neo",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:680px;margin:0 auto;padding:16px}h1{font-size:22px;margin:4px 0}h2{font-size:18px;margin:0 0 4px}p{margin:4px 0}.soft{color:#475569;font-size:14px}
.card{background:#fff;border:1px solid #dbe3ec;border-radius:12px;padding:16px;margin:12px 0}.pill{display:inline-block;padding:1px 10px;border-radius:99px;background:#e0ecff;color:#1e4fc2;font-size:14px;font-weight:700}
.pill.end{background:#e2e8f0;color:#334155}button,input,select,textarea{font:inherit}button{min-height:44px;padding:8px 16px;border:1px solid #cbd5e1;border-radius:8px;background:#fff;color:inherit}
button.main{background:#2563eb;border-color:#2563eb;color:#fff;font-weight:700;width:100%}button:disabled{opacity:.6}label{display:block;font-weight:700;margin:12px 0}label small{font-weight:400;color:#475569}
select,input,textarea{display:block;width:100%;min-height:44px;margin-top:4px;padding:8px 12px;border:1px solid #94a3b8;border-radius:8px;background:#fff;color:inherit}ul{list-style:none;margin:12px 0 0;padding:0}
li{padding:8px 0;border-top:1px solid #e2e8f0}dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:12px 0}dt{color:#475569}dd{margin:0}.what{padding:12px;border-radius:8px;background:#f8fafc;white-space:pre-wrap}
.text{white-space:pre-wrap}.bad{color:#b42318}summary{padding:8px 0;min-height:44px;cursor:pointer;color:#1e4fc2;font-weight:700}.top{display:flex;justify-content:space-between;align-items:center;gap:12px}</style></head>
<body><main id="app"><p>불러오는 중입니다…</p></main><script>
var app = document.getElementById('app'), token = '', data = null, END = ['완료', '수리 불가', '취소'];
function h(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return '&#' + c.charCodeAt(0) + ';'; }); }
function when(ms) { var d = new Date(ms); return (d.getMonth() + 1) + '월 ' + d.getDate() + '일 ' + d.getHours() + ':' + ('0' + d.getMinutes()).slice(-2); }
function day(s) { var p = s.split('-'); return +p[1] + '월 ' + +p[2] + '일'; }
function call(name, args, done) {
  var run = google.script.run.withSuccessHandler(done).withFailureHandler(function () { done({ ok: false, error: '보내지 못했습니다. 인터넷 연결을 확인하고 다시 눌러 주세요.' }); });
  run[name].apply(run, args);
}
function card(t) {
  var ended = END.indexOf(t.status) >= 0;
  var rows = [['위치', t.place], ['기기', [t.kind, t.name].filter(function (x, i, a) { return x && a.indexOf(x) === i; }).join(' · ')], ['모델', t.model], ['관리번호', t.mgmt], ['신청자', t.by], ['비밀번호', t.access], ['접수', when(t.at)], ['방문', t.visit && day(t.visit)]];
  var notes = t.notes.map(function (n) { return '<li><b>' + h(n.side === 'tech' ? n.name : '학교') + '</b> <span class="soft">' + when(n.at) + (n.status ? ' · ' + h(n.status) : '') + (n.visit ? ' · ' + day(n.visit) + ' 방문' : '') + (n.waiting ? ' · 학교로 보내는 중' : '') + '</span>' + (n.text ? '<div class="text">' + h(n.text) + '</div>' : '') + '</li>'; }).join('');
  var past = (t.past || []).map(function (p) { return '<li><span class="soft">' + day(p.date) + ' · ' + h(p.status) + '</span><div class="text">' + h(p.what) + (p.fix ? '<br>→ ' + h(p.fix) : '') + '</div></li>'; }).join('');
  return '<section class="card" data-id="' + h(t.id) + '"><div class="top"><h2>' + h(t.place || t.name || t.kind) + '</h2><span class="pill' + (ended ? ' end' : '') + '">' + h(t.status) + '</span></div><p class="soft">접수 ' + t.no + '번</p><p class="what">' + h(t.what) + '</p><dl>' +
    rows.filter(function (r) { return r[1]; }).map(function (r) { return '<dt>' + r[0] + '</dt><dd>' + h(r[1]) + '</dd>'; }).join('') + '</dl>' +
    (notes ? '<ul>' + notes + '</ul>' : '') + (past ? '<details><summary>이 기기의 지난 수리 ' + t.past.length + '건</summary><ul>' + past + '</ul></details>' : '') +
    (ended ? '' : '<form><label>진행 상태<select name="status"><option value="">그대로 두기</option>' + data.statuses.map(function (s) { return '<option>' + h(s) + '</option>'; }).join('') + '</select></label><label>방문할 날 <small>정했을 때만</small><input type="date" name="visit"></label>' +
    '<label>고장 원인과 처리 내용<textarea name="text" rows="3" maxlength="500" placeholder="예: 전원부 고장. 부품을 주문했습니다."></textarea></label><p class="bad" role="alert"></p><button class="main">학교에 보내기</button></form>') + '</section>';
}
function draw(d) {
  if (!d || !d.ok) { app.innerHTML = '<div class="card"><h1>열 수 없는 링크입니다</h1><p>' + h(d && d.error || '링크가 바뀌었거나 끊겼습니다. 학교에 새 링크를 부탁해 주세요.') + '</p></div>'; return; }
  data = d;
  var open = d.tickets.filter(function (t) { return END.indexOf(t.status) < 0; }).sort(function (a, b) { return a.at - b.at; }), ended = d.tickets.filter(function (t) { return END.indexOf(t.status) >= 0; }).sort(function (a, b) { return b.at - a.at; });
  app.innerHTML = '<div class="top"><div><h1>기기 고장 접수</h1><p class="soft">' + h(d.school) + (d.school ? ' · ' : '') + h(d.name) + '님</p></div><button type="button" id="again">새로 고침</button></div>' +
    (open.length ? open.map(card).join('') : '<div class="card"><p>지금 처리할 접수가 없습니다.</p></div>') +
    (ended.length ? '<details class="card"><summary>최근에 끝난 접수 ' + ended.length + '건</summary>' + ended.map(card).join('') + '</details>' : '') +
    '<p class="soft">이 링크는 ' + h(d.name) + '님 전용입니다. 다른 사람에게 보내지 마세요. 적은 내용은 1~2분 안에 학교로 전달됩니다.</p>';
  document.getElementById('again').onclick = function () { this.disabled = true; call('load', [token], draw); };
}
app.addEventListener('submit', function (e) {
  e.preventDefault();
  var f = e.target, button = f.querySelector('button'), bad = f.querySelector('.bad');
  var note = { ticket: f.closest('[data-id]').getAttribute('data-id'), status: f.elements.status.value, visit: f.elements.visit.value, text: f.elements.text.value };
  if (!note.status && !note.visit && !note.text.trim()) { bad.textContent = '상태나 내용을 하나는 적어 주세요.'; return; }
  button.disabled = true; bad.textContent = '';
  call('write', [token, note], function (d) { if (d && d.ok) draw(d); else { button.disabled = false; bad.textContent = d && d.error || '보내지 못했습니다. 다시 눌러 주세요.'; } });
});
google.script.url.getLocation(function (at) { token = at.parameter.k || ''; call('load', [token], draw); });
</script></body></html>
'''


def script(key):
    page = json.dumps(PAGE, ensure_ascii=False).replace('</', '<\\/')
    return CODE.replace('__KEY__', json.dumps(key)).replace('__VERSION__', str(VERSION)).replace('__PAGE__', page)
