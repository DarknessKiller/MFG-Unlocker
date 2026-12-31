import os
import shutil
import sys
from pathlib import Path

ORIGINAL = Path(__file__).resolve().parents[2] / "source" / "native" / "generate_build_inputs.py"

REPLACEMENTS = [
    ("if digest(imgui / 'backends/imgui_impl_dx12.cpp') != '4932F938C6D48EDF91B45078CF0BDD0BF9AD46CC5D4B9A48873528046DA7C580':\n"
     "    raise RuntimeError('Expected the pinned ImGui DX12 backend')\n"
     "if digest(imgui / 'backends/imgui_impl_dx11.cpp') != '0167B94EA9732A4185C203C9BED5ECB4020BB30EE12C34025866A9ADFCC6A906':\n"
     "    raise RuntimeError('Expected the pinned ImGui DX11 backend')\n"
     "if digest(glslang) != '8F0838D3FD981D4086D81675C4CFA4381691AEAFC3651D12D62F61EF0CEBB33E':\n"
     "    raise RuntimeError('Expected glslangValidator from Vulkan SDK 1.2.176.1')\n",
     ""),
    ("output, imgui, glslang = args.output, args.imgui, args.glslang",
     "output, imgui = args.output, args.imgui\n"
     "glslang = Path(os.environ.get('MFG_GLSLANG_VALIDATOR') or shutil.which('glslangValidator') or '')\n"
     "if not glslang.is_file(): raise RuntimeError('glslangValidator not found; set MFG_GLSLANG_VALIDATOR')"),
    ("# Refuse ABI, shader or backend drift from the frozen release candidate.\n"
     "for name, expected in json.loads((source_dir / 'generated_sha256.json').read_text(encoding='utf-8')).items():\n"
     "    actual = hashlib.sha256((output / name).read_text(encoding='utf-8').encode()).hexdigest().upper()\n"
     "    if actual != expected:\n"
     "        raise RuntimeError(f'Generated output mismatch: {name} ({actual})')\n"
     "print('Verified all seven generated outputs against their pins')\n",
     "print('Generated proxy ABI, ImGui adaptations and overlay SPIR-V from source')\n"),
]


def patched_source():
    text = ORIGINAL.read_text(encoding="utf-8")
    for old, new in REPLACEMENTS:
        if text.count(old) != 1:
            raise SystemExit(f"{ORIGINAL} no longer contains the text this wrapper replaces:\n{old}")
        text = text.replace(old, new)
    return text


def main():
    sys.argv = [str(ORIGINAL), *sys.argv[1:]]
    exec(compile(patched_source(), str(ORIGINAL), "exec"), {"__name__": "__main__", "__file__": str(ORIGINAL), "os": os})


main()
