# Building v1.8.2

The v1.8.2 release combines the DLSS MFG backend, the scene feed for games
without DLSS, the built-in menu with its translations, RTX 50, RTX 30 and
experimental RTX 20 support, XeSS Multi Frame Generation (XeMFG) standalone,
through OptiScaler or as OptiScaler's DLSS Frame Generation provider, including
the XeMFG tensor-core kernels, the DLSS 5 stage and the RTX Hair conversion, in
one DLL. ProductVersion is 1.8.2; FileVersion is 1.8.2.67.

The release target is `RTXMFGUnified`, producing `Release/MFGUnlocker.dll`.
Use Windows x64, Visual Studio 2022/MSVC 14.38.33130, Windows SDK
10.0.22621.0 (including its `dxc.exe`), CMake 4.3.3, and Python 3.10 or newer.

Required external inputs:

- Streamline SDK **2.14.1**.
- Dear ImGui revision `3912b3d9a9c1b3f17431aebafd86d2f40ee6e59c`
  from ReShade 6.8.0, including its backends.
- Vulkan SDK 1.2.176.1 headers and `glslangValidator.exe`.
- Vulkan SDK 1.4.363.0 headers (the XeMFG Vulkan layer; the RTX Hair SPIR-V operand
  table is generated from its `spirv/unified1/spirv.core.grammar.json`, pinned by
  SHA-256) and its `Bin/dxc.exe` with
  `dxcompiler.dll` and `spirv-val.exe`, which compile `dlss5.cpp`'s DLSS 5 passes
  to SPIR-V for the Vulkan stage (`build.ps1 -Dlss5VulkanDxc`; all three pinned
  by SHA-256, and the generator pins every output).
- XeSS SDK **3.0.2** public headers (`inc/xess_fg`, `inc/xell`).
- CUDA Toolkit **13.2** (`nvcc` V13.2.51), for the XeMFG tensor-core kernels
  (`source/native/xess/cuda/xefg_cuda_layers.cu`). `build.ps1` defaults to
  `C:/Program Files/NVIDIA GPU Computing Toolkit/CUDA/v13.2`; pass `-CudaRoot`
  for another location. No CUDA runtime is linked or shipped: the kernels are
  embedded as one fatbin and run through the NVIDIA driver.
- The pinned XeSS Frame Generation program set: `programs/programs.tsv`
  (SHA-256 `D74BD783D29280ED372653701CE9B0395362E381FAACE1213206E0BDD9BFC9E5`)
  and the 54 DXIL programs it lists. Most are derived from Intel's XeSS SDK;
  see [NOTICE.md](NOTICE.md). They are a separately prepared build input and are
  not included in this source tree.
- The validated SM86 kernel cache, with this directory layout:

```text
native-cache/ampere_native_manifest.inc
native-cache/manifest.json
native-cache/RTX30MFG-Kernels/*.fatbin
native-cache-3109/ampere_native_manifest.inc
native-cache-3109/manifest.json
native-cache-3109/RTX30MFG-Kernels/*.fatbin
all-provider-layouts/native-cache-complete/ampere_native_manifest_additional.inc
all-provider-layouts/native-cache-complete/additional-resources.json
all-provider-layouts/native-cache-complete/RTX30MFG-Kernels/*.fatbin
```

The complete-program cache includes the DLSS Frame Generation 310.9.16 program
(additional program 10, resources 5200-5225).

Kernel caches and the XeSS program set are separately prepared build inputs. A
source checkout alone cannot reproduce the DLL without them. The build script
pins the tools, SDK headers, program set and manifests by SHA-256; CMake also
verifies every embedded kernel's and program's size and hash. No provider DLL is
modified on disk.

With those inputs available, run from the repository root, supplying their
actual paths and a fresh build directory:

```powershell
./source/native/build.ps1 `
    -StreamlineRoot 'C:/SDKs/streamline-sdk-v2.14.1' `
    -ImGuiRoot 'C:/SDKs/reshade-6.8.0/deps/imgui' `
    -NativeCacheRoot 'C:/BuildInputs/rtxmfg-sm86' `
    -XessSdkRoot 'C:/SDKs/xess-sdk-3.0.2' `
    -XessProgramsRoot 'C:/BuildInputs/xess-programs' `
    -BuildDirectory "$PWD/build/v1.8.2" `
    -EnableNgxCreateResultDiagnostics `
    -EnableSessionDiagnostics
```

This reproduces the release configuration: the built-in menu and bounded hook
installation are enabled, with the existing bounded NGX Create result log and
the session diagnostics below.
GPU fault capture, menu suppression, skipped GPU work and test fault injection
remain disabled. Do not enable those diagnostic switches for a release build.

Release, alpha and beta builds add `-EnableSessionDiagnostics`
(`MFG_UNLOCK_SESSION_DIAGNOSTICS`).
The runtime log then stamps every line with local time and opens with the
Windows build, CPU, memory, display adapters and driver versions. It logs
hook-state lines only when they change, and adds a `State` line when the
frame-generation state changes. It records first-chance faults (observed, never
handled) and unhandled exceptions with registers and an unwound stack, and
writes a minidump beside the log (`*.crash.dmp`). A `Session end` record at
process exit names the exiting thread's stack and the last state. A log that
stops without `Session end` was ended abruptly: fail-fast, TerminateProcess or
Task Manager, or a hang. If the runtime log is still held open by another
process, the session writes `<log>.<pid>.log` and says why. The switch is off by
default.

The proxy dispatchers, Vulkan shader arrays, adapted ImGui DX12 and DX11 backends, the
embedded XeSS program table, MFG Unlocker's own XeFG shaders
(`source/native/xess/port/splat_motion_aware.hlsl` and `unet_conv.hlsl`,
compiled with the Windows SDK's `dxc.exe`) and the tensor-core kernel fatbin (sm_75, sm_86, sm_89 and sm_120 SASS,
compiled by `xess/cuda/generate_cuda_layers.py` with the pinned `nvcc` in the
pinned MSVC toolset's environment) are generated in the build directory. A reused build directory keeps MFG Unlocker's
XeFG shaders and the fatbin while their sources, flags, compiler and pinned hashes are unchanged; a new one compiles them. The proxy and shader
outputs' normalized SHA-256 values must match
`source/native/generated_sha256.json`; the XeSS generators pin their own inputs
and outputs. The fixed export map is recorded in `proxy_exports.txt`; generation
does not scan DLLs on the build machine. Third-party notices, including the
XeSS program-data notice, remain embedded in the release DLL.

The scene feed's shaders (`source/native/scene_feed/shaders`) are compiled with
the Windows SDK's `fxc.exe`, and its Unity URP helper
(`source/native/scene_feed/unity`) with the .NET Framework 4 `csc.exe` that
Windows includes. Both are embedded in the DLL.

The release ZIP also holds `Only for games without DLSS\RTXMFG-Streamline`:
NVIDIA's signed `sl.interposer.dll` from the Streamline SDK 2.14.1, unmodified,
with the two licence files in `source/native/third_party/streamline`.

The Witcher 3 hair converter header is generated from
`source/native/witcher_dots/converter.hlsl` and `converter_source.h.in`.
Generated headers and runtime shader caches are not source inputs to publish.
The hair code discovery in `source/native/witcher_dots/game_discovery.cpp`
decodes instructions with the hde64 decoder bundled with MinHook in
`source/native/third_party/minhook`; it needs no additional build input.

Test projects:

- `tests/release_regression`: menu, loader, control, NVIDIA policy and provider
  gate harnesses. See its [README](tests/release_regression/README.md). They
  must load the freshly built DLL. The Vulkan cases use a real Vulkan device;
  DirectX 12 presentation cases use WARP. They exercise synthetic presentation
  and control paths, not a game's Frame Generation output.
- `tests/provider_audits`: DLSS Frame Generation provider admission audits
  (310.9.0 and 310.9.16, Preset C) against those providers, mapped without
  running provider code. Its RTX 30 audit is built only when configured with the
  same `MFG_AMPERE_*` SM86 cache arguments as the release, and checks that the
  complete 26-slot native program is selected from the embedded kernels.
- `tests/ampere_audits` and `tests/ampere_runtime`: RTX 30 font, publication,
  selection and policy checks with data-only provider images and mock CUDA calls.
  `ampere_runtime`'s CTest runs the batch, options, status, Streamline OTA and
  OptiScaler private Streamline startup checks, which need no inputs, the NVAPI
  factory-detour check, which needs
  the installed NVIDIA driver (a split driver-store `nvapi64_impl.dll`), and the
  GPU name override check, which needs an NVIDIA DXGI adapter and detours the
  real System32 `dxgi.dll` inside its own process only. Its
  flip-metering, wrapper, selection and architecture tests take real
  `sl.dlss_g.dll` wrappers and DLSS-G providers as arguments.
- `tests/blackwell_runtime`: RTX 50 identification and menu policy. Its CTest
  runs the selection, Vulkan admission, Streamline OTA, menu family and Dynamic
  MFG checks, which need no inputs, and the adapter probe, which runs the
  production RTX 50 check against the machine's NVIDIA adapters through the
  installed driver's CUDA (exit 2 without one). RTX 50 runs DLSS-G unmodified,
  so nothing here maps or patches a provider.
- `tests/xess_cuda`: the XeMFG tensor-core route against Intel's DXIL programs,
  through the production route code, on an NVIDIA RTX 20/30/40/50 GPU. Every layer
  program, padded and poisoned outputs, fuzzed and shrunken constants, and the
  fallback for incomplete recording state must be byte-identical. It needs the
  build's fatbin, libxess_fg 3.0.2's layer programs and the pinned program set.
- `tests/intel_native`: the Intel Arc native route's driver contract and XeLL
  pairing rules. It maps the Intel driver's XeFG and XeLL files and the XeSS SDK
  3.0.2 runtime without running their code; configure with `XESS_SDK_ROOT` and
  the `INTEL_*` and `XESS_*` fixture paths.
- `tests/scene_feed`: the scene feed's decisions on the CPU, and its observers,
  composer, DirectX 11 bridge and OptiScaler route on WARP devices. A test exits
  77, which counts as skipped, where WARP cannot do what it needs.
- `tests/localization`: menu translation lookup and Auto language rules,
  the shipped catalogs and whether the Windows fonts they list draw every
  character, the catalog generator's rejections, and that every catalog
  matches the sources. Configure with `IMGUI_ROOT`.

The menu catalogs in `source/native/locale` are validated and compiled in at
configure time by `source/native/generate_locale.py`; a catalog error fails the
configure. See [locale/README.md](source/native/locale/README.md).

These checks do not establish live provider execution or correct final
presentation in a game.


## Building on Linux

`tools/linux/build.sh` builds the current checkout into `build/linux/MFGUnlocker.dll` with clang-cl and lld-link
against an xwin copy of the Windows CRT and SDK. It rebuilds the versioned outputs from the checked-out source on
every run, so updating the checkout (for example to a newer upstream release) needs no version-specific inputs:

- `glslangValidator` for the overlay, Vulkan input-copy and RTX Hair SPIR-V.
- `dxc` and `spirv-val` for the DLSS 5 Vulkan SPIR-V and XeFG DXIL shaders.
- `nvcc` for the XeFG tensor-core CUDA kernels.
- `wine` running the Windows SDK `fxc.exe` for the SceneFeed DXBC shaders.
- Mono `csc` (and `mscorlib.dll`) for the SceneFeed URP assembly.

The Windows build above is untouched: `source/native/CMakeLists.txt` only takes the Linux branches when
`MFG_PREGENERATED_INPUTS` is set, and `build.ps1` never sets it. `tools/linux/build_inputs.py` points that switch at
outputs it generated from the current source for this build.

Tools on the machine: clang-cl, lld-link, llvm-rc, llvm-mt, llvm-ml, llvm-lib, CMake 3.24 or newer, Ninja, Python 3.10
or newer, the shader/CUDA/.NET/Wine tools above, and an xwin splat of the CRT and SDK in `~/.xwin` (or
`~/.cache/mfg-unlocker/xwin`). The script prints the versions it finds and does not fail on them.

Source dependencies, checked against the hashes in `source/native/build.ps1`:

| Input | Default location | Override |
| --- | --- | --- |
| Streamline SDK 2.14.1 | `~/.cache/mfg-unlocker/sdk/streamline-sdk-v2.14.1` | `MFG_STREAMLINE_ROOT` |
| XeSS SDK 3.0.2 | `~/.cache/mfg-unlocker/sdk/xess-sdk-3.0.2` | `MFG_XESS_SDK_ROOT` |
| Dear ImGui `3912b3d` | `~/.cache/mfg-unlocker/sdk/imgui` | `MFG_IMGUI_ROOT` |
| Vulkan 1.2.176 headers | `~/.cache/mfg-unlocker/sdk/vulkan-1.2.176.1` (a git checkout tagged `v1.2.176`) | `MFG_VULKAN12_HEADERS_GIT` |
| Vulkan 1.4.363 headers and SPIR-V grammar | `~/.cache/mfg-unlocker/sdk/vulkan-1.4.363.0/include` | `MFG_VULKAN14_INCLUDE` |
| Windows SDK FXC | `~/.cache/mfg-unlocker/sdk/fxc/fxc.exe` + `d3dcompiler_47.dll` | `MFG_FXC` |

The pins describe the Windows checkouts, which use CRLF. ImGui and the Vulkan headers match only after LF to CRLF, so the
script verifies them in that form and builds from a pinned CRLF copy in `~/.cache/mfg-unlocker/sdk/crlf`. The Vulkan
1.4.363 `vk_video` headers and `spirv/unified1/spirv.core.grammar.json` are not pinned by `build.ps1` (the grammar is
pinned by `source/native/CMakeLists.txt`, in its CRLF form); `tools/linux/check_sdk.py` pins them too. Compiler version
and generated-output hashes from the Windows generators are not enforced on Linux, so newer distro compilers work.

The SM86 kernel cache, XeSS program set and xvk SPIR-V program set are third-party build inputs rather than source.
`tools/linux/extract_inputs.py external` extracts only those sets from an official release DLL and caches them in
`~/.cache/mfg-unlocker/external`; it does not check a release version or zip/DLL hash. `build_inputs.py` reuses that
cache across source updates and extracts it on demand from `~/.cache/mfg-unlocker/release/v<version>/MFGUnlocker-v<version>.zip`
(version read from `source/native/single_version.rc`; override with `MFG_RELEASE_ZIP`) when the cache is empty. The cache
holds third-party payloads under their notices (see [NOTICE.md](NOTICE.md)); it stays outside the repository.

Everything else — the proxy ABI, ImGui adaptations, overlay/Vulkan/DLSS 5/XeFG shaders, XeFG CUDA fatbin, SceneFeed DXBC,
Unity URP payload — is generated from the current source into `build/linux/inputs` before CMake configures.

`tools/linux/test.sh` builds local test projects with the same toolchain and runs them under Wine in
`~/.cache/mfg-unlocker/wineprefix`. GPU tests need `MFG_TEST_GPU=1` and an available NVIDIA device; the default report
marks them not runnable.

`tools/linux/finalize_dll.py` rewrites the export directory name to `RTXMFG.dll` after linking (lld names it after the
output file) and `target_link_options` gives `MfgXeFGVkGetApi` / `MfgXeMFGProviderGetApi` their release ordinals; the
`/MERGE:.edata=.edata` keeps the export table 4-byte aligned. The build uses `/EHa` because clang-cl otherwise drops
`__try` guards around plain memory reads. Compare a build with `tools/linux/compare_dll.py <release.dll>
build/linux/MFGUnlocker.dll`; exports, imports, delay imports and resource identities are reported.

Set `MFG_CACHE`, `MFG_RELEASE_ZIP`, `MFG_INPUTS_DIR`, `MFG_EXTERNAL_INPUTS_DIR`, `MFG_BUILD_DIR`, `MFG_XWIN`,
`MFG_FXC`, `MFG_NVCC`, `MFG_DXC`, `MFG_GLSLANG_VALIDATOR`, `MFG_TEST_BUILD_DIR` or `MFG_WINEPREFIX` to move the other
paths. After a change to `tools/linux/toolchain.cmake`, delete `build/linux` and `build/linux-tests`: CMake keeps the
flags from the first configure.


## Proton nvcuda.dll patcher

MFGUnlocker's adapter verification still loads `nvcuda.dll` and needs a LUID, compute capability and
stub CUDA module entry points. Proton's stub lacks them, so `tools/linux/patch-proton-nvcuda.py` installs the
bundled lite `tools/linux/nvcuda.dll` into Proton builds and keeps the original as `nvcuda.dll.proton-stub`.
Its source is `tools/linux/nvcuda/nvcuda_min.c`; `tools/linux/nvcuda/build.sh` rebuilds the deterministic bundled DLL from it.

```sh
tools/linux/patch-proton-nvcuda.py --list
tools/linux/patch-proton-nvcuda.py --all
tools/linux/patch-proton-nvcuda.py --proton "$HOME/.local/share/Steam/compatibilitytools.d/GE-Proton11-20"
tools/linux/patch-proton-nvcuda.py --all --undo
```

Proton updates replace `nvcuda.dll`, so run `--all` again after updating. Pass `--dll PATH` to use another DLL.
