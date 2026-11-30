import mimetypes
import re
from pathlib import Path

from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from django.utils.http import content_disposition_header
from django.utils.translation import gettext as _


def matches_file_signature(file, mime):
    head = file.read(12)
    file.seek(0)
    signatures = {
        'application/pdf': b'%PDF-',
        'image/jpeg': b'\xff\xd8\xff',
        'image/png': b'\x89PNG\r\n\x1a\n',
    }
    if mime == 'image/webp':
        return head.startswith(b'RIFF') and head[8:12] == b'WEBP'
    signature = signatures.get(mime)
    return signature is not None and head.startswith(signature)


def private_file(field, request, *, filename=None, inline=False, video=False):
    """Stream private local files, including single byte ranges for HTML5 video."""
    try:
        handle = field.open('rb')
        size = field.size
    except (FileNotFoundError, OSError, ValueError):
        raise Http404(_("File is unavailable."))
    filename = filename or Path(field.name).name
    mime = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    if video:
        mime = 'video/mp4'
    elif inline:
        inline = matches_file_signature(handle, mime)
    range_header = request.headers.get('Range') if video else None
    if range_header:
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', range_header)
        if not match or not any(match.groups()) or size == 0 or len(range_header) > 100:
            handle.close()
            return HttpResponse(status=416, headers={'Content-Range': f'bytes */{size}'})
        first, last = match.groups()
        start = int(first) if first else max(0, size - int(last))
        end = min(int(last), size - 1) if first and last else size - 1
        if start >= size or end < start:
            handle.close()
            return HttpResponse(status=416, headers={'Content-Range': f'bytes */{size}'})
        handle.seek(start)

        def chunks():
            remaining = end - start + 1
            try:
                while remaining:
                    block = handle.read(min(65536, remaining))
                    if not block:
                        break
                    remaining -= len(block)
                    yield block
            finally:
                handle.close()
        response = StreamingHttpResponse(chunks(), status=206, content_type=mime)
        response['Content-Range'] = f'bytes {start}-{end}/{size}'
        response['Content-Length'] = end - start + 1
        response._resource_closers.append(handle.close)
    else:
        response = FileResponse(handle, as_attachment=not inline and not video, filename=filename, content_type=mime)
    response['Content-Disposition'] = content_disposition_header(not inline and not video, filename)
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    if video:
        response['Accept-Ranges'] = 'bytes'
    return response
