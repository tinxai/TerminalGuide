"""Immutable PNG evidence and Kitty graphics output. No image viewer process."""
import base64
import hashlib
import os
from pathlib import Path
import struct
import sys
import uuid
import zlib

MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_IMAGE_PIXELS = 32 * 1024 * 1024
SIGNATURE = b'\x89PNG\r\n\x1a\n'


def png_size(data):
    if len(data) > MAX_IMAGE_BYTES or not data.startswith(SIGNATURE):
        raise ValueError('Screenshot must be a PNG no larger than 16 MiB.')
    offset, dimensions, has_data = 8, None, False
    while offset + 12 <= len(data):
        size = struct.unpack('!I', data[offset:offset + 4])[0]
        end = offset + 12 + size
        if end > len(data): raise ValueError('Truncated screenshot PNG.')
        kind = data[offset + 4:offset + 8]
        payload = data[offset + 8:end - 4]
        crc = struct.unpack('!I', data[end - 4:end])[0]
        if zlib.crc32(kind + payload) & 0xffffffff != crc:
            raise ValueError('Screenshot PNG checksum failed.')
        if dimensions is None:
            if kind != b'IHDR' or size != 13: raise ValueError('Invalid screenshot PNG header.')
            width, height = struct.unpack('!II', payload[:8])
            if not width or not height or width * height > MAX_IMAGE_PIXELS:
                raise ValueError('Screenshot dimensions exceed 32 megapixels.')
            dimensions = (width, height)
        elif kind == b'IHDR': raise ValueError('Duplicate screenshot PNG header.')
        if kind == b'IDAT': has_data = True
        if kind == b'IEND':
            if size or end != len(data) or not has_data: raise ValueError('Invalid screenshot PNG end.')
            return dimensions
        offset = end
    raise ValueError('Incomplete screenshot PNG.')


def read_screenshot(path):
    with Path(path).open('rb') as stream:
        data = stream.read(MAX_IMAGE_BYTES + 1)
    width, height = png_size(data)
    return dict(mime='image/png', width=width, height=height,
                sha256=hashlib.sha256(data).hexdigest(), png_base64=base64.b64encode(data).decode('ascii'))


def validate_screenshot(value):
    if not isinstance(value, dict) or value.get('mime') != 'image/png':
        raise ValueError('Invalid screenshot metadata.')
    encoded = value.get('png_base64')
    if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_IMAGE_BYTES + 2) // 3):
        raise ValueError('Invalid screenshot size.')
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError):
        raise ValueError('Invalid screenshot encoding.') from None
    width, height = png_size(data)
    if (value.get('width'), value.get('height')) != (width, height):
        raise ValueError('Screenshot dimensions do not match its PNG.')
    if value.get('sha256') != hashlib.sha256(data).hexdigest():
        raise ValueError('Screenshot hash does not match its PNG.')
    return data


class KittyImage:
    """Upload once, replace only our placement, and remove our image on exit."""
    def __init__(self, screenshot, stream=None):
        self.data = validate_screenshot(screenshot)
        self.width, self.height = screenshot['width'], screenshot['height']
        self.stream = stream if stream is not None else sys.stdout.buffer
        self.identifier = int(uuid.uuid4().hex[:7], 16) or 1
        self.uploaded = False
        self.visible = False

    def command(self, controls, payload=b''):
        self.stream.write(b'\x1b_G' + controls.encode('ascii') + b';' + payload + b'\x1b\\')

    def hide(self):
        if self.visible:
            self.command(f'a=d,d=i,i={self.identifier},q=2')
            self.stream.flush()
            self.visible = False

    def draw(self, row, col, rows, cols, zoom=1.0, pan_x=0.5, pan_y=0.5):
        if rows < 1 or cols < 1: return
        if not self.uploaded:
            encoded = base64.b64encode(self.data)
            for start in range(0, len(encoded), 4096):
                chunk = encoded[start:start + 4096]
                controls = f'a=t,f=100,t=d,i={self.identifier},q=2,' if start == 0 else ''
                self.command(controls + f'm={int(start + 4096 < len(encoded))}', chunk)
            self.uploaded = True
        zoom = max(1.0, min(8.0, zoom))
        crop_w, crop_h = max(1, int(self.width / zoom)), max(1, int(self.height / zoom))
        crop_x = int((self.width - crop_w) * max(0, min(1, pan_x)))
        crop_y = int((self.height - crop_h) * max(0, min(1, pan_y)))
        # Save/restore cursor around the placement so curses retains ownership.
        self.stream.write(f'\x1b7\x1b[{row + 1};{col + 1}H'.encode('ascii'))
        self.command(f'a=p,i={self.identifier},p=1,q=2,C=1,x={crop_x},y={crop_y},w={crop_w},h={crop_h},c={cols},r={rows}')
        self.stream.write(b'\x1b8')
        self.stream.flush()
        self.visible = True

    def close(self):
        if self.uploaded:
            self.command(f'a=d,d=I,i={self.identifier},q=2')
            self.stream.flush()
            self.uploaded, self.visible = False, False
