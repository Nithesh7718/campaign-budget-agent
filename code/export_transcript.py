#!/usr/bin/env python3
"""Package selected real coding-session exports; disclose unavailable hosted exports."""
import argparse
import io
import json
import os
import zipfile
from pathlib import Path


def main():
    """Package the provided coding-session export and distinguish any missing export."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session-export', action='append', default=[], help='A challenge-specific exported session file, repeatable')
    parser.add_argument('--allow-missing-export', action='store_true', help='Create a disclosed incomplete transcript archive when hosted export is unavailable')
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    log = root/'log.txt'
    if not log.is_file():
        raise ValueError('Development log.txt is missing')
    paths = [Path(p).resolve() for p in args.session_export]
    if not paths and not args.allow_missing_export:
        raise ValueError('A real coding-session export is required; see agent_trace_instructions.md')
    key = os.environ.get('OPENAI_API_KEY', '').encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        manifest = {'raw_coding_session_export_present': bool(paths),
                    'format': 'selected original exports' if paths else 'missing hosted export notice; not a raw trace',
                    'development_log': 'log.txt at root of outer chat_transcript.zip',
                    'limitation': None if paths else 'The hosted conversation has no accessible raw export tool or local session directory. Export the completed conversation after it closes and rerun this script with --session-export before final upload when available.'}
        archive.writestr('agent-trace/codex/manifest.json', json.dumps(manifest, indent=2) + '\n')
        for i, path in enumerate(paths):
            if not path.is_file() or path.name in ('auth.json', 'config.toml', '.env'):
                raise ValueError('Only selected session exports may be archived')
            data = path.read_bytes()
            if (key and key in data) or b'-----BEGIN PRIVATE KEY-----' in data:
                raise ValueError('Credential detected in selected export; review and redact a staging copy')
            archive.writestr(f'agent-trace/codex/{i+1}-{path.name}', data)
        if not paths:
            archive.writestr('agent-trace/codex/EXPORT_UNAVAILABLE.txt',
                'No raw hosted coding-session export was available. This notice is not a fabricated trace.\n'
                'The outer log.txt is a readable, explicitly summarized development record.\n'
                'The campaign agent tool traces are separately included in code.zip under traces/.\n'
                'Add a genuine completed-session export before final upload when one is available.\n')
    (root/'agent-trace.zip').write_bytes(buffer.getvalue())
    with zipfile.ZipFile(root/'chat_transcript.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.write(log, 'log.txt')
        archive.writestr('agent-trace.zip', buffer.getvalue())
    for filename in ('agent-trace.zip', 'chat_transcript.zip'):
        with zipfile.ZipFile(root/filename) as archive:
            if archive.testzip():
                raise ValueError('Transcript ZIP integrity failure')
    print('Transcript ZIPs created. Raw coding-session export present:', bool(paths))


if __name__ == '__main__':
    main()
