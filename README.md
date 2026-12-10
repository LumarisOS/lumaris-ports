# Lumaris Ports

Lumaris Ports builds user-space software for LumarisOS with Nix and prepares it for delivery through IPS. Nix stages each package in a separate install tree (a *prototype*); LumarisOS/pkg5 turns those trees into an IPS archive on a separate worker.

The initial `base-system` bundle contains GNU Hello 2.12.2, zlib 1.4, and xz 5.8.4. It is not a bootable root filesystem and does not build Gate, GCC, EDK2, or pkg5. The separate `zlib-consumer` target verifies downstream linkage and is not part of the bundle. See the [design and roadmap (Chinese)](lumaris_ports.md) for planned work.

## Verify the Build Pipeline

On an x86_64 Linux host with Nix 2.28.5 or a compatible version, enable the `nix-command` and `flakes` experimental features. Run the following from the repository root:

```sh
nix flake check path:.
```

The explicit `path:.` flake reference includes untracked recipes. Keep the SDK and secrets outside the checkout so they are not copied into the Nix store.

The `linux-fixture` check uses pinned Linux tools to build the actual package sources. It checks C and C++ compilation, Hello's output, an xz compression round trip, and a program dynamically linked against the staged zlib. It also runs tests for sysroot conflicts and IPS metadata. This check does not validate the Lumaris ABI, and its outputs cannot be published as Lumaris IPS packages.

## Build with the Lumaris SDK

Prepare a relocatable **Linux x86_64 to Lumaris x86_64** SDK outside the checkout. The GCC source tree in `../gcc` is not an SDK. Use the GCC and Gate revisions pinned in [the x86_64 profile](toolchains/x86_64.nix). The SDK must provide:

- Installed GCC, G++, matching GNU binutils, and the Linux runtime dependencies needed to run those tools inside the Nix sandbox.
- A target sysroot with headers, C runtime startup objects (CRT), libc, the runtime linker, and GCC runtime libraries. Do not include development files supplied by the zlib or xz recipes; duplicate files cause the sysroot merge to fail.
- An `sdk.json` following [the sample configuration](toolchains/sdk.example.json), with SDK-relative tool and sysroot paths. Tool paths must resolve inside the SDK. Absolute symlinks within the target sysroot are interpreted relative to the target root.

```sh
SDK=/absolute/path/to/lumaris-sdk
nix build path:.#sdk-check --override-input sdk "path:$SDK" --no-write-lock-file
nix build path:.#base-system --override-input sdk "path:$SDK" --no-write-lock-file -o result-base
nix build path:.#zlib-consumer --override-input sdk "path:$SDK" --no-write-lock-file -o result-consumer
```

Keep the Nix sandbox enabled for target builds. Package builds depend on `sdk-check`, which compiles and links C and C++ smoke programs and checks the target triplet, runtime objects, and ELF interpreter. Each `result-base/<name>/` contains `proto/`, `licenses/`, and `install-metadata.json`. For release builds, pin the SDK by content hash rather than relying on a mutable local directory.

The x86_64 profile still needs validation with a real Lumaris SDK. Native Nix builds, other target architectures, and end-to-end IPS installation on Lumaris have not been validated.

## Create an IPS Archive

Use a compatible Lumaris or illumos worker with Bash, Python 3.11 or later, and the installed `pkg`, `pkgdepend`, `pkglint`, `pkgrepo`, `pkgsend`, and `pkgrecv` commands in one directory. Use LumarisOS/pkg5 revision `e4532e5928eff3fbd9f7079318ed64c1c9eafc51`; the `../pkg5` source checkout is not a substitute for the installed commands.

Prepare a separate, version-pinned IPS reference image with the target ABI and the required base packages installed. Transfer each complete package directory to the worker, copying the directories that the Nix bundle links to and preserving the symlinks inside each `proto/` tree. Run from the Ports checkout and choose an output directory that does not already exist:

```sh
bash ips/package.sh /absolute/pkg5/bin /absolute/reference-image ./ips-out \
  ./result-base/hello ./result-base/zlib ./result-base/xz
```

The worker checks the prototypes' architecture against the reference image and requires all prototypes to report the same SDK provenance. It resolves dependencies across the full package set and the reference image, then lints the resolved manifests. If those checks pass, it publishes to a temporary local repository and exports `ips-out/package.p5p`, intermediate manifests, the reference architecture and package list, and SHA-256 digests. It does not modify the reference image or publish to a remote repository.

For release acceptance, install the archive into a separate clean target image and verify Hello, an xz compression round trip, and the zlib consumer on the target. The consumer is a test artifact, not a package in the archive.

## Add a Package Recipe

Add a recipe under `pkgs/` and register it in `lib/package-set.nix`. Pin the source and its hash, select a build backend, and declare patches in application order, license files, and required installed files. Use `buildInputs` for target dependencies. The builder merges their prototypes into a private sysroot and restricts `pkgconf` to that sysroot.

The local zlib 1.4 patch selects the GNU linker shared-library rules when `CHOST` is a full Solaris target triplet. It has not been submitted upstream. The xz recipe omits helper scripts that depend on target shell utilities.
