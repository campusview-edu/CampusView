"""자료 취합: a teacher asks colleagues for something and gets it back in one place.

Four ways to answer: 'check' (a notice: read and confirmed, and printed as a register), 'file' (one file each), 'line' (the
given choices: one, several or in order of preference; or a short text) and 'table' (the asker's own Excel form, filled in by
everyone and joined into one workbook). 연수 이수증 stays in training.py: it is kept as proof,
is ordered by course and is what the tray program reads, while everything here is deleted some days after it closes.

Who may do what
  Every signed-in teacher may ask, unless the administrator has blocked them from collecting (training.py).
  Only the asker and the administrator see the answers. A one-line question may be opened to everyone who is asked.
  Without names ('secret'), who has answered and what was answered are stored apart (cl_ballots) with nothing that joins them,
  not even a time or an order. So nobody, the administrator included, can look it up, and an answer cannot be changed. The
  count is shown only after closing and from SECRET_MIN answers on; a running count would tell who had just answered. For the
  same reason it is not opened again once somebody has answered.
Recipients are rules (모두, 부서, 직위, 부장교사, 개인; grants.fits), read against the staff list every time: a teacher who
joins the department halfway is asked too, and one who left is no longer waited for. Who has answered stays on the list.

It closes by itself after its last day; only its asker opens it again, with a new last day. `keep` days after it closed, files
and answers are deleted, never before the asker has been told WARN_DAYS earlier. No thread does this: sweep() looks once a day
when a screen is opened.

Files lie outside the database as <runtime>/collect/<request>/<file id>.<type>; no name from a client is used in a path.
Standard library only, no network.
"""
import base64
import binascii
import hmac
import json
import re
import secrets
import shutil
import sqlite3
import tempfile
import zipfile
import zlib
from datetime import date, datetime, timedelta
from io import BytesIO
from urllib.parse import parse_qs, quote, urlsplit

staff = reminders = training = grants = features = tt = None

KINDS = {'check': '읽고 확인', 'file': '파일 올리기', 'line': '한 줄 답', 'table': '표 채우기'}
TYPES = ('all', 'head', 'position', 'dept', 'person')
KEEPS = (7, 14, 30, 60, 90)
KEEP = 30
WARN_DAYS = 3
SHOW_CLOSED = 14            # days a closed request stays on the list of someone who did not answer
FORGET_DAYS = 180           # the bare title of a request whose answers are gone
MAX_DAYS = 365
MAX_MINE, MAX_ALL, MAX_RULES = 50, 500, 100
MAX_CHOICES, MAX_CHOICE, MAX_ANSWER = 12, 40, 200
PICKS = ('one', 'many', 'rank')          # how many of the choices: one, several, or 1순위·2순위·...
MAX_NOTICE = 2000
SECRET_MIN = 3
MAX_FORM = 1024 * 1024
MAX_XLSX = 5 * 1024 * 1024
MAX_TOTAL = 500 * 1024 * 1024       # files of one request
MAX_COLS, MAX_LINES, MAX_CELL, MAX_LINES_ALL, MAX_HEAD = 40, 500, 1000, 20000, 10
UPLOAD_PATHS = frozenset(('/api/collect/upload',))
ITEM_ID = re.compile(r'[0-9a-f]{16}')
ZIP, OLE = b'PK\x03\x04', b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
FILE_TYPES = {'pdf': (b'%PDF-',), 'hwp': (OLE, b'HWP Document File'), 'hwpx': (ZIP,), 'docx': (ZIP,), 'xlsx': (ZIP,), 'pptx': (ZIP,),
              'jpg': (b'\xff\xd8\xff',), 'jpeg': (b'\xff\xd8\xff',), 'png': (b'\x89PNG\r\n\x1a\n',)}
XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
CLOSED = '마감된 취합입니다. 만든 선생님이 다시 열어야 낼 수 있습니다.'
GONE = '취합이 없거나 볼 수 없습니다.'
MACRO = '매크로가 든 엑셀 파일은 받지 않습니다. 엑셀에서 「Excel 통합 문서(*.xlsx)」로 저장해 올려 주세요.'


class Denied(Exception):
    """403: signed in, but not allowed."""


def bind(staff_module, reminders_module, training_module, grants_module, features_module, timetable_module):
    global staff, reminders, training, grants, features, tt
    staff, reminders, training, grants, features, tt = staff_module, reminders_module, training_module, grants_module, features_module, timetable_module


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS cl_items(id TEXT PRIMARY KEY, owner TEXT NOT NULL, owner_name TEXT NOT NULL, title TEXT NOT NULL, note TEXT NOT NULL,
            kind TEXT NOT NULL, spec TEXT NOT NULL, rules TEXT NOT NULL, open INTEGER NOT NULL, due TEXT NOT NULL, keep INTEGER NOT NULL,
            closed TEXT NOT NULL DEFAULT '', nagged TEXT NOT NULL DEFAULT '', warned TEXT NOT NULL DEFAULT '', wiped TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cl_forms(item_id TEXT PRIMARY KEY, name TEXT NOT NULL, body BLOB NOT NULL, given TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cl_answers(item_id TEXT NOT NULL, staff_id TEXT NOT NULL, name TEXT NOT NULL, dept TEXT NOT NULL,
            answer TEXT NOT NULL, count INTEGER NOT NULL, at TEXT NOT NULL, PRIMARY KEY(item_id, staff_id));
        CREATE TABLE IF NOT EXISTS cl_files(id TEXT PRIMARY KEY, item_id TEXT NOT NULL, staff_id TEXT NOT NULL, folder TEXT NOT NULL,
            filename TEXT NOT NULL, shown TEXT NOT NULL, size INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS cl_files_item ON cl_files(item_id, staff_id);
        CREATE TABLE IF NOT EXISTS cl_ballots(id TEXT PRIMARY KEY, item_id TEXT NOT NULL, answer TEXT NOT NULL) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS cl_ballots_item ON cl_ballots(item_id);
        CREATE TABLE IF NOT EXISTS cl_trash(folder TEXT NOT NULL, filename TEXT NOT NULL, PRIMARY KEY(folder, filename));''')


def today():
    return reminders.local_now().date()


# ------------------------------------------------------------------ when it closes, and when it is deleted
def last_day(item):
    return min(item['due'], item['closed'] or item['due'])


def is_closed(item):
    return bool(item['closed'] or item['wiped']) or today().isoformat() > item['due']


def wipe_day(item):
    """The earliest day the answers go: `keep` days after it closed, and WARN_DAYS after its asker was told."""
    days = [date.fromisoformat(last_day(item)) + timedelta(days=item['keep'])]
    if item['warned']:
        days.append(date.fromisoformat(item['warned']) + timedelta(days=WARN_DAYS))
    return max(days)


def day_text(iso):
    d = date.fromisoformat(iso)
    return f'{d.month}월 {d.day}일({reminders.WEEKDAYS[d.weekday()]})'


def root(handler):
    return handler.store.path.parent / 'collect'


def _discard(db, where, *args):
    """Forget stored files. They go from the disk after the commit (empty_trash), so a failure in between loses nothing."""
    db.execute(f'INSERT OR IGNORE INTO cl_trash SELECT folder, filename FROM cl_files WHERE {where}', args)
    db.execute(f'DELETE FROM cl_files WHERE {where}', args)


def _wipe(db, iid):
    _discard(db, 'item_id=?', iid)
    db.execute('DELETE FROM cl_answers WHERE item_id=?', (iid,))
    db.execute('DELETE FROM cl_ballots WHERE item_id=?', (iid,))
    db.execute('DELETE FROM cl_forms WHERE item_id=?', (iid,))
    _untell(db, iid)


def empty_trash(handler, db):
    """A file that cannot be deleted now (open on the server PC) is tried again with the next sweep."""
    rows = db.execute('SELECT folder, filename FROM cl_trash').fetchall()
    for r in rows:
        try:
            (root(handler) / r['folder'] / r['filename']).unlink(missing_ok=True)
        except OSError:
            continue
        db.execute('DELETE FROM cl_trash WHERE folder=? AND filename=?', (r['folder'], r['filename']))
        try:
            (root(handler) / r['folder']).rmdir()        # only when it is empty
        except OSError:
            pass
    if rows:
        db.commit()


def sweep(handler, db):
    """Once a day, with an ordinary request: tell askers what will be deleted, and delete what is due. Runs with the feature off too."""
    now, store = today(), handler.store
    if getattr(store, 'collect_swept', None) == now:
        return
    try:
        if db.execute('SELECT 1 FROM cl_items').fetchone():
            db.execute('BEGIN IMMEDIATE')
            for item in db.execute('SELECT * FROM cl_items').fetchall():
                if item['wiped']:
                    if now > date.fromisoformat(item['wiped']) + timedelta(days=FORGET_DAYS):
                        db.execute('DELETE FROM cl_items WHERE id=?', (item['id'],))
                    continue
                if not is_closed(item):
                    continue
                _untell(db, item['id'])
                if item['warned'] and now >= wipe_day(item):
                    _wipe(db, item['id'])
                    db.execute("UPDATE cl_items SET wiped=?, spec='{}' WHERE id=?", (now.isoformat(), item['id']))
                elif not item['warned'] and now >= wipe_day(item) - timedelta(days=WARN_DAYS):
                    gone = max(wipe_day(item), now + timedelta(days=WARN_DAYS)).isoformat()
                    db.execute('UPDATE cl_items SET warned=? WHERE id=?', (now.isoformat(), item['id']))
                    if '#' not in item['owner']:
                        reminders.notify(db, item['owner'], f'collect-wipe:{item["id"]}', '취합한 자료가 곧 지워집니다',
                                         f'{item["title"]}\n{day_text(gone)}에 받은 답과 파일을 지웁니다. 필요하면 그 전에 「자료 취합」에서 내려받아 주세요.', gone)
            db.commit()
        empty_trash(handler, db)
        store.collect_swept = now
    except sqlite3.OperationalError:            # busy: the next request tries again
        db.rollback()


# ------------------------------------------------------------------ who is asked
def fits(rule, person):
    return rule['type'] == 'all' or grants.fits(rule, person['id'], person)


def targets(item, people):
    """Today's recipients, in the order of 부서 and name."""
    rules = json.loads(item['rules'])
    return sorted((p for p in people if any(fits(r, p) for r in rules)), key=lambda p: (p.get('dept') or '', p['name']))


def _groups(people):
    return {k: sorted({(p.get(k) or '').strip() for p in people} - {''}) for k in ('dept', 'position')}


def clean_rules(given, people, before=()):
    if not isinstance(given, list) or not 1 <= len(given) <= MAX_RULES:
        raise ValueError('받을 사람을 골라 주세요.')
    known = {'all': [''], 'head': [''], **_groups(people), 'person': {p['id'] for p in people}}
    out = []
    for r in given:
        if not isinstance(r, dict) or r.get('type') not in TYPES or not isinstance(r.get('who'), str):
            raise ValueError('받을 사람 형식이 올바르지 않습니다.')
        r = {'type': r['type'], 'who': r['who']}
        if r['who'] not in known[r['type']] and r not in before:
            raise ValueError('교직원 명렬에 없는 부서·직위·선생님입니다. 화면을 새로 열어 다시 골라 주세요.')
        if r not in out:
            out.append(r)
    return out


def _tell(db, item, people):
    check = item['kind'] == 'check'
    note = f'{item["owner_name"]} 선생님이 ' + (f'알립니다. {day_text(item["due"])}까지 「자료 취합」에서 읽고 [확인]을 눌러 주세요.' if check else f'요청했습니다. {day_text(item["due"])}까지 「자료 취합」에서 내 주세요.') + (f'\n{item["note"]}' if item['note'] else '')
    for uid in people:
        reminders.notify(db, uid, f'collect:{item["id"]}', f'{"읽을 전달사항" if check else "낼 자료"}: {item["title"]}', note, item['due'])


def _untell(db, iid, uid=None):
    """Nobody is asked for what they have handed in, or can no longer hand in."""
    db.execute('DELETE FROM rm_news WHERE tag=? AND acked=0' + (' AND staff_id=?' if uid else ''), (f'collect:{iid}',) + ((uid,) if uid else ()))


# ------------------------------------------------------------------ signed in as
def context(handler, db):
    """The teacher (their own requests and answers) and, in the same browser, the administrator (everyone's requests)."""
    session, me = handler.session(db), staff.current(handler, db)
    ctx = {'admin': bool(session), 'uid': me['id'] if me else '', 'csrf': [x['csrf'] for x in (me, session) if x]}
    ctx['who'] = ctx['uid'] or ('admin:' + session['username'] if session else '')
    ctx['person'] = {**json.loads(me['payload']), 'id': me['id']} if me else None
    ctx['blocked'] = bool(me) and training._blocked(db, me['id'])
    return ctx


def _signed(ctx, handler):
    return any(hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), c) for c in ctx['csrf'])


def upload_refusal(handler, db, path):
    """(status, message) when the headers alone show that the sender may not upload, else None."""
    ctx = context(handler, db)
    if not ctx['uid']:
        return 401, training.SIGN_IN
    return None if _signed(ctx, handler) else (403, training.BAD_CSRF)


def _runs(ctx, item):
    return ctx['admin'] or bool(ctx['uid']) and item['owner'] == ctx['uid'] and not ctx['blocked']


def _item(db, iid):
    row = db.execute('SELECT * FROM cl_items WHERE id=?', (iid,)).fetchone() if isinstance(iid, str) and ITEM_ID.fullmatch(iid) else None
    if not row:
        raise LookupError(GONE)
    return row


def _running(db, ctx, iid):
    item = _item(db, iid)
    if not _runs(ctx, item):
        raise LookupError(GONE)         # the same answer as for no request at all, so ids cannot be probed
    return item


def _asked(ctx, item):
    return bool(ctx['person']) and any(fits(r, ctx['person']) for r in json.loads(item['rules']))


def _answering(db, ctx, iid):
    item = _item(db, iid)
    if not _asked(ctx, item):
        raise LookupError(GONE)
    if is_closed(item):
        raise Denied(CLOSED)
    return item


# ------------------------------------------------------------------ reads
def _view(item, names):
    spec = json.loads(item['spec'])
    return {'id': item['id'], 'title': item['title'], 'note': item['note'], 'kind': item['kind'], 'owner': names.get(item['owner'], item['owner_name']),
            'due': item['due'], 'dueText': day_text(item['due']), 'closed': is_closed(item), 'open': bool(item['open']), 'choices': spec.get('choices', []),
            'columns': spec.get('columns', []), 'wiped': item['wiped'], 'pick': spec.get('pick', 'one'), 'max': spec.get('max', 1), 'secret': bool(spec.get('secret'))}


def _said(item, answer):
    """An answer as people read it. Several choices are stored one a line, in order."""
    if item['kind'] != 'line':
        return ''
    picks = answer.split('\n')
    return ', '.join(f'{n}순위 {x}' for n, x in enumerate(picks, 1)) if json.loads(item['spec']).get('pick') == 'rank' and answer else ', '.join(picks)


def result_of(db, item):
    """{'rows': [{'choice', 'counts': [per rank]}], 'texts': answers without a name, 'hidden': why nothing is shown}"""
    spec = json.loads(item['spec'])
    if item['kind'] != 'line' or item['wiped']:
        return {'rows': [], 'texts': [], 'hidden': ''}
    if spec.get('secret'):
        given = [r['answer'] for r in db.execute('SELECT answer FROM cl_ballots WHERE item_id=? ORDER BY id', (item['id'],))]
        if not is_closed(item):
            return {'rows': [], 'texts': [], 'hidden': '이름 없이 받는 취합은 마감한 뒤에 결과가 나옵니다.'}
        if len(given) < SECRET_MIN:
            return {'rows': [], 'texts': [], 'hidden': f'답이 {SECRET_MIN}명보다 적어 결과를 보이지 않습니다. 누구의 답인지 짐작할 수 있기 때문입니다.'}
    else:
        given = [r['answer'] for r in db.execute('SELECT answer FROM cl_answers WHERE item_id=?', (item['id'],))]
    choices, ranks = spec.get('choices', []), spec.get('max', 1) if spec.get('pick') == 'rank' else 1
    rows = []
    for c in choices:
        at = [x.split('\n').index(c) for x in given if c in x.split('\n')]
        rows.append({'choice': c, 'counts': [at.count(n) for n in range(ranks)] if ranks > 1 else [len(at)]})
    return {'rows': rows, 'texts': given if spec.get('secret') and not choices else [], 'hidden': ''}


def _mine(db, item, uid):
    a = db.execute('SELECT * FROM cl_answers WHERE item_id=? AND staff_id=?', (item['id'], uid)).fetchone() if uid else None
    if not a:
        return None
    f = db.execute('SELECT id, shown FROM cl_files WHERE item_id=? AND staff_id=?', (item['id'], uid)).fetchone()
    return {'at': a['at'], 'answer': _said(item, a['answer']), 'picks': a['answer'].split('\n') if item['kind'] == 'line' else [], 'count': a['count'], 'file': dict(f) if f else None}


def overview(db, ctx):
    people = grants._people(db)
    names, inbox, made = {p['id']: p['name'] for p in people}, [], []
    recent = (today() - timedelta(days=SHOW_CLOSED)).isoformat()
    for item in db.execute('SELECT * FROM cl_items ORDER BY due, created_at').fetchall():
        view = _view(item, names)
        if ctx['uid'] and not item['wiped']:
            mine, asked = _mine(db, item, ctx['uid']), _asked(ctx, item)
            if mine or asked and (not view['closed'] or last_day(item) >= recent):
                inbox.append({**view, 'asked': asked, 'mine': mine})
        if _runs(ctx, item):
            to = {p['id'] for p in targets(item, people)}
            done = {r['staff_id'] for r in db.execute('SELECT staff_id FROM cl_answers WHERE item_id=?', (item['id'],))}
            made.append({**view, 'own': item['owner'] == ctx['uid'], 'total': len(to | done), 'done': len(done),
                         'wipe': '' if item['wiped'] else wipe_day(item).isoformat()})
    return {'signedIn': bool(ctx['uid']), 'admin': ctx['admin'], 'blocked': ctx['blocked'], 'csrfToken': ctx['csrf'][0], 'inbox': inbox, 'made': [x for x in made if not x['closed']] + [x for x in made[::-1] if x['closed']],
            'count': sum(1 for x in inbox if x['asked'] and not x['closed'] and not x['mine']),
            'keeps': KEEPS, 'keep': KEEP, 'types': sorted(FILE_TYPES), 'maxFile': training.MAX_PDF, 'maxXlsx': MAX_XLSX}


def roster(db, item):
    """Everyone asked, and everyone who answered while they were."""
    people, answers = grants._people(db), {a['staff_id']: a for a in db.execute('SELECT * FROM cl_answers WHERE item_id=?', (item['id'],))}
    files = {f['staff_id']: f for f in db.execute('SELECT * FROM cl_files WHERE item_id=?', (item['id'],))}
    asked, out = targets(item, people), []
    known = {p['id']: p for p in people}
    left = [known.get(sid) or {'id': sid, 'name': a['name'], 'dept': a['dept']} for sid, a in answers.items() if sid not in {p['id'] for p in asked}]
    for p in asked + sorted(left, key=lambda p: (p.get('dept') or '', p['name'])):
        a, f = answers.get(p['id']), files.get(p['id'])
        out.append({'id': p['id'], 'name': p['name'], 'dept': p.get('dept') or '', 'position': p.get('position') or '', 'done': bool(a), 'at': a['at'] if a else '',
                    'answer': _said(item, a['answer']) if a else '', 'count': a['count'] if a else 0,
                    'file': {'id': f['id'], 'shown': f['shown'], 'size': f['size']} if f else None, 'asked': len(out) < len(asked)})
    return out


def _local(at):
    return datetime.fromisoformat(at).astimezone().strftime('%Y-%m-%d %H:%M') if at else ''


def workbook(db, item):
    """Every cell is written as text ('@' cells), so nothing a colleague typed can run as a formula, also after editing the cell."""
    people, kind = roster(db, item), item['kind']
    if kind == 'check':
        return register(item, people)
    last = {'line': '답', 'file': '낸 파일', 'table': '낸 줄 수'}[kind]
    status = [[(x, 1) for x in ('이름', '부서', '직위', last, '낸 때')]] + [
        [(x, 0) for x in (p['name'], p['dept'], p['position'], (p['answer'] or ('냄' if p['done'] else '')) if kind == 'line' else (p['file'] or {}).get('shown', '') if kind == 'file' else str(p['count'] or ''),
                          _local(p['at']))] for p in people]
    sheets = [{'name': '제출 현황', 'rows': status, 'widths': [12, 14, 12, 40 if kind != 'table' else 10, 18], 'freeze': (1, 0)}]
    found = result_of(db, item)
    if found['rows']:
        ranks = len(found['rows'][0]['counts'])
        rows = [[(x, 1) for x in ['고를 답'] + ([f'{n}순위' for n in range(1, ranks + 1)] + ['합계'] if ranks > 1 else ['고른 사람'])]]
        rows += [[(x, 0) for x in [r['choice']] + [str(n) for n in r['counts']] + ([str(sum(r['counts']))] if ranks > 1 else [])] for r in found['rows']]
        sheets.insert(0, {'name': '집계', 'rows': rows, 'widths': [30] + [10] * (ranks + 1), 'freeze': (1, 0)})
    elif found['texts']:
        sheets.insert(0, {'name': '받은 답', 'rows': [[('답(이름 없음)', 1)]] + [[(x, 0)] for x in found['texts']], 'widths': [80], 'freeze': (1, 0)})
    if kind == 'table':
        spec = json.loads(item['spec'])
        above, columns = spec['above'], spec['columns']
        rows = [[('', 0), ('', 0)] + [(x, 4) for x in line] for line in above] + [[(x, 1) for x in ['이름', '부서'] + columns]]
        lines = {a['staff_id']: json.loads(a['answer']) for a in db.execute('SELECT staff_id, answer FROM cl_answers WHERE item_id=?', (item['id'],))}
        for p in people:
            rows += [[(x, 0) for x in [p['name'], p['dept']] + line] for line in lines.get(p['id'], ())]
        sheets.insert(0, {'name': '합친 표', 'rows': rows, 'widths': [12, 14] + [min(40, max(10, 2 * len(c) + 2)) for c in columns], 'freeze': (len(above) + 1, 0)})
    return tt.write_xlsx(sheets)


def register(item, people):
    """등록부: who was told and when each confirmed it. The time is the proof; it is not an electronic signature, and says so."""
    done = sum(1 for p in people if p['done'])
    rows = [[(item['title'], 1)], [(f'{item["owner_name"]} 선생님 · {day_text(item["due"])}까지 · {len(people)}명 중 {done}명 확인', 0)],
            [('본인이 교직원 로그인을 하고 누른 시각입니다. 법에서 말하는 전자서명은 아닙니다.', 0)], [],
            [(x, 1) for x in ('번호', '부서', '직위', '이름', '확인한 때')]]
    rows += [[(x, 0) for x in (str(n), p['dept'], p['position'], p['name'], _local(p['at']))] for n, p in enumerate(people, 1)]
    return tt.write_xlsx([{'name': '등록부', 'rows': rows, 'widths': [8, 16, 14, 14, 20], 'freeze': (5, 0)}])


def _get(handler, db, ctx, route):
    iid = parse_qs(urlsplit(handler.path).query).get('id', [''])[0]
    if route == 'me':
        return handler.reply(200, overview(db, ctx))
    if route == 'people':
        people = grants._people(db)
        return handler.reply(200, {**_groups(people), 'heads': sum(1 for p in people if fits({'type': 'head', 'who': ''}, p)), 'total': len(people),
                                   'person': [{'id': p['id'], 'name': p['name'], 'dept': p['dept']} for p in reminders.directory(db)]})
    if route == 'file':
        f = db.execute('SELECT * FROM cl_files WHERE id=?', (iid,)).fetchone()
        item = _item(db, f['item_id'] if f else '')
        if f['staff_id'] != ctx['uid'] or not ctx['uid']:
            _running(db, ctx, item['id'])
            _log(db, handler, ctx, '취합 파일 내려받기', item, f['staff_id'], f['shown'])
            db.commit()
        try:
            body = (root(handler) / f['folder'] / f['filename']).read_bytes()
        except OSError:
            raise LookupError('서버에 저장된 파일을 찾을 수 없습니다. 낸 선생님에게 다시 올려 달라고 하세요.') from None
        return handler.devices.send_file(handler, body, f['shown'])
    if route in ('form.xlsx', 'shared'):
        item = _item(db, iid)
        if not _asked(ctx, item) and not _runs(ctx, item):
            raise LookupError(GONE)
        if route == 'shared':
            if not item['open'] or item['wiped']:
                raise Denied('서로 보이게 한 취합이 아닙니다.')
            secret = json.loads(item['spec']).get('secret')
            return handler.reply(200, {'answers': [] if secret else [{k: p[k] for k in ('name', 'dept', 'answer')} for p in roster(db, item) if p['done']], 'result': result_of(db, item)})
        form = db.execute('SELECT * FROM cl_forms WHERE item_id=?', (iid,)).fetchone()
        if not form:
            raise LookupError('양식이 없습니다.')
        return handler.devices.send_file(handler, form['body'], form['name'], XLSX_MIME)
    item = _running(db, ctx, iid)
    if route == 'detail':
        people = roster(db, item)
        if item['owner'] != ctx['uid']:
            training.audit_view(db, handler, ctx['who'], '취합한 답 보기', iid)
        names = {p['id']: p['name'] for p in grants._people(db)}
        return handler.reply(200, {**_view(item, names), 'own': item['owner'] == ctx['uid'], 'keep': item['keep'], 'people': people, 'result': result_of(db, item),
                                   'rules': [{**r, 'label': '모두' if r['type'] == 'all' else grants._label(r, names)} for r in json.loads(item['rules'])],
                                   'waiting': sum(1 for p in people if p['asked'] and not p['done']), 'nagged': item['nagged'] == today().isoformat(),
                                   'wipe': '' if item['wiped'] else wipe_day(item).isoformat(), 'wipeText': '' if item['wiped'] else day_text(wipe_day(item).isoformat())})
    if item['wiped']:
        raise LookupError('보관 기간이 지나 답과 파일을 지웠습니다.')
    if route == 'result.xlsx':
        body = workbook(db, item)
        _log(db, handler, ctx, '취합 결과 내려받기', item)
        db.commit()
        return handler.devices.send_file(handler, body, (training.safe_name(item['title'], 60) or '취합') + '.xlsx', XLSX_MIME)
    if route == 'files.zip' and item['kind'] == 'file':
        return _send_zip(handler, db, ctx, item)
    raise LookupError(training.NOT_FOUND)


def _send_zip(handler, db, ctx, item):
    """All files as <이름>_<file name>, made on the disk: together they can be far larger than the memory should hold."""
    used, lost = set(), []
    with tempfile.TemporaryFile() as temp:
        try:
            with zipfile.ZipFile(temp, 'w', zipfile.ZIP_STORED) as z:
                for f in db.execute('SELECT f.*, a.name FROM cl_files f JOIN cl_answers a ON a.item_id=f.item_id AND a.staff_id=f.staff_id WHERE f.item_id=? ORDER BY a.dept, a.name, a.staff_id', (item['id'],)).fetchall():
                    stem, _, kind = f'{training.safe_name(f["name"], 40) or "이름 없음"}_{f["shown"]}'.rpartition('.')
                    name, n = f'{stem}.{kind}', 1
                    while name.casefold() in used:
                        n += 1
                        name = f'{stem} ({n}).{kind}'
                    used.add(name.casefold())
                    path = root(handler) / f['folder'] / f['filename']
                    if path.is_file():
                        z.write(path, name)
                    else:
                        lost.append(name)
                if lost:
                    z.writestr('찾지 못한 파일.txt', '서버에 저장된 파일을 찾지 못했습니다. 낸 선생님에게 다시 올려 달라고 하세요.\r\n' + '\r\n'.join(lost))
        except OSError:
            raise ValueError('파일을 한데 묶지 못했습니다. 관리자에게 서버의 디스크 공간을 확인해 달라고 하거나, 하나씩 내려받아 주세요.') from None
        if not used:
            raise LookupError('아직 올라온 파일이 없습니다.')
        _log(db, handler, ctx, '취합 결과 내려받기', item, '', f'파일 {len(used)}개')
        db.commit()
        size = temp.tell()
        temp.seek(0)
        handler.send_response(200)
        handler.headers_common()
        handler.send_header('Content-Type', 'application/zip')
        handler.send_header('Content-Disposition', f"attachment; filename=\"files.zip\"; filename*=UTF-8''{quote((training.safe_name(item['title'], 60) or '취합') + '.zip')}")
        handler.send_header('Content-Length', str(size))
        handler.end_headers()
        shutil.copyfileobj(temp, handler.wfile, 1024 * 1024)


def _log(db, handler, ctx, action, item, target='', detail=''):
    """Into the record the administrator already reads for 이수증: who took whose answers, and when."""
    training.audit(db, handler, ctx['who'], action, item['id'], target, ' · '.join(x for x in (item['title'], detail) if x))


# ------------------------------------------------------------------ Excel
def _blob(value, limit, what='파일'):
    try:
        blob = base64.b64decode(value or '', validate=True)
    except (TypeError, ValueError, binascii.Error):
        raise ValueError('파일을 읽을 수 없습니다.') from None
    if not blob:
        raise ValueError('빈 파일입니다. 내용을 채워 올려 주세요.')
    if len(blob) > limit:
        raise OverflowError(f'{what}은 {limit // 1024 // 1024}MB까지 올릴 수 있습니다.')
    return blob


def _file_name(value):
    """(name without its type, type) of what the sender calls the file. Only shown, never used as a path."""
    stem, _, kind = (value if isinstance(value, str) else '').replace('\\', '/').split('/')[-1].rpartition('.')
    return training.safe_name(stem, 80), kind.lower()


def _has_macros(blob):
    try:
        with zipfile.ZipFile(BytesIO(blob)) as z:
            types = z.read('[Content_Types].xml') if '[Content_Types].xml' in z.namelist() and z.getinfo('[Content_Types].xml').file_size < 1 << 20 else b''
            return any(n.lower().endswith('vbaproject.bin') for n in z.namelist()) or b'macroenabled' in types.lower()
    except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, OSError):
        return False            # not a readable zip: the caller says what is wrong with it


def sheets_of(blob, kind):
    """[rows] of each visible sheet that holds something."""
    if kind in ('xlsm', 'xltm', 'xlsb', 'xlam') or _has_macros(blob):
        raise ValueError(MACRO)
    if kind != 'xlsx' or not blob.startswith(ZIP):
        raise ValueError('엑셀 파일(.xlsx)만 올릴 수 있습니다. 옛 형식(.xls)이거나 암호를 건 파일이면 엑셀에서 「Excel 통합 문서(*.xlsx)」로 저장해 올려 주세요.')
    try:
        sheets = [s['rows'] for s in tt.read_workbook(blob, shown=True)]
    except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError):
        raise ValueError('엑셀 파일을 읽을 수 없습니다.') from None
    except ValueError as e:
        raise ValueError(str(e) if re.search('[가-힣]', str(e)) else '엑셀 파일을 읽을 수 없습니다.') from None
    sheets = [[[c.strip() for c in line] for line in rows] for rows in sheets]
    if not any(any(line) for rows in sheets for line in rows):
        raise ValueError('빈 파일입니다. 내용을 채워 올려 주세요.')
    return sheets


def _names(rows, head):
    """The column names in row `head`, however they are spaced or broken into lines."""
    return _trim([' '.join(c.split()) for c in rows[head - 1]]) if len(rows) >= head else []


def _trim(line, width=0):
    n = len(line)
    while n > width and not line[n - 1]:
        n -= 1
    return line[:n] + [''] * (width - n)


def read_form(blob, kind, head):
    """(what a form expects, the lines it already has). head: which row holds the column names, or 0 to look for it: the first row with two different texts
    (a title across merged cells is one text)."""
    rows = sheets_of(blob, kind)[0]
    if type(head) is not int or not 0 <= head <= MAX_HEAD:
        raise ValueError(f'머리글 줄은 1부터 {MAX_HEAD} 사이로 골라 주세요.')
    if not head:
        head = next((n for n, line in enumerate(rows[:MAX_HEAD], 1) if len(set(line) - {''}) > 1), None) \
            or next(n for n, line in enumerate(rows, 1) if any(line))
    columns = _names(rows, head)
    if not columns:
        raise ValueError(f'양식의 {head}번째 줄이 비어 있습니다. 머리글(칸 이름)이 있는 줄을 골라 주세요.')
    if len(columns) > MAX_COLS:
        raise ValueError(f'양식의 칸은 {MAX_COLS}개까지 둘 수 있습니다.')
    if head > MAX_HEAD or max(map(len, columns)) > MAX_CELL:
        raise ValueError(f'머리글은 위에서 {MAX_HEAD}줄 안에 짧게 적어 주세요.')
    # Merged titles come back once per cell; above the header only the first of them is kept.
    above = [[x if x not in line[:n] else '' for n, x in enumerate(line[:len(columns)])] for line in rows[:head - 1]]
    given = [_trim(line, len(columns)) for line in rows[head:] if any(line)]
    if len(given) > MAX_LINES:
        raise ValueError(f'양식에 미리 적은 줄은 {MAX_LINES}개까지 둘 수 있습니다.')
    return {'head': head, 'above': above, 'columns': columns}, given


def read_answer(blob, kind, spec, given):
    """The filled-in lines. Lines the form already had (an example, empty rows with labels) are left out unless they were changed."""
    columns, head, sheets = spec['columns'], spec['head'], sheets_of(blob, kind)
    rows = next((r for r in sheets if _names(r, head) == columns), None)
    if rows is None:
        found = _names(sheets[0], head)
        n = next((i for i in range(max(len(found), len(columns))) if found[i:i + 1] != columns[i:i + 1]))
        want, have = (columns[n] if n < len(columns) else ''), (found[n] if n < len(found) else '')
        raise ValueError(f'머리글이 양식과 다릅니다. {head}번째 줄 {n + 1}번째 칸이 「{want[:40] or "빈칸"}」이어야 하는데 「{have[:40] or "빈칸"}」입니다. '
                         '내려받은 양식의 머리글은 그대로 두고 채워 주세요.')
    given, out = [_trim(x) for x in given], []
    for n, line in enumerate(rows[head:], head + 1):
        line = _trim(line)
        if not line or line in given:
            continue
        if len(line) > len(columns):
            raise ValueError(f'{n}번째 줄에서 양식에 없는 칸({len(line)}번째)에 내용이 있습니다. 양식의 칸 안에만 적어 주세요.')
        if max(map(len, line)) > MAX_CELL:
            raise ValueError(f'{n}번째 줄에 {MAX_CELL}자가 넘는 칸이 있습니다. 줄여서 올려 주세요.')
        out.append(_trim(line, len(columns)))
        if len(out) > MAX_LINES:
            raise ValueError(f'한 사람이 {MAX_LINES}줄까지 낼 수 있습니다.')
    if not out:
        raise ValueError('채운 줄이 없습니다. 양식의 머리글 아래에 내용을 적어 올려 주세요.')
    if len(rows) >= tt.MAX_ROWS:
        raise ValueError(f'파일이 너무 깁니다. {tt.MAX_ROWS}번째 줄보다 위에 적어 주세요.')
    return out


# ------------------------------------------------------------------ writes
def _due(value):
    now = today()
    try:
        if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError
        day = date.fromisoformat(value)
    except ValueError:
        raise ValueError('마감 날짜를 골라 주세요.') from None
    if not now <= day <= now + timedelta(days=MAX_DAYS):
        raise ValueError('마감은 오늘부터 1년 안의 날짜로 골라 주세요.')
    return value


def _spec(data, kind):
    if kind == 'table':
        name, ext = _file_name(data.get('formName'))
        blob = _blob(data.get('form'), MAX_FORM, '양식')
        spec, given = read_form(blob, ext, data.get('head', 0))
        return spec, (f'{name or "양식"}.xlsx', blob, json.dumps(given, ensure_ascii=False))
    if kind in ('file', 'check'):
        return {}, None
    choices = data.get('choices', [])
    if not isinstance(choices, list) or len(choices) > MAX_CHOICES:
        raise ValueError(f'고를 답은 {MAX_CHOICES}개까지 둘 수 있습니다.')
    choices = [' '.join(reminders._text(x, MAX_CHOICE, '고를 답', True).split()) for x in choices]
    if len(set(choices)) != len(choices) or len(choices) == 1:
        raise ValueError('고를 답은 서로 다르게 두 개 이상 적어 주세요. 비워 두면 짧은 글로 받습니다.')
    pick, most, secret = data.get('pick', 'one'), data.get('max', 0), data.get('secret', False)
    if pick not in PICKS or not isinstance(secret, bool) or type(most) is not int or most < 0:
        raise ValueError('고르는 방법을 다시 골라 주세요.')
    if not choices or pick == 'one':
        pick, most = 'one', 1
    elif pick == 'many':
        most = min(most or len(choices), len(choices))
    else:
        most = min(most or 3, len(choices), 5)
    return {'choices': choices, 'pick': pick, 'max': most, 'secret': secret}, None


def _picked(value, spec):
    """What was chosen, or typed, as it is stored."""
    choices = spec['choices']
    if not choices:
        return ' '.join(reminders._text(value, MAX_ANSWER, '답', True).split())
    given = value if isinstance(value, list) else [value]
    if not given or not all(isinstance(x, str) for x in given):
        raise ValueError('답을 골라 주세요.')
    given = [' '.join(x.split()) for x in given]
    if not all(x in choices for x in given):
        raise ValueError('보기에 있는 답을 골라 주세요.')
    if len(set(given)) != len(given):
        raise ValueError('같은 답을 두 번 고를 수 없습니다.')
    if len(given) > spec.get('max', 1):
        raise ValueError(f'{spec.get("max", 1)}개까지 고를 수 있습니다.')
    return '\n'.join(given if spec.get('pick') == 'rank' else sorted(given, key=choices.index))


def _notice(value):
    """A notice keeps its lines."""
    if not isinstance(value, str):
        raise ValueError('내용 형식이 올바르지 않습니다.')
    text = '\n'.join(reminders._CTRL.sub(' ', x).rstrip() for x in value.splitlines()).strip()
    if not text or len(text) > MAX_NOTICE:
        raise ValueError(f'전할 내용을 {MAX_NOTICE}자 안으로 적어 주세요.')
    return text


def _save(handler, db, ctx, data, ready):
    if ctx['blocked']:
        raise Denied('관리자가 취합 권한을 차단했습니다. 관리자에게 문의하세요.')
    old = _running(db, ctx, data.get('id')) if data.get('id') else None
    if old is None and not ctx['uid']:
        raise Denied('취합은 선생님 본인 로그인으로 만듭니다.')
    if old and old['wiped']:
        raise Denied('보관 기간이 지나 답과 파일을 지운 취합입니다. 새로 만들어 주세요.')
    people = grants._people(db)
    rules = clean_rules(data.get('rules'), people, json.loads(old['rules']) if old else ())
    title = reminders._text(data.get('title'), training.TITLE_LIMIT, '제목', True)
    keep, shared, kind = data.get('keep', KEEP), data.get('open', False), old['kind'] if old else data.get('kind')
    note = _notice(data.get('note')) if kind == 'check' else reminders._text(data.get('note'), 300, '안내')
    if type(keep) is not int or keep not in KEEPS:
        raise ValueError('며칠 뒤에 지울지 골라 주세요.')
    if not isinstance(shared, bool) or shared and kind != 'line':
        raise ValueError('「서로 보이게」는 한 줄 답에서만 쓸 수 있습니다.')
    asked = {'rules': json.dumps(rules, ensure_ascii=False)}
    if not targets(asked, people):
        raise ValueError('고른 부서·직위에 지금 선생님이 없습니다. 받을 사람을 다시 골라 주세요.')
    if old:
        iid = old['id']
        if shared and not old['open'] and db.execute('SELECT 1 FROM cl_answers WHERE item_id=?', (iid,)).fetchone():
            raise Denied('이미 답한 사람이 있어 「서로 보이게」로 바꿀 수 없습니다.')
        due = data.get('due')
        if due != old['due']:
            if is_closed(old):
                raise Denied('마감된 취합입니다. 날짜를 바꾸려면 [다시 열기]를 눌러 주세요.')
            due = _due(due)
        db.execute('UPDATE cl_items SET title=?, note=?, rules=?, open=?, due=?, keep=? WHERE id=?', (title, note, asked['rules'], shared, due, keep, iid))
        if (due, keep) != (old['due'], old['keep']):
            db.execute("UPDATE cl_items SET warned='' WHERE id=?", (iid,))
            db.execute('DELETE FROM rm_news WHERE tag=? AND acked=0', (f'collect-wipe:{iid}',))     # it names the old day
        item, before = _item(db, iid), {p['id'] for p in targets(old, people)}
        now = {p['id'] for p in targets(item, people)}
        for uid in before - now:
            _untell(db, iid, uid)
        if not is_closed(item):
            # Besides the new people, those who have not read the first notice yet: it must not go on naming the old title or day.
            unread = {r['staff_id'] for r in db.execute('SELECT staff_id FROM rm_news WHERE tag=? AND acked=0', (f'collect:{iid}',))}
            _tell(db, item, [p for p in sorted(now - before | unread & now) if p != item['owner'] and not _mine(db, item, p)])
        _log(db, handler, ctx, '자료 취합 고치기', item)
        return {'id': iid}
    count = lambda where, *args: db.execute(f"SELECT COUNT(*) FROM cl_items WHERE wiped='' {where}", args).fetchone()[0]
    if count('AND owner=?', ctx['uid']) >= MAX_MINE or count('') >= MAX_ALL:
        raise ValueError(f'취합은 한 사람이 {MAX_MINE}개, 학교 전체에 {MAX_ALL}개까지 둘 수 있습니다. 끝난 것을 먼저 지워 주세요.')
    spec, form = ready
    iid = secrets.token_hex(8)
    db.execute('INSERT INTO cl_items(id,owner,owner_name,title,note,kind,spec,rules,open,due,keep,nagged,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
               (iid, ctx['uid'], ctx['person']['name'], title, note, kind, json.dumps(spec, ensure_ascii=False), asked['rules'], shared, _due(data.get('due')), keep,
                today().isoformat(), staff.now()))
    if form:
        db.execute('INSERT INTO cl_forms VALUES(?,?,?,?)', (iid, *form))
    item = _item(db, iid)
    to = [p['id'] for p in targets(item, people)]
    _tell(db, item, [p for p in to if p != ctx['uid']])
    _log(db, handler, ctx, '자료 취합 만들기', item)
    return {'id': iid, 'total': len(to), 'columns': spec.get('columns', []), 'head': spec.get('head', 0)}


def _hand_in(db, ctx, item, answer, count):
    db.execute('INSERT OR REPLACE INTO cl_answers VALUES(?,?,?,?,?,?,?)',
               (item['id'], ctx['uid'], ctx['person']['name'], ctx['person'].get('dept') or '', answer, count, staff.now()))
    _untell(db, item['id'], ctx['uid'])


def _upload(db, ctx, data, ready):
    item = _answering(db, ctx, data.get('id'))          # again, now that nobody else can write: it may have closed meanwhile
    held = lambda column, table: db.execute(f'SELECT COALESCE(SUM({column}),0) FROM {table} WHERE item_id=? AND staff_id<>?', (item['id'], ctx['uid'])).fetchone()[0]
    if item['kind'] == 'table':
        if held('count', 'cl_answers') + len(ready) > MAX_LINES_ALL:
            raise ValueError(f'이 취합에 모인 줄이 {MAX_LINES_ALL}줄을 넘어 더 받을 수 없습니다. 만든 선생님에게 알려 주세요.')
        _hand_in(db, ctx, item, json.dumps(ready, ensure_ascii=False), len(ready))
        return {'count': len(ready)}
    fid, filename, shown, size = ready
    if held('size', 'cl_files') + size > MAX_TOTAL:
        raise ValueError(f'이 취합에 모인 파일이 {MAX_TOTAL // 1024 // 1024}MB를 넘어 더 받을 수 없습니다. 만든 선생님에게 알려 주세요.')
    _discard(db, 'item_id=? AND staff_id=?', item['id'], ctx['uid'])
    db.execute('INSERT INTO cl_files VALUES(?,?,?,?,?,?,?)', (fid, item['id'], ctx['uid'], item['id'], filename, shown, size))
    _hand_in(db, ctx, item, '', 1)
    return {'count': 1}


def _prepare(handler, db, ctx, route, data, undo):
    """The slow part, before the database is locked: decoding, reading Excel, writing the file."""
    if route == 'save' and not data.get('id'):
        if data.get('kind') not in tuple(KINDS):
            raise ValueError('취합 방법을 골라 주세요.')
        return _spec(data, data['kind'])
    if route != 'upload':
        return None
    item = _answering(db, ctx, data.get('id'))
    stem, kind = _file_name(data.get('name'))
    if item['kind'] == 'table':
        given = db.execute('SELECT given FROM cl_forms WHERE item_id=?', (item['id'],)).fetchone()['given']
        return read_answer(_blob(data.get('file'), MAX_XLSX), kind, json.loads(item['spec']), json.loads(given))
    if item['kind'] != 'file':
        raise ValueError('파일로 받는 취합이 아닙니다.')
    blob = _blob(data.get('file'), training.MAX_PDF)
    if kind == 'xlsm' or blob.startswith(ZIP) and _has_macros(blob):
        raise ValueError(MACRO)
    if kind not in FILE_TYPES or not blob.startswith(FILE_TYPES[kind]):
        raise ValueError(f'{", ".join(sorted(FILE_TYPES))} 파일만 올릴 수 있습니다. 파일 이름의 끝과 내용이 맞는지 확인해 주세요.')
    fid = secrets.token_hex(8)
    place = root(handler) / item['id']
    place.mkdir(parents=True, exist_ok=True)
    path = place / f'{fid}.{kind}'
    undo.append(lambda: path.unlink(missing_ok=True))
    path.write_bytes(blob)
    return fid, path.name, f'{stem or "파일"}.{kind}', len(blob)


def _write(handler, db, ctx, route, data, ready):
    if route == 'save':
        return _save(handler, db, ctx, data, ready)
    if route == 'upload':
        return _upload(db, ctx, data, ready)
    if route == 'answer':
        item = _answering(db, ctx, data.get('id'))
        if item['kind'] != 'line':
            raise ValueError('한 줄로 답하는 취합이 아닙니다.')
        spec = json.loads(item['spec'])
        text = _picked(data.get('answer'), spec)
        if spec.get('secret'):
            if _mine(db, item, ctx['uid']):
                raise Denied('이미 냈습니다. 이름 없이 낸 답은 누구 것인지 알 수 없어 바꿀 수 없습니다.')
            db.execute('INSERT INTO cl_ballots VALUES(?,?,?)', (secrets.token_hex(16), item['id'], text))
            text = ''
        _hand_in(db, ctx, item, text, 1)
        return {'count': 1}
    if route == 'check':
        item = _answering(db, ctx, data.get('id'))
        if item['kind'] != 'check':
            raise ValueError('읽고 확인하는 전달사항이 아닙니다.')
        if not _mine(db, item, ctx['uid']):              # the first time counts
            _hand_in(db, ctx, item, '', 1)
        return {'count': 1}
    if route == 'withdraw':
        item = _item(db, data.get('id'))
        if not _mine(db, item, ctx['uid']):
            raise LookupError('낸 것이 없습니다.')
        if is_closed(item):
            raise Denied(CLOSED)
        if json.loads(item['spec']).get('secret'):
            raise Denied('이름 없이 낸 답은 누구 것인지 알 수 없어 거둘 수 없습니다.')
        _discard(db, 'item_id=? AND staff_id=?', item['id'], ctx['uid'])
        db.execute('DELETE FROM cl_answers WHERE item_id=? AND staff_id=?', (item['id'], ctx['uid']))
        return {'count': 0}
    item = _running(db, ctx, data.get('id'))
    iid = item['id']
    if route == 'delete':
        _wipe(db, iid)
        db.execute('DELETE FROM cl_items WHERE id=?', (iid,))
        db.execute('DELETE FROM rm_news WHERE tag=? AND acked=0', (f'collect-wipe:{iid}',))
        _log(db, handler, ctx, '자료 취합 지우기', item)
        return {'id': iid}
    if route == 'close':
        if is_closed(item):
            raise ValueError('이미 마감된 취합입니다.')
        db.execute("UPDATE cl_items SET closed=?, warned='' WHERE id=?", (today().isoformat(), iid))
        _untell(db, iid)
        _log(db, handler, ctx, '자료 취합 마감', item)
        return {'id': iid}
    if route == 'reopen':
        if item['wiped']:
            raise Denied('보관 기간이 지나 답과 파일을 지운 취합은 다시 열 수 없습니다.')
        if not is_closed(item):
            raise ValueError('아직 마감되지 않은 취합입니다.')
        if db.execute('SELECT 1 FROM cl_ballots WHERE item_id=?', (iid,)).fetchone():
            raise Denied('이름 없이 답을 받은 취합은 다시 열 수 없습니다. 결과가 바뀐 것을 보고 누구의 답인지 알 수 있기 때문입니다.')
        db.execute("UPDATE cl_items SET closed='', warned='', due=? WHERE id=?", (_due(data.get('due')), iid))
        db.execute('DELETE FROM rm_news WHERE tag=? AND acked=0', (f'collect-wipe:{iid}',))
        _log(db, handler, ctx, '자료 취합 다시 열기', item)
        return {'id': iid}
    if route == 'nag':
        if is_closed(item):
            raise Denied(CLOSED)
        if item['nagged'] == today().isoformat():
            raise ValueError('오늘은 이미 알렸습니다. 내일 다시 알릴 수 있습니다.')
        people = [p['id'] for p in roster(db, item) if p['asked'] and not p['done'] and p['id'] != item['owner']]
        if people:
            db.execute('UPDATE cl_items SET nagged=? WHERE id=?', (today().isoformat(), iid))
            _tell(db, item, people)
        return {'sent': len(people)}
    raise LookupError(training.NOT_FOUND)


# ------------------------------------------------------------------ web
def _answer(handler, db, action):
    try:
        return action()
    except Denied as e:
        status, message = 403, str(e)
    except LookupError as e:
        status, message = 404, str(e)
    except ValueError as e:
        status, message = 400, str(e)
    except OverflowError as e:
        status, message = 413, str(e)
    db.rollback()
    return handler.fail(status, message)


def _enter(handler, db):
    """The caller, or None once a refusal has been sent."""
    ctx = context(handler, db)
    if not ctx['who']:
        return handler.fail(401, '교직원 로그인을 하면 자료를 내거나 걷을 수 있습니다.')
    if features.load(db)['collect'] == 'off':
        return handler.fail(404, '우리 학교는 자료 취합을 쓰지 않습니다.')
    return ctx


def get(handler, db, path):
    ctx = _enter(handler, db)
    if ctx:
        _answer(handler, db, lambda: _get(handler, db, ctx, path.removeprefix('/api/collect/')))


def mutate(handler, db, path, data):
    ctx = context(handler, db)
    if ctx['who'] and not _signed(ctx, handler):
        return handler.fail(403, training.BAD_CSRF)
    ctx, route, undo = _enter(handler, db), path.removeprefix('/api/collect/'), []

    def action():
        try:
            ready = _prepare(handler, db, ctx, route, data, undo)
            db.execute('BEGIN IMMEDIATE')
            out = _write(handler, db, ctx, route, data, ready)
            db.commit()
        except BaseException as e:
            db.rollback()
            for step in undo:
                try:
                    step()
                except OSError:
                    pass
            if isinstance(e, OSError):
                return handler.fail(503, '서버의 저장 폴더에 쓰지 못했습니다. 관리자에게 디스크 공간을 확인해 달라고 하세요.')
            raise
        empty_trash(handler, db)
        return handler.reply(200, out)
    if ctx:
        _answer(handler, db, action)
