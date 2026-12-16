"""Runs every WealthFlow test suite (each in its own browser session) and fails if any check fails."""
import subprocess, sys, pathlib, re, time

HERE = pathlib.Path(__file__).resolve().parent
SUITES = ['test_core.py', 'test_edit.py', 'test_features.py', 'test_sync_and_tools.py', 'test_categories.py', 'test_analytics.py', 'test_pages.py']

total_pass = total = 0
failed = []
for suite in SUITES:
    t0 = time.time()
    proc = subprocess.run([sys.executable, str(HERE / suite)], cwd=HERE, capture_output=True, text=True, timeout=900)
    out = proc.stdout + proc.stderr
    m = re.search(r'(\d+)/(\d+) .* checks passed', out)
    passed, count = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    total_pass += passed
    total += count
    status = 'ok' if proc.returncode == 0 else 'FAILED'
    print(f'{suite:28s} {passed:3d}/{count:<3d} {status}  ({time.time() - t0:.0f}s)')
    if proc.returncode != 0:
        failed.append(suite)
        for line in out.splitlines():
            if line.startswith('FAIL') or 'Error' in line or 'JS errors' in line:
                print('    ' + line)
print(f'\n{total_pass}/{total} checks passed' + (f' · failing suites: {", ".join(failed)}' if failed else ''))
sys.exit(1 if failed else 0)
