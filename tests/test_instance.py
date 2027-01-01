"""Instance provenance, compatibility, and refusal without conversion."""
import json
from pathlib import Path
import tempfile
import unittest

from bootstrap_graph import __version__
from bootstrap_graph.instance import initialize_manifest, read_manifest, record_run


class InstanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)

    def test_new_manifest_records_creator_and_run_without_exact_version_pinning(self):
        value=initialize_manifest(self.home)
        self.assertEqual(value['created_with'],__version__)
        self.assertIsNone(value['last_run_with'])
        value['created_with']='0.1.0'
        (self.home/'instance.json').write_text(json.dumps(value))
        self.assertEqual(read_manifest(self.home)['created_with'],'0.1.0')
        record_run(self.home)
        saved=read_manifest(self.home)
        self.assertEqual(saved['created_with'],'0.1.0')
        self.assertEqual(saved['last_run_with'],__version__)

    def test_existing_unversioned_inputs_are_never_adopted_implicitly(self):
        source=self.home/'initial-graph.ttl';source.write_text('Existing instance')
        with self.assertRaisesRegex(ValueError,'Unversioned instance'):initialize_manifest(self.home)
        self.assertEqual(source.read_text(),'Existing instance')
        self.assertFalse((self.home/'instance.json').exists())

    def test_incompatible_and_malformed_manifests_are_not_modified(self):
        original=initialize_manifest(self.home)
        for field,value in [('instance_format',1),('instance_format',True),
                            ('execution_protocol','graph_exchange_v1'),('state_format',99),
                            ('created_with',''),('last_run_with',42)]:
            with self.subTest(field=field,value=value):
                text=json.dumps({**original,field:value});path=self.home/'instance.json';path.write_text(text)
                with self.assertRaises(ValueError):initialize_manifest(self.home)
                self.assertEqual(path.read_text(),text)

    def test_manifest_symlink_is_not_followed(self):
        target=self.home/'outside.json';target.write_text('{}')
        (self.home/'instance.json').symlink_to(target)
        with self.assertRaisesRegex(ValueError,'symbolic link'):read_manifest(self.home)
        self.assertEqual(target.read_text(),'{}')

    def test_retired_manifest_is_rejected_without_modifying_recovery_evidence(self):
        current = initialize_manifest(self.home)
        retired = {**current, 'instance_format': 3, 'execution_protocol': 'native_tools_v1'}
        manifest = self.home / 'instance.json'
        manifest.write_text(json.dumps(retired))
        ledger = self.home / '.native-tools' / 'session.json'
        ledger.parent.mkdir()
        ledger.write_text('{"pending":{"phase":"executing"}}')
        before = manifest.read_bytes(), ledger.read_bytes()
        for operation in (read_manifest, initialize_manifest, record_run):
            with self.assertRaisesRegex(ValueError, 'Unsupported instance format'):
                operation(self.home)
        self.assertEqual((manifest.read_bytes(), ledger.read_bytes()), before)
        self.assertFalse((self.home / '.execution').exists())

    def test_recovery_directory_alone_is_not_adopted_as_a_new_instance(self):
        for name in ('.native-tools', '.execution'):
            with self.subTest(name=name):
                directory = self.home / name
                directory.mkdir()
                ledger = directory / 'session.json'
                ledger.write_text('{"pending":{"phase":"executing"}}')
                with self.assertRaisesRegex(ValueError, 'Unversioned instance'):
                    initialize_manifest(self.home)
                self.assertFalse((self.home / 'instance.json').exists())
                self.assertEqual(ledger.read_text(), '{"pending":{"phase":"executing"}}')
                ledger.unlink()
                directory.rmdir()

    def test_current_manifest_cannot_hide_retired_recovery_directory(self):
        initialize_manifest(self.home)
        directory = self.home / '.native-tools'
        directory.mkdir()
        with self.assertRaisesRegex(ValueError, 'Unsupported recovery directory'):
            read_manifest(self.home)
        self.assertFalse((self.home / '.execution').exists())

    def test_nonregular_manifest_is_rejected_without_reading(self):
        import os
        path=self.home/'instance.json'
        path.mkdir()
        with self.assertRaisesRegex(ValueError,'regular file'):read_manifest(self.home)
        path.rmdir()
        os.mkfifo(path)
        with self.assertRaisesRegex(ValueError,'regular file'):read_manifest(self.home)
