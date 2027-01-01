"""Extended capability discovery is allowlisted, structured and read-only."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('worker_info',Path(__file__).resolve().parents[1]/'docker/worker-info.py')
worker_info=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker_info)

class InventoryTests(unittest.TestCase):
    def test_reports_versions_without_environment_values_or_shell_dispatch(self):
        with patch.object(worker_info.shutil,'which',side_effect=lambda n:'/usr/bin/'+n), \
             patch.object(worker_info.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='version 1\nextra')) as run, \
             patch.object(worker_info.importlib.metadata,'version',return_value='1.0'), \
             patch.dict('os.environ',{'OPENAI_API_KEY':'private-not-in-inventory',
                                       'PYTHONPATH':'/workspace/shadow', 'PYTHONHOME':'/workspace/python'}):
            value=worker_info.inventory()
        self.assertEqual(value['schema_version'],1)
        self.assertEqual(value['profile'],'extended-v1')
        self.assertEqual(value['missing'],[])
        self.assertNotIn('private-not-in-inventory',json.dumps(value))
        self.assertEqual(set(value['commands']),set(worker_info.COMMANDS))
        for args,kwargs in run.call_args_list:
            self.assertIsInstance(args[0],list)
            self.assertNotIn('shell',kwargs)
            self.assertEqual(kwargs['timeout'],10)
            self.assertEqual(kwargs['cwd'],'/')
            self.assertNotIn('OPENAI_API_KEY',kwargs['env'])
            self.assertNotIn('PYTHONPATH',kwargs['env'])
            self.assertNotIn('PYTHONHOME',kwargs['env'])
            self.assertEqual(kwargs['env']['PYTHONNOUSERSITE'],'1')

    def test_missing_tools_and_packages_are_explicit_and_check_exits_nonzero(self):
        with patch.object(worker_info.shutil,'which',return_value=None), \
             patch.object(worker_info.importlib.metadata,'version',side_effect=worker_info.importlib.metadata.PackageNotFoundError), \
             patch('sys.argv',['bootstrap-worker-info','--json','--check']), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(worker_info.main(),1)
        value=json.loads(output.getvalue())
        self.assertEqual(set(value['missing']),set(worker_info.COMMANDS)|set(worker_info.PACKAGES))
        self.assertTrue(all(v is None for v in value['python_packages'].values()))

    def test_program_error_and_timeout_are_unavailable_not_silent_success(self):
        with patch.object(worker_info.shutil,'which',return_value='/usr/bin/fixture'), \
             patch.object(worker_info.subprocess,'run',side_effect=worker_info.subprocess.TimeoutExpired('fixture',10)), \
             patch.object(worker_info.importlib.metadata,'version',return_value='1'):
            value=worker_info.inventory()
        self.assertEqual(set(value['missing']),set(worker_info.COMMANDS))

    def test_multiline_version_banner_keeps_the_actual_release(self):
        banner='Copyright Info-ZIP\nThis is Zip 3.0 (July 5th 2008)\nBuild details\n'
        with patch.object(worker_info.shutil,'which',return_value='/usr/bin/fixture'), \
             patch.object(worker_info.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=banner)), \
             patch.object(worker_info.importlib.metadata,'version',return_value='1'):
            value=worker_info.inventory()
        self.assertIn('Zip 3.0',value['commands']['zip']['version'])

    def test_requirements_match_inventory(self):
        text=(Path(__file__).resolve().parents[1]/'docker/extended-requirements.txt').read_text()
        names={line.split('>=')[0] for line in text.splitlines() if line and not line.startswith('#')}
        self.assertEqual(names,set(worker_info.PACKAGES))
