#!/usr/bin/env python3
"""Package Magisk / KernelSU / APatch module ZIPs for nftables-android16-6.12.

Produces two ZIPs (no deprecated META-INF/update-binary, no /system mount):
  1. nftables-android16-6.12-magisk-v1.1.zip          (late_start load via service.sh from $MODDIR/modules/)
  2. nftables-android16-6.12-magisk-v1.1-hotload.zip  (SKIPUNZIP=1: extracts to /data/local/tmp/nftables-android16-6.12/modules/, hot-loads on flash, and persists via service.sh)
"""
import hashlib
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'output'
MAGISK_DIR = ROOT / 'magisk'
MOD_SRC = MAGISK_DIR / 'nftables-android16-6.12'

VERSION = '1.1'
STANDARD_ZIP = MAGISK_DIR / f'nftables-android16-6.12-magisk-v{VERSION}.zip'
HOTLOAD_ZIP = MAGISK_DIR / f'nftables-android16-6.12-magisk-v{VERSION}-hotload.zip'


def parse_deps(dep_path):
    deps = {}
    for line in dep_path.read_text().splitlines():
        if not line.strip():
            continue
        mod, rest = line.split(':', 1)
        deps[Path(mod.strip()).stem] = [Path(x).stem for x in rest.split()]
    return deps


def topological_order(deps):
    order = []
    visiting = set()
    visited = set()

    def visit(module):
        if module in visiting:
            raise ValueError(f'circular module dependency at {module}')
        if module in visited:
            return
        visiting.add(module)
        for dependency in deps[module]:
            if dependency not in deps:
                raise ValueError(f'{module} depends on unbundled module {dependency}')
            visit(dependency)
        visiting.remove(module)
        visited.add(module)
        order.append(module + '.ko')

    for module in sorted(deps):
        visit(module)
    return order


def verify_module_order(order_text, deps):
    order = [line.strip() for line in order_text.splitlines() if line.strip()]
    expected = topological_order(deps)
    if order != expected:
        raise ValueError('modules.order is not the dependency-derived topological order')
    names = [Path(item).stem for item in order]
    if len(names) != len(set(names)):
        raise ValueError('modules.order contains duplicate modules')
    seen = set()
    for module in names:
        missing = [dependency for dependency in deps[module] if dependency not in seen]
        if missing:
            raise ValueError(f'{module} listed before dependencies {missing}')
        seen.add(module)
    return order


def add_bytes(zf, arcname, data, mode=0o644):
    zi = zipfile.ZipInfo(arcname, date_time=(1980, 1, 1, 0, 0, 0))
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = (mode & 0xFFFF) << 16
    zf.writestr(zi, data)


def build_zip(out_path, module_prop_bytes, customize_bytes, service_bytes, deps_bytes, order_bytes, ko_files):
    with zipfile.ZipFile(out_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        add_bytes(zf, 'module.prop', module_prop_bytes, 0o644)
        add_bytes(zf, 'customize.sh', customize_bytes, 0o755)
        add_bytes(zf, 'service.sh', service_bytes, 0o755)
        add_bytes(zf, 'modules/modules.dep', deps_bytes, 0o644)
        add_bytes(zf, 'modules/modules.order', order_bytes, 0o644)
        for ko in ko_files:
            add_bytes(zf, f'modules/{ko.name}', ko.read_bytes(), 0o644)


def main():
    dep_path = OUTPUT / 'modules.dep'
    order_path = OUTPUT / 'modules.order'
    if not dep_path.is_file():
        sys.exit(f'missing {dep_path}; run scripts/build.py first')
    if not order_path.is_file():
        sys.exit(f'missing {order_path}; run scripts/build.py first')
    deps = parse_deps(dep_path)

    ko_files = sorted(OUTPUT.glob('*.ko'))
    if {p.stem for p in ko_files} != set(deps):
        sys.exit('output/*.ko does not match output/modules.dep')

    load_sh = (ROOT / 'load.sh').read_text()
    service = (MOD_SRC / 'service.sh').read_text()
    cust_std = (MOD_SRC / 'customize.sh').read_text()
    cust_hot = (MOD_SRC / 'customize.hotload.sh').read_text()
    prop_std = (MOD_SRC / 'module.prop').read_text()

    order = verify_module_order(order_path.read_text(), deps)
    if 'modules.order' not in load_sh or 'modules.order' not in service:
        sys.exit('load.sh and service.sh must consume modules.order')

    prop_hot = (
        f'id=nftables-android16-6.12\n'
        f'name=Android 16 6.12 nftables LKM (Hot-Load)\n'
        f'version={VERSION}-hotload\n'
        f'versionCode=2\n'
        f'author=ohmylkm\n'
        f'description=Extracts all {len(ko_files)} ABI-compatible android16-6.12 modules to /data/local/tmp/nftables-android16-6.12/modules, hot-loads in dependency order on flash, and persists via late_start service.sh.\n'
    )

    deps_bytes = dep_path.read_bytes()
    build_zip(
        STANDARD_ZIP,
        prop_std.encode(),
        cust_std.encode(),
        service.encode(),
        deps_bytes,
        ('\n'.join(order) + '\n').encode(),
        ko_files,
    )
    build_zip(
        HOTLOAD_ZIP,
        prop_hot.encode(),
        cust_hot.encode(),
        service.encode(),
        deps_bytes,
        ('\n'.join(order) + '\n').encode(),
        ko_files,
    )

    for zpath in (STANDARD_ZIP, HOTLOAD_ZIP):
        with zipfile.ZipFile(zpath, 'r') as zf:
            names = zf.namelist()
            assert not any(n.startswith(('META-INF/', 'system/')) for n in names), f'unexpected META-INF/system in {zpath}'
            kos = {Path(n).stem for n in names if n.startswith('modules/') and n.endswith('.ko')}
            assert kos == set(deps), f'ko mismatch in {zpath}'
        sha = hashlib.sha256(zpath.read_bytes()).hexdigest()
        size_mb = zpath.stat().st_size / (1024 * 1024)
        print(f'OK {zpath.name}: {len(ko_files)} modules, {size_mb:.2f} MiB, sha256={sha[:16]}...')


if __name__ == '__main__':
    main()
