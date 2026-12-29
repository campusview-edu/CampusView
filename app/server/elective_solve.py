"""선택과목 수업군 편성 풀기. 한 묶음(택k)씩 풉니다. 묶음이 다르면 과목군(시간)이 달라 서로 걸리지 않습니다.

정할 것은 두 가지입니다. x[과목][과목군] = 그 과목군에 여는 분반 수, 학생마다 고른 k과목을 k개 과목군에 하나씩.
지킬 것: (과목, 과목군)의 학생 수 ≤ 정원 × 분반 수, 한 과목군에서 필요한 선생님 수(아는 과목만).

1. 필요조건(자리 수)을 먼저 봅니다.
2. 배치와 학생 배정을 함께 조금씩 바꾸어(담금질) 넘치는 자리를 0으로 만듭니다. 과목군 이름만 바꾼 배치는 같은 안으로 셉니다.
3. 안이 2개가 안 나오면 배치를 빠짐없이 훑습니다. 끝까지 훑었고 판정하지 못한 배치가 없으면 「더 없음」이 증명된 것이고,
   아니면 「시간 안에 못 찾음」입니다.
표준 라이브러리만 씁니다.
"""
import math
import random
import time


def need_rooms(people, cap):
    return -(-people // cap)


class Problem:
    """k 과목군, subjects 과목 이름, rooms 과목별 분반 수, cap 정원, students 학생마다 과목 번호 k개, teachers {과목 번호: 선생님들}."""

    def __init__(self, k, subjects, rooms, cap, students, teachers=None):
        self.k, self.subjects, self.rooms, self.cap = k, list(subjects), list(rooms), cap
        self.students = [tuple(s) for s in students]
        self.teachers = {s: frozenset(t) for s, t in (teachers or {}).items()}
        self.demand = [0] * len(self.subjects)
        for picks in self.students:
            for s in picks:
                self.demand[s] += 1
        types = {}
        for picks in self.students:
            key = tuple(sorted(picks))
            types[key] = types.get(key, 0) + 1
        self.types = types
        self._taught = {}

    def taught(self, column):
        """column: 분반 수 per subject in one group. Has every 분반 a teacher of its own?"""
        if not self.teachers:
            return True
        key = tuple(column)
        if key not in self._taught:
            taken = {}

            def give(i, need, seen):
                for t in self.teachers[need[i]]:
                    if t not in seen:
                        seen.add(t)
                        if t not in taken or give(taken[t], need, seen):
                            taken[t] = i
                            return True
                return False
            need = [s for s, n in enumerate(column) for _ in range(n) if s in self.teachers]
            self._taught[key] = all(give(i, need, set()) for i in range(len(need)))
        return self._taught[key]

    def reasons(self):
        """Why no plan can exist, from counting alone. Empty when counting cannot tell."""
        out, seats = [], need_rooms(len(self.students), self.cap)
        for s, name in enumerate(self.subjects):
            n, d = self.rooms[s], self.demand[s]
            if d > n * self.cap:
                out.append(f'「{name}」 신청 {d}명은 {n}개 분반(정원 {self.cap}명)에 다 들어가지 않습니다.')
            if s in self.teachers and n > self.k * len(self.teachers[s]):
                out.append(f'「{name}」 {n}개 분반을 {len(self.teachers[s])}명의 선생님이 {self.k}개 과목군 시간에 다 맡을 수 없습니다.')
        total = sum(self.rooms[s] for s in range(len(self.subjects)) if self.demand[s])
        if total < self.k * seats:
            out.append(f'분반이 모두 {total}개인데, 학생 {len(self.students)}명이 과목군 {self.k}개에 다 앉으려면 {self.k * seats}개 이상이어야 합니다.')
        return out


def canonical(x):
    """The same for two layouts that differ only in the names of the groups."""
    return tuple(sorted(zip(*x))) if x else ()


def distance(a, b, k):
    """How many 분반 stand somewhere else, with the groups of b renamed to fit a best."""
    one, two = list(zip(*a)), list(zip(*b))
    cost = [[sum(abs(p - q) for p, q in zip(u, v)) for v in two] for u in one]
    best = {0: 0}
    for i in range(k):
        step = {}
        for used, total in best.items():
            for j in range(k):
                if not used >> j & 1:
                    m, c = used | 1 << j, total + cost[i][j]
                    if c < step.get(m, c + 1):
                        step[m] = c
        best = step
    return best[(1 << k) - 1] // 2


class Board:
    """A layout and every student's place on it."""

    def __init__(self, p, x, rng):
        self.p, self.x, self.rng = p, [list(r) for r in x], rng
        n, k = len(p.subjects), p.k
        self.load = [[0] * k for _ in range(n)]
        self.members = [[[] for _ in range(k)] for _ in range(n)]
        self.slot = [dict() for _ in p.students]             # student -> {subject: index in members}
        self.group = [[None] * k for _ in p.students]        # student -> group of the j-th pick
        self.at = [[None] * k for _ in p.students]           # student -> pick index in each group
        self.total, self.hot = 0, set()
        order = list(range(len(p.students)))
        rng.shuffle(order)
        for i in order:
            picks, free = p.students[i], set(range(k))
            for j in sorted(range(k), key=lambda j: (sum(1 for v in self.x[picks[j]] if v), rng.random())):
                s = picks[j]
                g = min(free, key=lambda g: (self.x[s][g] == 0, self.load[s][g] >= p.cap * self.x[s][g],
                                             self.load[s][g] / (self.x[s][g] or 1), rng.random()))
                free.remove(g)
                self._put(i, j, g)

    def over(self, s, g, more=0):
        v = self.load[s][g] + more - self.p.cap * self.x[s][g]
        return v if v > 0 else 0

    def _count(self, s, g, more):
        self.total += self.over(s, g, more) - self.over(s, g)
        self.load[s][g] += more
        if self.load[s][g] > self.p.cap * self.x[s][g]:
            self.hot.add((s, g))
        else:
            self.hot.discard((s, g))

    def _put(self, i, j, g):
        s = self.p.students[i][j]
        self.group[i][j], self.at[i][g] = g, j
        self.slot[i][s] = len(self.members[s][g])
        self.members[s][g].append(i)
        self._count(s, g, 1)

    def _take(self, i, j):
        s, g = self.p.students[i][j], self.group[i][j]
        here, n = self.members[s][g], self.slot[i][s]
        last = here.pop()
        if last != i:
            here[n] = last
            self.slot[last][s] = n
        self._count(s, g, -1)

    def cost(self, i, j, h):
        """Change of the overflow when the j-th pick of student i changes places with the pick standing in group h."""
        g, j2 = self.group[i][j], self.at[i][h]
        s, t = self.p.students[i][j], self.p.students[i][j2]
        return (self.over(s, g, -1) - self.over(s, g) + self.over(s, h, 1) - self.over(s, h)
                + self.over(t, h, -1) - self.over(t, h) + self.over(t, g, 1) - self.over(t, g))

    def swap(self, i, j, h):
        g, j2 = self.group[i][j], self.at[i][h]
        self._take(i, j)
        self._take(i, j2)
        self._put(i, j, h)
        self._put(i, j2, g)

    def reseat(self, s, g, h):
        x = self.x[s]
        x[g] -= 1
        x[h] += 1
        for q in (g, h):
            if self.load[s][q] > self.p.cap * x[q]:
                self.hot.add((s, q))
            else:
                self.hot.discard((s, q))
        self.total += sum(max(0, self.load[s][q] - self.p.cap * x[q]) for q in (g, h)) \
            - max(0, self.load[s][g] - self.p.cap * (x[g] + 1)) - max(0, self.load[s][h] - self.p.cap * (x[h] - 1))

    def student_move(self, temperature):
        rng, p = self.rng, self.p
        if self.hot and rng.random() < 0.85:
            s, g = rng.choice(tuple(self.hot))
            i = rng.choice(self.members[s][g])
            j = self.at[i][g]
            targets = [h for h in range(p.k) if h != g and self.x[s][h]]
            if not targets:
                return
            h = rng.choice(targets)
        else:
            i, j, h = rng.randrange(len(p.students)), rng.randrange(p.k), rng.randrange(p.k)
            if h == self.group[i][j]:
                return
        d = self.cost(i, j, h)
        if d <= 0 or rng.random() < math.exp(-d / temperature):
            self.swap(i, j, h)

    def layout_move(self, temperature, subjects=None):
        """Move one 분반 to another group (and perhaps one the other way), then let the students follow."""
        rng, p = self.rng, self.p
        if p.k < 2:
            return
        hot = tuple(self.hot)
        if hot and rng.random() < 0.6:
            s, h = rng.choice(hot)                          # bring a 분반 to where the students overflow
            froms = [g for g in range(p.k) if g != h and self.x[s][g]]
            if not froms:
                return
            g = rng.choice(froms)
        else:
            s = rng.randrange(len(p.subjects))
            froms = [g for g in range(p.k) if self.x[s][g]]
            if not froms:
                return
            g = rng.choice(froms)
            h = rng.choice([q for q in range(p.k) if q != g])
        moves = [(s, g, h)]
        back = [t for t in range(len(p.subjects)) if t != s and self.x[t][h]]
        if back and rng.random() < 0.7:
            moves.append((rng.choice(back), h, g))
        before, done = self.total, []
        for a, frm, to in moves:
            self.reseat(a, frm, to)
        if p.teachers and not all(p.taught([row[q] for row in self.x]) for q in (g, h)):
            for a, frm, to in reversed(moves):
                self.reseat(a, to, frm)
            return
        for a, frm, to in moves:
            while self.load[a][frm] > p.cap * self.x[a][frm]:
                here = self.members[a][frm]
                best = None
                for i in (rng.sample(here, 8) if len(here) > 8 else here):
                    j = self.at[i][frm]
                    d = self.cost(i, j, to)
                    if best is None or d < best[0]:
                        best = (d, i, j)
                _, i, j = best
                done.append((i, j, self.group[i][j]))
                self.swap(i, j, to)
        worse = self.total - before
        if worse > 0 and rng.random() >= math.exp(-worse / temperature):
            for i, j, old in reversed(done):
                self.swap(i, j, old)
            for a, frm, to in reversed(moves):
                self.reseat(a, to, frm)

    def level(self, steps):
        """Among the ways that seat everyone, the one with classes of more equal size."""
        rng, p, load = self.rng, self.p, self.load
        for _ in range(steps):
            i, j, h = rng.randrange(len(p.students)), rng.randrange(p.k), rng.randrange(p.k)
            g = self.group[i][j]
            if g == h or self.cost(i, j, h) > 0:
                continue
            s, t = p.students[i][j], p.students[i][self.at[i][h]]
            x, y = self.x[s], self.x[t]
            if not (x[h] and y[g]):
                continue
            d = (1 - 2 * load[s][g]) / x[g] + (1 + 2 * load[s][h]) / x[h] + (1 - 2 * load[t][h]) / y[h] + (1 + 2 * load[t][g]) / y[g]
            if d < -1e-9:
                self.swap(i, j, h)

    def seats(self):
        return [[self.p.students[i][self.at[i][g]] for g in range(self.p.k)] for i in range(len(self.p.students))]


def first_layout(p, rng):
    """분반 spread so that every group has about the same number of seats, within the teachers."""
    k = p.k
    x = [[0] * k for _ in p.subjects]
    filled = [0.0] * k
    parts = [(p.demand[s] / p.rooms[s], rng.random(), s) for s in range(len(p.subjects)) if p.demand[s] for _ in range(p.rooms[s])]
    for each, _, s in sorted(parts, key=lambda v: (-v[0] * (0.7 + 0.6 * v[1]), v[1])):
        order = sorted(range(k), key=lambda g: (x[s][g], filled[g] + rng.random() * p.cap * 0.5))
        for g in order:
            x[s][g] += 1
            if p.taught([row[g] for row in x]):
                filled[g] += each
                break
            x[s][g] -= 1
        else:
            return None
    return x


def assignment(board):
    """(layout, seats) with 분반 nobody sits in taken out."""
    x = [[min(n, board.load[s][g]) for g, n in enumerate(row)] for s, row in enumerate(board.x)]
    return x, board.seats()


class Search:
    """Random starts until time is up or enough different layouts are found. Keeps the nearest miss."""

    def __init__(self, p, seed, stop=lambda: False, pause=lambda: None):
        self.p, self.rng, self.stop, self.pause = p, random.Random(seed), stop, pause
        self.found = {}                                     # canonical layout -> (x, seats)
        self.best = None                                    # (overflow, x, seats)

    def keep(self, board):
        board.level(min(60000, 120 * len(self.p.students) * self.p.k))
        x, seats = assignment(board)
        key = canonical(x)
        if key in self.found:
            return False
        self.found[key] = (x, seats)
        return True

    def run(self, deadline, want=6, patience=6.0):
        p, rng = self.p, self.rng
        if not p.students:
            return
        last_new, starts = time.monotonic(), 0
        while len(self.found) < want and not self.stop():
            now = time.monotonic()
            if now >= deadline or (len(self.found) >= 2 and now - last_new > patience):
                break
            starts += 1
            x = first_layout(p, rng)
            if x is None:
                if starts > 200:
                    break
                continue
            board = Board(p, x, rng)
            low, since, temperature = board.total, 0, 0.35
            limit = 6000 + 40 * len(p.students)
            n = 0
            while board.total and since < limit:
                n += 1
                since += 1
                if n % 25 == 0:
                    board.layout_move(1.0 + 0.02 * len(p.students) * (n % 500) / 500)
                else:
                    board.student_move(temperature)
                if board.total < low:
                    low, since = board.total, 0
                if n % 1500 == 0:
                    self.pause()
                    if self.stop() or time.monotonic() >= deadline:
                        break
            if self.best is None or board.total < self.best[0]:
                self.best = (board.total, [list(r) for r in board.x], board.seats())
            if not board.total and self.keep(board):
                last_new = time.monotonic()


# ------------------------------------------------------------------ every layout
class Limit(Exception):
    pass


def _distinct(masks):
    """Can each of these subjects stand in a group of its own?"""
    taken = {}

    def give(i, seen):
        free = masks[i]
        while free:
            g = free & -free
            free ^= g
            if g not in seen:
                seen.add(g)
                if g not in taken or give(taken[g], seen):
                    taken[g] = i
                    return True
        return False
    return all(give(i, set()) for i in range(len(masks)))


def _ways(picks, x, left, k):
    """Every way to seat one student in the places still free: a tuple of groups, one for each pick. A choice that would
    leave a later pick without a group is not followed, so no time is lost in dead ends (there are k! orders)."""
    out = [0] * len(picks)
    free = [sum(1 << g for g in range(k) if left[s][g] > 0) for s in picks]

    def walk(j, used):
        if j == len(picks):
            yield tuple(out)
            return
        for g in range(k):
            if free[j] >> g & 1 and not used >> g & 1 and _distinct([m & ~(used | 1 << g) for m in free[j + 1:]]):
                out[j] = g
                yield from walk(j + 1, used | 1 << g)
    return walk(0, 0) if _distinct(free) else iter(())


def seat_exactly(p, x, limit, check):
    """('ok', seats) · ('no', None): proven that this layout cannot seat everyone · ('unknown', None)."""
    k = p.k
    left = [[p.cap * n for n in row] for row in x]
    order = sorted(range(len(p.students)), key=lambda i: (sum(sum(1 for n in x[s] if n) for s in p.students[i]), sorted(p.students[i])))
    picks = [tuple(sorted(p.students[i])) for i in order]
    open_seats = [sum(row[g] for row in left) for g in range(k)]
    if any(n < len(order) for n in open_seats):
        return 'no', None
    stack, chosen, at, nodes = [None] * len(order), [None] * len(order), 0, 0
    while 0 <= at < len(order):
        if stack[at] is None:
            stack[at] = _ways(picks[at], x, left, k)
        else:
            for s, g in zip(picks[at], chosen[at]):
                left[s][g] += 1
                open_seats[g] += 1
        way = None
        for w in stack[at]:
            nodes += 1
            if nodes > limit:
                return 'unknown', None
            if nodes % 2000 == 0:
                check()
            # students with the same picks are alike: only one order of their seats is tried
            if at and picks[at - 1] == picks[at] and w < chosen[at - 1]:
                continue
            if all(left[s][g] > 0 for s, g in zip(picks[at], w)) and all(open_seats[g] - 1 >= len(order) - at - 1 for g in range(k)):
                way = w
                break
        if way is None:
            stack[at] = chosen[at] = None
            at -= 1
            continue
        chosen[at] = way
        for s, g in zip(picks[at], way):
            left[s][g] -= 1
            open_seats[g] -= 1
        at += 1
    if at < 0:
        return 'no', None
    seats = [None] * len(order)
    for n, i in enumerate(order):
        by = dict(zip(picks[n], chosen[n]))
        row = [None] * k
        for s in p.students[i]:
            row[by[s]] = s
        seats[i] = row
    return 'ok', seats


def exhaust(search, deadline, want=6):
    """Walk through every layout (one of each set of renamed groups). True when nothing was left undecided."""
    p, k = search.p, search.p.k
    order = sorted((s for s in range(len(p.subjects)) if p.demand[s]), key=lambda s: (p.rooms[s], -p.demand[s]))
    types = [list(t) for t in p.types]
    of = {s: [t for t in types if s in t] for s in order}
    x = [[0] * k for _ in p.subjects]
    mask, have = [None] * len(p.subjects), [0] * k
    seats = need_rooms(len(p.students), p.cap)
    remain = [0] * (len(order) + 1)
    for i in range(len(order) - 1, -1, -1):
        remain[i] = remain[i + 1] + p.rooms[order[i]]
    undecided, nodes = [False], [0]

    def check():
        search.pause()
        if search.stop() or time.monotonic() >= deadline:
            raise Limit

    def spread(n, g, same, last):
        """Compositions of n rooms over the groups g.. ; groups that were alike so far are filled in falling order."""
        if g == k - 1:
            if not same[g] or n <= last:
                yield (n,)
            return
        top = min(n, last) if same[g] else n
        for c in range(top, -1, -1):
            for rest in spread(n - c, g + 1, same, c):
                yield (c,) + rest

    def walk(at, same):
        if at == len(order):
            leaf()
            return
        s = order[at]
        for comp in spread(p.rooms[s], 0, same, p.rooms[s]):
            nodes[0] += 1
            if nodes[0] % 500 == 0:
                check()
            x[s] = list(comp)
            for g in range(k):
                have[g] += comp[g]
            mask[s] = sum(1 << g for g in range(k) if comp[g])
            if (sum(max(0, seats - n) for n in have) <= remain[at + 1]
                    and all(p.taught([row[g] for row in x]) for g in range(k) if comp[g])
                    and all(_distinct([mask[a] for a in t if mask[a] is not None]) for t in of[s])):
                walk(at + 1, [g > 0 and same[g] and comp[g] == comp[g - 1] for g in range(k)])
            for g in range(k):
                have[g] -= comp[g]
            x[s], mask[s] = [0] * k, None
            if len(search.found) >= want:
                raise Limit

    def leaf():
        check()
        used = [[min(n, p.demand[s]) for n in row] for s, row in enumerate(x)]
        if canonical(used) in search.found:
            return
        board = Board(p, x, search.rng)
        for n in range(1500 + 6 * len(p.students) * k):
            if not board.total:
                break
            board.student_move(0.3)
            if n % 500 == 499:
                check()                                     # one layout of a large grade takes seconds: yield, and obey [멈추기]
        if not board.total:
            search.keep(board)
            return
        kind, places = seat_exactly(p, x, 60000, check)
        if kind == 'unknown':
            undecided[0] = True
        elif kind == 'ok':
            exact = Board(p, x, search.rng)
            _seat(exact, places)
            search.keep(exact)

    try:
        walk(0, [g > 0 for g in range(k)])
    except Limit:
        return False
    return not undecided[0]


def _seat(board, places):
    for i, row in enumerate(places):
        for g, s in enumerate(row):
            j = board.p.students[i].index(s)
            if board.group[i][j] != g:
                board.swap(i, j, g)


# ------------------------------------------------------------------ what stands in the way
def unseated(p, x, rng, check=lambda: None):
    """Seat as many as fit on one layout, one student after another: who is left over, by 과목 조합."""
    left = [[p.cap * n for n in row] for row in x]
    order = list(range(len(p.students)))
    rng.shuffle(order)
    out = {}
    for n, i in enumerate(order):
        if n % 50 == 0:
            check()
        way = next(_ways(p.students[i], x, left, p.k), None)
        if way is None:
            key = tuple(sorted(p.students[i]))
            out[key] = out.get(key, 0) + 1
            continue
        for s, g in zip(p.students[i], way):
            left[s][g] -= 1
    return out


def solve(p, seconds, seed=1, stop=lambda: False, pause=lambda: None, want=6):
    """{'found': [(x, seats)], 'complete': every layout was looked at, 'reasons': [...], 'best': the nearest miss}"""
    search = Search(p, seed, stop, pause)
    reasons = p.reasons() if p.students else []
    if reasons:
        return {'found': [], 'complete': True, 'reasons': reasons, 'best': None}
    begin, complete = time.monotonic(), False
    search.run(begin + min(2.0, seconds * 0.2), want)
    # a small case is settled at once by looking at every layout; a large one goes back to random starts
    if len(search.found) < 2 and not stop():
        complete = exhaust(search, time.monotonic() + seconds * 0.2, want=2)
    if len(search.found) < 3 and not complete and not stop():
        search.run(begin + seconds * 0.7, want)
    if len(search.found) < 2 and not complete and not stop():
        complete = exhaust(search, begin + seconds, want=2)
    if not search.found and search.best is None:
        x = first_layout(p, search.rng)
        if x:
            search.best = (None, x, None)
    return {'found': list(search.found.values()), 'complete': complete, 'reasons': [], 'best': search.best}


def pick_plans(found, k, limit=3):
    """Up to `limit` of the layouts found: the most level one first, then whatever differs most from those taken."""
    def unevenness(item):
        x, seats = item
        load = {}
        for row in seats:
            for g, s in enumerate(row):
                load[s, g] = load.get((s, g), 0) + 1
        sizes = [load.get((s, g), 0) / n for s, row in enumerate(x) for g, n in enumerate(row) if n]
        mean = sum(sizes) / len(sizes) if sizes else 0
        return (sum((v - mean) ** 2 for v in sizes), canonical(x))
    rest = sorted(found, key=unevenness)
    out = rest[:1]
    rest = rest[1:]
    while rest and len(out) < limit:
        best = max(range(len(rest)), key=lambda i: (min(distance(rest[i][0], o[0], k) for o in out), -i))
        out.append(rest.pop(best))
    return out
