"""모든 시험을 파일별로 나눠 동시에 돌립니다: python -X utf8 tests/run_all.py
한 파일이라도 실패하거나 시험이 하나도 없으면 실패로 끝납니다."""
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(name):
    begun = time.time()
    done = subprocess.run([sys.executable, '-X', 'utf8', '-m', 'unittest', name], cwd=HERE, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = done.stdout.decode('utf-8', 'replace')
    count = re.search(r'^Ran (\d+) test', text, re.M)
    count = int(count[1]) if count else 0
    return name, done.returncode == 0 and count > 0, count, time.time() - begun, text


names = sorted(p.stem for p in HERE.glob('test_*.py'))
total, failed = 0, []
with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
    for name, ok, count, took, text in pool.map(run, names):
        total += count
        print(f'{"OK  " if ok else "FAIL"} {name} {count} tests {took:.0f}s', flush=True)
        if not ok:
            failed.append(name)
            print(text, flush=True)
print(f'{len(names)} files, {total} tests, {len(failed)} failed: {", ".join(failed)}' if failed else f'{len(names)} files, {total} tests, all passed')
sys.exit(1 if failed or not names else 0)
