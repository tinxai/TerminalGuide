"""Retrieve images and create pixel-based evidence; no live browser navigation."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import time
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
import uuid

import pageguide as pg
from evidence_image import MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS, SIGNATURE, png_size, read_screenshot
from herdr_integration import save_snapshot
from png_viewport import PNGViewport

DEFAULT_ENDPOINT = 'https://api.pixelrag.ai'
MAX_RESULTS = 10


def http_url(value):
    if not isinstance(value,str) or len(value)>8192 or pg.clean(value)!=value or any(ord(c)<32 for c in value):
        raise ValueError('Expected a clean http(s) URL.')
    parsed=urlsplit(value)
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Expected an http(s) URL without credentials.')
    return value


def fetch(url, payload=None, limit=4*1024*1024, timeout=25):
    headers={'User-Agent':'PageGuide-Visual/0.2','Accept':'application/json, image/*'}
    if payload is not None: headers['Content-Type']='application/json'
    request=Request(http_url(url),data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
    with urlopen(request,timeout=timeout) as response:
        http_url(response.geturl())
        data=response.read(limit+1)
    if len(data)>limit: raise ValueError('Remote response exceeds the size limit.')
    return data


def canonical_png(data):
    """Keep compatible PNGs; optionally decode other formats without a browser."""
    if len(data)>MAX_IMAGE_BYTES: raise ValueError('Image exceeds 16 MiB.')
    if data.startswith(SIGNATURE):
        png_size(data)
        if PNGViewport(data).supported: return data
    try:
        import PIL
        from PIL import Image, ImageOps
    except ImportError:
        raise ValueError('JPEG/WebP and other formats need optional Pillow>=10; PNG retrieval needs no extra packages.') from None
    if int(PIL.__version__.split('.')[0])<10:
        raise ValueError('Image decoding needs Pillow>=10 in the Python environment running pg visual.')
    with Image.open(io.BytesIO(data)) as image:
        if not (0<image.width*image.height<=MAX_IMAGE_PIXELS):
            raise ValueError('Image exceeds 32 megapixels.')
        if getattr(image,'n_frames',1)!=1:
            raise ValueError('Animated images need a specific still frame; they are not silently flattened.')
        normalized=ImageOps.exif_transpose(image).convert('RGBA')
        stream=io.BytesIO();normalized.save(stream,format='PNG')
    result=stream.getvalue();png_size(result)
    return result


def read_json(path,limit=4*1024*1024):
    with Path(path).open('rb') as stream: data=stream.read(limit+1)
    if len(data)>limit: raise ValueError('JSON file exceeds the size limit.')
    return json.loads(data)


def query_text(value):
    if not isinstance(value,str) or not value.strip() or len(value)>2000:
        raise ValueError('Supply a query of 1–2000 characters.')
    return pg.clean(value).strip()


def source_url(value,wikipedia=False):
    # The hosted index returns Wikipedia titles; custom indexes can return URLs.
    if not isinstance(value,str) or not value.strip():
        raise ValueError('Retrieval hit has no source URL or Wikipedia title.')
    if value.startswith(('http:','https:')): return http_url(value)
    if not wikipedia:
        raise ValueError('Custom index hits must provide original http(s) source URLs, not local paths or bare titles.')
    if len(value)>512 or pg.clean(value)!=value:
        raise ValueError('Invalid retrieved title.')
    return 'https://en.wikipedia.org/wiki/'+quote(value,safe='_():,')


def pixelrag_candidates(query,endpoint,top_k):
    endpoint=http_url(endpoint).rstrip('/')
    if urlsplit(endpoint).query or urlsplit(endpoint).fragment:
        raise ValueError('PixelRAG endpoint cannot contain a query or fragment.')
    value=json.loads(fetch(endpoint+'/search',dict(queries=[dict(text=query)],n_docs=top_k,
                                                  include_images=False,articles_only=True)))
    if not isinstance(value,dict) or not isinstance(value.get('results'),list) or len(value['results'])!=1:
        raise ValueError('Invalid PixelRAG search response.')
    hits=value['results'][0].get('hits')
    if not isinstance(hits,list): raise ValueError('Invalid PixelRAG hit list.')
    candidates=[]
    for hit in hits[:top_k]:
        if not isinstance(hit,dict):raise ValueError('Invalid PixelRAG hit object.')
        ids=[hit.get(key) for key in ('article_id','tile_index','chunk_index')]
        if any(type(v) is not int or v<0 for v in ids):
            raise ValueError('Invalid PixelRAG tile identifiers.')
        score=hit.get('score')
        if isinstance(score,bool) or not isinstance(score,(int,float)) or not math.isfinite(score):
            raise ValueError('Invalid retrieval score.')
        candidates.append(dict(source_url=source_url(hit.get('url'),urlsplit(endpoint).hostname in ('api.pixelrag.ai','pixelrag.ai')),title=pg.clean(hit['url']),
            image_url=endpoint+'/tile/'+'/'.join(map(str,ids)),score=score,
            tile=dict(zip(('article_id','tile_index','chunk_index'),ids))))
    return candidates


def save_evidence(image_path,record,query,backend,note=None,label=None,box=None):
    image_path=Path(image_path)
    with image_path.open('rb') as stream:data=stream.read(MAX_IMAGE_BYTES+1)
    width,height=png_size(data)
    digest=hashlib.sha256(data).hexdigest()
    if digest!=record['sha256']:raise ValueError('Candidate image changed since retrieval.')
    region=None
    if box is not None:
        if len(box)!=4 or any(type(v) is not int for v in box):
            raise ValueError('Region needs integer x y width height in source-image pixels.')
        x,y,w,h=box
        if not(w>0 and h>0 and x>=0 and y>=0 and x+w<=width and y+h<=height):
            raise ValueError('Region lies outside the source image.')
        crop=PNGViewport(data).crop(x,y,w,h)
        region=dict(x=x,y=y,width=w,height=h,source_sha256=digest)
    stamp=uuid.uuid4().hex[:12]
    report_path=image_path.parent/('evidence-'+stamp+'.txt')
    observation=pg.clean(note) if note else 'Retrieval candidate; not yet visually reviewed. A retrieval score is not proof of an answer.'
    label=pg.clean(label or ('Visual observation' if note else f"Candidate {record['rank']}: {record['title']}"))
    lines=['PageGuide retrieved image evidence',
           'Observation (agent-authored): '+observation,
           'Source page: '+(record.get('source_url') or '(explicit local image)'),
           'Image URL: '+(record.get('image_url') or '(explicit local file)'),
           'Retrieval backend: '+backend,'Query: '+query,
           'Image SHA256: '+digest,
           f'Image dimensions: {width}x{height}',
           'Image status: retrieved snapshot; not a live view of the current website.']
    if record.get('score') is not None: lines.append('Retrieval score (not confidence): '+str(record['score']))
    if region: lines.append(f'Region in source pixels: x={x}, y={y}, width={w}, height={h}')
    report_path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    doc=pg.make_document(str(report_path),title=label)
    doc['annotations']=pg.validate_notes([dict(start_line=1,end_line=len(doc['lines']),label=label,
        note=observation,quote=lines[1],kind='evidence')],doc['lines'])
    doc['visual_retrieval']=dict(backend=backend,query=query,rank=record['rank'],
        reviewed=bool(note),retrieval_score=record.get('score'),image_url=record.get('image_url'))
    # Embed the bytes just checked, rather than re-reading a mutable artifact.
    doc['screenshot']=dict(mime='image/png',width=width,height=height,sha256=digest,
                           png_base64=base64.b64encode(data).decode('ascii'))
    if region:
        doc['evidence_region']=region
        crop_path=image_path.parent/('crop-'+stamp+'.png');crop_path.write_bytes(crop)
        doc['detail_screenshot']=read_screenshot(crop_path)
    citations=save_snapshot(doc,source_url=record.get('source_url'))
    return dict(citations=citations,region=region,report=str(report_path),
                crop=str(crop_path) if region else None)


def collect(query,candidates,output,backend,endpoint=None,root=None):
    query=query_text(query)
    if not isinstance(candidates,list) or not 1<=len(candidates)<=MAX_RESULTS:
        raise ValueError('Supply 1–10 image candidates.')
    output=Path(output).resolve();output.parent.mkdir(parents=True,exist_ok=True)
    output.mkdir(exist_ok=False,mode=0o700)
    start=time.monotonic()
    manifest=dict(version=1,kind='visual_retrieval',query=query,backend=backend,endpoint=endpoint,
                  retrieved_at=datetime.now(timezone.utc).isoformat(),results=[],errors=[])
    for rank,candidate in enumerate(candidates,1):
        try:
            if not isinstance(candidate,dict): raise ValueError('Candidate must be an object.')
            source=http_url(candidate['source_url']) if candidate.get('source_url') else None
            image_url=http_url(candidate['image_url']) if candidate.get('image_url') else None
            if image_url:
                if not source: raise ValueError('A remote image needs its source-page URL.')
                raw=fetch(image_url,limit=MAX_IMAGE_BYTES)
            elif candidate.get('path') and root is not None:
                local=Path(candidate['path']).expanduser()
                local=local if local.is_absolute() else Path(root)/local
                with local.open('rb') as stream:raw=stream.read(MAX_IMAGE_BYTES+1)
            else: raise ValueError('Candidate needs image_url or an explicit local path.')
            data=canonical_png(raw)
            path=output/f'{rank:03d}.png';path.write_bytes(data)
            record=dict(rank=rank,title=pg.clean(str(candidate.get('title') or source or f'Image {rank}'))[:500],
                        source_url=source,image_url=image_url,image=path.name,
                        sha256=hashlib.sha256(data).hexdigest(),download_sha256=hashlib.sha256(raw).hexdigest(),
                        dimensions=list(png_size(data)),score=candidate.get('score') if backend=='pixelrag' else None,tile=candidate.get('tile'))
            record['evidence']=save_evidence(path,record,query,backend)
            manifest['results'].append(record)
        except Exception as exc:
            manifest['errors'].append(dict(rank=rank,error=pg.clean(str(exc))[:1000]))
    manifest['elapsed_seconds']=round(time.monotonic()-start,3)
    manifest['status']='partial' if manifest['errors'] and manifest['results'] else 'ok' if manifest['results'] else 'failed'
    path=output/'results.json';path.write_text(json.dumps(manifest,indent=2)+'\n')
    manifest['manifest']=str(path)
    return manifest


def cite(manifest_path,rank,note,label=None,box=None):
    if not isinstance(note,str) or not note.strip() or len(note)>8000:
        raise ValueError('Supply an observation of 1–8000 characters after inspecting the image.')
    manifest_path=Path(manifest_path).resolve();manifest=read_json(manifest_path)
    if manifest.get('version')!=1 or manifest.get('kind')!='visual_retrieval':
        raise ValueError('Expected a PageGuide visual-retrieval manifest.')
    matches=[r for r in manifest['results'] if r.get('rank')==rank]
    if len(matches)!=1: raise ValueError('Candidate rank is missing or ambiguous.')
    record=matches[0]
    name=record['image']
    if name!=f'{rank:03d}.png': raise ValueError('Unexpected candidate image path.')
    path=manifest_path.parent/name
    if path.is_symlink(): raise ValueError('Candidate image cannot be a symlink.')
    with path.open('rb') as stream:data=stream.read(MAX_IMAGE_BYTES+1)
    png_size(data)
    if hashlib.sha256(data).hexdigest()!=record['sha256']:
        raise ValueError('Candidate image changed since retrieval.')
    if record.get('source_url'):http_url(record['source_url'])
    return save_evidence(path,record,query_text(manifest['query']),pg.clean(manifest['backend']),note,label,box)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    search=sub.add_parser('search',help='Retrieve screenshot tiles from a PixelRAG index')
    search.add_argument('query');search.add_argument('--endpoint',default=DEFAULT_ENDPOINT)
    search.add_argument('--top-k',type=int,default=3);search.add_argument('-o','--output',required=True)
    imported=sub.add_parser('import',help='Capture images found by agent image search; preserve supplied order')
    imported.add_argument('candidates',help='JSON with query and candidates; does not claim PixelRAG ranking')
    imported.add_argument('-o','--output',required=True)
    observed=sub.add_parser('cite',help='Attach an inspected observation and optional pixel crop')
    observed.add_argument('manifest');observed.add_argument('--rank',type=int,required=True)
    observed.add_argument('--note',required=True);observed.add_argument('--label')
    observed.add_argument('--box',type=int,nargs=4,metavar=('X','Y','WIDTH','HEIGHT'))
    for command in (search,imported,observed):command.add_argument('--json',action='store_true',help='Output is always structured JSON')
    args=parser.parse_args(argv)
    try:
        if args.action=='search':
            if not 1<=args.top_k<=MAX_RESULTS:raise ValueError('top-k must be 1–10.')
            query=query_text(args.query)
            start=time.monotonic()
            candidates=pixelrag_candidates(query,args.endpoint,args.top_k)
            if not candidates:raise ValueError('PixelRAG returned no images; try a different query or import image-search candidates.')
            result=collect(query,candidates,args.output,'pixelrag',args.endpoint)
            result['total_seconds']=round(time.monotonic()-start,3)
        elif args.action=='import':
            path=Path(args.candidates).resolve();value=read_json(path)
            result=collect(value['query'],value['candidates'],args.output,'image-search-provided-order',root=path.parent)
        else:result=cite(args.manifest,args.rank,args.note,args.label,args.box)
        print(json.dumps(result,indent=2))
        return 2 if result.get('status')=='failed' else 0
    except Exception as exc:
        print('pageguide visual: '+pg.clean(str(exc)),file=sys.stderr)
        return 2


if __name__=='__main__':sys.exit(main())
