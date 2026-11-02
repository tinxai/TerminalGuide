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
MAX_FRAMES = 120
MIN_DELAY_MS = 20
MAX_DELAY_MS = 10000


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


def read_frames(paths):
    """Read an ordered list of PNG frames that share a single size."""
    frames = [read_screenshot(path) for path in paths]
    if not frames:
        raise ValueError('Animated evidence needs at least one frame.')
    if len(frames) > MAX_FRAMES:
        raise ValueError(f'Animated evidence is limited to {MAX_FRAMES} frames.')
    size = (frames[0]['width'], frames[0]['height'])
    for frame in frames:
        if (frame['width'], frame['height']) != size:
            raise ValueError('All animation frames must share one size.')
    return frames


def validate_frames(value, screenshot=None):
    """Re-validate stored frames on load: valid PNGs, one shared size."""
    if not isinstance(value, list) or not value:
        raise ValueError('Invalid animation frames.')
    if len(value) > MAX_FRAMES:
        raise ValueError(f'Animated evidence is limited to {MAX_FRAMES} frames.')
    size = None
    for frame in value:
        validate_screenshot(frame)
        current = (frame['width'], frame['height'])
        if size is None:
            size = current
        elif current != size:
            raise ValueError('Animation frames must share one size.')
    if screenshot is not None and size != (screenshot['width'], screenshot['height']):
        raise ValueError('Animation frames must match the still screenshot size.')
    return value


def validate_frame_delay(value):
    if isinstance(value, bool) or not isinstance(value, int) or not (MIN_DELAY_MS <= value <= MAX_DELAY_MS):
        raise ValueError(f'Frame delay must be an integer between {MIN_DELAY_MS} and {MAX_DELAY_MS} ms.')
    return value


def write_gif(frame_paths, path, delay_ms=600):
    """Assemble an animated GIF89a from PNG frames. Pillow if present, else pure Python."""
    delay_ms = validate_frame_delay(int(delay_ms))
    frames = []
    for frame_path in frame_paths:
        with Path(frame_path).open('rb') as stream:
            data = stream.read(MAX_IMAGE_BYTES + 1)
        png_size(data)
        frames.append(data)
    if not frames:
        raise ValueError('A GIF needs at least one frame.')
    if len(frames) > MAX_FRAMES:
        raise ValueError(f'A GIF is limited to {MAX_FRAMES} frames.')
    try:
        _write_gif_pillow(frames, path, delay_ms)
    except ImportError:
        _write_gif_pure(frames, path, delay_ms)
    return str(path)


def _write_gif_pillow(frames, path, delay_ms):
    from io import BytesIO
    from PIL import Image  # Optional: present in the demo venv, not required by the skill.
    images = [Image.open(BytesIO(data)).convert('RGB') for data in frames]
    # Omit the GIF loop extension: play once and leave the completed drawing on
    # its final frame. PageGuide's terminal viewer provides U Replay explicitly.
    images[0].save(str(path), save_all=True, append_images=images[1:],
                   duration=max(MIN_DELAY_MS, delay_ms), disposal=2, optimize=False)


def _web_palette():
    """A deterministic 6x6x6 web-safe palette padded to 256 colors."""
    levels = (0, 51, 102, 153, 204, 255)
    palette = bytearray()
    for r in levels:
        for g in levels:
            for b in levels:
                palette += bytes((r, g, b))
    palette += bytes(3 * (256 - 216))
    return bytes(palette)


def _rgb_pixels(data):
    viewport = PNGViewport(data)
    viewport.decode()
    channels, width, height = viewport.channels, viewport.width, viewport.height
    stride = width * channels
    pixels = viewport.pixels
    rgb = bytearray(width * height * 3)
    out = 0
    for y in range(height):
        base = y * stride
        for x in range(width):
            i = base + x * channels
            if channels >= 3:
                rgb[out], rgb[out + 1], rgb[out + 2] = pixels[i], pixels[i + 1], pixels[i + 2]
            else:
                rgb[out] = rgb[out + 1] = rgb[out + 2] = pixels[i]
            out += 3
    return width, height, rgb


# Map a 0..255 channel value to its nearest web-safe level index (0..5).
_LEVEL = bytes(min(5, (value + 25) // 51) for value in range(256))


def _quantize(rgb, count):
    indices = bytearray(count)
    level = _LEVEL
    for p in range(count):
        indices[p] = level[rgb[3 * p]] * 36 + level[rgb[3 * p + 1]] * 6 + level[rgb[3 * p + 2]]
    return indices


def _lzw(indices):
    """GIF LZW with an 8-bit minimum code size and full-table resets."""
    minimum = 8
    clear, end = 1 << minimum, (1 << minimum) + 1
    out = bytearray()
    bitbuf = bitcount = 0
    code_size = minimum + 1

    def emit(code):
        nonlocal bitbuf, bitcount
        bitbuf |= code << bitcount
        bitcount += code_size
        while bitcount >= 8:
            out.append(bitbuf & 0xFF)
            bitbuf >>= 8
            bitcount -= 8

    table = {bytes([i]): i for i in range(clear)}
    next_code = end + 1
    emit(clear)
    current = bytes([indices[0]])
    for value in indices[1:]:
        candidate = current + bytes([value])
        if candidate in table:
            current = candidate
            continue
        emit(table[current])
        table[candidate] = next_code
        next_code += 1
        if next_code == 4096:
            emit(clear)
            table = {bytes([i]): i for i in range(clear)}
            next_code, code_size = end + 1, minimum + 1
        elif next_code == (1 << code_size) and code_size < 12:
            code_size += 1
        current = bytes([value])
    emit(table[current])
    emit(end)
    if bitcount:
        out.append(bitbuf & 0xFF)
    return bytes(out)


def _write_gif_pure(frames, path, delay_ms):
    import struct as _struct
    palette = _web_palette()
    delay_cs = max(2, round(delay_ms / 10))
    buffer = bytearray(b'GIF89a')
    width = height = None
    frame_blocks = []
    for data in frames:
        frame_width, frame_height, rgb = _rgb_pixels(data)
        if width is None:
            width, height = frame_width, frame_height
        elif (frame_width, frame_height) != (width, height):
            raise ValueError('All GIF frames must share one size.')
        frame_blocks.append(_lzw(_quantize(rgb, frame_width * frame_height)))
    buffer += _struct.pack('<HH', width, height) + bytes((0xF7, 0, 0)) + palette
    # No NETSCAPE loop extension: standards-compliant viewers play once and
    # retain the last rendered frame instead of jumping back to the beginning.
    for block in frame_blocks:
        buffer += b'\x21\xf9\x04\x00' + _struct.pack('<H', delay_cs) + b'\x00\x00'
        buffer += b'\x2c' + _struct.pack('<HHHH', 0, 0, width, height) + b'\x00' + bytes((8,))
        for start in range(0, len(block), 255):
            chunk = block[start:start + 255]
            buffer.append(len(chunk))
            buffer += chunk
        buffer.append(0)
    buffer += b'\x3b'
    Path(path).write_bytes(bytes(buffer))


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
