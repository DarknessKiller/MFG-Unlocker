"""Extract the third-party input sets that cannot be built from this source tree.

The SM86 kernel cache, the XeSS Frame Generation DXIL programs and the XeMFG Vulkan SPIR-V
programs are separate provider build inputs. A release DLL embeds them, so this script pulls
only those sets out of an official release zip. The result is version-independent cache data;
tools/linux/build_inputs.py rebuilds everything else from the checked-out source.
"""
import argparse
import ast
import collections
import hashlib
import json
import lzma
import struct
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pe_image import PE

RELEASE_DLL_NAME = "MFGUnlocker.dll"
PLACEHOLDER = "@MFG_PREGENERATED_INPUTS@"
UPPER_SHA = rb"[0-9A-F]{64}"
LOWER_SHA = rb"[0-9a-f]{64}"
FIRST_KERNEL_ID = 4000
FIRST_ADDITIONAL_ID = 4200
FIRST_XESS_PROGRAM_ID = 7000
XESS_PROGRAM_IDS = 30
XESS_MANIFEST_ID = 7030
FIRST_XVK_ID = 7400
XVK_BINDING_STRIDE = 4
XVK_ROW_FORMAT = "<QIIQIIII"
XVK_ROW_SIZE = struct.calcsize(XVK_ROW_FORMAT)
NATIVE_PROGRAM_FORMAT = "<QQQQI"
NATIVE_PROGRAM_COUNT = 13
ENTRY_SIZE = 24
CONTRACT_FORMAT = "<QI3IIIIIQI"
CONTRACT_SIZE = 56
PACKED_RESOURCE_IDS = ()
PACKED_ITEM_FORMAT = "<III"
PACKED_ITEM_SIZE = struct.calcsize(PACKED_ITEM_FORMAT)

Contract = collections.namedtuple("Contract", "name parameters threads shared registers abi flags metadata count")


class InputError(Exception):
    pass


def reject(path, reason):
    raise InputError(f"{path}: {reason}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_bytes(root, relative, data):
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def write_text(root, relative, text):
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def xvk_manifest(native):
    tree = ast.parse((native / "xess/vulkan/generate_xvk_programs.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "MANIFEST_SHA256":
            return ast.literal_eval(node.value)
    raise InputError("generate_xvk_programs.py: MANIFEST_SHA256 not found")


def read_release_dll(zip_path):
    if not zip_path.is_file():
        reject(zip_path, "release zip not found")
    with zipfile.ZipFile(zip_path) as archive:
        if RELEASE_DLL_NAME not in archive.namelist():
            reject(zip_path, f"has no {RELEASE_DLL_NAME}")
        return archive.read(RELEASE_DLL_NAME)


def rdata_offsets(pe):
    section = pe.section(".rdata")
    return range(section.raw_offset, section.raw_offset + section.raw_size - 64, 8)


def read_kernel_rows(pe, start):
    rows = []
    while True:
        pointer, identifier = struct.unpack_from("<QI", pe.data, start + 16 * len(rows))
        sha = pe.hex_string_at_va(pointer, UPPER_SHA)
        if sha is None:
            return rows
        rows.append((sha, identifier))


def find_kernel_table(pe):
    for start in rdata_offsets(pe):
        pointer, identifier = struct.unpack_from("<QI", pe.data, start)
        if identifier == FIRST_KERNEL_ID and pe.hex_string_at_va(pointer, UPPER_SHA):
            return read_kernel_rows(pe, start)
    reject(RELEASE_DLL_NAME, "kKernelResources table not found")


def read_entries(pe, address, count):
    start = pe.va_to_offset(address)
    if start is None:
        return None
    entries = []
    for index in range(count):
        ptx, fatbin, size = struct.unpack_from("<QQI", pe.data, start + ENTRY_SIZE * index)
        ptx_sha = pe.hex_string_at_va(ptx, UPPER_SHA)
        fatbin_sha = pe.hex_string_at_va(fatbin, UPPER_SHA)
        if not ptx_sha or not fatbin_sha:
            return None
        entries.append((ptx_sha, fatbin_sha, size))
    return entries


def read_contracts(pe, address, count):
    start = pe.va_to_offset(address)
    if start is None:
        return None
    contracts = []
    for index in range(count):
        fields = struct.unpack_from(CONTRACT_FORMAT, pe.data, start + CONTRACT_SIZE * index)
        name = pe.string_at_va(fields[0])
        metadata = pe.hex_string_at_va(fields[9], UPPER_SHA)
        if not name or not metadata:
            return None
        contracts.append(Contract(name.decode(), fields[1], fields[2:5], *fields[5:9], metadata, fields[10]))
    return contracts


def find_native_programs(pe):
    programs = []
    for start in rdata_offsets(pe):
        entries_at, entry_count, contracts_at, contract_count, first = struct.unpack_from(
            NATIVE_PROGRAM_FORMAT, pe.data, start)
        if not (20 <= entry_count <= 38 and 3900 < first < 8000 and contract_count == entry_count):
            continue
        entries = read_entries(pe, entries_at, entry_count)
        contracts = read_contracts(pe, contracts_at, contract_count) if entries else None
        if entries and contracts:
            programs.append({"first": first, "entries": entries, "contracts": contracts})
    if len(programs) != NATIVE_PROGRAM_COUNT:
        reject(RELEASE_DLL_NAME, f"found {len(programs)} native program tables, expected {NATIVE_PROGRAM_COUNT}")
    return sorted(programs, key=lambda program: program["first"])


def format_entries(name, entries):
    rows = ",\n".join(f'    {{"{ptx}", "{fatbin}", {size}u}}' for ptx, fatbin, size in entries)
    return f"constexpr std::array<Entry, {len(entries)}> {name}{{{{\n{rows}\n}}}};\n"


def format_contract(contract):
    x, y, z = contract.threads
    return (f'    {{"{contract.name}", {contract.parameters}u, {{{x}u, {y}u, {z}u}}, {contract.shared}u, '
            f'{contract.registers}u, {contract.abi}u, {contract.flags}u, "{contract.metadata}", {contract.count}u}}')


def format_contracts(name, contracts):
    rows = ",\n".join(format_contract(contract) for contract in contracts)
    return f"constexpr std::array<NativeContract, {len(contracts)}> {name}{{{{\n{rows}\n}}}};\n"


def format_single_manifest(program):
    return (format_entries("kNativeManifest", program["entries"])
            + format_contracts("kNativeContracts", program["contracts"])
            + "#define MFG_AMPERE_NATIVE_MANIFEST_HAS_CONTRACTS\n")


def format_additional_manifest(programs):
    text = ""
    for index, program in enumerate(programs):
        text += format_entries(f"kAdditional{index}Entries", program["entries"])
        text += format_contracts(f"kAdditional{index}Contracts", program["contracts"])
    rows = ",\n".join(f"    {{kAdditional{index}Entries, kAdditional{index}Contracts, {program['first']}}}"
                      for index, program in enumerate(programs))
    return text + f"constexpr NativeProgram kAdditionalNativePrograms[]{{\n{rows}\n}};\n"


def additional_resources(programs, manifest_text):
    resources = [{"id": program["first"] + index, "sha256": fatbin, "bytes": size}
                 for program in programs for index, (_, fatbin, size) in enumerate(program["entries"])]
    return json.dumps({"schema": 1, "manifest_sha256": digest(manifest_text.encode()).upper(),
                       "resources": resources}, indent=1) + "\n"


def embed_order(single_manifests, resources):
    assigned = []
    ordered = [fatbin for program in single_manifests for _, fatbin, _ in program["entries"]]
    ordered += [resource["sha256"] for resource in resources]
    for sha in ordered:
        if sha not in assigned:
            assigned.append(sha)
    return [(sha, FIRST_KERNEL_ID + index) for index, sha in enumerate(assigned)]


def read_xvk_rows(pe, start):
    rows = []
    while True:
        key, resource, _, spirv, size, push, first, count = struct.unpack_from(
            XVK_ROW_FORMAT, pe.data, start + XVK_ROW_SIZE * len(rows))
        key_sha = pe.hex_string_at_va(key, LOWER_SHA)
        spirv_sha = pe.hex_string_at_va(spirv, LOWER_SHA)
        if not (key_sha and spirv_sha and FIRST_XVK_ID <= resource < FIRST_XVK_ID + 200):
            return rows
        rows.append((key_sha, resource, spirv_sha, size, push, first, count))


def read_xvk_bindings(pe, table_start, rows):
    total = rows[-1][5] + rows[-1][6]
    at = table_start - XVK_BINDING_STRIDE * total
    return [struct.unpack_from("<HH", pe.data, at + XVK_BINDING_STRIDE * index) for index in range(total)]


def find_xvk_table(pe):
    for start in rdata_offsets(pe):
        pointer, identifier = struct.unpack_from("<QI", pe.data, start)
        if identifier == FIRST_XVK_ID and pe.hex_string_at_va(pointer, LOWER_SHA):
            rows = read_xvk_rows(pe, start)
            return rows, read_xvk_bindings(pe, start, rows)
    reject(RELEASE_DLL_NAME, "xvk program table not found")


def format_xvk_header(manifest, rows, bindings):
    lines = ["#pragma once", '#include "xvk_embedded.h"', "namespace xvk::embedded {",
             f'inline constexpr char manifestSha256[] = "{manifest}";', "inline constexpr BindingRow bindings[] = {"]
    lines += [f"    {{{binding}, {kind}}}," for binding, kind in bindings]
    lines += ["};", "inline constexpr ProgramAsset programs[] = {"]
    lines += [f'    {{"{key}", {resource}, "{spirv}", {size}, {push}, {first}, {count}}},'
              for key, resource, spirv, size, push, first, count in rows]
    return "\n".join(lines + ["};", "}"]) + "\n"


def resource_script(entries):
    lines = ["#include <windows.h>", "LANGUAGE LANG_NEUTRAL, SUBLANG_NEUTRAL"]
    lines += [f'{identifier} RCDATA "{PLACEHOLDER}/{relative}"' for identifier, relative in entries]
    return "\n".join(lines) + "\n"


def collect_rcdata(pe):
    rcdata = {}
    for kind, identifier, _, data in pe.resources():
        if kind != 10:
            continue
        if identifier not in PACKED_RESOURCE_IDS:
            rcdata[identifier] = data
            continue
        section = pe.section(".rdata")
        limit = section.raw_offset + section.raw_size
        tables = []
        for start in range(section.raw_offset, limit - PACKED_ITEM_SIZE, 4):
            rows = []
            total = 0
            position = start
            while position + PACKED_ITEM_SIZE <= limit and total < len(data):
                item, offset, size = struct.unpack_from(PACKED_ITEM_FORMAT, pe.data, position)
                if offset != total or not size or not 0 < item <= 0xFFFF:
                    break
                rows.append((item, offset, size))
                total += size
                position += PACKED_ITEM_SIZE
            if rows and total == len(data):
                tables.append(rows)
        if len(tables) != 1:
            reject(f"{RELEASE_DLL_NAME} RCDATA {identifier}", "packed item table not unique")
        raw = lzma.decompress(data, format=lzma.FORMAT_ALONE)
        for item, offset, size in tables[0]:
            rcdata[item] = raw[offset:offset + size]
    return rcdata


def write_ampere_inputs(pe, rcdata, root):
    kernel_table = find_kernel_table(pe)
    programs = find_native_programs(pe)
    single = [program for program in programs if program["first"] in (4000, 4100)]
    additional = [program for program in programs if program["first"] >= FIRST_ADDITIONAL_ID]
    additional_text = format_additional_manifest(additional)
    resources_text = additional_resources(additional, additional_text)
    if embed_order(single, json.loads(resources_text)["resources"]) != kernel_table:
        reject(RELEASE_DLL_NAME, "the native program tables do not reproduce the release's kernel resource order")
    for sha, identifier in kernel_table:
        write_bytes(root, f"kernels/{sha}.fatbin", rcdata[identifier])
    write_text(root, "native-cache/ampere_native_manifest.inc", format_single_manifest(single[0]))
    write_text(root, "native-cache-3109/ampere_native_manifest.inc", format_single_manifest(single[1]))
    write_text(root, "native-cache-additional/ampere_native_manifest_additional.inc", additional_text)
    write_text(root, "native-cache-additional/additional-resources.json", resources_text)


def write_xess_program_inputs(rcdata, root):
    manifest = rcdata[XESS_MANIFEST_ID]
    by_digest = {digest(rcdata[identifier]): rcdata[identifier]
                 for identifier in range(FIRST_XESS_PROGRAM_ID, FIRST_XESS_PROGRAM_ID + XESS_PROGRAM_IDS)}
    write_bytes(root, "xess-programs/programs/programs.tsv", manifest)
    for line in manifest.decode("ascii").splitlines():
        key, wanted = line.split("\t")
        if wanted not in by_digest:
            reject(f"{RELEASE_DLL_NAME} program {key}", f"no RCDATA resource has sha256 {wanted}")
        write_bytes(root, f"xess-programs/programs/{key}.dxil", by_digest[wanted])


def write_xvk_inputs(pe, rcdata, root, native):
    rows, bindings = find_xvk_table(pe)
    for key, resource, _, _, _, _, _ in rows:
        write_bytes(root, f"pregenerated/xvk/{key}.spv", rcdata[resource])
    write_text(root, "pregenerated/embedded_xvk_programs.generated.h",
               format_xvk_header(xvk_manifest(native), rows, bindings))
    write_text(root, "pregenerated/embedded_xvk_programs.rc.in",
               resource_script([(resource, f"xvk/{key}.spv") for key, resource, _, _, _, _, _ in rows]))


def extract_external(zip_path, output, native):
    data = read_release_dll(zip_path)
    pe = PE(data)
    rcdata = collect_rcdata(pe)
    write_ampere_inputs(pe, rcdata, output)
    write_xess_program_inputs(rcdata, output)
    write_xvk_inputs(pe, rcdata, output, native)
    print(f"extracted third-party inputs from {zip_path} to {output}")


def save_release_dll(zip_path, output):
    data = read_release_dll(zip_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("external", "release-dll"))
    parser.add_argument("--zip", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native", type=Path, default=Path(__file__).resolve().parents[2] / "source" / "native")
    args = parser.parse_args()
    try:
        if args.command == "external":
            extract_external(args.zip, args.output, args.native)
        else:
            save_release_dll(args.zip, args.output)
        print(f"wrote {args.output}")
    except InputError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
