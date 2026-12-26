#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repository=$(cd "$here/../../.." && pwd)
output=${1:-$repository/tools/linux/nvcuda.dll}
temporary=$(mktemp -d)
trap 'rm -rf "$temporary"' EXIT

clang-cl --target=x86_64-pc-windows-msvc -c "$here/nvcuda_min.c" \
    -Fo"$temporary/nvcuda_min.obj" /GS- /O2 \
    -fno-builtin -fno-builtin-memset -fno-builtin-memcpy -fno-builtin-strlen
llvm-dlltool -m i386:x86-64 -d "$here/kernel32.def" -l "$temporary/kernel32.lib"
lld-link /Brepro /dll /noentry /nodefaultlib /subsystem:windows /implib:"$temporary/nvcuda.lib" \
    /out:"$output" "$temporary/nvcuda_min.obj" "$temporary/kernel32.lib"
python3 -I "$here/stamp_builtin.py" "$output"
sha256sum "$output"
