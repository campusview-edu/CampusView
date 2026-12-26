"""홈 정리: which parts of the home screen one person sees, in what order, and which shortcuts stand under the search box.

Kept with the login and not in the browser, so it is the same on the classroom PC and the one in the office. Only names are stored; the web knows
what they stand for and ignores one it does not know, so a part added later simply appears in its usual place. Standard library only.
"""
import hmac
import json
import re

staff = None
NAME = re.compile(r'[a-zA-Z]{2,20}')
MAX_NAMES, MAX_LINKS = 30, 8


def bind(staff_module):
    global staff
    staff = staff_module


def initialize(db):
    db.execute('CREATE TABLE IF NOT EXISTS hm_prefs(who TEXT PRIMARY KEY, body TEXT NOT NULL)')


def _who(handler, db):
    """(whose home it is, their CSRF token). A teacher who is also signed in as the administrator keeps their own home."""
    me = staff.current(handler, db)
    if me:
        return me['id'], me['csrf']
    session = handler.session(db)
    return ('admin:' + session['username'], session['csrf']) if session else (None, '')


def _names(value, most, what):
    if not isinstance(value, list) or len(value) > most or not all(isinstance(x, str) and NAME.fullmatch(x) for x in value) or len(set(value)) != len(value):
        raise ValueError(f'{what} 형식이 올바르지 않습니다. 화면을 새로 열어 다시 해 주세요.')
    return value


def get(handler, db):
    who, csrf = _who(handler, db)
    row = db.execute('SELECT body FROM hm_prefs WHERE who=?', (who,)).fetchone() if who else None
    return handler.reply(200, {'signedIn': bool(who), 'csrfToken': csrf, 'maxLinks': MAX_LINKS, 'home': json.loads(row['body']) if row else None})


def mutate(handler, db, data):
    """{'home': {'order', 'hidden', 'links'}} keeps it, {'home': None} goes back to the usual home."""
    who, csrf = _who(handler, db)
    if not who:
        return handler.fail(401, '로그인을 하면 홈을 정리할 수 있습니다.')
    if not hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), csrf):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    home = data.get('home')
    if home is None:
        db.execute('DELETE FROM hm_prefs WHERE who=?', (who,))
    else:
        try:
            if not isinstance(home, dict):
                raise ValueError('홈 설정 형식이 올바르지 않습니다.')
            home = {'order': _names(home.get('order'), MAX_NAMES, '칸 순서'), 'hidden': _names(home.get('hidden'), MAX_NAMES, '숨긴 칸'),
                    'links': _names(home.get('links'), MAX_LINKS, '바로 가기')}
        except ValueError as e:
            return handler.fail(400, str(e))
        db.execute('INSERT OR REPLACE INTO hm_prefs VALUES(?,?)', (who, json.dumps(home)))
    db.commit()
    return handler.reply(200, {'home': home})
