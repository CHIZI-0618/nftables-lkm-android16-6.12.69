# nftables-android16-6.12

Out-of-tree `nf_tables` + `nf_flow_table` + `nft_gki_shim` LKM set built against Ylarod's `android16-6.12` DDK (`/opt/ddk/kdir/android16-6.12`, `clang-r536225`) without modifying `/opt/ddk`, adapted for stock Google-signed Android 16 6.12 GKI kernels (`CONFIG_TRIM_UNUSED_KSYMS=y`, `CONFIG_CFI_CLANG=y`, `CONFIG_MODVERSIONS=y`, `CONFIG_EXTENDED_MODVERSIONS=y`, `CONFIG_ARM64_4K_PAGES=y`, `CONFIG_LTO_NONE=y`).

## Target Device Extraction (`boot.img` -> `inputs/`)

Place the device's original `boot.img` at the repository root and extract the real kernel tables:

```bash
python3 scripts/extract_boot.py
```

This extracts (all gitignored under `inputs/`):
- `inputs/boot-image/Image`: raw ARM64 kernel image
- `inputs/target.config`: live kernel `.config` from `IKCONFIG`
- `inputs/boot-image/target.btf`: embedded `vmlinux` BTF
- `inputs/boot-image/target.kallsyms`: full kernel symbol table (132,200 symbols on `6.12.69-android16-6-g5fd39602326e-ab16372235-4k`)
- `inputs/Module.symvers`: real exported `__ksymtab`/`__kcrctab` table (9,933 symbols under `CONFIG_TRIM_UNUSED_KSYMS=y`)

## Modules (22 in real-target mode)

- GKI trimmed-ksymtab shim (loads first): `nft_gki_shim.ko` — resolves the 84 trimmed host symbols present in `vmlinux` kallsyms (83 functions + `audit_enabled`) via kprobe-located `kallsyms_lookup_name` and exports KCFI-matching typed wrappers (`84/84` outgoing KCFI typeids statically verified bit-for-bit against `Image[fn-4]`).
- Core: `nf_tables.ko` (`NF_TABLES_INET`, `NF_TABLES_IPV4`, `NF_TABLES_IPV6`, `NF_TABLES_ARP`, `NF_TABLES_NETDEV`)
- Match / action / NAT: `nft_ct`, `nft_nat`, `nft_chain_nat`, `nft_masq`, `nft_limit`, `nft_redir`, `nft_log`, `nft_fib`, `nft_fib_ipv4`, `nft_fib_ipv6`, `nft_fib_inet`, `nft_reject`, `nft_reject_ipv4`, `nft_reject_ipv6`, `nft_reject_inet`
- Flow offload: `nf_flow_table`, `nf_flow_table_inet`, `nft_flow_offload`
- Transparent proxy / socket: `nft_tproxy`, `nft_socket`

### Why `NF_TABLES_BRIDGE` is excluded

The Android 16 6.12 GKI kernel has `CONFIG_NETFILTER_FAMILY_BRIDGE` disabled (`struct netns_nf` has no `hooks_bridge[]`, and `nf_hook_entry_head()` has no `NFPROTO_BRIDGE` branch).

## Host ABI Preservation (4 patches)

1. `0001-preserve-struct-net-move-nft-state-to-pernet.patch`: removes `struct netns_nftables nft` from `struct net`, moves `gencursor` and `base_seq` into `struct nftables_pernet`, and exports `nf_tables_net_id`.
2. `0002-nft-chain-nat-inet-family-ops-adapter.patch`: replaces missing host symbols `nf_nat_inet_register_fn` / `nf_nat_inet_unregister_fn` with dual IPv4 + IPv6 registration backed by `chain_alloc_size` in `nft_chain_type`.
3. `0003-flowtable-private-pernet-host-abi.patch`: removes `struct netns_ft ft` from `struct net` and `offload_timeout` from `struct nf_tcp_net` / `struct nf_udp_net`, moving them into private pernet storage (`nf_flow_table_net_id`).
4. `0004-audit-enabled-indirect-for-gki-shim.patch`: redirects `audit_enabled` in `include/linux/audit.h` through `(*nft_gki_audit_enabled_ptr)` exported by `nft_gki_shim.ko`.

## Build, Verify, Package

```bash
python3 scripts/extract_boot.py
JOBS=8 python3 scripts/build.py
python3 scripts/verify.py
python3 scripts/package.py
```

## Magisk / KernelSU / APatch ZIPs (no `META-INF`, no `/system` overlay)

- `magisk/nftables-android16-6.12-magisk-v1.0.zip`: stores 22 `.ko` under `$MODDIR/modules/` and loads in topological dependency order at `post-fs-data` on boot.
- `magisk/nftables-android16-6.12-magisk-v1.0-hotload.zip`: `SKIPUNZIP=1`, extracts 22 `.ko` directly to `/data/local/tmp/nftables-android16-6.12/modules/`, hot-loads in-place in topological dependency order during `customize.sh` (`BOOTMODE=true`), and persists at `post-fs-data` on reboot.

## GitHub Actions Artifacts

The repository tracks the device `boot.img` as the input needed for the real-target build. The workflow follows the upstream `extract_boot.py` → `build.py` → `verify.py` → `package.py` flow, fails instead of falling back to DDK-only mode, and checks that all 22 real-target modules pass verification before packaging. It publishes two ZIP files in one Actions artifact:

- `nftables-android16-6.12-diagnostics.zip`: compiled `.ko` files and `modules.dep` from `output/`, verification reports, the build log, and the target config/symbol-version/summary inputs useful for diagnosis. It excludes `boot.img` and the extracted kernel image, kallsyms, and BTF payloads.
- `nftables-android16-6.12-magisk-modules.zip`: an outer ZIP containing the two installable Magisk ZIPs listed above, unchanged.

If the image or extraction fails, the workflow still uploads the diagnostics produced so far. The boot image is used only as a build input and is not copied into the published artifacts; extracted kernel payloads are also excluded from diagnostics.

## Linux ARM64 `nft` Userspace Binary

The same workflow has an independent native `ubuntu-24.04-arm` job that builds upstream nftables v1.1.7 for **Linux ARM64 with glibc**, dynamically linked. It builds the required libnftnl v1.3.2 from its upstream tag and verifies that this exact library is used at link time. The uploaded `nft-userspace-linux-arm64-*` artifact contains `nftables-1.1.7-linux-arm64.tar.gz`, including `nft`, its `libnftables` and `libnftnl` shared libraries, build metadata, license files, and runtime dependency report. This is a standard Linux binary, not an Android/Bionic or Termux binary; glibc and the remaining system runtime libraries must be available on the target Linux system.

## Runtime Requirements

- Target kernel must match the extracted `boot.img` ABI (`6.12.69-android16-6-g5fd39602326e-ab16372235-4k`, 4K pages, `CONFIG_KPROBES=y`, `CONFIG_MODULE_SIG_FORCE=n`, `module_layout` CRC `0x797f2b3e`).
- Static verification checks all 15 host struct layouts against `target.btf`, all 22 split `.BTF` sections against `target.btf`, all modversion CRCs against real `inputs/Module.symvers`, all 84/84 `nft_gki_shim.ko` outgoing KCFI typeids + host callback KCFI typeids against `Image[fn-4]`, and zero collisions with `protected_symbol_exports[]`.
