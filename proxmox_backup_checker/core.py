"""Configuration and conservative, pure evidence evaluation."""
from datetime import datetime, timezone
from urllib.parse import urlsplit
import re
SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}\Z")
def ident(v): return isinstance(v,str) and bool(SAFE.fullmatch(v)) and '..' not in v
def integer(v,lo=0,hi=2**53): return type(v) is int and lo<=v<=hi
def validate(c):
    if not isinstance(c,dict): raise ValueError('invalid configuration')
    permitted={'base_url','nodes','storages','guests','max_age_hours','ca_file','timeout_seconds','visibility_confirmed'}
    if set(c)-permitted: raise ValueError('unknown configuration key')
    try:
        u=urlsplit(c['base_url']); port=u.port
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment or any(x.isspace() for x in c['base_url']): raise ValueError()
        nodes=c['nodes']; stores=c['storages']; guests=c['guests']; age=c['max_age_hours']
        if not isinstance(nodes,list) or not 1<=len(nodes)<=32 or not all(ident(n) for n in nodes) or len(set(nodes))!=len(nodes):raise ValueError()
        if not isinstance(stores,list) or not 1<=len(stores)<=64:raise ValueError()
        keys=set(); flags={}
        for s in stores:
            if set(s)!={'node','storage','shared'} or s['node'] not in nodes or not ident(s['storage']) or type(s['shared']) is not bool:raise ValueError()
            k=(s['node'],s['storage'])
            if k in keys or (s['storage'] in flags and flags[s['storage']]!=s['shared']):raise ValueError()
            keys.add(k);flags[s['storage']]=s['shared']
        if not integer(age,1,87600) or not isinstance(guests,list) or not 1<=len(guests)<=2048:raise ValueError()
        ids=set()
        for g in guests:
            if set(g)-{'vmid','type','max_age_hours','excluded_reason'} or not integer(g['vmid'],100,999999999) or g['vmid'] in ids or g['type'] not in ('qemu','lxc'):raise ValueError()
            ids.add(g['vmid'])
            if not integer(g.get('max_age_hours',age),1,87600):raise ValueError()
            if 'excluded_reason' in g and (not isinstance(g['excluded_reason'],str) or not g['excluded_reason'].strip() or len(g['excluded_reason'])>250):raise ValueError()
        if not integer(c.get('timeout_seconds',10),1,60) or type(c.get('visibility_confirmed',False)) is not bool:raise ValueError()
        if 'ca_file' in c and (not isinstance(c['ca_file'],str) or not c['ca_file']):raise ValueError()
    except (KeyError,TypeError,AttributeError,ValueError):raise ValueError('invalid configuration') from None
    return c.copy()

def evaluate(c, snapshot, now):
    """Report only fixed evidence fields; input strings never echoed except configured node/type."""
    if not integer(now,1,253402300799):raise ValueError('invalid observation epoch')
    d=snapshot if isinstance(snapshot,dict) else {}
    inv=d.get('inventory'); stores=d.get('storage'); tasks=d.get('tasks')
    rows=[]
    inv_ok=isinstance(inv,list) and all(isinstance(a,dict) and integer(a.get('vmid'),100,999999999) and a.get('type') in ('qemu','lxc') and ident(a.get('node')) for a in inv)
    for guest in sorted(c['guests'],key=lambda g:g['vmid']):
        vmid=guest['vmid']; maxage=guest.get('max_age_hours',c['max_age_hours']); status='UNKNOWN'; reason='incomplete_evidence'; archives={}; latest=None
        evidence_ok=c.get('visibility_confirmed',False) and inv_ok and isinstance(stores,dict) and isinstance(tasks,dict)
        if 'excluded_reason' in guest:status='EXCLUDED';reason='configured_exception'
        else:
            matched=[a for a in inv if a['vmid']==vmid] if inv_ok else []
            evidence_ok=evidence_ok and len(matched)==1 and matched[0]['type']==guest['type'] and matched[0]['node'] in c['nodes']
            rtime=matched[0].get('rtime',0) if len(matched)==1 else 0
            if not integer(rtime,0,now):evidence_ok=False;rtime=0
            for s in c['storages']:
                key=s['node']+'/'+s['storage']; vals=stores.get(key) if isinstance(stores,dict) else None
                if not isinstance(vals,list):evidence_ok=False;continue
                for a in vals:
                    if not isinstance(a,dict) or not integer(a.get('vmid'),100,999999999):evidence_ok=False;continue
                    if a['vmid']!=vmid:continue
                    v=a.get('volid'); t=a.get('ctime'); sz=a.get('size')
                    if a.get('content','backup')!='backup' or not isinstance(v,str) or not v.startswith(s['storage']+':') or len(v)>1024 or not integer(t,1,now) or not integer(sz,1):evidence_ok=False;continue
                    suffix=v.split(':',1)[1]
                    kind=guest['type'];pbs_kind='vm' if kind=='qemu' else 'ct'
                    if not (re.fullmatch(rf'backup/vzdump-{kind}-{vmid}-[^/]+',suffix) or re.fullmatch(rf'backup/{pbs_kind}/{vmid}/[^/]+',suffix)):
                        evidence_ok=False;continue
                    if t<rtime:continue
                    identity=(s['storage'] if s['shared'] else key,v)
                    if identity in archives and archives[identity]!=(t,sz):evidence_ok=False
                    archives[identity]=(t,sz)
            latest=max((a[0] for a in archives.values()),default=None)
            # If queried shared views differ for this guest, do not infer completeness.
            for storage in {s['storage'] for s in c['storages'] if s['shared']}:
                views=[stores.get(s['node']+'/'+storage) if isinstance(stores,dict) else None for s in c['storages'] if s['storage']==storage]
                seen=[{a['volid'] for a in view if isinstance(a,dict) and a.get('vmid')==vmid and isinstance(a.get('volid'),str)} for view in views if isinstance(view,list)]
                if len(seen)!=len(views) or any(v!=seen[0] for v in seen):evidence_ok=False
            recent=[]; task_ids={}
            for n in c['nodes']:
                vals=tasks.get(n) if isinstance(tasks,dict) else None
                if not isinstance(vals,list):evidence_ok=False;continue
                for t in vals:
                    if not isinstance(t,dict) or t.get('type')!='vzdump':evidence_ok=False;continue
                    tid=t.get('id'); raw=t.get('status'); start=t.get('starttime'); end=t.get('endtime'); upid=t.get('upid')
                    if not isinstance(tid,str) or (tid and not tid.isdecimal()):evidence_ok=False;continue
                    if tid not in ('',str(vmid)):continue
                    if not integer(start,1,now) or not integer(end,start,now) or not isinstance(raw,str) or not raw or not isinstance(upid,str) or not upid:evidence_ok=False;continue
                    item=(tid,start,end,raw)
                    if upid in task_ids and task_ids[upid]!=item:evidence_ok=False
                    task_ids[upid]=item
                    # A VMID can identify a different guest before its restoration epoch.
                    # Keep source validation above this filter; only valid old tasks are ignored.
                    if end<rtime:continue
                    if start<rtime:
                        # A task spanning the identity boundary cannot be attributed safely.
                        if (tid==str(vmid) or raw!='OK') and (latest is None or end>=latest):evidence_ok=False
                        continue
                    if tid=='' and raw!='OK' and (latest is None or end>=latest):evidence_ok=False
                    if tid==str(vmid):recent.append((end,raw))
            if evidence_ok:
                tail=[v for at,v in recent if at==max((a for a,v in recent),default=-1)]
                if len(set(tail))>1 or (tail and tail[0].strip().lower() in {'unknown','running'}):status='UNKNOWN';reason='ambiguous_latest_task'
                elif tail and tail[0]!='OK' and max(a for a,v in recent)>=(latest or 0):status='FAILED';reason='latest_exact_guest_task_not_ok'
                elif latest is None:status='MISSING';reason='no_archive_metadata'
                elif now-latest>maxage*3600:status='STALE';reason='archive_age_exceeds_threshold'
                else:status='HEALTHY';reason='recent_nonempty_archive_metadata'
        rows.append({'vmid':vmid,'type':guest['type'],'status':status,'reason':reason,'max_age_hours':maxage,
                     'archive_count':len(archives) if status not in ('UNKNOWN','EXCLUDED') else None,
                     'latest_archive_epoch':latest if status not in ('UNKNOWN','EXCLUDED') else None,
                     'integrity':'UNVERIFIED','restore':'UNVERIFIED'})
    code=3 if any(r['status']=='UNKNOWN' for r in rows) else 2 if any(r['status'] in ('MISSING','FAILED') for r in rows) else 1 if any(r['status']=='STALE' for r in rows) else 0
    return {'schema_version':1,'observed_at':datetime.fromtimestamp(now,timezone.utc).isoformat(),'exit_code':code,'guests':rows}


