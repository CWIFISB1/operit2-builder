#!/usr/bin/env python3
"""Operit2 CI cache keys and verified V8 artifact transport (no source patches)."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile

TARGET = 'aarch64-linux-android'
ARTIFACTS = ('librusty_v8.a', 'src_binding.rs', 'args.gn', 'manifest.json')
SCHEMA = 'o2-v3'


def emit(name: str, value: str, destination: str = 'GITHUB_OUTPUT') -> None:
    if '\n' in value or '\r' in value:
        raise ValueError('Multiline output is not allowed')
    if os.environ.get(destination):
        with open(os.environ[destination], 'a') as output:
            output.write(f'{name}={value}\n')
    print(f'[cache] {name}={value}', flush=True)


def digest_files(root: Path, patterns: list[str]) -> str:
    paths = sorted({p for pattern in patterns for p in root.glob(pattern) if p.is_file()})
    if not paths:
        raise RuntimeError(f'Cache key has no input files: {patterns}')
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode() + b'\0')
        digest.update(path.read_bytes())
        digest.update(b'\0')
    return digest.hexdigest()[:20]


def keys(root: Path) -> None:
    sha = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()
    repo = os.environ.get('O2_SOURCE_REPO', 'CWIFISB1/Operit2')
    namespace = hashlib.sha256(repo.lower().encode()).hexdigest()[:8]
    platform = f"{os.environ.get('RUNNER_OS', 'Linux')}-{os.environ.get('RUNNER_ARCH', 'X64')}-ubuntu24"
    tools = digest_files(root, ['apps/flutter/app/.fvmrc', 'apps/flutter/app/pubspec.lock', 'plugins/**/pnpm-lock.yaml'])
    gradle = digest_files(root, ['apps/flutter/app/android/**/*.gradle*', 'apps/flutter/app/android/**/gradle.properties', 'apps/flutter/app/android/**/gradle-wrapper.properties', 'tools/android-accessibility/**/*.gradle*', 'apps/flutter/app/.fvmrc'])
    rust = digest_files(root, ['core/Cargo.lock', 'core/**/Cargo.toml', 'apps/flutter/native/operit-flutter-bridge/Cargo.lock', 'apps/flutter/native/operit-flutter-bridge/Cargo.toml', 'tools/build_scripts/cargo_build.py', 'apps/flutter/app/android/app/build.gradle.kts', 'apps/flutter/app/.fvmrc'])
    emit('source_sha', sha)
    emit('tools_key', f'{SCHEMA}-tools-{platform}-{tools}')
    for label, fingerprint in [('gradle', gradle), ('rust', rust)]:
        toolchain = os.environ.get('RUST_TOOLCHAIN_VERSION', '1.95.0') if label == 'rust' else 'java17'
        prefix = f'{SCHEMA}-{label}-{platform}-{namespace}-{toolchain}-{fingerprint}-'
        emit(f'{label}_prefix', prefix)
        emit(f'{label}_key', prefix + sha)


def module(root: Path):
    spec = importlib.util.spec_from_file_location('operit_ci_prepare_v8', root / 'tools/build_scripts/prepare_android_v8.py')
    if spec is None or spec.loader is None:
        raise RuntimeError('Cannot load the source V8 cache verifier')
    loaded = importlib.util.module_from_spec(spec)
    # Match direct script execution: upstream helpers may import sibling modules.
    import sys
    directory = str((root / 'tools/build_scripts').resolve())
    sys.path.insert(0, directory)
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.path.remove(directory)
    return loaded


def ndk(root: Path) -> None:
    sdk = (root / 'apps/flutter/app/.fvm/flutter_sdk').resolve(strict=True)
    extension = sdk / 'packages/flutter_tools/gradle/src/main/kotlin/FlutterExtension.kt'
    match = re.search(r'\bndkVersion\s*:\s*String\s*=\s*"([0-9.]+)"', extension.read_text())
    if not match:
        raise RuntimeError(f'Cannot determine Flutter NDK version from {extension}')
    version = match.group(1)
    android = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    if not android:
        raise RuntimeError('ANDROID_HOME/ANDROID_SDK_ROOT is missing')
    sdkmanager = None
    for candidate in [
        Path(android) / 'cmdline-tools/latest/bin/sdkmanager',
        Path(android) / 'cmdline-tools/bin/sdkmanager',
        Path(android) / 'tools/bin/sdkmanager',
    ]:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            sdkmanager = candidate
            break
    if sdkmanager is None:
        raise RuntimeError(f'Cannot find sdkmanager below {android}')
    subprocess.run([str(sdkmanager), f'ndk;{version}', 'cmake;3.22.1'], check=True)
    directory = Path(android) / 'ndk' / version
    if not directory.is_dir():
        raise RuntimeError(f'Android NDK was not installed: {directory}')
    for name in ['ANDROID_NDK_HOME', 'ANDROID_NDK_ROOT', 'OPERIT_ANDROID_V8_NDK']:
        emit(name, str(directory), 'GITHUB_ENV')
    emit('ndk_version', version)


def v8_context(root: Path):
    loaded = module(root)
    version = loaded.version_from_lock()
    ndk_path = os.environ.get('OPERIT_ANDROID_V8_NDK') or os.environ.get('ANDROID_NDK_HOME')
    if not ndk_path or not Path(ndk_path).is_dir():
        raise RuntimeError('The Flutter-matching Android NDK must be configured first')
    config = loaded.configuration(version, TARGET, Path(ndk_path).resolve())
    relative = Path(version) / TARGET
    directory = root / 'tools/release/work/android-v8' / relative
    return loaded, config, relative, directory


def v8_key(root: Path) -> None:
    loaded, config, relative, directory = v8_context(root)
    digest = hashlib.sha256((root / 'tools/build_scripts/prepare_android_v8.py').read_bytes())
    digest.update(json.dumps(config, sort_keys=True).encode())
    # Include compiler/toolchain identity, not unrelated app dependency changes.
    digest.update(os.environ.get('RUST_TOOLCHAIN_VERSION', '1.95.0').encode())
    fingerprint = digest.hexdigest()[:20]
    emit('v8_key', f'android-v8-v2-{fingerprint}')
    emit('v8_asset', f'android-v8-v2-{fingerprint}.tar.gz')
    emit('v8_directory', 'operit2-src/tools/release/work/android-v8/' + relative.as_posix())


def validate(root: Path) -> None:
    loaded, config, relative, directory = v8_context(root)
    if not loaded.cache_valid(directory, config):
        raise RuntimeError(f'Incomplete or incompatible V8 cache: {directory}; all four artifacts are required')
    print(f'[cache] verified V8 cache: {directory}', flush=True)


def restore(root: Path, archive: Path) -> None:
    loaded, config, relative, directory = v8_context(root)
    expected = {(relative / name).as_posix() for name in ARTIFACTS}
    with tempfile.TemporaryDirectory(prefix='o2-v8-') as work:
        work = Path(work)
        found = set()
        with tarfile.open(archive, 'r:gz') as package:
            for member in package.getmembers():
                name = PurePosixPath(member.name)
                if name.is_absolute() or '..' in name.parts or member.issym() or member.islnk():
                    raise RuntimeError('Unsafe V8 archive member: ' + member.name)
                if member.isdir():
                    continue
                normalized = name.as_posix()
                if not member.isfile() or normalized not in expected or normalized in found:
                    raise RuntimeError('Unexpected or duplicate V8 artifact: ' + member.name)
                found.add(normalized)
                output = work / normalized
                output.parent.mkdir(parents=True, exist_ok=True)
                source = package.extractfile(member)
                if source is None:
                    raise RuntimeError('Unreadable V8 artifact: ' + member.name)
                with source, output.open('wb') as dest:
                    shutil.copyfileobj(source, dest)
        if found != expected or not loaded.cache_valid(work / relative, config):
            raise RuntimeError('V8 archive has missing artifacts or fails configuration/hash/GN verification')
        directory.mkdir(parents=True, exist_ok=True)
        for name in ARTIFACTS:
            shutil.copy2(work / relative / name, directory / name)
    validate(root)


def pack(root: Path, archive: Path) -> None:
    validate(root)
    loaded, config, relative, directory = v8_context(root)
    with tarfile.open(archive, 'w:gz', compresslevel=3) as package:
        for name in ARTIFACTS:
            package.add(directory / name, arcname=(relative / name).as_posix(), recursive=False)
    print(f'[cache] complete V8 archive: {archive} ({archive.stat().st_size} bytes)', flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['keys', 'ndk', 'v8-key', 'validate-v8', 'restore-v8', 'pack-v8'])
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.command in ['restore-v8', 'pack-v8'] and args.archive is None:
        parser.error('--archive is required for archive commands')
    {'keys': lambda: keys(root), 'ndk': lambda: ndk(root), 'v8-key': lambda: v8_key(root), 'validate-v8': lambda: validate(root), 'restore-v8': lambda: restore(root, args.archive), 'pack-v8': lambda: pack(root, args.archive)}[args.command]()


if __name__ == '__main__':
    main()
