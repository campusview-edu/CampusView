"""Make the example files of the fictional school (schools/sample/files/*.xlsx) from its seed data.

    python tools/make_sample_files.py

Teachers see these next to every step of 학교 시작하기, and the trial school accepts them as they are.
Everything in them is invented. Standard library only; the same seed gives the same bytes.
"""
import importlib.util
import io
import json
import sys
import zipfile
from collections import OrderedDict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SAMPLE = REPO / 'schools/sample'
OUT = SAMPLE / 'files'


def load_server():
    spec = importlib.util.spec_from_file_location('campus_server_for_samples', REPO / 'app/server/server.py')
    mod = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(mod)
    return mod


def steady(blob):
    """The same zip without today's date in it."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as src, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dst:
        for name in src.namelist():
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(info, src.read(name))
    return out.getvalue()


def staff_file(server, seed):
    header = [label for _, label in server.staff.COLUMNS]
    rows = [[str(p.get(k) if p.get(k) is not None else '') for k, _ in server.staff.COLUMNS] for p in seed['staff']]
    return server.devices.write_xlsx([
        {'name': '명렬', 'rows': [header] + rows, 'widths': [14, 12, 16, 10, 12, 8, 8, 8, 16, 16, 14, 24, 10]},
        {'name': '안내', 'rows': [['가상 학교의 교직원 명렬입니다. 이름과 전화번호는 모두 지어낸 것입니다.']], 'widths': [80], 'header': False}])


def timetable_file(server, seed):
    return server.devices.write_xlsx([{'name': '표준 목록', 'rows': [server.timetable.STD_COLUMNS] + seed['rows'], 'widths': [12, 8, 8, 10, 14, 8, 10]}])


def assets_file(server, demo):
    head = ['연번', '관리번호', '도입일자', '품명', '이름', '규격', '운영장소', '사용자', '상태', '수량', '비고']
    rows = [[str(i + 1), a['mgmtNo'], a['acquired'], a['kind'], a['name'], a['model'], a['room'], a['owner'], a['status'], str(a['qty']), a['note']]
            for i, a in enumerate(demo['assets'])]
    return server.devices.write_xlsx([{'name': '정보시스템 관리대장', 'rows': [head] + rows, 'widths': [6, 18, 12, 16, 26, 18, 14, 12, 10, 8, 24]}])


def plan_rows(seed):
    """시수표 rows counted from the sample timetable: classes taught together in one 선택군 share a row."""
    count = OrderedDict()
    slots = OrderedDict()
    for teacher, day, period, cls, subject, block, kind in seed['rows']:
        if kind in ('수업', '블록') and teacher:
            slots.setdefault((teacher, subject, block, day, period), []).append(cls)
    for (teacher, subject, block, _, _), classes in slots.items():
        key = (tuple(sorted(classes)), subject, teacher, block)
        count[key] = count.get(key, 0) + 1
    order = sorted(count.items(), key=lambda x: (x[0][0], x[0][3], x[0][1]))
    return [{'classes': list(c), 'subject': s, 'teacher': t, 'hours': n, 'run': 1, 'group': g} for (c, s, t, g), n in order]


# second term of the second grade: three groups at the same time, chosen from ten subjects (고교학점제)
CHOICES = [('국어', '언어생활 탐구'), ('사회', '세계사'), ('사회', '사회와 문화'), ('사회', '현대사회와 윤리'), ('사회', '한국지리 탐구'),
           ('과학', '물리학'), ('과학', '화학'), ('과학', '생명과학'), ('과학', '지구과학'), ('정보', '인공지능 기초')]
SECOND = [('국어', '국어', 5), ('수학', '수학', 5), ('영어', '영어', 4), ('사회', '역사', 3), ('체육', '체육', 3)]
AREA = {'윤리': '사회', '사문': '사회', '역사': '사회', '지구과학': '과학'}


def curriculum_file(server, table):
    """편제표 of the fictional school in the wide form of the education offices. The first term agrees with the sample timetable."""
    fixed, chosen = OrderedDict(), OrderedDict()
    for r in plan_rows(table):
        grade = int(r['classes'][0].split('-')[0])
        if r['group']:
            chosen[r['subject']] = {(grade, t): f'{r["group"]}/{r["hours"]}/1' for t in (1, 2)}
        else:
            for term in (1, 2):
                if (grade, term) != (2, 2):
                    fixed.setdefault(r['subject'], {})[(grade, term)] = str(r['hours'])
    for _, subject, hours in SECOND:
        fixed.setdefault(subject, {})[(2, 2)] = str(hours)
    order = ['국어', '수학', '영어', '사회', '과학', '체육', '음악', '미술', '정보']
    area = lambda s: AREA.get(s, s)
    lines = [('학교지정', area(s), s, c) for s, c in sorted(fixed.items(), key=lambda x: (order.index(area(x[0])), x[0]))]
    lines += [('학생선택', area(s), s, c) for s, c in chosen.items()] + [('학생선택', a, s, {(2, 2): 'a/4/3'}) for a, s in CHOICES]
    at = [(g, t) for g in (1, 2, 3) for t in (1, 2)]
    rows = [[('샘플고등학교(가상) 교육과정 편제표', 7)], [('2027학년도 전 학년. 선택 과목은 선택군/시수/고르는 수로 적습니다. 모두 지어낸 자료입니다.', 0)],
            [(v, 1) for v in ('구분', '교과(군)', '과목', '1학년', '1학년', '2학년', '2학년', '3학년', '3학년')],
            [(v, 1) for v in ('', '', '', '1학기', '2학기', '1학기', '2학기', '1학기', '2학기')]]
    rows += [[(k, 2), (a, 2), (s, 2)] + [(c.get(x, ''), 2) for x in at] for k, a, s, c in lines]
    rows.append([('교과 시수 소계', 1), ('', 1), ('', 1)] + [('', 1)] * 6)
    rows.append([('창의적 체험활동', 1), ('', 1), ('', 1)] + [('2', 1)] * 6)
    n = len(rows)
    return server.timetable.write_xlsx([{'name': '편제표', 'rows': rows, 'widths': [12, 12, 20] + [10] * 6, 'freeze': (4, 0),
                                         'merges': ['A1:I1', 'A2:I2', 'D3:E3', 'F3:G3', 'H3:I3', f'A{n - 1}:C{n - 1}', f'A{n}:C{n}'],
                                         'page': {'fit': True, 'portrait': True, 'titles': 4}}])


def files():
    server = load_server()
    seed, demo, table = (json.loads((SAMPLE / f).read_text(encoding='utf-8')) for f in ('staff-seed.json', 'demo.json', 'timetable-seed.json'))
    out = {'staff.xlsx': staff_file(server, seed), 'timetable.xlsx': timetable_file(server, table), 'assets.xlsx': assets_file(server, demo),
           'curriculum.xlsx': curriculum_file(server, table), 'hours.xlsx': server.maker.template({'rows': plan_rows(table)})}
    return {name: steady(blob) for name, blob in out.items()}


if __name__ == '__main__':
    OUT.mkdir(exist_ok=True)
    for name, blob in files().items():
        (OUT / name).write_bytes(blob)
        print(name, len(blob))
