import json,subprocess,sys,unittest,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class CLITests(unittest.TestCase):
    def run_cli(self,*args):
        env=os.environ.copy();env['PVE_API_TOKEN']='invalid-token-never-used'
        return subprocess.run([sys.executable,'-m','proxmox_backup_checker',*args],cwd=ROOT,text=True,capture_output=True,env=env)
    def test_fixture(self):
        r=self.run_cli('--config','examples/config.json','--fixture','examples/fixture.json','--json')
        self.assertEqual(r.returncode,0,r.stderr);d=json.loads(r.stdout);self.assertEqual(d['mode'],'fixture');self.assertEqual(d['schema_version'],1)
        self.assertNotIn('invalid-token-never-used',r.stdout+r.stderr)
    def test_no_implicit_live(self):
        r=self.run_cli('--config','examples/config.json','--json');self.assertNotEqual(r.returncode,0)
    def test_invalid_token_redacted(self):
        r=self.run_cli('--config','examples/config.json','--live','--json');self.assertEqual(r.returncode,3);self.assertNotIn('invalid-token-never-used',r.stdout+r.stderr)
    def test_usage_error_is_not_backup_failure(self):
        r=self.run_cli('--config','examples/config.json','--json')
        self.assertEqual(r.returncode,3,r.stderr)
        d=json.loads(r.stdout);self.assertEqual(d['exit_code'],3);self.assertEqual(d['source_issues'],['INVALID_ARGUMENTS'])
    def test_conflicting_modes_are_unknown_not_failed(self):
        r=self.run_cli('--config','examples/config.json','--fixture','examples/fixture.json','--live','--json')
        self.assertEqual(r.returncode,3,r.stderr);self.assertEqual(json.loads(r.stdout)['source_issues'],['INVALID_ARGUMENTS'])
    def test_help_still_succeeds(self):
        r=self.run_cli('--help');self.assertEqual(r.returncode,0);self.assertIn('--fixture',r.stdout)
    def test_partial_live_flag_does_not_authorize_network(self):
        r=self.run_cli('--config','examples/config.json','--li','--json')
        self.assertEqual(r.returncode,3);self.assertEqual(json.loads(r.stdout)['source_issues'],['INVALID_ARGUMENTS'])
    def test_usage_error_does_not_echo_positional_secret(self):
        r=self.run_cli('--config','examples/config.json','--fixture','examples/fixture.json','opaque-accidental-secret')
        self.assertEqual(r.returncode,3);self.assertNotIn('opaque-accidental-secret',r.stdout+r.stderr)

    def test_empty_fixture_argument_never_constructs_live_client(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from proxmox_backup_checker.cli import main
        output = StringIO()
        with patch('proxmox_backup_checker.cli.Client', side_effect=AssertionError('fixture mode must not construct a live client')) as client:
            with redirect_stdout(output):
                result = main(['--config', str(ROOT / 'examples/config.json'), '--fixture', '', '--json'])
        client.assert_not_called()
        self.assertEqual(result, 3)
        report = json.loads(output.getvalue())
        self.assertEqual(report['mode'], 'fixture')
        self.assertEqual(report['source_issues'], ['INPUT_OR_CLIENT_ERROR'])
