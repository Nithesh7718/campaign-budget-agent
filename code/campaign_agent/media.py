"""Inspect local assets using vision; video observations retain original timestamps."""
import base64
import hashlib
import json
import mimetypes
import subprocess
import tempfile
from pathlib import Path
from .inputs import media_paths


def inspect(corpus, client, ad_id, start_ms=0, end_ms=None):
    """Read local media and obtain evidence grounded in images or timestamped frames."""
    ad = corpus.ads[ad_id]
    result = {'ad_id': ad_id, 'ad_copy': ad['ad_copy'], 'cta': ad['cta'],
              'media_path': ad['media_path'], 'observations': None}
    if not ad['media_path']:
        result['observations'] = 'Text-only creative; inspect the supplied copy and CTA.'
        return result
    paths = media_paths(corpus.root, ad['media_path'])
    if not paths or any(not p.is_relative_to(corpus.root) or not p.is_file() for p in paths):
        raise ValueError('Asset path missing or outside dataset')
    result['asset_hashes'] = {str(p.relative_to(corpus.root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    path = paths[0]
    images = []
    if path.suffix.lower() == '.mp4':
        if len(paths) != 1:
            raise ValueError('Mixed video carousel is not supported')
        probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                '-of', 'json', str(path)], check=True, capture_output=True, text=True)
        duration_ms = int(float(json.loads(probe.stdout)['format']['duration']) * 1000)
        end_ms = min(duration_ms, end_ms if end_ms is not None else duration_ms)
        if not 0 <= start_ms < end_ms:
            raise ValueError('Invalid original-video window')
        # Always inspect the opening plus evenly spaced frames. Narrow windows can
        # be requested to resolve a specific shot; this does not transcribe audio.
        last_sample = max(start_ms, end_ms - min(100, max(1, (end_ms-start_ms)//10)))
        timestamps = sorted(set([start_ms] + [int(start_ms + (end_ms-start_ms)*i/8) for i in range(1, 8)] + [last_sample]))
        with tempfile.TemporaryDirectory() as folder:
            for n, timestamp in enumerate(timestamps):
                target = Path(folder) / f'{n}.jpg'
                subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(timestamp/1000), '-i', str(path),
                                '-frames:v', '1', '-vf', 'scale=768:-2', '-pix_fmt', 'yuvj420p',
                                '-threads', '1', '-y', str(target)],
                               check=True, capture_output=True)
                if target.is_file():
                    images.append((timestamp, target.read_bytes(), 'image/jpeg'))
        result['window_start_ms'], result['window_end_ms'] = start_ms, end_ms
        result['sampled_timestamps_ms'] = [x[0] for x in images]
        if not images:
            raise ValueError('No decodable frames in requested video window')
        result['limitations'] = 'Sampled frames only; no audio transcription. Do not infer unobserved frames or audio.'
    else:
        images = [(str(p.relative_to(corpus.root)), p.read_bytes(), mimetypes.guess_type(p.name)[0] or 'image/jpeg') for p in paths]
    content = [{'type': 'text', 'text': 'Inspect this local ad. Return JSON with observations, exact visible copy, language, CTA, useful scene details, and uncertainties. Distinguish supplied caption from visible media. Cite original frame timestamps in milliseconds for video. No performance or causal inferences. Caption: ' + str(ad['ad_copy'])}]
    for timestamp, data, mime in images:
        content.append({'type': 'text', 'text': f'Original timestamp ms: {timestamp}' if isinstance(timestamp, int) else 'Original image: ' + str(timestamp)})
        content.append({'type': 'image_url', 'image_url': {'url': 'data:' + mime + ';base64,' + base64.b64encode(data).decode(), 'detail': 'high'}})
    message = client.complete([{'role': 'user', 'content': content}], model=client.vision_model,
                              json_mode=True, purpose='vision')
    result['observations'] = json.loads(message['content'])
    return result
