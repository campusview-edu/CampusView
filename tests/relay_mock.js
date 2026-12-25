// 구글 Apps Script 흉내: 학교가 붙여 넣는 코드(relay.py)를 고치지 않고 그대로 돌립니다.
// node relay_mock.js <코드 파일>  →  첫 줄에 포트를 찍습니다. /macros/s/…/exec 는 진짜처럼 302를 거쳐 답합니다.
const http = require('http'), crypto = require('crypto'), vm = require('vm'), fs = require('fs');
const store = {}, mails = [], answers = {};
const sandbox = {
  PropertiesService: { getScriptProperties: () => ({
    getProperties: () => ({ ...store }), deleteProperty: k => { delete store[k]; },
    setProperty: (k, v) => put(k, v), setProperties: o => Object.keys(o).forEach(k => put(k, o[k])) }) },
  LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
  // 진짜처럼 부호 있는 바이트를 돌려줍니다.
  Utilities: { DigestAlgorithm: { SHA_256: 1 }, Charset: { UTF_8: 1 }, getUuid: () => crypto.randomUUID(),
    computeDigest: (a, text) => [...crypto.createHash('sha256').update(text, 'utf8').digest()].map(b => (b > 127 ? b - 256 : b)) },
  ContentService: { MimeType: { JSON: 1 }, createTextOutput: text => ({ text, setMimeType() { return this; } }) },
  HtmlService: { createHtmlOutput: html => ({ html, setTitle() { return this; }, addMetaTag() { return this; } }) },
  MailApp: { sendEmail: (to, subject, body) => { mails.push({ to, subject, body }); } }
};
function put(k, v) { if (typeof v !== 'string' || Buffer.byteLength(v) > 9216) throw new Error('property too big: ' + k); store[k] = v; }
vm.createContext(sandbox); vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), sandbox);
const SHIM = `<meta name="viewport" content="width=device-width,initial-scale=1"><script>window.google={script:{url:{getLocation:f=>f({parameter:Object.fromEntries(new URLSearchParams(location.search))})},run:{withSuccessHandler(ok){const c={withFailureHandler(bad){return new Proxy({},{get:(_,n)=>(...a)=>fetch('/run',{method:'POST',body:JSON.stringify([n,a])}).then(r=>r.json()).then(ok,bad)})}};return c}}}};</script>`;
const server = http.createServer((req, res) => {
  let body = ''; req.setEncoding('utf8'); req.on('data', d => { body += d; }); req.on('end', () => {
    const url = new URL(req.url, 'http://x');
    try {
      if (url.pathname === '/run') { const [name, args] = JSON.parse(body); if (!['load', 'write'].includes(name)) throw new Error(name); return res.end(JSON.stringify(sandbox[name](...args))); }
      if (url.pathname === '/peek') return res.end(JSON.stringify({ store, mails }));
      if (url.pathname === '/echo') return res.end(answers[url.searchParams.get('id')] || '');
      if (req.method === 'POST') { const id = crypto.randomUUID(); answers[id] = sandbox.doPost({ postData: { contents: body } }).text; res.writeHead(302, { Location: `http://127.0.0.1:${server.address().port}/echo?id=${id}` }); return res.end(); }
      res.setHeader('Content-Type', 'text/html; charset=utf-8'); res.end(sandbox.doGet({}).html.replace('<head>', '<head>' + SHIM));
    } catch (e) { res.statusCode = 500; res.end(String(e.stack)); }
  });
});
server.listen(+process.argv[3] || 0, '127.0.0.1', () => console.log(server.address().port));
