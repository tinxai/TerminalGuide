"""Crop browser PNG screenshots before sending them to a terminal renderer."""
import struct
import zlib
from functools import lru_cache
import io


@lru_cache(maxsize=1)
def native_image_decoder():
    """Use an optional maintained native decoder; keep the stdlib fallback."""
    try:
        import PIL
        if int(PIL.__version__.split('.')[0])>=10:
            from PIL import Image
            return Image
    except (ImportError, ValueError):
        pass
    return None


def chunk(kind, payload):
    return (struct.pack('!I', len(payload)) + kind + payload
            + struct.pack('!I', zlib.crc32(kind + payload) & 0xffffffff))


class PNGViewport:
    def __init__(self, data):
        self.data = data
        self.pixels = None
        self.width, self.height, depth, color, compression, filtering, interlace = struct.unpack('!IIBBBBB', data[16:29])
        self.color = color
        self.channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color)
        self.supported = depth == 8 and self.channels is not None and not (compression or filtering or interlace)

    def decode(self):
        if self.pixels is not None:
            return
        if not self.supported:
            raise ValueError('Zoom requires a non-interlaced, 8-bit PNG screenshot.')
        compressed, palette = [], []
        pos = 8
        while pos < len(self.data):
            size = struct.unpack('!I', self.data[pos:pos+4])[0]
            kind = self.data[pos+4:pos+8]
            payload = self.data[pos+8:pos+8+size]
            if kind == b'IDAT': compressed.append(payload)
            if kind in (b'PLTE', b'tRNS'): palette.append(chunk(kind, payload))
            pos += size + 12
        stride = self.width * self.channels
        expected = (stride + 1) * self.height
        decoder = zlib.decompressobj()
        try:
            raw = decoder.decompress(b''.join(compressed), expected + 1)
        except zlib.error as exc:
            raise ValueError('Invalid compressed PNG pixels.') from exc
        if len(raw) != expected or not decoder.eof:
            raise ValueError('Invalid PNG pixel data length.')
        self.palette = b''.join(palette)
        image_decoder = native_image_decoder()
        if image_decoder is not None:
            # Decode filters in native code, without converting colors, palette
            # indices or alpha. Crop serialization below stays identical to the
            # stdlib path, including for snapshots made before acceleration.
            try:
                with image_decoder.open(io.BytesIO(self.data)) as image:
                    mode = {0:'L',2:'RGB',3:'P',4:'LA',6:'RGBA'}[self.color]
                    if image.size!=(self.width,self.height) or image.mode!=mode:
                        raise ValueError('Decoded PNG format differs from its header.')
                    pixels = image.tobytes()
            except (OSError, SyntaxError) as exc:
                raise ValueError('Invalid PNG pixels.') from exc
            if len(pixels)!=stride*self.height:
                raise ValueError('Invalid decoded PNG pixel length.')
            self.pixels = pixels
            return
        pixels = bytearray(stride * self.height)
        previous = bytearray(stride)
        for y in range(self.height):
            offset = y * (stride + 1)
            mode = raw[offset]
            row = bytearray(raw[offset+1:offset+1+stride])
            if mode == 2:
                row = bytearray((a+b) & 255 for a,b in zip(row, previous))
            elif mode in (1, 3, 4):
                for x in range(stride):
                    left = row[x-self.channels] if x >= self.channels else 0
                    up = previous[x]
                    corner = previous[x-self.channels] if x >= self.channels else 0
                    if mode == 1: predictor = left
                    elif mode == 3: predictor = (left + up) // 2
                    else:
                        p = left + up - corner
                        a,b,c = abs(p-left),abs(p-up),abs(p-corner)
                        predictor = left if a <= b and a <= c else up if b <= c else corner
                    row[x] = (row[x] + predictor) & 255
            elif mode != 0:
                raise ValueError('Invalid PNG row filter.')
            pixels[y*stride:(y+1)*stride] = row
            previous = row
        self.pixels = pixels

    def crop(self, x, y, width, height):
        if not (width > 0 and height > 0 and x >= 0 and y >= 0
                and x + width <= self.width and y + height <= self.height):
            raise ValueError('PNG viewport is outside the screenshot.')
        self.decode()
        stride = self.width * self.channels
        rows = []
        for row in range(y, y + height):
            start = row * stride + x * self.channels
            rows.append(b'\0' + self.pixels[start:start + width*self.channels])
        header = struct.pack('!II', width, height) + self.data[24:29]
        return (self.data[:8] + chunk(b'IHDR', header) + self.palette
                + chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b''))
