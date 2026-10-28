"""One immutable answer with source-linked evidence from several captures."""
import json
from pathlib import Path
import re

import pageguide as pg

MAX_ITEMS=64
MAX_CLAIMS=128
MAX_ANSWER_CHARS=64000
MAX_COLLECTION_BYTES=80*1024*1024
ID=re.compile(r'[A-Za-z0-9_-]{1,80}\Z')
GROUP=re.compile(r'[0-9a-f]{32}\Z')


def text(value,field,limit=10000):
    if not isinstance(value,str) or not value.strip() or len(value)>limit or pg.clean(value)!=value:
        raise ValueError('Collection '+field+' must be nonempty clean text within its length limit.')
    return value


def validate_collection(value,selected=None,verify_all=False):
    from herdr_integration import parse_url,validate_snapshot
    if not isinstance(value,dict) or value.get('kind')!='collection':
        raise ValueError('Invalid evidence collection.')
    title=text(value.get('title'),'title',500)
    documents=value.get('documents')
    items=value.get('items')
    if not isinstance(items,list) or not 1<=len(items)<=MAX_ITEMS:
        raise ValueError('Collection requires 1–64 explicit evidence items.')
    if not isinstance(documents,list) or not 1<=len(documents)<=len(items):
        raise ValueError('Invalid collection documents.')
    if selected is not None and (type(selected) is not int or not 0<=selected<len(items)):
        raise ValueError('Citation number is outside the collection.')
    normalized,ids,refs=set(),set(),set()
    result_items=[]
    for item in items:
        if not isinstance(item,dict): raise ValueError('Collection item must be an object.')
        key=item.get('id')
        if not isinstance(key,str) or not ID.fullmatch(key) or key in ids:
            raise ValueError('Collection item IDs must be distinct letters/digits/underscores/hyphens.')
        ids.add(key)
        di,ai=item.get('document'),item.get('annotation')
        if type(di) is not int or not 0<=di<len(documents) or type(ai) is not int or ai<0:
            raise ValueError('Collection item references an invalid document or annotation.')
        citation=text(item.get('citation'),'source citation',200)
        group,original_index=parse_url(citation)
        doc_id=documents[di].get('id') if isinstance(documents[di],dict) else None
        # a short link names its snapshot by the first 16 characters of the stored id
        if not isinstance(doc_id,str) or not (doc_id==group or (len(group)<len(doc_id) and doc_id.startswith(group))) or original_index!=ai:
            raise ValueError('Collection source citation does not match its embedded evidence.')
        if (di,ai) in refs: raise ValueError('Duplicate collection evidence; reuse its ID in answer claims.')
        refs.add((di,ai));normalized.add(di)
        result_items.append(dict(id=key,label=text(item.get('label'),'item label',500),document=di,
                                 annotation=ai,citation=item['citation']))
    if len(normalized)!=len(documents): raise ValueError('Collection contains an unreferenced document.')
    result_documents=[]
    seen_groups=set()
    active_document=result_items[selected]['document'] if selected is not None else None
    for di,item in enumerate(documents):
        group=item.get('id')
        if not isinstance(group,str) or not GROUP.fullmatch(group) or group in seen_groups:
            raise ValueError('Invalid or duplicate collection document ID.')
        seen_groups.add(group)
        snapshot=item.get('snapshot')
        if (not isinstance(snapshot,dict) or snapshot.get('version') not in (1,2)
                or snapshot.get('kind') in ('collection','workspace')):
            raise ValueError('Collections accept image/text captures; nested collections or code workspaces are not supported.')
        # Structure, source hashes, quotes and URLs are always checked. Only
        # selected pixels are decoded on open; other captures validate on use.
        checked,_=validate_snapshot(dict(snapshot),0,verify_crop=True,
                                    verify_images=verify_all or di==active_document)
        result_documents.append(dict(id=group,snapshot=checked))
    annotations=[]
    for item in result_items:
        notes=result_documents[item['document']]['snapshot']['annotations']
        if item['annotation']>=len(notes): raise ValueError('Collection source annotation is outside its snapshot.')
        annotations.append(dict(notes[item['annotation']],label=item['label']))
    answer=value.get('answer')
    if not isinstance(answer,list) or not 1<=len(answer)<=MAX_CLAIMS:
        raise ValueError('Collection requires 1–128 answer claims with evidence references.')
    claims=[];total=0
    for claim in answer:
        if not isinstance(claim,dict): raise ValueError('Collection answer claim must be an object.')
        body=text(claim.get('text'),'answer claim');total+=len(body)
        references=claim.get('evidence')
        if (not isinstance(references,list) or not references or len(references)>MAX_ITEMS
                or any(not isinstance(ref,str) or ref not in ids for ref in references)
                or len(set(references))!=len(references)):
            raise ValueError('Answer claims must reference distinct existing evidence item IDs.')
        claims.append(dict(text=body,evidence=list(references)))
    if total>MAX_ANSWER_CHARS: raise ValueError('Collection answer exceeds 64,000 characters.')
    result=dict(kind='collection',path='-',title=title,documents=result_documents,
                items=result_items,answer=claims,annotations=annotations)
    if 'captured_at' in value: result['captured_at']=text(value['captured_at'],'capture time',100)
    result['version']=4
    return result


def build_collection(manifest):
    from herdr_integration import load_snapshot,parse_url
    with Path(manifest).open('rb') as stream: raw=stream.read(1024*1024+1)
    if len(raw)>1024*1024: raise ValueError('Collection manifest exceeds 1 MiB.')
    plan=json.loads(raw)
    if not isinstance(plan,dict) or plan.get('version')!=1:
        raise ValueError('Collection manifest requires version 1.')
    entries=plan.get('items')
    if not isinstance(entries,list) or not 1<=len(entries)<=MAX_ITEMS:
        raise ValueError('Collection requires 1–64 explicit evidence items.')
    documents=[];groups={};items=[];total=0
    for item in entries:
        if not isinstance(item,dict): raise ValueError('Collection item must be an object.')
        group,index=parse_url(text(item.get('citation'),'source citation',200))
        if group not in groups:
            snapshot,_=load_snapshot(item['citation'],verify_crop=False)
            total+=len(json.dumps(snapshot,ensure_ascii=True).encode('utf-8'))
            if total>MAX_COLLECTION_BYTES: raise ValueError('Collection captures exceed the 80 MiB snapshot limit.')
            groups[group]=len(documents);documents.append(dict(id=group,snapshot=snapshot))
        snapshot=documents[groups[group]]['snapshot']
        if snapshot.get('version') not in (1,2):
            raise ValueError('Use source captures, not nested collections or code workspaces.')
        if index>=len(snapshot['annotations']): raise ValueError('Collection source annotation is outside its snapshot.')
        items.append(dict(id=item.get('id'),label=item.get('label',snapshot['annotations'][index]['label']),
                          document=groups[group],annotation=index,citation=item['citation']))
    return validate_collection(dict(kind='collection',title=plan.get('title'),answer=plan.get('answer'),
                                    documents=documents,items=items))


def selected_document(doc,index):
    item=doc['items'][index]
    return doc['documents'][item['document']]['snapshot'],item['annotation']
