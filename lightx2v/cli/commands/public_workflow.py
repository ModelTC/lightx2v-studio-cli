"""Public Canvas commands. Domain schemas, authorization and execution stay remote."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.parse import urljoin, urlsplit
import uuid
import zipfile

import httpx

from lightx2v.cli.client import ApiError, LightX2VClient
from lightx2v.cli.config import resolve_config, ConfigError
from lightx2v.cli.json_util import load_json_arg

PROTOCOL = 'public-canvas-v1'


class CommandFailure(Exception):
    def __init__(self, code, message):self.code, self.message = code, message


def output(value):
    print(json.dumps(_canonical_commands(value), ensure_ascii=False, allow_nan=False))


def _canonical_commands(value):
    """Display current CLI spellings in server-supplied command/example text."""
    if isinstance(value, dict):
        return {key: _canonical_commands(item) if key not in {'command', 'hint', 'recovery', 'message'}
                else _command_text(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_canonical_commands(item) for item in value]
    return value


def _command_text(value):
    if not isinstance(value, str):
        return _canonical_commands(value)
    value = re.sub(r'(?<![\w/])(?:lightx2v )?workflow (?=(?:list|get|inputs|create|use|capabilities|nodes|edit|rename|delete|upload|wait|download|quote|operation|node|connect|disconnect|reorder-inputs|group|text|script|run|runs|status|stream|outputs|cancel|cancel-node)\b)',
                   lambda match: match.group().replace('workflow ', 'canvas '), value)
    return value.replace('--workflow-id', '--canvas-id').replace('WORKFLOW_ID', 'CANVAS_ID').replace('--topic workflow', '--topic canvas')


def _guide_commands(value):
    # Only documentation responses contain templates; never rewrite user content.
    if isinstance(value, dict):
        return {key: _guide_commands(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_guide_commands(item) for item in value]
    return _command_text(value) if isinstance(value, str) else value


def local_project_file():
    return Path.cwd() / '.lightx2v' / 'project.json'


def project_file():
    for root in [Path.cwd(), *Path.cwd().parents]:
        path = root / '.lightx2v' / 'project.json'
        if path.is_file():return path
    return local_project_file()


def atomic_json(path, value, *, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.write-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False)
            stream.flush();os.fsync(stream.fileno())
        if exclusive:
            publish_file(Path(name), path)
        else:
            os.replace(name, path)
    finally:
        if os.path.exists(name):os.unlink(name)


def publish_file(source, destination):
    # Atomic create-if-absent; a concurrent download must not overwrite it.
    os.link(source, destination)
    os.unlink(source)


def workflow_id(args, config, doctor):
    explicit = getattr(args, 'workflow_id', None) or getattr(args, 'target_workflow', None)
    if getattr(args, 'workflow_id', None) and getattr(args, 'target_workflow', None) and args.workflow_id != args.target_workflow:
        raise ValueError('Conflicting canvas IDs')
    if explicit:return explicit
    path = project_file()
    if not path.is_file():raise ValueError('Specify a canvas ID or run canvas use first')
    record = json.loads(path.read_text())
    if not record.get('workflow_id'):
        raise ValueError('Specify a canvas ID or run canvas use first')
    if record.get('base_url') != config.base_url.rstrip('/') or record.get('user_id') != doctor['user_id']:
        raise ValueError('Project context belongs to another service/account; run canvas use explicitly')
    return record['workflow_id']


def json_arg(value, default=None):
    result = load_json_arg(value) if value else (default if default is not None else {})
    if not isinstance(result, dict):raise ValueError('Expected a JSON object')
    return result


def workflow_path(wid, tail=''):
    if not isinstance(wid, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', wid):
        raise ValueError('Invalid canvas ID')
    base = f'/api/v1/workflow/{wid}'
    return f'{base}/{tail}' if tail else base


def api_path(wid, tail):
    return workflow_path(wid, f'public/{tail}')


def journal(config, doctor, wid, kind, oid):
    identity = json.dumps([config.base_url.rstrip('/'), doctor['user_id'], wid, kind, oid])
    return project_file().parent / 'operations' / (hashlib.sha256(identity.encode()).hexdigest() + '.json')


def mutate(client, doctor, args, wid, kind, body, sender, *, version=True):
    if getattr(args,'operation_id',None) and body.get('operation_id') not in (None,args.operation_id):
        raise ValueError('Conflicting operation IDs')
    if getattr(args,'version',None) is not None and body.get('version') not in (None,args.version):
        raise ValueError('Conflicting versions')
    oid=getattr(args,'operation_id',None) or body.get('operation_id') or uuid.uuid4().hex
    body={**body,'operation_id':oid}
    path=journal(client.config,doctor,wid,kind,oid)
    path.parent.mkdir(parents=True,exist_ok=True)
    # One immutable local request per operation, even with two CLI processes.
    with path.with_suffix('.lock').open('a+b') as lock:
        if os.name=='nt':
            import msvcrt
            lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(lock,fcntl.LOCK_EX)
        try:
            return _mutate_locked(client,doctor,args,wid,kind,body,sender,version=version)
        finally:
            if os.name=='nt':
                lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(lock,fcntl.LOCK_UN)


def _mutate_locked(client, doctor, args, wid, kind, body, sender, *, version=True):
    oid = getattr(args, 'operation_id', None) or body.get('operation_id') or uuid.uuid4().hex
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,96}', oid):raise ValueError('Invalid operation ID')
    if body.get('operation_id') not in (None, oid):raise ValueError('Conflicting operation IDs')
    body = {**body, 'operation_id': oid}
    path = journal(client.config, doctor, wid, kind, oid)
    supplied_version = getattr(args, 'version', None)
    if supplied_version is None:supplied_version=body.get('version')
    if supplied_version is not None and (type(supplied_version) is not int or supplied_version<1):raise ValueError('Version must be a positive integer')
    previous = json.loads(path.read_text()) if path.is_file() else None
    if version:
        if supplied_version is None and previous:
            body['version'] = previous['body']['version']
        else:
            body['version'] = supplied_version or client.get_workflow(wid)['version']
    if previous and previous['body'] != body:raise ValueError('Operation ID already has a different saved request')
    record = previous or {'protocol':PROTOCOL, 'base_url':client.config.base_url.rstrip('/'),
        'user_id':doctor['user_id'], 'workflow_id':wid, 'kind':kind, 'operation_id':oid, 'body':body}
    record['status']='sending'
    atomic_json(path, record)
    print(json.dumps({'operation_id':oid, 'recovery_file':str(path)}), file=sys.stderr, flush=True)
    if kind == 'create':
        retry_hint = 'Repeat canvas create with the same operation ID and original name and description.'
    else:
        retry_hint = 'Query the original operation or repeat this exact request; do not use a new ID.'
    unknown_result = {'code': 'outcome_unknown', 'operation_id': oid, 'kind': kind,
                      'workflow_id': wid, 'recovery_file': str(path), 'hint': retry_hint}
    try:
        result = sender(body)
    except (httpx.TransportError, KeyboardInterrupt) as error:
        record['status']='unknown';atomic_json(path,record)
        raise CommandFailure(4, unknown_result) from error
    except ApiError as error:
        payload = getattr(error, 'payload', {}) or {}
        detail=payload.get('detail') if isinstance(payload.get('detail'),dict) else {}
        code=payload.get('code') or detail.get('code')
        explicit = payload.get("outcome_unknown")
        unknown = explicit if isinstance(explicit, bool) else (error.status_code >= 500 and code not in {"public_canvas_disabled", "canvas_access_denied"})
        record['status']='unknown' if unknown else 'rejected';atomic_json(path,record)
        if unknown:
            raise CommandFailure(4, unknown_result) from error
        raise
    record.update(status='returned',result=result);atomic_json(path,record)
    return result



class AppendReferenceSource(argparse.Action):
    def __call__(self, parser, namespace, value, option_string=None):
        key = 'node_id' if option_string == '--from-node' else 'group_id'
        sources = getattr(namespace, self.dest) or []
        setattr(namespace, self.dest, [*sources, {key: value}])


def read_reference_sources(stream, canvas_id):
    if stream.isatty():
        raise ValueError('--from-stdin requires JSON or NDJSON piped from Canvas commands')
    data = stream.read(2_000_001)
    if not data.strip() or len(data) > 2_000_000:
        raise ValueError('Expected nonempty Canvas JSON or NDJSON up to 2 MB')
    try:
        records = [json.loads(data)]
    except json.JSONDecodeError:
        records = [json.loads(line) for line in data.splitlines() if line.strip()]
    nodes = {}
    for record in records:
        if not isinstance(record, dict) or record.get('workflow_id') != canvas_id:
            raise ValueError('Piped references must belong to the target canvas')
        if (record.get('ok') is False or record.get('saved') is False or record.get('outcome_unknown')
                or record.get('complete') is False or record.get('has_more') or record.get('next_cursor')
                or record.get('offset') not in (None, 0)):
            raise ValueError('Cannot use an unsuccessful, incomplete, or paginated Canvas result')
        if record.get('saved') is True and isinstance(record.get('item_nodes'), dict):
            ids = list(record['item_nodes'].values())
            if len(ids) != 1:
                raise ValueError('Pipe a receipt with exactly one saved node, or query the source nodes')
        elif record.get('view') in ('nodes', 'group_members') and isinstance(record.get('nodes'), list):
            search = record.get('search') or {}
            if record.get('total') != len(record['nodes']) or search.get('complete') is False:
                raise ValueError('Query must include all matching nodes before it can be piped')
            ids = [row.get('id') if isinstance(row, dict) else None for row in record['nodes']]
        else:
            raise ValueError('Expected a saved node receipt or a complete canvas nodes/group get result')
        if not ids or not all(isinstance(node, str) and node for node in ids):
            raise ValueError('Piped result has no usable source node IDs')
        nodes.update(dict.fromkeys(ids))
        if len(nodes) > 100:
            raise ValueError('At most 100 distinct source nodes can be piped')
    return [{'node_id': node} for node in nodes]

def edit_item(args, *, piped_sources=()):
    item = json_arg(getattr(args,'input',None))
    action = args.public_action
    item.update(item_id='item',action=action)
    sources = [*piped_sources, *(getattr(args, 'reference_sources', None) or ())]
    if sources:
        if 'inputs' in item or 'reference_sources' in item:
            raise ValueError('Reference flags cannot be combined with inputs or reference_sources in --input')
        item['reference_sources'] = sources
    for attr, key in [('node_id','node_id'),('name','name'),('tool_id','tool_id'),('group_id','group_id'),
                      ('source_node_id','source_node_id'),('target_node_id','target_node_id'),
                      ('source_port','source_port_id'),('target_port','target_port_id'),('connection_id','connection_id')]:
        value=getattr(args,attr,None)
        if value is not None:item[key]=value
    for attr, key in [('parameters','parameters'),('text_inputs','text_inputs')]:
        if getattr(args,attr,None):item[key]=json_arg(getattr(args,attr))
    prompt = getattr(args, 'prompt', None)
    if getattr(args, 'prompt_file', None) is not None:
        prompt = Path(args.prompt_file).expanduser().read_text(encoding='utf-8')
    if prompt is not None:
        text_inputs = item.setdefault('text_inputs', {})
        if not isinstance(text_inputs, dict) or 'in-text' in text_inputs:
            raise ValueError('--prompt and --prompt-file cannot be combined with text_inputs.in-text')
        text_inputs['in-text'] = prompt
        item['resolve_prompt_mentions'] = True
    if getattr(args,'body',None) is not None:item['body']=args.body
    if getattr(args,'body_file',None):item['body']=Path(args.body_file).read_text(encoding='utf-8')
    position={k:getattr(args,k) for k in ('x','y','width','height') if getattr(args,k,None) is not None}
    if position:item['position']=position
    if getattr(args,'node_ids',None):item['node_ids']=args.node_ids
    if getattr(args,'input_ids',None):item['input_ids']=args.input_ids
    if getattr(args,'target_port',None) and action=='reorder_inputs':
        item.pop('target_port_id',None);item['target_port_id']=args.target_port
    if getattr(args,'color',None):item['color']=args.color
    if action=='group_set_parent':
        item['expected_parent_group_id']=getattr(args,'expected_parent_group_id',None)
        item['parent_group_id']=None if args.root else args.parent_group_id
    if action=='group_move_members':
        item['source_group_id']=item.pop('group_id')
        item['target_group_id']=args.target_group_id
    if action=='copy':item['node_ids']=[item.pop('node_id')]
    return item


def edit_items(args, *, piped_sources=()):
    item = edit_item(args, piped_sources=piped_sources)
    if item['action'] != 'update':
        return [item]
    # The remote typed contract separates parameter edits, document revisions,
    # and layout. Keep one atomic batch rather than sending invalid update keys.
    body = item.pop('body', None)
    has_body = getattr(args, 'body', None) is not None or bool(getattr(args, 'body_file', None))
    supplied = json_arg(getattr(args, 'input', None))
    has_body = has_body or 'body' in supplied
    position = item.pop('position', None)
    parts = [item] if set(item) - {'item_id', 'action', 'node_id'} else []
    if has_body:
        parts.append({'item_id':'item-body' if parts else 'item','action':'body',
                      'node_id':item['node_id'],'body':body})
    if position is not None:
        parts.append({'item_id':'item-move' if parts else 'item','action':'move',
                      'node_id':item['node_id'],'position':position})
    return parts or [item]


def read_script(client, wid, args):
    body = {
        key: getattr(args, key)
        for key in ('node_id', 'revision', 'section', 'view', 'ids', 'offset', 'limit')
        if getattr(args, key) is not None
    }
    return client._request('POST', workflow_path(wid, 'script'),
                           json={**body, 'action': 'read'})


def handle(args):
    try:
        if getattr(args, 'payload_only', False) and not getattr(args, 'case', None):
            raise ValueError('--payload-only requires --case')
        op = args.public_operation
        if op == 'unuse':
            path = local_project_file()
            atomic_json(path, {'workflow_id': None})
            output({'ok': True, 'workflow_id': None, 'binding_file': str(path), 'bound': False})
            return 0
        config=resolve_config()
        with LightX2VClient(config,json_mode=True) as client:
            try:
                doctor=client._request('GET','/api/v1/workflow/public/doctor')
            except ApiError as error:
                if error.status_code in {404,405}:
                    raise CommandFailure(1, {'code':'public_canvas_protocol_unavailable',
                        'message':'Server does not support public-canvas-v1; upgrade the server'}) from error
                raise
            if doctor.get('protocol') != PROTOCOL:raise ValueError('Server does not support public-canvas-v1; upgrade the server')
            if op=='doctor':output(doctor);return 0
            if op == 'context':
                path = project_file()
                record = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
                current = (record.get('base_url') == config.base_url.rstrip('/')
                           and record.get('user_id') == doctor.get('user_id') and doctor.get('account_allowed'))
                output({'ok': True, 'base_url': config.base_url.rstrip('/'), 'user_id': doctor.get('user_id'),
                        'workflow_id': record.get('workflow_id') if current else None,
                        'cached_workflow_id': record.get('workflow_id'), 'binding_file': str(path) if path.is_file() else None,
                        'binding_source': ('current_directory' if path == local_project_file() else 'parent_directory') if path.is_file() else None,
                        'account_allowed': bool(doctor.get('account_allowed')), 'binding_matches_account': bool(current)})
                return 0
            if not doctor.get('account_allowed'):raise CommandFailure(1,{'code':'canvas_access_denied'})
            if op == 'script-guide':
                body = {'view': args.script_command}
                for key in ('section', 'field', 'case', 'topic', 'action'):
                    if getattr(args, key, None) is not None:
                        body[key] = 'workflow' if key == 'topic' and getattr(args, key) == 'canvas' else getattr(args, key)
                try:
                    result = client._request('POST', '/api/v1/workflow/script/guide', json=body)
                except ApiError as error:
                    if error.status_code in {404, 405} and error.payload in ({'detail': 'Not Found'}, {'detail': 'Method Not Allowed'}):
                        raise CommandFailure(1, {'code': 'script_contract_unavailable',
                            'message': 'Server lacks Script field discovery; upgrade the server. Do not infer fields from an outdated skill.'}) from error
                    raise
                if getattr(args, 'payload_only', False):
                    result = result['payload']
                else:
                    result = _guide_commands(result)
            elif op=='create':
                body={'name':args.name or '未命名画布','description':args.description or ''}
                result=mutate(client,doctor,args,'new','create',body,
                    client.create_workflow,version=False)
            else:
                wid=workflow_id(args,config,doctor)
                if op in ('text-get','text-edit'):
                    from .collaborative_text import handle_text
                    result=handle_text(client,doctor,args,wid)
                elif op=='use':
                    client.get_workflow(wid)
                    result={'base_url':config.base_url.rstrip('/'),'user_id':doctor['user_id'],'workflow_id':wid}
                    atomic_json(local_project_file(),result)
                elif op=='capabilities':
                    body=json_arg(args.input)
                    if args.tool_id:body['queries']=[{'tool_id':args.tool_id}]
                    if set(body) - {'queries'}:
                        raise ValueError('Capabilities accepts queries only')
                    query = {'view': 'capabilities'}
                    if 'queries' in body:
                        query['capability_queries'] = body['queries']
                    result = client._request('POST', workflow_path(wid, 'query'), json=query)
                    while cursor := result.get('next_cursor'):
                        page = client._request('POST', workflow_path(wid, 'query'),
                                               json={**query, 'capability_cursor': cursor})
                        result['items'].extend(page['items'])
                        result.update(next_cursor=page.get('next_cursor'), has_more=page.get('has_more'),
                                      returned=len(result['items']))
                elif op == 'script-read':
                    result = read_script(client, wid, args)
                elif op == 'script-stage':
                    command = args.script_command
                    body = json_arg(args.input)
                    path = workflow_path(wid, 'script')
                    action = {
                        'edit': 'edit',
                        'select-output': 'edit',
                        'preview': 'generator_preview',
                        'create-group': 'generator_create',
                        'prepare-anchors': 'anchor_batch_create',
                        'sync-anchors': 'anchor_sync',
                        'prompts': 'prompt_preview',
                    }[command]

                    def send_script(request):
                        if 'action' in request:
                            raise ValueError('Script command determines the action')
                        if command == 'select-output':
                            keys = {'node_id', 'expected_revision', 'operation_id', 'unit_id', 'selection'}
                            if set(request) != keys:
                                raise ValueError('Invalid select-output fields')
                            request = {key: request[key] for key in ('node_id', 'expected_revision', 'operation_id')} | {
                                'operations': [{'op': 'select', 'collection': 'units',
                                                'id': request['unit_id'], 'value': request['selection']}],
                            }
                        return client._request('POST', path, json={**request, 'action': action})

                    if command in {'preview', 'prompts'}:
                        if command == 'prompts':
                            body.setdefault('mode', 'compose')
                        result = send_script(body)
                    else:
                        kind = 'sync' if command == 'sync-anchors' else 'edit'
                        result = mutate(client, doctor, args, wid, kind, body, send_script, version=False)
                elif op in ('nodes','node-get'):
                    body=json_arg(args.input)
                    if op=='node-get':
                        body['node_ids']=[args.node_id]
                        if args.include is not None:body['include']=args.include
                        else:body.setdefault('include',['configuration'])
                    else:
                        body.setdefault('view','nodes')
                        body.setdefault('limit',50)
                        for attr,key in [('query','query'),('group_id','group_id'),('limit','limit'),('cursor','cursor')]:
                            if getattr(args,attr,None) is not None:body[key]=getattr(args,attr)
                        if args.category is not None:body['categories']=[args.category]
                    result=client._request('POST',workflow_path(wid, 'query'),json=body)
                elif op in ('group-list','group-get'):
                    body={'view':'groups' if op=='group-list' else 'group_members'}
                    if op == 'group-get':
                        body['group_id'] = args.group_id
                        if args.recursive:
                            body['recursive'] = True
                    for key in ('limit','cursor'):
                        if getattr(args,key,None) is not None:body[key]=getattr(args,key)
                    result=client._request('POST',workflow_path(wid, 'query'),json=body)
                elif op in ('edit','item','rename','video-upscale'):
                    if op=='edit':body=json_arg(args.input)
                    elif op=='rename':body={'items':[{'item_id':'rename','action':'metadata','name':args.name}]}
                    elif op == 'video-upscale':
                        item = {'item_id': 'upscale', 'action': 'create', 'tool_id': 'video-super-resolution',
                                'reference_sources': [{'node_id': args.node_id}]}
                        if args.name is not None:
                            item['name'] = args.name
                        parameters = {key: value for key, value in
                                      (('model', args.model), ('vsr_preset', args.preset)) if value is not None}
                        if parameters:
                            item['parameters'] = parameters
                        body = {'items': [item]}
                    else:
                        piped = read_reference_sources(sys.stdin, wid) if getattr(args, 'from_stdin', False) else ()
                        body = {'items': edit_items(args, piped_sources=piped)}
                    result=mutate(client,doctor,args,wid,'edit',body,lambda body:client._request('POST',workflow_path(wid,'edit'),json={'kind':'intent',**body}))
                    if op == 'video-upscale' and result.get('saved'):
                        result = {**result, 'node_id': result['item_nodes']['upscale']}
                elif op=='delete':
                    result=mutate(client,doctor,args,wid,'delete',{},lambda body:client._request('DELETE',workflow_path(wid),json=body),version=False)
                elif op=='operation':
                    params = {'kind': args.kind}
                    if args.kind == 'text':
                        saved = journal(config, doctor, wid, 'text', args.operation)
                        if not saved.is_file():
                            raise ValueError('Text operation identity is not available in this project')
                        params['client_id'] = json.loads(saved.read_text())['body']['client_id']
                    result = client._request('GET', workflow_path(wid, 'operations/' + args.operation), params=params)
                elif op in ('run','quote'):
                    from .workflow import _run_body
                    body=_run_body(args)
                    if args.node_ids and args.mode=='full':
                        raise ValueError('--node-id requires --mode single, downstream or upstream; full runs the entire canvas')
                    if args.group_id:
                        if args.node_ids:raise ValueError('Do not combine group and node scopes')
                        body.update(group_id=args.group_id,mode='single')
                    if op=='quote':
                        body.pop('save_as_default',None)
                        result=client._request('POST',api_path(wid,'quote'),json=body)
                    else:
                        result = mutate(
                            client, doctor, args, wid, 'run', body,
                            lambda request: client.start_workflow_run(wid, request), version=False,
                        )
                        if args.poll:return wait(client,wid,result['run_id'],args.timeout,args.poll_interval,'terminal')
                elif op=='wait':return wait(client,wid,args.run_id,args.timeout,args.poll_interval,args.until)
                elif op=='upload':
                    path=Path(args.file).expanduser().resolve()
                    with path.open('rb') as source:
                        sha=hashlib.sha256()
                        for chunk in iter(lambda:source.read(1024*1024),b''):sha.update(chunk)
                    body={'sha256':sha.hexdigest(),'name':args.name or path.name}
                    if args.node_id:body['node_id']=args.node_id
                    if args.group_id:body['group_id']=args.group_id
                    position={k:getattr(args,k) for k in ('x','y') if getattr(args,k,None) is not None}
                    if position:body['position']=position
                    def send_upload(body):
                        import mimetypes
                        for attempt in range(5):
                            with path.open('rb') as source:
                                request=httpx.Request('POST',urljoin(client.config.base_url+'/',api_path(wid,'uploads')),
                                    headers={'Authorization':'Bearer '+client.config.api_key},data={'arguments':json.dumps(body)},
                                    files={'file':(path.name,source,mimetypes.guess_type(path.name)[0] or 'application/octet-stream')})
                                response=client._client.send(request)
                            if response.status_code != 429 or attempt == 4:
                                break
                            time.sleep(0.05 * (attempt + 1))
                        if not response.is_success:raise client._parse_error(response)
                        return response.json()
                    result=mutate(client,doctor,args,wid,'upload',body,send_upload)
                elif op=='download':return download(client,wid,args)
                else:raise ValueError('Unsupported public command')
            if result.get('saved') is True and any(result.get(key) for key in
                                                   ('script_documents', 'script_generators', 'script_changes')):
                result = {key: value for key, value in result.items() if key not in {'patch', 'typed_intent_hash'}}
            output(result)
            if result.get('outcome_unknown'):return 4
            if result.get('saved') is False or result.get('ok') is False:return 1
            return 0
    except CommandFailure as error:output({'ok':False,**(error.message if isinstance(error.message,dict) else {'message':error.message})});return error.code
    except (ValueError,OSError,ConfigError) as error:output({'ok':False,'code':'invalid_arguments','message':str(error)});return 2
    except ApiError as error:
        payload=getattr(error,'payload',None)
        output({'ok':False,'http_status':error.status_code,'error':payload or error.message})
        return 1
    except httpx.TransportError:output({'ok':False,'code':'connection_unavailable'});return 1
    except KeyboardInterrupt:return 130


def wait(client,wid,rid,timeout,interval,until):
    if timeout<0 or interval<=0:raise ValueError('Invalid wait duration')
    deadline=time.monotonic()+timeout
    while True:
        row=client.get_workflow_run(wid,rid)
        status=str(row.get('status','')).lower()
        terminal=status in {'succeeded','failed','cancelled'}
        result={'workflow_id':wid,'run_id':rid,'status':status,'terminal':terminal}
        if terminal:
            if until=='outputs':
                manifest = client._request('GET', workflow_path(wid, f'runs/{rid}/outputs'), params={'view': 'download'})
                result['outputs']=manifest
                ready=manifest.get('complete',False)
            else:ready=True
            if ready:
                output({**result,'wait':{'outcome':'satisfied','until':until}})
                return 0 if status=='succeeded' else 1
            if status!='succeeded':
                output({**result,'wait':{'outcome':'blocked','until':until}});return 1
        if time.monotonic()>=deadline:
            output({**result,'wait':{'outcome':'timeout','until':until}});return 3
        time.sleep(min(interval,max(0,deadline-time.monotonic())))


def safe_name(value):
    name=re.sub(r'[^\w.\-\u4e00-\u9fff]+','_',str(value)).strip('._')[:100]
    return name or 'output'


def fetch_file(client,path,destination):
    from lightx2v.cli.downloads import stream_original
    with destination.open('wb') as stream:
        return stream_original(client.config,path,stream)


def download(client,wid,args):
    selection = {'view': 'download'}
    if args.node_ids:selection['node_ids'] = ','.join(args.node_ids)
    if args.group_id:selection['group_id']=args.group_id
    manifest = client._request('GET', workflow_path(wid, f'runs/{args.run_id}/outputs'), params=selection)
    root=Path(args.output).expanduser().resolve();root.mkdir(parents=True,exist_ok=True)
    files=[];failures=list(manifest.get('failures') or [])
    # A run-specific manifest is written even when some items are unavailable.
    manifest_path=root/('manifest-'+safe_name(args.run_id)+'.json')
    if manifest_path.exists():raise ValueError('Manifest already exists; choose a new output directory')
    with tempfile.TemporaryDirectory(prefix='.lightx2v-',dir=root) as temporary:
        staging=Path(temporary)
        for index,item in enumerate(manifest.get('items') or [],1):
            name=f'{index:03d}-'+safe_name(item.get('title') or item.get('object_id'))
            ext=item.get('ext') or '.bin'
            if not re.fullmatch(r'\.[A-Za-z0-9]{1,10}',ext):ext='.bin'
            name+=ext
            try:
                target=staging/name
                info=fetch_file(client,item['download_path'],target)
                if item.get('sha256') and item['sha256']!=info['sha256']:raise ValueError('Checksum mismatch')
                if item.get('size') is not None and item['size']!=info['size']:raise ValueError('Size mismatch')
                files.append({**item,**info,'filename':name})
            except (ValueError,OSError,httpx.HTTPError) as error:
                failures.append({'ref':item.get('ref'),'reason':type(error).__name__})
        if len(files)==1 and not args.zip:
            name=files[0]['filename'];destination=root/name
            if destination.exists():raise ValueError('Output already exists')
            publish_file(staging/name,destination)
        elif files:
            destination=root/('outputs-'+safe_name(args.run_id)+'.zip')
            if destination.exists():raise ValueError('ZIP already exists')
            bundle=staging/'outputs.zip'
            with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as archive:
                for item in files:archive.write(staging/item['filename'],item['filename'])
                archive.writestr('manifest.json',json.dumps({**manifest,'items':files,'failures':failures},ensure_ascii=False))
            publish_file(bundle,destination)
        result={**manifest,'items':files,'failures':failures,'complete':not failures,
                'manifest':str(manifest_path),**({'output':str(destination)} if files else {})}
        atomic_json(manifest_path,result,exclusive=True)
    output(result)
    return 0 if not failures else 1


def common(parser, *, workflow=True, mutation=False):
    if workflow:parser.add_argument('workflow_id',nargs='?',metavar='CANVAS_ID');parser.add_argument('--canvas-id','--workflow-id',dest='target_workflow',metavar='CANVAS_ID')
    parser.add_argument('--json',action='store_true');parser.add_argument('--quiet',action='store_true')
    if mutation:parser.add_argument('--operation-id');parser.add_argument('--version',type=int)
    return parser


def extend(nested,create,run):
    from .collaborative_text import add_text_commands
    add_text_commands(nested,handle)
    script = nested.add_parser('script', help='Read and prepare structured Script records')
    script_commands = script.add_subparsers(dest='script_command', required=True)
    schema = common(script_commands.add_parser('schema', help='Query live field types, defaults, semantics and maintenance ownership; no canvas required'), workflow=False)
    choice = schema.add_mutually_exclusive_group()
    choice.add_argument('--section', choices=['script', 'shots', 'anchors', 'units'])
    choice.add_argument('--action', help='Read the exact public request schema for edit, prepare-anchors, sync-anchors, prompts or another advertised action')
    choice.add_argument('--field', help='Field path, e.g. anchors.variant_of or shots.dialogue.speaker_id')
    schema.set_defaults(handler=handle, public_operation='script-guide')
    example = common(script_commands.add_parser('examples', help='List complete server-backed save/preview examples; no generation'), workflow=False)
    example.add_argument('--case', help='Case from the example catalogue')
    example.add_argument('--payload-only', action='store_true', help='Emit only the JSON payload for --case; fill documented runtime values before submitting')
    example.set_defaults(handler=handle, public_operation='script-guide')
    guide = common(script_commands.add_parser('guide', help='Read canvas, anchor prompt authoring, variants, editing or preflight rules without a basic skill'), workflow=False)
    guide.add_argument('--topic', choices=['canvas', 'workflow', 'editing', 'variants', 'anchor-prompts', 'preflight'], default='canvas', metavar='{canvas,editing,variants,anchor-prompts,preflight}')
    guide.set_defaults(handler=handle, public_operation='script-guide')
    read = common(script_commands.add_parser('read', help='Read a Script summary or a page of detail'), workflow=False)
    read.add_argument('node_id')
    read.add_argument('--canvas-id', '--workflow-id', dest='target_workflow', metavar='CANVAS_ID')
    read.add_argument('--revision', help='Pin an exact Script revision')
    read.add_argument('--section', choices=['shots', 'anchors', 'units', 'subjects', 'outputs', 'media_sources', 'production'])
    read.add_argument('--view', choices=['summary', 'detail'])
    read.add_argument('--id', action='append', dest='ids', help='Read one or more stable IDs within the section')
    read.add_argument('--offset', type=int)
    read.add_argument('--limit', type=int)
    read.set_defaults(handler=handle, public_operation='script-read')
    for name, description in (
        ('edit', 'Patch Script records by stable ID and expected_revision'),
        ('prepare-anchors', 'Save image/voice anchor generators without running them'),
        ('sync-anchors', 'Reconcile existing anchor results; reuse the operation ID for recovery'),
        ('prompts', 'Read options or compose candidates; optimize uses the full-reference video preset for generation_model'),
        ('select-output', 'Adopt an exact image/video output, or clear it with selection:null'),
        ('preview', 'Preview video nodes and their ordered anchor inputs'),
        ('create-group', 'Save a previewed video group without running it'),
    ):
        stage = common(script_commands.add_parser(name, help=description))
        example = {'preview': 'preview-video', 'edit': 'edit-record'}.get(name, name)
        input_help = f'JSON object or @file. Read canvas script examples --case {example}.'
        if name == 'prompts':
            input_help += ' The default mode is compose. Use mode=options to find generation_models. In mode=optimize pass an ID with preset_id as generation_model.'
        else:
            input_help += ' See canvas script guide --topic preflight.'
        stage.add_argument('--input', required=True, help=input_help)
        if name not in {'preview', 'prompts'}:
            stage.add_argument('--operation-id', help='Stable ID for retry and canvas operation get')
        stage.set_defaults(handler=handle, public_operation='script-stage')
    # Preserve legacy JSON create; --name creates an idempotent empty canvas.
    create.add_argument('--name');create.add_argument('--description');create.add_argument('--operation-id')
    run.add_argument('--operation-id');run.add_argument('--group-id')
    run.set_defaults(handler=handle,public_operation='run')
    p=common(nested.add_parser('use'));p.set_defaults(handler=handle,public_operation='use')
    for name, help_text in [('context', 'Show the active service, account, and directory canvas binding'),
                            ('unuse', 'Clear the canvas binding for this working directory')]:
        p = common(nested.add_parser(name, help=help_text), workflow=False)
        p.set_defaults(handler=handle, public_operation=name)
    video = nested.add_parser('video', help='Create video post-processing nodes').add_subparsers(dest='video_command', required=True)
    p = common(video.add_parser('upscale', help='Save an upscale node referencing a source video'), workflow=False, mutation=True)
    p.add_argument('node_id')
    p.add_argument('--canvas-id', '--workflow-id', dest='target_workflow', metavar='CANVAS_ID')
    p.add_argument('--name')
    p.add_argument('--model')
    p.add_argument('--preset', help='Preset ID from video-super-resolution capabilities')
    p.set_defaults(handler=handle, public_operation='video-upscale')

    p=common(nested.add_parser('capabilities'));p.add_argument('--tool-id');p.add_argument('--input');p.set_defaults(handler=handle,public_operation='capabilities')
    p=common(nested.add_parser('nodes'));p.add_argument('--query');p.add_argument('--category');p.add_argument('--group-id');p.add_argument('--limit',type=int);p.add_argument('--cursor');p.add_argument('--input');p.set_defaults(handler=handle,public_operation='nodes')
    p=common(nested.add_parser('edit'),mutation=True);p.add_argument('--input',required=True);p.set_defaults(handler=handle,public_operation='edit')
    p=common(nested.add_parser('rename'),mutation=True);p.add_argument('--name',required=True);p.set_defaults(handler=handle,public_operation='rename')
    p=common(nested.add_parser('delete'),mutation=True);p.set_defaults(handler=handle,public_operation='delete')
    p=common(nested.add_parser('upload'),mutation=True);p.add_argument('--file',required=True);p.add_argument('--name');p.add_argument('--node-id');p.add_argument('--group-id');p.add_argument('--x',type=float);p.add_argument('--y',type=float);p.set_defaults(handler=handle,public_operation='upload')
    p=common(nested.add_parser('wait'));p.add_argument('run_id');p.add_argument('--timeout',type=float,default=300);p.add_argument('--poll-interval',type=float,default=2);p.add_argument('--until',choices=['terminal','outputs'],default='terminal');p.set_defaults(handler=handle,public_operation='wait')
    p=common(nested.add_parser('download'));p.add_argument('--run-id',required=True);p.add_argument('--node-id',action='append',dest='node_ids');p.add_argument('--group-id');p.add_argument('-o','--output',default='.');p.add_argument('--zip',action='store_true');p.set_defaults(handler=handle,public_operation='download')
    p=common(nested.add_parser('quote'));p.add_argument('--mode',choices=['full','single','downstream','upstream'],default='full');p.add_argument('--intent',choices=['generate-document'],help='Quote explicit regeneration of one text document');p.add_argument('--node-id',action='append',dest='node_ids');p.add_argument('--group-id');p.add_argument('--inputs');p.add_argument('--input-file',action='append',default=[]);p.add_argument('--no-include-upstream',action='store_true');p.set_defaults(handler=handle,public_operation='quote',save_as_default=False)
    p=nested.add_parser('operation');sub=p.add_subparsers(dest='operation_command',required=True);p=common(sub.add_parser('get'));p.add_argument('operation');p.add_argument('--kind',choices=['edit','upload','run','text','sync'],default='edit');p.set_defaults(handler=handle,public_operation='operation')
    node=nested.add_parser('node').add_subparsers(dest='node_command',required=True)
    for name,action in [('create','create'),('update','update'),('move','move'),('copy','copy'),('delete','delete'),('get',None)]:
        p=common(node.add_parser(name),workflow=False,mutation=bool(action));p.add_argument('--canvas-id','--workflow-id',dest='target_workflow',metavar='CANVAS_ID')
        if name != 'create':
            p.add_argument('node_id')
        else:
            p.add_argument('--from-stdin', action='store_true',
                           help='Read complete same-canvas source results as JSON or NDJSON from stdin')
            p.add_argument('--from-node', dest='reference_sources', action=AppendReferenceSource, metavar='NODE_ID',
                           help='Reference an existing source node. Repeat to add sources in order.')
            p.add_argument('--from-group', dest='reference_sources', action=AppendReferenceSource, metavar='GROUP_ID',
                           help='Reference all members, including nested groups, in canvas order.')
        if action:
            p.add_argument('--input');p.add_argument('--name');p.add_argument('--tool-id');p.add_argument('--parameters');p.add_argument('--text-inputs', help='Local generation-node prompt JSON, e.g. {"in-text":"..."}; prefer this to a separate prompt document')
            if action in {'create', 'update'}:
                prompt = p.add_mutually_exclusive_group()
                prompt.add_argument('--prompt', help='Composer prompt; quote a connected node as @"name or ID"')
                prompt.add_argument('--prompt-file', help='Read a UTF-8 composer prompt from a file')
            body=p.add_mutually_exclusive_group();body.add_argument('--body');body.add_argument('--body-file')
            for key in ['x','y','width','height']:p.add_argument('--'+key,type=float)
            p.set_defaults(handler=handle,public_operation='item',public_action=action)
        else:p.add_argument('--input');p.add_argument('--include',action='append',choices=['configuration','inputs','content','runtime','outputs','layout','diagnostics']);p.set_defaults(handler=handle,public_operation='node-get')
    for name,action in [('connect','connect'),('disconnect','disconnect'),('reorder-inputs','reorder_inputs')]:
        p=common(nested.add_parser(name),workflow=False,mutation=True);p.add_argument('--canvas-id','--workflow-id',dest='target_workflow',metavar='CANVAS_ID');p.add_argument('--input')
        if action=='connect':p.add_argument('source_node_id');p.add_argument('target_node_id');p.add_argument('--source-port');p.add_argument('--target-port')
        elif action=='disconnect':p.add_argument('connection_id')
        else:p.add_argument('node_id');p.add_argument('--target-port',required=True);p.add_argument('--input-id',action='append',dest='input_ids',required=True)
        p.set_defaults(handler=handle,public_operation='item',public_action=action)
    group=nested.add_parser('group').add_subparsers(dest='group_command',required=True)
    for name,action in [('list',None),('get',None),('create','group'),('update','group'),('add','group_add_members'),('remove','group_remove_members'),('move','group_move_members'),('set-parent','group_set_parent'),('ungroup','ungroup'),('copy','copy_group')]:
        p=common(group.add_parser(name),workflow=False,mutation=bool(action));p.add_argument('--canvas-id','--workflow-id',dest='target_workflow',metavar='CANVAS_ID')
        if name not in {'create','list'}:p.add_argument('group_id')
        if action:
            p.add_argument('--input');p.add_argument('--name');p.add_argument('--color');p.add_argument('--node-id',action='append',dest='node_ids')
            if name=='move':p.add_argument('--target-group-id',required=True)
            if name=='set-parent':
                parent=p.add_mutually_exclusive_group(required=True);parent.add_argument('--root',action='store_true');parent.add_argument('--parent-group-id');p.add_argument('--expected-parent-group-id')
            p.set_defaults(handler=handle,public_operation='item',public_action=action)
        else:
            p.add_argument('--limit',type=int)
            if name == 'get':
                p.add_argument('--recursive', action='store_true', help='Include members of nested groups')
            p.add_argument('--cursor',help='Continue the same server snapshot with next_cursor')
            p.set_defaults(handler=handle,public_operation='group-list' if name=='list' else 'group-get')


def add_doctor(subparsers):
    p=common(subparsers.add_parser('doctor',help='Read account and public Canvas protocol readiness'),workflow=False)
    p.set_defaults(handler=handle,public_operation='doctor')
