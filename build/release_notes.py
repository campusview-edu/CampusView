"""GitHub 릴리스 설명을 CHANGELOG.md에서 뽑습니다. 앱의 업데이트 팝업이 이 글을 보여 줍니다.

    python -X utf8 build/release_notes.py 1.2.13 --since v1.2.12

--since(바로 전에 공개한 버전)를 주면 그 뒤에 적었지만 따로 공개하지 않은 버전의 글도 함께 넣습니다.
해당 버전의 글이 없으면 실패합니다. 「다음 버전」을 [버전] — 날짜로 바꾼 뒤 태그를 올리세요.
"""
import argparse
import re
from pathlib import Path

HEADING = re.compile(r'^## \[(\d+)\.(\d+)\.(\d+)\].*$', re.M)


def parse(text):
    m = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', text or '')
    return tuple(map(int, m.groups())) if m else None


def notes(changelog, version, since=''):
    wanted, after = parse(version), parse(since)
    marks = list(HEADING.finditer(changelog))
    parts = []
    for i, m in enumerate(marks):
        found = tuple(map(int, m.groups()))
        if found == wanted or after and wanted and after < found < wanted:
            end = changelog.find('\n## ', m.end())
            parts.append((found, changelog[m.start():len(changelog) if end < 0 else end].strip()))
    if not any(found == wanted for found, _ in parts):
        raise SystemExit(f'CHANGELOG.md에 [{version}] 글이 없습니다.')
    return '\n\n'.join(text for _, text in sorted(parts, reverse=True)) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('version')
    parser.add_argument('--since', default='')
    parser.add_argument('--changelog', type=Path, default=Path(__file__).resolve().parent.parent / 'CHANGELOG.md')
    args = parser.parse_args()
    print(notes(args.changelog.read_text(encoding='utf-8'), args.version.lstrip('v'), args.since), end='')
