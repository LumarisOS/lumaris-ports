import hashlib
import json
import os
import posixpath
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath


TOOLS = {
    'cc': 'gcc', 'cxx': 'g++', 'ar': 'ar', 'as': 'as', 'ld': 'ld',
    'nm': 'nm', 'ranlib': 'ranlib', 'strip': 'strip',
}

IPS_DIRECTORY_GROUPS = {'usr': 'sys', 'usr/share': 'sys', 'usr/share/lib': 'sys'}


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + '\n')


def run(*args):
    return subprocess.check_output(args, text=True)


def entries(root):
    for directory, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(dirs + files):
            yield Path(directory, name)


def link_destination(path, target):
    normalized = posixpath.normpath(posixpath.join(str(path.parent), target))
    if normalized == '..' or normalized.startswith('../'):
        raise ValueError(f'symlink escapes payload: {path} -> {target}')
    return normalized.lstrip('/')


def merge_tree(source, target):
    for entry in entries(source):
        relative = entry.relative_to(source)
        dest = target / relative
        info = entry.lstat()
        if stat.S_ISDIR(info.st_mode):
            if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
                raise ValueError(f'sysroot directory collision: {relative}')
            dest.mkdir(exist_ok=True)
            continue
        if stat.S_ISLNK(info.st_mode):
            # An absolute target link is rooted in the sysroot, not the build host.
            link = posixpath.relpath(link_destination(relative, os.readlink(entry)), relative.parent)
            if dest.is_symlink() and os.readlink(dest) == link:
                continue
            if dest.exists() or dest.is_symlink():
                raise ValueError(f'sysroot collision: {relative}')
            dest.symlink_to(link)
        elif stat.S_ISREG(info.st_mode):
            if dest.exists() or dest.is_symlink():
                raise ValueError(f'sysroot collision: {relative}')
            shutil.copyfile(entry, dest)
            dest.chmod(stat.S_IMODE(info.st_mode) | stat.S_IWUSR)
        else:
            raise ValueError(f'unsupported sysroot entry: {relative}')


def sdk_path(sdk, name):
    relative = PurePosixPath(name)
    if relative.is_absolute() or '..' in relative.parts or not relative.parts:
        raise ValueError(f'invalid SDK-relative path: {name}')
    candidate = sdk / relative
    if not candidate.resolve(strict=True).is_relative_to(sdk):
        raise ValueError(f'SDK path escapes input: {candidate}')
    return candidate


def setup(settings, sdk, dependencies, work):
    config, profile = settings['config'], settings['profile']
    for field in ('buildSystem', 'hostTriplet', 'gccRevision', 'gateRevision', 'libDir', 'ipsArch', 'elf'):
        if config.get(field) != profile.get(field):
            raise ValueError(f'SDK {field} mismatch: expected {profile[field]!r}, got {config.get(field)!r}')
    if config['schemaVersion'] != 1 or not config['sdkId'] or not config['abiRevision']:
        raise ValueError('expected SDK schemaVersion 1 and nonempty sdkId and abiRevision')
    sdk = sdk.resolve(strict=True)
    sysroot = work / 'sysroot'
    sysroot.mkdir(parents=True)
    merge_tree(sdk_path(sdk, config['sysroot']), sysroot)
    for dep in dependencies:
        merge_tree(Path(dep, 'proto'), sysroot)
    if not profile['fixture']:
        for required in ['usr/include/stdio.h', *[entry.lstrip('/') for entry in profile['elf']['interpreters']]]:
            if not (sysroot / required).is_file():
                raise ValueError(f'missing SDK system file: {required}')

    bindir = work / 'bin'
    bindir.mkdir()
    helperdir = work / 'target-tools'
    helperdir.mkdir()
    for name, tool_name in TOOLS.items():
        tool = sdk_path(sdk, config['tools'][name])
        if not tool.is_file() or not os.access(tool, os.X_OK):
            raise ValueError(f'SDK tool is not executable: {tool}')
        wrapper = bindir / f'lumaris-{name}'
        args = [str(tool)]
        if name in ('cc', 'cxx') and not profile['fixture']:
            args += [f'--sysroot={sysroot}', f'-B{helperdir}/', f'-L{sysroot}{profile["libDir"]}']
        wrapper.write_text(f'#!{shutil.which("bash")}\nexec {shlex.join(args)} "$@"\n')
        wrapper.chmod(0o755)
        if name not in ('cc', 'cxx'):
            for alias in (tool_name, f'{profile["hostTriplet"]}-{tool_name}'):
                (helperdir / alias).symlink_to(wrapper)

    paths = [profile['libDir'] + '/pkgconfig', '/usr/share/pkgconfig']
    (work / 'pkgconfig').write_text(':'.join(str(sysroot) + path for path in paths) + '\n')


def elf_data(path, profile):
    with path.open('rb') as stream:
        header = stream.read(20)
    if header[:4] != b'\x7fELF':
        return None
    if len(header) != 20:
        raise ValueError(f'truncated ELF header: {path}')
    elf = profile['elf']
    elf_class = {1: 32, 2: 64}.get(header[4])
    endian = {1: 'little', 2: 'big'}.get(header[5], elf['endian'])
    machine = int.from_bytes(header[18:20], endian)
    if header[5] not in (1, 2) or (elf_class, endian, machine) != (elf['class'], elf['endian'], elf['machine']):
        raise ValueError(f'wrong ELF architecture: {path}: {(elf_class, endian, machine)}')
    details = run('readelf', '-W', '-l', '-d', str(path))
    match = re.search(r'Requesting program interpreter:\s*([^\]]+)\]', details)
    interpreter = match.group(1) if match else None
    if interpreter and interpreter not in elf['interpreters']:
        raise ValueError(f'wrong ELF interpreter: {path}: {interpreter}')
    needed = re.findall(r'\(NEEDED\).*?\[([^\]]+)\]', details)
    if any('/' in name for name in needed):
        raise ValueError(f'non-soname ELF dependency: {path}: {needed}')
    if not profile['fixture'] and ('libc.so.6' in needed or re.search(r'\bGLIBC_[0-9]', run('readelf', '-W', '-V', str(path)))):
        raise ValueError(f'Linux ABI dependency: {path}')
    for rpath in re.findall(r'\((?:RUNPATH|RPATH)\).*?\[([^\]]*)\]', details):
        for directory in rpath.split(':'):
            if not profile['fixture'] and directory not in (profile['libDir'], '/lib/amd64'):
                raise ValueError(f'undeclared ELF runtime path: {path}: {directory}')
    return {'interpreter': interpreter, 'needed': sorted(needed)}


def smoke(settings, out):
    profile = settings['profile']
    expected = profile['hostTriplet']
    for tool in ('lumaris-cc', 'lumaris-cxx'):
        actual = run(tool, '-dumpmachine').strip()
        if actual != expected:
            raise ValueError(f'{tool} targets {actual}, expected {expected}')
    for file in ('crt1.o', 'libgcc_s.so.1', 'libstdc++.so'):
        compiler = 'lumaris-cxx' if file == 'libstdc++.so' else 'lumaris-cc'
        located = Path(run(compiler, f'-print-file-name={file}').strip())
        if not located.is_absolute() or not located.is_file():
            raise ValueError(f'compiler cannot locate {file}: {located}')
        if not profile['fixture'] and not any(
            located.resolve().is_relative_to(Path(root).resolve())
            for root in (os.environ['sdk'], 'work/sysroot')
        ):
            raise ValueError(f'compiler locates {file} outside the SDK: {located}')
    out.mkdir()
    for tool, suffix, contents in (
        ('lumaris-cc', 'c', '#include <stdio.h>\nint main(void) {return puts("Lumaris") < 0;}\n'),
        ('lumaris-cxx', 'cc', '#include <iostream>\nint main() {std::cout << "Lumaris";}\n'),
    ):
        source = Path(f'smoke.{suffix}')
        source.write_text(contents)
        executable = out / f'smoke-{suffix}'
        subprocess.run([tool, str(source), '-o', str(executable)], check=True)
        info = elf_data(executable, profile)
        if not info or not info['interpreter'] or (not profile['fixture'] and 'libc.so.1' not in info['needed']):
            raise ValueError(f'SDK did not produce a dynamically linked target executable: {executable}')
    write_json(out / 'sdk.json', settings['config'])


def inspect(settings, recipe, out):
    profile = settings['profile']
    records, needed = [], set()
    proto = out / 'proto'
    for entry in entries(proto):
        relative = entry.relative_to(proto)
        # Capture install modes before Nix normalizes permissions in the store.
        mode = entry.lstat().st_mode
        if mode & 0o7022 and not stat.S_ISLNK(mode):
            raise ValueError(f'unsafe installed mode: {relative}')
        record = {'path': str(relative), 'mode': f'{stat.S_IMODE(mode):04o}'}
        if entry.is_symlink():
            target = os.readlink(entry)
            link_destination(relative, target)
            if '/nix/store/' in target or (target.startswith('/') and not target.startswith(('/usr/', '/lib/'))):
                raise ValueError(f'host link in prototype: {relative} -> {target}')
            record.update(type='link', target=target)
        elif entry.is_dir():
            record.update(type='dir')
        elif stat.S_ISREG(mode):
            data = entry.read_bytes()
            elf = elf_data(entry, profile)
            if not (profile['fixture'] and elf):
                for marker in (b'/nix/store/', os.environ.get('NIX_BUILD_TOP', '/build').encode() + b'/'):
                    if marker in data:
                        raise ValueError(f'build path in prototype: {relative}: {marker!r}')
            record.update(type='file', sha256=hashlib.sha256(data).hexdigest())
            if elf:
                needed.update(elf['needed'])
                record['elf'] = elf
        else:
            raise ValueError(f'unsupported installed file: {relative}')
        records.append(record)
    if not set(recipe.get('expectedNeeded', [])).issubset(needed):
        raise ValueError(f'expected dependencies not linked: {recipe["expectedNeeded"]}, only found {sorted(needed)}')
    metadata = {key: recipe[key] for key in ('name', 'version', 'fmri', 'summary')}
    config = settings['config']
    metadata.update(
        ipsArch=profile['ipsArch'], sdkId=config['sdkId'], abiRevision=config['abiRevision'],
        gccRevision=config['gccRevision'], gateRevision=config['gateRevision'], fixture=profile['fixture'],
    )
    metadata['licenses'] = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted((out / 'licenses').iterdir())}
    write_json(out / 'install-metadata.json', dict(metadata, files=records))


def bundle(packages, out):
    out.mkdir()
    for name, package in packages.items():
        (out / name).symlink_to(package)
    write_json(out / 'packages.json', sorted(packages))


def read_ips_metadata(metadata_path):
    metadata = read_json(metadata_path)
    if metadata.get('fixture'):
        raise ValueError('Linux fixture artifacts cannot be published as Lumaris IPS packages')
    return metadata


def check_ips_inputs(architecture_path, metadata_paths):
    fields = architecture_path.read_text().strip().split('\t')
    if len(fields) != 2 or fields[0] != 'variant.arch' or not fields[1]:
        raise ValueError('could not read variant.arch of the IPS reference image')
    expected_arch = fields[1]
    shared = None
    keys = ('sdkId', 'abiRevision', 'gccRevision', 'gateRevision')
    for metadata_path in metadata_paths:
        metadata = read_ips_metadata(metadata_path)
        if metadata['ipsArch'] != expected_arch:
            raise ValueError(f'{metadata_path}: expected IPS architecture {expected_arch!r}, got {metadata["ipsArch"]!r}')
        provenance = tuple(metadata[key] for key in keys)
        if not all(isinstance(value, str) and value for value in provenance):
            raise ValueError(f'{metadata_path}: missing SDK provenance')
        if shared is not None and provenance != shared:
            raise ValueError(f'{metadata_path}: SDK provenance does not match the other packages')
        shared = provenance


def ips_manifest(metadata_path, output_path):
    metadata = read_ips_metadata(metadata_path)

    def ips_quote(value):
        if not isinstance(value, str) or any(ord(char) < 32 for char in value):
            raise ValueError(f'invalid IPS value: {value!r}')
        escaped = str(value).replace('\\', '\\\\').replace('"', '\\"')
        return f'"{escaped}"'

    fmri = 'pkg://lumaris/{fmri}@{version}'.format_map(metadata)
    lines = [
        f'set name=pkg.fmri value={ips_quote(fmri)}',
        f'set name=pkg.summary value={ips_quote(metadata["summary"])}',
        f'set name=variant.arch value={ips_quote(metadata["ipsArch"])}',
    ]
    for item in metadata['files']:
        relative = PurePosixPath(item['path'])
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError(f'invalid IPS path: {relative}')
        path = ips_quote(item['path'])
        entry = metadata_path.parent / 'proto' / relative
        if item['type'] == 'dir':
            if entry.is_symlink() or not entry.is_dir():
                raise ValueError(f'prototype directory mismatch: {entry}')
            group = IPS_DIRECTORY_GROUPS.get(item['path'], 'bin')
            if relative.parts[-1] == 'pkgconfig' and relative.parts[:2] == ('usr', 'lib'):
                group = 'other'
            lines.append(f'dir path={path} owner=root group={group} mode={item["mode"]}')
        elif item['type'] == 'link':
            if not entry.is_symlink() or os.readlink(entry) != item['target']:
                raise ValueError(f'prototype symlink mismatch: {entry}')
            lines.append(f'link path={path} target={ips_quote(item["target"])}')
        elif item['type'] == 'file':
            verify_payload(entry, item['sha256'])
            lines.append(f'file path={path} owner=root group=bin mode={item["mode"]}')
        else:
            raise ValueError(f'unsupported IPS action: {item["type"]}')
    for name, digest in metadata['licenses'].items():
        if name in ('.', '..') or '/' in name:
            raise ValueError(f'invalid license name: {name}')
        verify_payload(metadata_path.parent / 'licenses' / name, digest)
        lines.append(
            f'license {ips_quote(name)} license={ips_quote(name)}'
        )
    Path(output_path).write_text('\n'.join(lines) + '\n')
    return fmri


def file_digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_payload(path, expected):
    if path.is_symlink() or not path.is_file() or file_digest(path) != expected:
        raise ValueError(f'prototype digest mismatch: {path}')


def main(operation, *args):
    if operation == 'values':
        data = read_json(args[0]).get(args[1], [])
        for value in data if isinstance(data, list) else [data]:
            sys.stdout.buffer.write(value.encode() + b'\0')
    elif operation == 'setup':
        setup(read_json(args[0]), Path(args[1]), json.loads(args[2]), Path(args[3]))
    elif operation == 'smoke':
        smoke(read_json(args[0]), Path(args[1]))
    elif operation == 'inspect':
        inspect(read_json(args[0]), read_json(args[1]), Path(args[2]))
    elif operation == 'bundle':
        bundle(json.loads(args[0]), Path(args[1]))
    elif operation == 'manifest':
        print(ips_manifest(Path(args[0]), Path(args[1])))
    elif operation == 'check-ips-inputs':
        check_ips_inputs(Path(args[0]), [Path(path) for path in args[1:]])
    elif operation == 'digests':
        root = Path(args[0])
        write_json(root / 'sha256.json', {str(path.relative_to(root)): file_digest(path) for path in entries(root) if path.is_file()})
    else:
        raise ValueError(f'unknown build operation: {operation}')


if __name__ == '__main__':
    try:
        main(*sys.argv[1:])
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f'lumaris: {error}')
