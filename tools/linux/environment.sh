here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repository=$(cd "$here/../.." && pwd)
native=$repository/source/native
export PYTHONDONTWRITEBYTECODE=1

cache=${MFG_CACHE:-$HOME/.cache/mfg-unlocker}
version=$(sed -n 's/.*VALUE "ProductVersion", "\([^"]*\)".*/\1/p' "$native/single_version.rc" | head -n 1)
streamline=${MFG_STREAMLINE_ROOT:-$cache/sdk/streamline-sdk-v2.14.1}
xess=${MFG_XESS_SDK_ROOT:-$cache/sdk/xess-sdk-3.0.2}
imgui=${MFG_IMGUI_ROOT:-$cache/sdk/imgui}
vulkan12_git=${MFG_VULKAN12_HEADERS_GIT:-$cache/sdk/vulkan-1.2.176.1}
vulkan14_include=${MFG_VULKAN14_INCLUDE:-$cache/sdk/vulkan-1.4.363.0/include}
release_zip=${MFG_RELEASE_ZIP:-$cache/release/v$version/MFGUnlocker-v$version.zip}
build=${MFG_BUILD_DIR:-$repository/build/linux}
inputs=${MFG_INPUTS_DIR:-$build/inputs}
external=${MFG_EXTERNAL_INPUTS_DIR:-$cache/external}
if [ -z "${MFG_XWIN:-}" ]; then
    if [ -d "$cache/xwin" ]; then xwin=$cache/xwin; else xwin=$HOME/.xwin; fi
else
    xwin=$MFG_XWIN
fi
export MFG_CACHE=$cache
export MFG_XWIN=$xwin

declare -A root

first_line() {
    "$@" 2>&1 | head -n 1 || true
}

print_versions() {
    local sdk_version
    sdk_version=$(cd "$xwin/sdk/include" 2>/dev/null && ls -d [0-9]* 2>/dev/null | head -n 1 || true)
    printf 'clang-cl  %s\n' "$(first_line clang-cl --version)"
    printf 'lld-link  %s\n' "$(first_line lld-link --version)"
    printf 'cmake     %s\n' "$(first_line cmake --version)"
    printf 'ninja     %s\n' "$(first_line ninja --version)"
    printf 'xwin crt  MSVC STL %s\n' "$(grep -h -E '#define _MSVC_STL_(VERSION|UPDATE)' "$xwin/crt/include/yvals_core.h" 2>/dev/null | awk '{print $3}' | paste -sd' ' || true)"
    printf 'xwin sdk  %s\n' "${sdk_version:-unknown}"
    printf 'python    %s\n' "$(first_line python3 --version)"
}

resolve_sdk_roots() {
    local resolved key value
    resolved=$(python3 -I "$here/check_sdk.py" \
        --build-script "$native/build.ps1" --native "$native" \
        --streamline "$streamline" --xess "$xess" --imgui "$imgui" \
        --vulkan12-git "$vulkan12_git" --vulkan14-include "$vulkan14_include" \
        --copies "$cache/sdk/crlf")
    while IFS== read -r key value; do
        root[$key]=$value
    done <<<"$resolved"
}

build_inputs() {
    python3 -I "$here/build_inputs.py" \
        --output "$inputs" --external "$external" --cache "$cache" \
        --release-zip "$release_zip" "$@"
}

ensure_inputs() {
    if [ ! -f "$inputs/.complete" ]; then
        build_inputs
    fi
}
