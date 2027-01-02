"""CLI: fixture mode never constructs a network client; live is explicit."""
import argparse,json,os,sys,time
from pathlib import Path
from .api import Client,collect,parse_json,ApiError,MAX_BODY
from .core import validate,evaluate
def read_file(path):
    with open(path,'rb') as f:raw=f.read(MAX_BODY+1)
    if len(raw)>MAX_BODY:raise ValueError('input too large')
    return parse_json(raw.decode('utf-8-sig'))
class UsageError(Exception): pass
class MonitoringParser(argparse.ArgumentParser):
    def error(self, message):
        # Never echo unrecognized arguments: an accidental secret may be present.
        raise UsageError()

def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    parser=MonitoringParser(description='Read-only Proxmox backup metadata checker',allow_abbrev=False)
    parser.add_argument('--config',required=True)
    p=parser.add_mutually_exclusive_group(required=True);p.add_argument('--fixture');p.add_argument('--live',action='store_true')
    parser.add_argument('--json',action='store_true')
    try:
        args=parser.parse_args(argv)
    except UsageError:
        if '--json' in argv:
            print(json.dumps({'schema_version':1,'observed_at':None,'exit_code':3,'guests':[],
                'source_issues':['INVALID_ARGUMENTS'],'mode':'unknown'},indent=2,sort_keys=True))
        else:
            parser.print_usage(sys.stderr)
            print('Invalid arguments; see --help.', file=sys.stderr)
        return 3
    mode='live' if args.live else 'fixture'
    try:
        c=validate(read_file(args.config))
        # Only the explicit --live flag may select the network path.
        if not args.live:
            f=read_file(args.fixture)
            if not isinstance(f,dict) or set(f)!={'observation_epoch','snapshot'}:raise ValueError('invalid fixture')
            now=f['observation_epoch'];s=f['snapshot']
        else:
            now=int(time.time())
            client=Client(c['base_url'],os.environ.get('PVE_API_TOKEN',''),c.get('ca_file'),c.get('timeout_seconds',10))
            s=collect(c,client)
            now=int(time.time())
        report=evaluate(c,s,now)
        # Issue codes are generated internally, never copied from fixture input.
        report['source_issues']=sorted(set(s.get('issues',[]))) if args.live else []
    except (OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError,ApiError):
        report={'schema_version':1,'observed_at':None,'exit_code':3,'guests':[],'source_issues':['INPUT_OR_CLIENT_ERROR']}
    report['mode']=mode
    if args.json:print(json.dumps(report,indent=2,sort_keys=True))
    else:
        print(f"Proxmox Backup Checker | {mode.upper()} | exit={report['exit_code']}")
        for r in report['guests']:print(f"{r['type'].upper():4} {r['vmid']:>9} {r['status']:8}  {r['reason']}")
        if report['source_issues']:print('Source issues: '+', '.join(report['source_issues']))
        print('Metadata only; archive integrity and restore are UNVERIFIED.')
    return report['exit_code']

