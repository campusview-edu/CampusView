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


def files():
    server = load_server()
    seed, demo, table = (json.loads((SAMPLE / f).read_text(encoding='utf-8')) for f in ('staff-seed.json', 'demo.json', 'timetable-seed.json'))
    out = {'staff.xlsx': staff_file(server, seed), 'timetable.xlsx': timetable_file(server, table), 'assets.xlsx': assets_file(server, demo),
           'hours.xlsx': server.maker.template({'rows': plan_rows(table)})}
    return {name: steady(blob) for name, blob in out.items()}


if __name__ == '__main__':
    OUT.mkdir(exist_ok=True)
    for name, blob in files().items():
        (OUT / name).write_bytes(blob)
        print(name, len(blob))
