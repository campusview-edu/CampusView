"""New-version notice for administrators.

Once a day (only while an administrator is signed in) the server asks GitHub for the latest
CampusView release and compares it with PACKAGE-INFO.json. Nothing about the school is sent:
the request carries no data, and administrators can turn the check off. Nothing is downloaded
or installed by this module; an administrator may then ask for that (update_install.py).
"""
import json
import re
import threading
import time
import urllib.request
from datetime import datetime, timezone

REPO = 'campusview-edu/CampusView'
RELEASE_API = f'https://api.github.com/repos/{REPO}/releases/latest'
RELEASE_PAGE = f'https://github.com/{REPO}/releases/'
RELEASE_LIST = f'https://api.github.com/repos/{REPO}/releases?per_page=30'
NOTES_LIMIT = 8000
CHECK_EVERY = 24 * 3600
RETRY_AFTER = 6 * 3600
TIMEOUT = 6
_lock = threading.Lock()


def installed_version(root):
    try:
        info = json.loads((root / 'PACKAGE-INFO.json').read_text(encoding='utf-8-sig'))
        return str(info.get('version') or '') or None
    except (OSError, ValueError):
        return None


def parse(version):
    m = re.match(r'v?(\d+)\.(\d+)\.(\d+)', version or '')
    return tuple(int(x) for x in m.groups()) if m else None


def load(db):
    row = db.execute("SELECT value FROM settings WHERE key='updateCheck'").fetchone()
    data = json.loads(row['value']) if row else {}
    data.setdefault('enabled', True)
    return data


def store(db, data):
    db.execute("INSERT OR REPLACE INTO settings VALUES('updateCheck',?)", (json.dumps(data),))


def get_json(url):
    req = urllib.request.Request(url, headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'CampusView-update-check'})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        return json.loads(res.read(2 * 1024 * 1024))


def fetch_notes(current, latest):
    """What changed, newest first, for every release after the installed one."""
    found = []
    for r in get_json(RELEASE_LIST):
        version, text = parse(r.get('tag_name')), r.get('body')
        if version and not r.get('draft') and not r.get('prerelease') and parse(current) < version <= parse(latest) and isinstance(text, str):
            found.append((version, {'version': r['tag_name'].lstrip('v'), 'text': text.replace('\r\n', '\n').strip()[:NOTES_LIMIT]}))
    return [note for _, note in sorted(found, key=lambda x: x[0], reverse=True)[:10]]


def fetch_latest():
    body = get_json(RELEASE_API)
    tag, url = body.get('tag_name'), body.get('html_url')
    if not isinstance(tag, str) or not parse(tag) or not isinstance(url, str) or not url.startswith(RELEASE_PAGE):
        raise ValueError('unexpected release data')
    return {'latest': tag.lstrip('v'), 'url': url, 'published': str(body.get('published_at') or '')[:10]}


def status(store_, root, force=False):
    """Return the notice state; refresh from GitHub when due. Network I/O happens outside the DB."""
    with store_.connect() as db:
        data = load(db)
    current = installed_version(root)
    due = data['enabled'] and current and (force or time.time() - data.get('checkedAt', 0) > (RETRY_AFTER if data.get('error') else CHECK_EVERY))
    if due and _lock.acquire(blocking=False):
        try:
            try:
                data.update(fetch_latest(), error=None)
                if parse(current) and parse(data['latest']) > parse(current):
                    try:
                        data['notes'] = fetch_notes(current, data['latest'])
                    except Exception:       # the notice works without the text
                        data['notes'] = []
            except Exception:  # offline school networks are normal; just retry later
                data['error'] = '최신 버전을 확인하지 못했습니다(인터넷 또는 GitHub 접속 불가).'
            data['checkedAt'] = time.time()
            with store_.connect() as db:
                fresh = load(db)
                fresh.update({k: v for k, v in data.items() if k != 'enabled'})
                store(db, fresh)
                data = fresh
        finally:
            _lock.release()
    newer = bool(data['enabled'] and current and data.get('latest') and parse(data['latest']) and parse(current)
                 and parse(data['latest']) > parse(current))
    checked = data.get('checkedAt')
    notes = [n for n in data.get('notes') or [] if newer and parse(n['version']) > parse(current)]
    return {'enabled': data['enabled'], 'current': current, 'latest': data.get('latest'), 'url': data.get('url') if newer else None,
            'published': data.get('published'), 'newer': newer, 'notes': notes, 'error': data.get('error'),
            'checkedAt': datetime.fromtimestamp(checked, timezone.utc).isoformat(timespec='seconds') if checked else None}


def set_enabled(store_, enabled):
    with store_.connect() as db:
        data = load(db)
        data['enabled'] = enabled
        store(db, data)
