#!/usr/bin/env python3
"""Package source; submission mode requires actual evaluated predictions."""
import argparse
import csv
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path


def main():
    """Stage a source or submission archive from the local workspace."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', required=True)
    parser.add_argument('--source-only', action='store_true', help='Explicitly create a development archive, not a submission')
    args = parser.parse_args()
    code = Path(__file__).resolve().parent
    repo = code.parent
    dest = Path(args.destination)
    dest.mkdir(parents=True, exist_ok=True)
    if not args.source_only:
        subprocess.run([sys.executable, str(code/'evaluation/main.py'), '--dataset', str(repo/'dataset'),
                        '--output', str(repo/'output.csv')], cwd=repo, check=True)
        with (repo/'output.csv').open(newline='') as handle:
            rows = list(csv.DictReader(handle))
        if len(rows) != 500:
            raise ValueError('Official submission requires 500 generated cases')
        if not (repo/'agent-trace.zip').is_file():
            raise ValueError('Coding-session trace export is missing; see agent_trace_instructions.md')
    archive = dest / ('campaign-agent-source.zip' if args.source_only else 'code.zip')
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        for path in sorted(code.rglob('*')):
            relative = path.relative_to(code)
            if not path.is_file() or any(p in ('__pycache__', '.venv', 'node_modules', 'dataset', 'data', '.git') for p in relative.parts):
                continue
            if path.suffix in ('.zip', '.pyc') or (path.name.startswith('.env') and path.name != '.env.example'):
                continue
            z.write(path, str(relative))
    with zipfile.ZipFile(archive) as z:
        if z.testzip():
            raise ValueError('Archive integrity check failed')
        names = z.namelist()
        for required in ('main.py', 'README.md', 'requirements.txt', 'evaluation/main.py'):
            if required not in names:
                raise ValueError('Archive missing ' + required)
    if not args.source_only:
        (dest/'output.csv').write_bytes((repo/'output.csv').read_bytes())
        with zipfile.ZipFile(dest/'chat_transcript.zip', 'w', zipfile.ZIP_DEFLATED) as z:
            z.write(repo/'log.txt', 'log.txt')
            z.write(repo/'agent-trace.zip', 'agent-trace.zip')
    checksums = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in dest.iterdir() if p.is_file() and p.suffix in ('.csv', '.zip')}
    (dest/'checksums.json').write_text(json.dumps(checksums, indent=2) + '\n')
    print(archive)


if __name__ == '__main__':
    main()
