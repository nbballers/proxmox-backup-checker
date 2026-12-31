import unittest
from proxmox_backup_checker.core import evaluate,validate
NOW=1800000000
CFG={'base_url':'https://pve.example.invalid:8006','nodes':['node-a','node-b'],'storages':[{'node':'node-a','storage':'vault','shared':True},{'node':'node-b','storage':'vault','shared':True}], 'guests':[{'vmid':501,'type':'qemu'},{'vmid':502,'type':'lxc','max_age_hours':4},{'vmid':503,'type':'qemu','excluded_reason':'Retired lab guest'}], 'max_age_hours':24,'visibility_confirmed':True}
def guest(id,kind,node='node-a'):
    return {'vmid':id,'type':kind,'node':node}
def archive(id,age=10,size=100):
    return {'vmid':id,'volid':f'vault:backup/vzdump-{"lxc" if id==502 else "qemu"}-{id}-example.tar.zst','ctime':NOW-age,'size':size,'content':'backup'}
def data():
    ar=[archive(501),archive(502)]
    return {'inventory':[guest(501,'qemu'),guest(502,'lxc','node-b'),guest(503,'qemu')],
      'storage':{'node-a/vault':ar,'node-b/vault':list(ar)},
      'tasks':{'node-a':[],'node-b':[]}}
def row(s,id=501): return next(r for r in evaluate(validate(CFG),s,NOW)['guests'] if r['vmid']==id)
class CoreTests(unittest.TestCase):
    def test_healthy_shared_dedup(self):
        r=evaluate(validate(CFG),data(),NOW);self.assertEqual(r['exit_code'],0);self.assertEqual(row(data())['archive_count'],1)
        self.assertEqual(row(data(),503)['status'],'EXCLUDED')
    def test_missing(self):
        s=data();s['storage']={k:[a for a in v if a['vmid']!=501] for k,v in s['storage'].items()};self.assertEqual(row(s)['status'],'MISSING')
    def test_stale_override(self):
        s=data()
        for v in s['storage'].values():
            for a in v:a['ctime']=NOW-5*3600
        self.assertEqual(row(s,502)['status'],'STALE');self.assertEqual(row(s)['status'],'HEALTHY')
    def test_failure_after_archive(self):
        s=data();s['tasks']['node-b']=[{'upid':'fake1','id':'501','type':'vzdump','starttime':NOW-5,'endtime':NOW-1,'status':'job failed'}];self.assertEqual(row(s)['status'],'FAILED')
    def test_failure_before_new_archive(self):
        s=data();s['tasks']['node-b']=[{'upid':'fake2','id':'501','type':'vzdump','starttime':NOW-20,'endtime':NOW-15,'status':'job failed'}];self.assertEqual(row(s)['status'],'HEALTHY')
    def test_unknown_partial(self):
        s=data();s['storage']['node-b/vault']=None;self.assertEqual(row(s)['status'],'UNKNOWN')
    def test_future(self):
        s=data();s['storage']['node-a/vault'][0]['ctime']=NOW+1;self.assertEqual(row(s)['status'],'UNKNOWN')
    def test_conflict(self):
        s=data();s['storage']['node-b/vault']=[archive(501,size=9),archive(502)];self.assertEqual(row(s)['status'],'UNKNOWN')
    def test_invisible_expected(self):
        s=data();s['inventory']=[guest(502,'lxc','node-b')];self.assertEqual(row(s)['status'],'UNKNOWN')
    def test_unknown_task_status(self):
        s=data();s['tasks']['node-a']=[{'upid':'id','id':'501','type':'vzdump','starttime':NOW-5,'endtime':NOW-1}];self.assertEqual(row(s)['status'],'UNKNOWN')
    def test_bulk_task_ambiguous(self):
        s=data();s['tasks']['node-a']=[{'upid':'fake','id':'','type':'vzdump','starttime':NOW-5,'endtime':NOW-1,'status':'failure'}];self.assertEqual(row(s)['status'],'UNKNOWN')
    def test_invalid_config(self):
        with self.assertRaises(ValueError):validate(dict(CFG,base_url='http://pve.example.invalid'))
        with self.assertRaises(ValueError):validate(dict(CFG,nodes=['../a']))
    def test_zero_receipt(self):
        s=data()
        for v in s['storage'].values():
            for a in v:a['size']=0
        self.assertEqual(row(s)['status'],'UNKNOWN')
    def test_task_not_restore(self):
        r=row(data());self.assertEqual(r['integrity'],'UNVERIFIED');self.assertEqual(r['restore'],'UNVERIFIED')
    def test_unverified_api_visibility(self):
        c=dict(CFG,visibility_confirmed=False);self.assertEqual(evaluate(validate(c),data(),NOW)['guests'][0]['status'],'UNKNOWN')
    def test_reused_id(self):
        s=data();s['inventory'][0]['rtime']=NOW-1
        self.assertEqual(row(s)['status'],'MISSING')
    def test_optional_content_field(self):
        s=data()
        for v in s['storage'].values():
            for a in v:a.pop('content',None)
        self.assertEqual(row(s)['status'],'HEALTHY')
    def test_wrong_archive_type(self):
        s=data()
        for v in s['storage'].values():
            for a in v:
                if a['vmid']==501:a['volid']='vault:backup/vzdump-lxc-501-example.tar.zst'
        self.assertEqual(row(s)['status'],'UNKNOWN')

    def test_explicit_unknown_task_state(self):
        s=data();s['tasks']['node-a']=[{'upid':'fake','id':'501','type':'vzdump','starttime':NOW-5,'endtime':NOW-1,'status':'unknown'}]
        self.assertEqual(row(s)['status'],'UNKNOWN')
    def test_local_storage_same_name_distinct(self):
        c=dict(CFG,storages=[dict(x,shared=False) for x in CFG['storages']])
        self.assertEqual(evaluate(validate(c),data(),NOW)['guests'][0]['archive_count'],2)
    def test_shared_missing_view_is_unknown(self):
        s=data();s['storage']['node-b/vault']=[archive(502)]
        self.assertEqual(row(s)['status'],'UNKNOWN')

    def test_reused_id_ignores_pre_restore_exact_failure(self):
        s=data();s['inventory'][0]['rtime']=NOW-1
        s['tasks']['node-a']=[{'upid':'old-exact','id':'501','type':'vzdump','starttime':NOW-20,'endtime':NOW-15,'status':'failure'}]
        self.assertEqual(row(s)['status'],'MISSING')

    def test_reused_id_ignores_pre_restore_bulk_failure_only_for_new_identity(self):
        s=data();s['inventory'][0]['rtime']=NOW-1
        s['tasks']['node-a']=[{'upid':'old-bulk','id':'','type':'vzdump','starttime':NOW-8,'endtime':NOW-5,'status':'failure'}]
        self.assertEqual(row(s)['status'],'MISSING')
        self.assertEqual(row(s,502)['status'],'UNKNOWN')

    def test_reused_id_task_crossing_restore_is_ambiguous(self):
        for raw in ('OK','failure'):
            with self.subTest(raw=raw):
                s=data();s['inventory'][0]['rtime']=NOW-15
                s['tasks']['node-a']=[{'upid':'crossing','id':'501','type':'vzdump','starttime':NOW-20,'endtime':NOW-1,'status':raw}]
                self.assertEqual(row(s)['status'],'UNKNOWN')
        s=data();s['inventory'][0]['rtime']=NOW-15
        s['tasks']['node-a']=[{'upid':'current','id':'501','type':'vzdump','starttime':NOW-15,'endtime':NOW-1,'status':'failure'}]
        self.assertEqual(row(s)['status'],'FAILED')
        s['tasks']['node-a']=[{'upid':'superseded','id':'501','type':'vzdump','starttime':NOW-20,'endtime':NOW-12,'status':'failure'}]
        self.assertEqual(row(s)['status'],'HEALTHY')
