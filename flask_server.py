#!/usr/bin/env python3
"""
Flask video streaming server with Range request support.
"""

from flask import Flask, Response, request, send_file
import os
import re

app = Flask(__name__)

BASE_DIR = '/mnt/d/MonogatariBooks'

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

if __name__ == '__main__':
    print('Video streaming server running on http://localhost:8080')
    print('Open http://localhost:8080/player.html in your browser')
    app.run(host='0.0.0.0', port=8080, threaded=True)