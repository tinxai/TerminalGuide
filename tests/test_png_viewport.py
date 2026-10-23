"""Pixel-level zoom checks independent of a terminal's crop implementation."""
import base64
import io
from pathlib import Path
import re
import struct
import sys
import unittest
import zlib
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/pageguide/scripts'))
import png_viewport
from png_viewport import PNGViewport, chunk
from evidence_image import KittyImage, SIGNATURE, png_size
import hashlib


def fixture(color=2, mode=0):
    channels={0:1,2:3,3:1,4:2,6:4}[color]
    width,height=8,6
    pixels=bytes((i*17+i//7) % 256 for i in range(width*height*channels))
    stride=width*channels
    previous=bytes(stride)
    rows=[]
    for y in range(height):
        row=pixels[y*stride:(y+1)*stride]
        encoded=bytearray()
        for x,value in enumerate(row):
            left=row[x-channels] if x>=channels else 0
            up=previous[x];corner=previous[x-channels] if x>=channels else 0
            if mode==0: predictor=0
            elif mode==1: predictor=left
            elif mode==2: predictor=up
            elif mode==3: predictor=(left+up)//2
            else:
                p=left+up-corner
                distances=[abs(p-v) for v in (left,up,corner)]
                predictor=(left,up,corner)[distances.index(min(distances))]
            encoded.append((value-predictor)&255)
        rows.append(bytes([mode])+encoded);previous=row
    palette=chunk(b'PLTE',bytes(range(256))*3)+chunk(b'tRNS',bytes(range(256))) if color==3 else b''
    data=(SIGNATURE+chunk(b'IHDR',struct.pack('!IIBBBBB',width,height,8,color,0,0,0))+palette
          +chunk(b'IDAT',zlib.compress(b''.join(rows)))+chunk(b'IEND',b''))
    return data,pixels,channels


def uploaded_images(output):
    uploads=[]
    for controls,payload in re.findall(rb'\x1b_G([^;]*);(.*?)\x1b\\',output,re.S):
        if controls.startswith((b'a=t,',b'a=T,')): uploads.append(b'')
        if payload: uploads[-1]+=payload
    return [base64.b64decode(data) for data in uploads]


class ViewportTests(unittest.TestCase):
    def test_all_filters_and_screenshot_color_formats(self):
        for color in (0,2,3,4,6):
            for mode in range(5):
                with self.subTest(color=color,mode=mode):
                    data,pixels,channels=fixture(color,mode)
                    view=PNGViewport(data)
                    crop=view.crop(2,1,3,4)
                    self.assertEqual(png_size(crop),(3,4))
                    # The output uses filter 0; compare bytes to the original
                    # fixture directly instead of decoding with the same code.
                    offset=8;compressed=b''
                    while offset<len(crop):
                        size=struct.unpack('!I',crop[offset:offset+4])[0]
                        if crop[offset+4:offset+8]==b'IDAT':compressed+=crop[offset+8:offset+8+size]
                        offset+=size+12
                    expected=b''.join(b'\0'+pixels[(y*8+2)*channels:(y*8+5)*channels] for y in range(1,5))
                    self.assertEqual(zlib.decompress(compressed),expected)
                    if color==3:self.assertIn(b'PLTE',crop);self.assertIn(b'tRNS',crop)

    @unittest.skipUnless(png_viewport.native_image_decoder() is not None,'Optional Pillow>=10 is not installed')
    def test_native_decoder_preserves_exact_crop_bytes_for_existing_snapshots(self):
        for color in (0,2,3,4,6):
            for mode in range(5):
                with self.subTest(color=color,mode=mode):
                    data,pixels,channels=fixture(color,mode)
                    with patch.object(png_viewport,'native_image_decoder',return_value=None):
                        original=PNGViewport(data).crop(2,1,3,4)
                    accelerated=PNGViewport(data)
                    self.assertEqual(accelerated.crop(2,1,3,4),original)
                    self.assertEqual(accelerated.pixels,pixels)

    def test_zoom_pan_fit_and_repeated_zoom_have_real_pixels(self):
        data,_,_=fixture(mode=4)
        screenshot=dict(mime='image/png',width=8,height=6,sha256=hashlib.sha256(data).hexdigest(),png_base64=base64.b64encode(data).decode())
        stream=io.BytesIO();viewer=KittyImage(screenshot,stream)
        viewer.draw(0,0,20,80)
        viewer.draw(0,0,20,80,zoom=2,pan_x=0,pan_y=0)
        viewer.draw(0,0,20,80,zoom=2,pan_x=1,pan_y=1)
        viewer.draw(0,0,20,80,zoom=2,pan_x=1,pan_y=1)
        viewer.draw(0,0,20,80,zoom=1)
        uploads=uploaded_images(stream.getvalue())
        self.assertEqual([png_size(p) for p in uploads],[(8,6),(4,3),(4,3),(8,6)])
        self.assertEqual(uploads[1],PNGViewport(data).crop(0,0,4,3))
        self.assertEqual(uploads[2],PNGViewport(data).crop(4,3,4,3))
        self.assertEqual(uploads[3],data)
        frames=re.findall(rb'\x1b_G([^;]*);(.*?)\x1b\\',stream.getvalue(),re.S)
        controls=[c for c,_ in frames]
        for i,c in enumerate(controls):
            if c.startswith(b'a=d,'):self.assertTrue(controls[i-1].startswith((b'a=p,',b'a=T,')))
        self.assertTrue(all(b',x=' not in c and b',y=' not in c for c in controls if c.startswith((b'a=p,',b'a=T,'))))
        viewer.close()

    def test_invalid_crop_and_compressed_data(self):
        data,_,_=fixture()
        for box in ((-1,0,1,1),(0,0,0,1),(7,5,2,2)):
            with self.assertRaises(ValueError):PNGViewport(data).crop(*box)
        broken=data[:33]+chunk(b'IDAT',zlib.compress(b'\0'))+chunk(b'IEND',b'')
        with self.assertRaisesRegex(ValueError,'length'):PNGViewport(broken).crop(0,0,1,1)


if __name__=='__main__':unittest.main()
