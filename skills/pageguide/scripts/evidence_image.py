"""Immutable PNG evidence and Kitty graphics output. No image viewer process."""
import base64
import hashlib
import math
from pathlib import Path
import struct
import sys
import uuid
import zlib
from png_viewport import PNGViewport

MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_IMAGE_PIXELS = 32 * 1024 * 1024
SIGNATURE = b'\x89PNG\r\n\x1a\n'


def terminal_cell_size(stream):
    """Read pixel geometry where available; use conventional 1:2 cells otherwise."""
    try:
        import fcntl
        import termios
        rows, cols, width, height = struct.unpack('HHHH', fcntl.ioctl(stream.fileno(), termios.TIOCGWINSZ, b'\0' * 8))
        if rows and cols and width and height:
            cell_width, cell_height = width / cols, height / rows
            if 1 <= cell_width <= 100 and 1 <= cell_height <= 200:
                return cell_width, cell_height
    except (AttributeError, OSError, ValueError, ImportError):
        pass
    return 8.0, 16.0


def fit_cells(width, height, rows, cols, cell_size=(8.0, 16.0)):
    """Fit pixel aspect ratio into a cell rectangle, rather than stretching it."""
    cell_width, cell_height = cell_size
    scale = min(cols * cell_width / width, rows * cell_height / height)
    return (max(1, min(rows, math.floor(height * scale / cell_height + 1e-9))),
            max(1, min(cols, math.floor(width * scale / cell_width + 1e-9))))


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


def validate_detail_region(doc):
    """An evidence crop must contain the exact pixels of its declared source region."""
    if 'detail_screenshot' not in doc and 'evidence_region' not in doc:
        return
    if not isinstance(doc.get('evidence_region'),dict) or 'detail_screenshot' not in doc or 'screenshot' not in doc:
        raise ValueError('A detail crop needs a source screenshot and pixel region.')
    region=doc['evidence_region']
    values=[region.get(key) for key in ('x','y','width','height')]
    if any(type(value) is not int for value in values):
        raise ValueError('Crop coordinates must be integers.')
    variant=region.get('source_variant','original')
    if variant not in ('original','annotated'):
        raise ValueError('Crop source variant must be original or annotated.')
    original=doc['screenshot'] if variant=='annotated' else doc.get('original_screenshot') or doc['screenshot']
    source=validate_screenshot(original)
    if region.get('source_sha256')!=original['sha256']:
        raise ValueError('Crop refers to a different source image.')
    crop=validate_screenshot(doc['detail_screenshot'])
    if crop!=PNGViewport(source).crop(*values):
        raise ValueError('Crop pixels do not match the source region.')


class KittyImage:
    """Display a materialized viewport and remove only our graphics on exit."""
    def __init__(self, screenshot, stream=None):
        self.data = validate_screenshot(screenshot)
        self.width, self.height = screenshot['width'], screenshot['height']
        self.stream = stream if stream is not None else sys.stdout.buffer
        self.identifier = int(uuid.uuid4().hex[:7], 16) or 1
        self.uploaded = False
        self.visible = False
        self.placement = 0
        self.viewport = PNGViewport(self.data)
        self.crop_key = None

    def command(self, controls, payload=b''):
        self.stream.write(b'\x1b_G' + controls.encode('ascii') + b';' + payload + b'\x1b\\')

    def hide(self):
        if self.visible:
            self.command(f'a=d,d=i,i={self.identifier},q=2')
            self.stream.flush()
            self.visible = False

    def draw(self, row, col, rows, cols, zoom=1.0, pan_x=0.5, pan_y=0.5, force_upload=False):
        if rows < 1 or cols < 1: return
        zoom = max(1.0, min(8.0, zoom))
        crop_w, crop_h = max(1, int(self.width / zoom)), max(1, int(self.height / zoom))
        crop_x = int((self.width - crop_w) * max(0, min(1, pan_x)))
        crop_y = int((self.height - crop_h) * max(0, min(1, pan_y)))
        key = (crop_x, crop_y, crop_w, crop_h)
        fit_rows, fit_cols = fit_cells(crop_w, crop_h, rows, cols, terminal_cell_size(self.stream))
        row += (rows - fit_rows) // 2
        col += (cols - fit_cols) // 2
        needs_upload = force_upload or not self.uploaded or key != self.crop_key
        if needs_upload:
            # Prepare pixels before changing placement state. An unsupported
            # zoom must leave the currently displayed placement untouched.
            data = self.data if zoom == 1 else self.viewport.crop(*key)
            encoded = base64.b64encode(data)
        old_identifier = None
        previous_placement = self.placement
        self.placement += 1
        placement = f'i={self.identifier},p={self.placement},q=2,C=1,c={fit_cols},r={fit_rows}'
        # Position before transmitting: a=T binds pixels and placement in the
        # same transaction, including when upload chunks span relay frames.
        self.stream.write(f'\x1b7\x1b[{row + 1};{col + 1}H'.encode('ascii'))
        if needs_upload:
            # Materialize zoom/pan pixels locally. Native source rectangles can
            # disappear when relayed through a multiplexer and outer terminal.
            if self.uploaded:
                old_identifier = self.identifier
                self.identifier = int(uuid.uuid4().hex[:7], 16) or 1
            placement = f'i={self.identifier},p={self.placement},q=2,C=1,c={fit_cols},r={fit_rows}'
            for start in range(0, len(encoded), 4096):
                chunk = encoded[start:start + 4096]
                controls = f'a=T,f=100,t=d,{placement},' if start == 0 else ''
                self.command(controls + f'm={int(start + 4096 < len(encoded))}', chunk)
            self.uploaded = True
            self.crop_key = key
        else:
            # Ordinary repaints reuse uploaded pixels and a fresh placement ID.
            self.command('a=p,'+placement)
        # Place first, then retire the previous placement/image. Never leave a
        # zero-placement gap that can evict the displayed image from a cache.
        if old_identifier is not None:
            self.command(f'a=d,d=I,i={old_identifier},q=2')
        elif self.visible:
            self.command(f'a=d,d=i,i={self.identifier},p={previous_placement},q=2')
        self.stream.write(b'\x1b8')
        self.stream.flush()
        self.visible = True

    def close(self):
        if self.uploaded:
            self.command(f'a=d,d=I,i={self.identifier},q=2')
            self.stream.flush()
            self.uploaded, self.visible = False, False
