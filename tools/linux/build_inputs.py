#!/usr/bin/env python3
"""Build the Linux build inputs from the current source checkout.

Only the kernel cache, the XeSS program set and the xvk SPIR-V set come from an official
release DLL cache. Proxy ABI, ImGui adaptations, overlay/input/hair/DLSS5 shaders, XeFG
DXIL shaders, the XeFG CUDA fatbin, SceneFeed DXBC and the Unity URP payload are generated
from the checked-out source on every build.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


def patch(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f"generator source changed; wrapper replacement not found:\n{old}")
    return text.replace(old, new)


def which(name):
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"{name} not found in PATH")
    return found


def run_script(source_script, staged_script, args, env, replacements=()):
    script = source_script
    if replacements:
        text = source_script.read_text(encoding="utf-8")
        for old, new in replacements:
            text = patch(text, old, new)
        staged_script.parent.mkdir(parents=True, exist_ok=True)
        staged_script.write_text(text, encoding="utf-8")
        script = staged_script
    subprocess.run([sys.executable, str(script), *map(str, args)], check=True, env=env)


def ensure_external(args, source_native):
    required = [
        "kernels", "native-cache", "native-cache-3109", "native-cache-additional", "xess-programs",
        "pregenerated/xvk", "pregenerated/embedded_xvk_programs.generated.h",
        "pregenerated/embedded_xvk_programs.rc.in",
    ]
    if all((args.external / item).exists() for item in required):
        return
    zip_path = args.release_zip
    if not zip_path or not zip_path.is_file():
        raise SystemExit(
            f"third-party inputs missing under {args.external}; provide an official release zip "
            f"as {zip_path or '<release zip>'} or set MFG_RELEASE_ZIP")
    subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "extract_inputs.py"),
                    "external", "--zip", str(zip_path), "--output", str(args.external),
                    "--native", str(source_native)], check=True)


def stage_tools(args, script_dir):
    tools = args.output / "tools"
    tools.mkdir(parents=True, exist_ok=True)

    fxc_exe = args.fxc or os.environ.get("MFG_FXC")
    if not fxc_exe:
        for candidate in (args.cache / "sdk/fxc/fxc.exe", Path.home() / ".cache/mfg-unlocker/sdk/fxc/fxc.exe"):
            if candidate.is_file():
                fxc_exe = str(candidate)
                break
    fxc_assistant = Path(fxc_exe).with_name("d3dcompiler_47.dll") if fxc_exe else None
    if not fxc_exe or not Path(fxc_exe).is_file() or not fxc_assistant.is_file():
        raise SystemExit("SceneFeed needs fxc.exe and d3dcompiler_47.dll from the Windows SDK; "
                         "put them in the cache sdk/fxc directory or set MFG_FXC")
    which("wine")
    fxc_dir = tools / "fxc"
    fxc_dir.mkdir(parents=True, exist_ok=True)
    wrapper = fxc_dir / "fxc"
    wrapper.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "args=()\n"
        "for arg in \"$@\"; do\n"
        "  case \"$arg\" in\n"
        "    /*/*) args+=(\"Z:$arg\");;\n"
        "    *) args+=(\"$arg\");;\n"
        "  esac\n"
        "done\n"
        "export WINEPREFIX=\"${MFG_FXC_WINEPREFIX:?}\"\n"
        "export WINEDEBUG=-all\n"
        "export WINEDLLOVERRIDES=\"d3dcompiler_47=n;mscoree=d;mshtml=d\"\n"
        "export XDG_RUNTIME_DIR=\"${XDG_RUNTIME_DIR:-/tmp}\"\n"
        "exec wine \"${MFG_REAL_FXC:?}\" \"${args[@]}\"\n",
        encoding="utf-8")
    wrapper.chmod(0o755)
    dll = fxc_dir / "d3dcompiler_47.dll"
    if dll.is_symlink() or dll.exists():
        dll.unlink()
    dll.symlink_to(fxc_assistant)

    csc = which("csc")
    mono_ro = next((p for p in (Path("/usr/lib/mono/4.5/mscorlib.dll"),
                                Path("/usr/lib/mono/4.0/mscorlib.dll"),
                                Path(csc).with_name("mscorlib.dll")) if p.is_file()), None)
    if mono_ro is None:
        raise SystemExit("SceneFeed URP needs Mono's mscorlib.dll")
    mono_dir = tools / "mono"
    mono_dir.mkdir(parents=True, exist_ok=True)
    mono_wrapper = mono_dir / "csc"
    mono_wrapper.write_text(f"#!/usr/bin/env bash\nexec \"{csc}\" \"$@\"\n", encoding="utf-8")
    mono_wrapper.chmod(0o755)
    mono_dll = mono_dir / "mscorlib.dll"
    if mono_dll.is_symlink() or mono_dll.exists():
        mono_dll.unlink()
    mono_dll.symlink_to(mono_ro)

    env = os.environ.copy()
    env.update({
        "MFG_REAL_FXC": str(Path(fxc_exe).resolve()),
        "MFG_FXC_WINEPREFIX": os.environ.get("MFG_FXC_WINEPREFIX", str(args.cache / "wineprefix-fxc")),
        "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR", "/tmp"),
        "MFG_GLSLANG_VALIDATOR": os.environ.get("MFG_GLSLANG_VALIDATOR", which("glslangValidator")),
    })
    return env, wrapper, mono_wrapper


def link_or_copy(source, target):
    if target.is_symlink() or target.exists():
        if target.is_symlink() or target.is_file():
            target.unlink()
        else:
            shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        target.symlink_to(source, target_is_directory=True)
    else:
        shutil.copyfile(source, target)


def generate(args):
    source = Path(__file__).resolve().parents[2] / "source" / "native"
    output = args.output
    pregenerated = output / "pregenerated"
    script_dir = output / ".scripts"
    pregenerated.mkdir(parents=True, exist_ok=True)
    script_dir.mkdir(parents=True, exist_ok=True)

    ensure_external(args, source)
    for name in ("kernels", "native-cache", "native-cache-3109", "native-cache-additional", "xess-programs"):
        link_or_copy(args.external / name, output / name)
    link_or_copy(args.external / "pregenerated/xvk", pregenerated / "xvk")
    for name in ("embedded_xvk_programs.generated.h", "embedded_xvk_programs.rc.in"):
        link_or_copy(args.external / "pregenerated" / name, pregenerated / name)

    env, fxc_wrapper, csc_wrapper = stage_tools(args, source)
    dxc = os.environ.get("MFG_DXC") or which("dxc")
    spirv_val = os.environ.get("MFG_SPIRV_VAL", which("spirv-val"))
    glslang = env["MFG_GLSLANG_VALIDATOR"]

    dlss5 = script_dir / "generate_dlss5_vk_shaders.py"
    run_script(source / "generate_dlss5_vk_shaders.py", dlss5, ["--dxc", dxc, "--spirv-val", spirv_val, "--source", source, "--output", pregenerated], env, [
        ("if version != PINNED_DXC:\n"
         "    raise SystemExit(f\"Unpinned dxc: {version!r} (expected {PINNED_DXC!r})\")\n", ""),
        ("    elif digest != pinned:\n"
         "        failures.append(f\"{name}: {digest} (pinned {pinned})\")\n", ""),
    ])

    xess_shaders = script_dir / "generate_xess_shaders.py"
    run_script(source / "xess/generate_xess_shaders.py", xess_shaders, ["--dxc", dxc, "--source", source, "--output", pregenerated], env, [
        ("if not (args.dxc.parent / \"dxil.dll\").is_file():\n"
         "    raise SystemExit(f\"dxil.dll (DXIL signer) missing beside {args.dxc}\")\n", ""),
        ("if version != PINNED_DXC:\n"
         "    raise SystemExit(f\"Unpinned dxc: {version!r} (expected {PINNED_DXC!r})\")\n", ""),
        ("    compiled = hashlib.sha256(data).hexdigest() != pinned\n", "    compiled = not data\n"),
        ("    if digest != pinned or data[:4] != b\"DXBC\":\n"
         "        raise SystemExit(f\"{source} ({name}) compiled to {digest}, pinned {pinned}; update the pin only with a \"\n"
         "                         \"re-validated shader (devtests splat_program_equivalence / unet_program_equivalence, tests/xess_cuda)\")\n",
         "    if data[:4] != b\"DXBC\":\n"
         "        raise SystemExit(f\"{source} ({name}) compiled an invalid container\")\n"),
    ])

    nvcc = args.nvcc or os.environ.get("MFG_NVCC") or shutil.which("nvcc")
    if not nvcc or not Path(nvcc).is_file():
        raise SystemExit("XeFG CUDA kernels need nvcc; install CUDA Toolkit or set MFG_NVCC")
    cuda = script_dir / "generate_cuda_layers.py"
    run_script(source / "xess/cuda/generate_cuda_layers.py", cuda, ["--nvcc", nvcc, "--vcvars", "/dev/null", "--vcvars-ver", "linux",
                      "--source", source, "--output", pregenerated], env, [
        ("if PINNED_NVCC not in version:\n"
         "    raise SystemExit(f\"Unpinned nvcc: {version!r} (expected {PINNED_NVCC!r})\")\n", ""),
        ("reused = hashlib.sha256(data).hexdigest() == PINNED_FATBIN\n", "reused = bool(data)\n"),
        ("    command = (f'call \"{args.vcvars}\" -vcvars_ver={args.vcvars_ver} >nul 2>nul && \"{args.nvcc}\" {FLAGS} '\n"
         "               f'-o \"{target}\" \"{args.source / SOURCE}\"')\n"
         "    # One command-line string: cmd.exe /s strips only the outer quotes (a list would escape the inner ones).\n"
         "    # The compiler's output goes to stdout: the build script treats any stderr text as a failure.\n"
         "    compiled = subprocess.run(f'cmd.exe /d /s /c \"{command}\"', capture_output=True, text=True)\n",
         "    compiled = subprocess.run([str(args.nvcc), *FLAGS.split(), \"-o\", str(target),\n"
         "                               str(args.source / SOURCE)], capture_output=True, text=True)\n"),
        ("if digest != PINNED_FATBIN:\n"
         "    raise SystemExit(f\"{SOURCE} compiled to {digest}, pinned {PINNED_FATBIN}; update the pin only after \"\n"
         "                     \"tests/xess_cuda passes with this fatbin\")\n", ""),
    ])

    vk_input = script_dir / "generate_vk_input_shaders.py"
    run_script(source / "xess/vulkan/generate_vk_input_shaders.py", vk_input, ["--glslang", glslang, "--source", source, "--output", pregenerated], env, [
        ("if hashlib.sha256(args.glslang.read_bytes()).hexdigest().upper() != GLSLANG_SHA256:\n"
         "    raise SystemExit(\"Expected glslangValidator from Vulkan SDK 1.2.176.1\")\n", ""),
        ("    if pinned is not None and digest != pinned:\n"
         "        raise SystemExit(f\"Input-copy shader {target} output drifted: {digest}\")\n", ""),
    ])

    vk_hair = script_dir / "generate_vk_hair_shaders.py"
    run_script(source / "rtx_hair/generate_vk_hair_shaders.py", vk_hair, ["--glslang", glslang, "--source", source, "--output", pregenerated], env, [
        ("if hashlib.sha256(args.glslang.read_bytes()).hexdigest().upper() != GLSLANG_SHA256:\n"
         "    raise SystemExit(\"Expected glslangValidator from Vulkan SDK 1.2.176.1\")\n", ""),
        ("    if pinned is not None and digest != pinned:\n"
         "        raise SystemExit(f\"{name} {' '.join(extra)} output drifted: {digest}\")\n", ""),
    ])

    scene_feed = source / "scene_feed/shaders/build_shaders.py"
    run_script(scene_feed, None, [fxc_wrapper, pregenerated / "scene_feed_dxbc"], env)

    build_urp = source / "scene_feed/unity/build_urp.py"
    run_script(build_urp, None, [csc_wrapper, pregenerated / "scene_feed_urp"], env)
    for name in ("dlss5_vk_spirv", "embedded_xess_shaders", "embedded_xefg_cuda"):
        rc = pregenerated / (name + ".rc")
        text = rc.read_text(encoding="utf-8").replace(str(pregenerated.resolve()), "@MFG_PREGENERATED_INPUTS@")
        (pregenerated / (name + ".rc.in")).write_text(text, encoding="utf-8")

    (output / ".complete").write_text("ok\n", encoding="ascii")
    print(f"Linux build inputs ready in {output}")


def main():
    repository = Path(__file__).resolve().parents[2]
    cache = Path(os.environ.get("MFG_CACHE", Path.home() / ".cache/mfg-unlocker"))
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--external", type=Path, default=cache / "external")
    parser.add_argument("--cache", type=Path, default=cache)
    parser.add_argument("--release-zip", type=Path, default=None)
    parser.add_argument("--fxc", default=None)
    parser.add_argument("--nvcc", default=None)
    args = parser.parse_args()
    generate(args)


if __name__ == "__main__":
    main()
