"""A deleted or reused 교직원코드 must not pass rights or personal data to its next holder.

Fictional sample school only; standard library only.
"""
import contextlib
import json
import sqlite3
import unittest

from test_staff import INITIAL, Base

GONE, OTHER = 'G001', 'G002'


class CodeReuse(Base):
    @contextlib.contextmanager
    def db(self):
        con = sqlite3.connect(self.db_path, timeout=20)
        try:
            with con:
                yield con
        finally:
            con.close()

    def seed(self, sid):
        """Everything other parts of the program keep under a 교직원코드."""
        person = {'key': sid, 'id': sid, 'name': '가상교사'}
        item = {'id': 'aa11', 'type': 'swap', 'cls': '1-1', 'grade': 1, 'date': '2030-01-02', 'period': 1, 'date2': '2030-01-03',
                'period2': 2, 'subject': '가상', 'subject2': '견본', 'teacher': person,
                'teacher2': {'key': OTHER, 'id': OTHER, 'name': '다른교사'}}
        with self.db() as db:
            def put(table, **row):
                db.execute(f'INSERT OR REPLACE INTO {table}({",".join(row)}) VALUES({",".join("?" * len(row))})', list(row.values()))
            put('settings', key='timetable', value=json.dumps({'managers': [OTHER, sid]}))
            put('settings', key='calendarAlerts', value=json.dumps({'enabled': True, 'rules': [
                {'category': 'a', 'staff': [sid], 'managers': False}, {'category': 'b', 'staff': [OTHER, sid], 'managers': False}]}))
            for rid, owner, people in ((f'{sid}-alone', sid, [sid]), (f'{sid}-shared', sid, [sid, OTHER]), (f'{sid}-theirs', OTHER, [sid, OTHER])):
                put('rm_items', id=rid, owner=owner, title='가상 기한', note='', due_date='2030-01-01', due_time='', leads='[]',
                    created_at='x', updated_at='x')
                for p in people:
                    put('rm_people', item_id=rid, staff_id=p)
            put('rm_codes', code_hash=f'code-{sid}', staff_id=sid, expires=9e12)
            put('rm_devices', id=f'dev-{sid}', staff_id=sid, token_hash=f'tok-{sid}', name='가상 PC', pw_salt='', created_at='x',
                seen_at='x', expires=9e12)
            put('cal_alert_acks', who=sid, key=f'k-{sid}', at='x')
            put('tt_versions', id=901, status='draft', label='가상', source='x', file_name='', layouts='[]', notes='[]',
                names=json.dumps({'가상교사': sid, '다른교사': OTHER}), created_at='x', created_by='x')
            db.execute('DELETE FROM tt_slots WHERE version_id=901')
            put('tt_slots', version_id=901, day=0, period=1, grade=1, cls='1-1', teacher='가상교사', teacher_id=sid,
                subject='가상', block='', kind='수업')
            db.execute('DELETE FROM sw_changes')
            db.execute('DELETE FROM sw_answers')
            put('sw_changes', bundle_id=1, seq=0, date='2030-01-02', period=1, cls='1-1', grade=1, before_id=sid, before_name='가상교사',
                before_subject='가상', after_id=sid, after_name='가상교사', after_subject='가상', kind='swap')
            for bid, status, owner in ((901, 'asked', sid), (902, 'approved', sid), (903, 'agreed', OTHER)):
                put('sw_bundles', id=bid, status=status, direct=0, owner=owner, owner_name='가상교사', reason='', items=json.dumps([item]),
                    created_at='x', updated_at='x', note='')
                put('sw_answers', bundle_id=bid, item_id='aa11', staff_id=sid, answer='yes', comment='', at='x')
            put('mk_state', key='plan', value=json.dumps({'rules': {'off': [
                {'type': 'teacher', 'who': sid, 'day': 0, 'period': 0}, {'type': 'all', 'who': '', 'day': 1, 'period': 0}]}}))
            put('mk_state', key='result', value=json.dumps({'lessons': [{'teacher': '가상교사', 'teacherId': sid, 'key': sid}]}))
            put('staff_records', kind='duty', id=f'd-{sid}', payload=json.dumps({'title': '가상 업무', 'staffId': sid}),
                updated_at='x', updated_by='x')
            put('staff_records', kind='room', id=f'r-{sid}', payload=json.dumps({'name': '가상실', 'managerId': sid}),
                updated_at='x', updated_by='x')
            put('seats', room=f'room-{sid}', payload=json.dumps([{'x': 1, 'staffId': sid}, {'x': 2, 'staffId': OTHER}]),
                updated_at='x', updated_by='x')

    def one(self, sql, *args):
        with self.db() as db:
            return [r[0] for r in db.execute(sql, args)]

    def value(self, sql, *args):
        return json.loads(self.one(sql, *args)[0])

    def assert_released(self, sid):
        self.assertEqual(self.value("SELECT value FROM settings WHERE key='timetable'")['managers'], [OTHER])
        rules = self.value("SELECT value FROM settings WHERE key='calendarAlerts'")['rules']
        self.assertEqual([(r['staff'], r['managers']) for r in rules], [([], True), ([OTHER], False)])
        for table, column in (('rm_people', 'staff_id'), ('rm_codes', 'staff_id'), ('rm_devices', 'staff_id'), ('cal_alert_acks', 'who'),
                              ('rm_items', 'owner'), ('tt_slots', 'teacher_id'), ('sw_changes', 'before_id'),
                              ('sw_changes', 'after_id'), ('sw_bundles', 'owner'), ('sw_answers', 'staff_id')):
            self.assertEqual(self.one(f'SELECT 1 FROM {table} WHERE {column}=?', sid), [], f'{table}.{column}')
        # a deadline only the leaver had is gone; what colleagues receive stays
        self.assertEqual(sorted(self.one('SELECT id FROM rm_items WHERE id LIKE ?', f'{sid}-%')), [f'{sid}-shared', f'{sid}-theirs'])
        self.assertEqual(self.value('SELECT names FROM tt_versions WHERE id=901'), {'다른교사': OTHER})
        # swap requests are kept as records; the open ones are cancelled
        self.assertEqual(self.one('SELECT status FROM sw_bundles WHERE id>900 ORDER BY id'), ['cancelled', 'approved', 'cancelled'])
        for text in self.one('SELECT items FROM sw_bundles WHERE id>900'):
            teacher = json.loads(text)[0]['teacher']
            self.assertTrue(teacher['id'].startswith(sid + '#') and teacher['key'] == teacher['id'], teacher)
        self.assertEqual(len(self.one('SELECT 1 FROM sw_answers WHERE bundle_id>900')), 3)
        lesson = self.value("SELECT value FROM mk_state WHERE key='result'")['lessons'][0]
        self.assertEqual((lesson['teacherId'], lesson['key']), ('', '가상교사'))
        self.assertEqual(self.value('SELECT payload FROM staff_records WHERE id=?', f'd-{sid}')['staffId'], '')
        self.assertEqual(self.value('SELECT payload FROM staff_records WHERE id=?', f'r-{sid}')['managerId'], '')

    def test_delete_then_reuse_of_the_code(self):
        admin = self.admin()
        self.set_initial()
        for sid, who in ((GONE, '가상교사'), (OTHER, '다른교사')):
            self.assertEqual(admin.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': sid, 'name': who}})[0], 200)
        name = self.value('SELECT payload FROM staff WHERE id=?', GONE)['name']
        self.seed(GONE)
        status, out = admin.post('/api/staff/admin/delete', {'kind': 'staff', 'id': GONE})
        self.assertEqual(status, 200, out)
        self.assert_released(GONE)
        off = self.value("SELECT value FROM mk_state WHERE key='plan'")['rules']['off']
        self.assertEqual([o['who'] for o in off], [name, ''])     # the free time follows the name, not the code
        self.assertEqual(self.value('SELECT payload FROM seats WHERE room=?', f'room-{GONE}'), [{'x': 1}, {'x': 2, 'staffId': OTHER}])
        # the screens that show the kept records still work
        self.assertEqual(admin.get('/api/swaps/manage')[0], 200)
        self.assertEqual(admin.get('/api/swaps/bundle?id=902')[0], 200)
        other, status, out = self.staff_login(OTHER, INITIAL, new='other-teacher-password-1')
        self.assertEqual(status, 200, out)
        self.assertEqual(other.get('/api/reminders/me')[0], 200)
        self.assertEqual(other.get('/api/swaps/me')[0], 200)

        status, out = admin.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': GONE, 'name': '새 가상교사'}})
        self.assertEqual(status, 200, out)
        new, status, out = self.staff_login(GONE, INITIAL, new='new-teacher-password-1')
        self.assertEqual(status, 200, out)
        mine = new.get('/api/reminders/me')[1]
        self.assertEqual((mine['items'], mine['devices']), ([], []))

    def test_leftovers_are_cleared_when_an_unused_code_is_registered(self):
        """Codes deleted before 1.2.10 left these behind. Seats may be linked in advance, so they stay."""
        admin = self.admin()
        self.seed('Z900')
        status, out = admin.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': 'Z900', 'name': '새 가상교사'}})
        self.assertEqual(status, 200, out)
        self.assert_released('Z900')
        off = self.value("SELECT value FROM mk_state WHERE key='plan'")['rules']['off']
        self.assertEqual([o['type'] for o in off], ['all'])
        self.assertEqual(self.value("SELECT payload FROM seats WHERE room='room-Z900'")[0], {'x': 1, 'staffId': 'Z900'})
        # saving the same person again keeps what was linked after registration
        with self.db() as db:
            db.execute("INSERT INTO rm_devices VALUES('dev-new','Z900','tok-new','가상 PC','','x','x',9e12)")
        self.assertEqual(admin.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': 'Z900', 'name': '새 가상교사'}})[0], 200)
        self.assertEqual(self.one("SELECT id FROM rm_devices WHERE staff_id='Z900'"), ['dev-new'])

    def test_clear_sample_releases_the_codes(self):
        admin = self.admin()
        self.seed('T003')
        status, out = admin.post('/api/staff/admin/clear-sample', {})
        self.assertEqual(status, 200, out)
        for table, column in (('rm_devices', 'staff_id'), ('rm_people', 'staff_id'), ('sw_bundles', 'owner')):
            self.assertEqual(self.one(f"SELECT 1 FROM {table} WHERE {column}='T003'"), [], table)
        self.assertNotIn('T003', self.value("SELECT value FROM settings WHERE key='timetable'")['managers'])


if __name__ == '__main__':
    unittest.main()
