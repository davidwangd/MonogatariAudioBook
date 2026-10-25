#!/usr/bin/env python3
"""
Flask video streaming server with Range request support.
"""

from flask import Flask, Response, request, send_file, jsonify
import os
import re
from urllib.parse import unquote

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SRT_DIR = os.path.join(BASE_DIR, 'Audiobook SRT Subs')

TIMESTAMP_RE = re.compile(
    r'(\d{1,2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,.]\d{3})'
)
CHAPTER_MARKER_RE = re.compile(r'\d{1,4}')

def parse_range_header(range_header, file_size):
    """Parse Range header and return start, end positions."""
    if not range_header:
        return None, None
    
    # Parse: bytes=start-end or bytes=start-
    range_match = re.match(r'bytes=(\d+)-(\d*)', range_header)
    if not range_match:
        return None, None
    
    start = int(range_match.group(1))
    end = int(range_match.group(2)) if range_match.group(2) else file_size - 1
    
    return start, end

def parse_srt_timestamp(timestamp):
    """Convert an SRT timestamp (HH:MM:SS,mmm) to seconds."""
    match = re.match(r'(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})', timestamp.strip())
    if not match:
        return None
    hours, minutes, seconds, milliseconds = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds + milliseconds / 1000

def format_seconds(seconds):
    """Format seconds as HH:MM:SS."""
    total = int(seconds)
    return f'{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}'

def extract_chapters(srt_path):
    """Extract chapter markers (e.g. 001, 005, 015) from an SRT file.

    A chapter marker is a subtitle whose entire text is a number. The marker's
    subtitle start time is used as the chapter position.
    """
    with open(srt_path, 'r', encoding='utf-8-sig', errors='replace') as f:
        content = f.read()

    content = content.replace('\r\n', '\n').replace('\r', '\n')

    chapters = []
    for block in re.split(r'\n\s*\n', content):
        lines = [line.strip() for line in block.split('\n') if line.strip()]
        if not lines:
            continue

        timestamp_index = None
        timestamp_match = None
        for i, line in enumerate(lines):
            match = TIMESTAMP_RE.search(line)
            if match:
                timestamp_index = i
                timestamp_match = match
                break

        if not timestamp_match:
            continue

        text = ' '.join(lines[timestamp_index + 1:]).strip()
        text = re.sub(r'<[^>]+>', '', text).strip()
        if not CHAPTER_MARKER_RE.fullmatch(text):
            continue

        start = parse_srt_timestamp(timestamp_match.group(1))
        end = parse_srt_timestamp(timestamp_match.group(2))
        if start is None or end is None:
            continue

        number = int(text)
        chapters.append({
            'number': number,
            'label': f'{number:03d}',
            'start': round(start, 3),
            'end': round(end, 3),
            'startTime': format_seconds(start),
            'endTime': format_seconds(end),
        })

    # Chapter numbers can restart within a file (e.g. new story arcs), so keep
    # track of how many times each label has appeared.
    occurrences = {}
    for chapter in chapters:
        occurrences[chapter['number']] = occurrences.get(chapter['number'], 0) + 1
        chapter['occurrence'] = occurrences[chapter['number']]

    return chapters

def resolve_srt_path(filename):
    """Resolve an SRT path and ensure it stays inside the subtitle directory."""
    srt_root = os.path.realpath(SRT_DIR)
    candidates = [
        os.path.realpath(os.path.join(BASE_DIR, filename)),
        os.path.realpath(os.path.join(SRT_DIR, filename)),
    ]

    for candidate in candidates:
        try:
            if os.path.commonpath([srt_root, candidate]) == srt_root:
                return candidate
        except ValueError:
            continue

    return None

def stream_file(path, start, end, chunk_size=64*1024):
    """Stream file chunk by chunk."""
    with open(path, 'rb') as f:
        f.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            chunk = f.read(min(chunk_size, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk

@app.route('/')
def index():
    """Serve the player HTML."""
    return send_file(os.path.join(BASE_DIR, 'player.html'))

@app.route('/player.html')
def player():
    """Serve the player HTML."""
    return send_file(os.path.join(BASE_DIR, 'player.html'))

@app.route('/MP4/<path:filename>')
def serve_mp4(filename):
    """Serve MP4 files with Range support."""
    # Decode URL-encoded filename
    from urllib.parse import unquote
    filename = unquote(filename)
    
    file_path = os.path.join(BASE_DIR, 'MP4', filename)
    
    print(f"Request for MP4: {filename}")
    print(f"File path: {file_path}")
    print(f"File exists: {os.path.exists(file_path)}")
    
    if not os.path.exists(file_path):
        return f'File not found: {file_path}', 404
    
    file_size = os.path.getsize(file_path)
    range_header = request.headers.get('Range')
    
    if range_header:
        start, end = parse_range_header(range_header, file_size)
        
        if start is None:
            return 'Invalid Range', 400
        
        if start >= file_size:
            return 'Range Not Satisfiable', 416
        
        if end >= file_size:
            end = file_size - 1
        
        chunk_size = end - start + 1
        
        headers = {
            'Content-Range': f'bytes {start}-{end}/{file_size}',
            'Accept-Ranges': 'bytes',
            'Content-Length': str(chunk_size),
            'Content-Type': 'video/mp4'
        }
        
        return Response(
            stream_file(file_path, start, end),
            status=206,
            headers=headers
        )
    
    # No Range header - send full file
    return send_file(file_path, mimetype='video/mp4')

@app.route('/Audiobook SRT Subs/<path:filename>')
def serve_srt(filename):
    """Serve SRT subtitle files."""
    file_path = os.path.join(BASE_DIR, 'Audiobook SRT Subs', filename)
    
    if not os.path.exists(file_path):
        return 'File not found', 404
    
    return send_file(file_path, mimetype='text/plain')

@app.route('/api/chapters/<path:filename>')
def get_chapters(filename):
    """Return chapter markers extracted from an SRT subtitle file."""
    filename = unquote(filename)
    file_path = resolve_srt_path(filename)

    if not file_path or not os.path.isfile(file_path):
        return jsonify({'error': 'Subtitle file not found', 'chapters': []}), 404

    if not file_path.lower().endswith('.srt'):
        return jsonify({'error': 'Not an SRT file', 'chapters': []}), 400

    chapters = extract_chapters(file_path)
    return jsonify({'count': len(chapters), 'chapters': chapters})

if __name__ == '__main__':
    print('Video streaming server running on http://localhost:8080')
    print('Open http://localhost:8080/player.html in your browser')
    app.run(host='0.0.0.0', port=8080, threaded=True)