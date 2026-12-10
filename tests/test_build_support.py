import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE = Path(__file__).resolve().parents[1] / 'scripts' / 'build_support.py'
SPEC = importlib.util.spec_from_file_location('build_support', MODULE)
build_support = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_support)


class BuildSupportTests(unittest.TestCase):
    def test_sysroot_merge_rejects_conflicting_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'source'
            target = root / 'target'
            (source / 'usr/include').mkdir(parents=True)
            (target / 'usr/include').mkdir(parents=True)
            (source / 'usr/include/example.h').write_text('source')
            (target / 'usr/include/example.h').write_text('dependency')
            with self.assertRaisesRegex(ValueError, 'sysroot collision'):
                build_support.merge_tree(source, target)

    def test_sysroot_merge_rejects_escaping_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'source'
            source.mkdir()
            (source / 'bad').symlink_to('../../outside')
            with self.assertRaisesRegex(ValueError, 'escapes payload'):
                build_support.merge_tree(source, root / 'target')

    def test_manifest_keeps_explicit_modes_and_license_actions(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary = root / 'proto/usr/bin/example'
            binary.parent.mkdir(parents=True)
            binary.touch()
            binary.with_name('example-link').symlink_to('example')
            license_path = root / 'licenses/COPYING'
            license_path.parent.mkdir()
            license_path.touch()
            metadata = {
                'fixture': False,
                'fmri': 'utility/example',
                'version': '1.0',
                'summary': 'Example package',
                'ipsArch': 'i386',
                'licenses': {'COPYING': build_support.file_digest(license_path)},
                'files': [
                    {'path': 'usr', 'type': 'dir', 'mode': '0755'},
                    {'path': 'usr/bin/example', 'type': 'file', 'mode': '0555', 'sha256': build_support.file_digest(binary)},
                    {'path': 'usr/bin/example-link', 'type': 'link', 'mode': '0777', 'target': 'example'},
                    {'path': 'usr/lib/amd64/pkgconfig', 'type': 'dir', 'mode': '0755'},
                    {'path': 'usr/share', 'type': 'dir', 'mode': '0755'},
                ],
            }
            (root / 'proto/usr/share').mkdir()
            (root / 'proto/usr/lib/amd64/pkgconfig').mkdir(parents=True)
            metadata_path = root / 'metadata.json'
            manifest_path = root / 'package.p5m'
            metadata_path.write_text(json.dumps(metadata))
            build_support.ips_manifest(metadata_path, manifest_path)
            manifest = manifest_path.read_text()
            self.assertIn('pkg://lumaris/utility/example@1.0', manifest)
            self.assertIn('dir path="usr" owner=root group=sys mode=0755', manifest)
            self.assertIn('dir path="usr/share" owner=root group=sys mode=0755', manifest)
            self.assertIn('dir path="usr/lib/amd64/pkgconfig" owner=root group=other mode=0755', manifest)
            self.assertIn('path="usr/bin/example" owner=root group=bin mode=0555', manifest)
            self.assertIn('target="example"', manifest)
            self.assertIn('license "COPYING" license="COPYING"', manifest)
            binary.write_text('unexpected')
            with self.assertRaisesRegex(ValueError, 'digest mismatch'):
                build_support.ips_manifest(metadata_path, manifest_path)

    def test_ips_manifest_rejects_linux_fixture_outputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            metadata = root / 'metadata.json'
            metadata.write_text(json.dumps({'fixture': True}))
            with self.assertRaisesRegex(ValueError, 'cannot be published'):
                build_support.ips_manifest(metadata, root / 'package.p5m')

    def test_ips_inputs_require_image_arch_and_matching_sdk_provenance(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            arch = root / 'reference-architecture.tsv'
            arch.write_text('variant.arch\ti386\n')
            first, second = root / 'first.json', root / 'second.json'
            metadata = {
                'fixture': False, 'ipsArch': 'i386', 'sdkId': 'a',
                'abiRevision': 'abi', 'gccRevision': 'gcc', 'gateRevision': 'gate',
            }
            first.write_text(json.dumps(metadata))
            second.write_text(json.dumps(metadata))
            build_support.check_ips_inputs(arch, [first, second])
            with self.assertRaisesRegex(ValueError, 'SDK provenance does not match'):
                second.write_text(json.dumps(dict(metadata, sdkId='b')))
                build_support.check_ips_inputs(arch, [first, second])
            with self.assertRaisesRegex(ValueError, 'expected IPS architecture'):
                arch.write_text('variant.arch\taarch64\n')
                build_support.check_ips_inputs(arch, [first])


if __name__ == '__main__':
    unittest.main()
