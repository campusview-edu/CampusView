"""선택과목 편성안의 검산. 푸는 코드(elective_solve.py)를 쓰지 않고, 받은 안만 가지고 학생 전원을 처음부터 다시 확인합니다.

pools    [{'key', 'label', 'names': [과목군 이름], 'cap': 한 분반 정원, 'teachers': {과목: [선생님]}}]
students [{'no': 번호, 'picks': {key: [과목]}}]
plan     {key: {'rooms': {과목: [과목군마다 분반 수]}, 'seats': {번호: [[과목, 몇 반] × 과목군 순서]}}}
          몇 반은 그 과목의 분반을 과목군 순서대로 1부터 매긴 번호입니다.
"""
import re

GROUP = re.compile(r'[A-Z가나다라마바사아자차카타파하][0-9]?')


def _teachers_enough(need, teachers):
    """Can every 분반 of one 과목군 have its own teacher? need: [subject]; teachers: {subject: [names]}, unknown ones free."""
    taken = {}

    def give(i, seen):
        for t in teachers[need[i]]:
            if t not in seen:
                seen.add(t)
                if t not in taken or give(taken[t], seen):
                    taken[t] = i
                    return True
        return False
    return all(give(i, set()) for i, s in enumerate(need) if s in teachers)


def verify(pools, students, plan):
    """What is wrong with the plan, in words. An empty list means every student was checked and found right."""
    bad = []
    names = [n for p in pools for n in p['names']]
    if len(names) != len(set(names)) or any(not GROUP.fullmatch(n) for n in names) or any(not 1 <= len(p['names']) <= 12 for p in pools):
        bad.append('과목군 이름이 겹치거나 형식에 맞지 않습니다.')
    numbers = [s['no'] for s in students]
    if len(numbers) != len(set(numbers)):
        bad.append('학생 번호가 겹칩니다.')
    for p in pools:
        key, k = p['key'], len(p['names'])
        made = plan.get(key)
        if not made:
            bad.append(f'{p["label"]}: 편성 내용이 없습니다.')
            continue
        owns = {}                                           # (subject, 반 번호) -> the group it stands in
        for subject, rooms in made['rooms'].items():
            if len(rooms) != k or any(n < 0 for n in rooms):
                bad.append(f'{p["label"]} {subject}: 분반 수가 과목군 수와 맞지 않습니다.')
                continue
            number = 0
            for g, n in enumerate(rooms):
                for _ in range(n):
                    number += 1
                    owns[(subject, number)] = g
        here = [s for s in students if key in s['picks']]
        if set(made['seats']) != {s['no'] for s in here}:
            bad.append(f'{p["label"]}: 배정표의 학생이 수요조사의 학생과 다릅니다.')
        size = {}
        for s in here:
            seat, picks = made['seats'].get(s['no']), s['picks'][key]
            if seat is None:
                continue
            if len(picks) != k or len(seat) != k:
                bad.append(f'{s["no"]}번: 과목군마다 한 과목이 아닙니다.')
            elif sorted(x[0] for x in seat) != sorted(picks) or len(set(picks)) != len(picks):
                bad.append(f'{s["no"]}번: 고른 과목과 배정한 과목이 다릅니다.')
            for g, (subject, number) in enumerate(seat):
                if owns.get((subject, number)) != g:
                    bad.append(f'{s["no"]}번: {subject} {number}반은 그 과목군에 없습니다.')
                size[(subject, number)] = size.get((subject, number), 0) + 1
        for (subject, number), n in size.items():
            if n > p['cap']:
                bad.append(f'{p["label"]} {subject} {number}반: {n}명으로 정원 {p["cap"]}명을 넘습니다.')
        for g in range(k):
            need = [subject for subject, rooms in made['rooms'].items() for _ in range(rooms[g] if g < len(rooms) else 0)]
            if not _teachers_enough(need, p.get('teachers', {})):
                bad.append(f'{p["label"]} {p["names"][g]}: 같은 시간에 필요한 선생님이 모자랍니다.')
    return bad[:40]
