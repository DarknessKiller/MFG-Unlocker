/*
 * Minimal nvcuda.dll for Proton/Wine + MFGUnlocker on Ampere.
 * Same device/LUID reporting as dlssg-open nvcuda-lite, plus stub CUDA
 * module APIs needed by MFGUnlocker's pre-publication validation.
 * Build with tools/linux/nvcuda/build.sh (clang-cl + lld-link, no CRT).
 */
typedef unsigned int u32;
typedef unsigned long long u64;
typedef unsigned long long size_t;
typedef void *HMODULE;
typedef void *HANDLE;
typedef int BOOL;
typedef unsigned int DWORD;

#define API __declspec(dllexport) int __stdcall
#define WINAPI __stdcall

__declspec(dllimport) unsigned int __stdcall GetEnvironmentVariableA(const char *, char *, unsigned int);
__declspec(dllimport) HMODULE __stdcall LoadLibraryA(const char *);
__declspec(dllimport) void *__stdcall GetProcAddress(HMODULE, const char *);
__declspec(dllimport) BOOL __stdcall FreeLibrary(HMODULE);
__declspec(dllimport) HMODULE __stdcall GetModuleHandleA(const char *);
__declspec(dllimport) HANDLE __stdcall CreateFileA(const char *, unsigned int, unsigned int, void *, unsigned int, unsigned int, HANDLE);
__declspec(dllimport) BOOL __stdcall WriteFile(HANDLE, const void *, unsigned int, unsigned int *, void *);
__declspec(dllimport) BOOL __stdcall CloseHandle(HANDLE);

static int g_inited;
static int g_cc_major = 8, g_cc_minor = 6;
static u64 g_luid;
static int g_luid_valid;
static unsigned char g_uuid[16];
static int g_uuid_valid;
static char g_name[256] = "NVIDIA GeForce RTX 3080";
static void *g_ctx = (void *)0x4E564355;
static int g_dummy;
static HANDLE g_log;

static void mcpy(void *d, const void *s, size_t n) { unsigned char *a = d; const unsigned char *b = s; while (n--) *a++ = *b++; }
static void mset(void *d, int c, size_t n) { unsigned char *a = d; while (n--) *a++ = (unsigned char)c; }
static size_t slen(const char *s) { size_t n = 0; while (s && s[n]) ++n; return n; }
static int scmp(const char *a, const char *b) { while (*a && *a == *b) { ++a; ++b; } return (unsigned char)*a - (unsigned char)*b; }
static void scpy(char *d, const char *s, size_t cap) { size_t i = 0; if (!cap) return; while (i + 1 < cap && s[i]) { d[i] = s[i]; ++i; } d[i] = 0; }

static char *put(char *p, const char *s) { while (*s) *p++ = *s++; return p; }
static char *putdec(char *p, u64 v) { char t[24]; int n = 0; if (!v) { *p++ = '0'; return p; } while (v) { t[n++] = (char)('0' + v % 10); v /= 10; } while (n--) *p++ = t[n]; return p; }
static char *puthex(char *p, u64 v, int width) { static const char h[] = "0123456789abcdef"; int i; for (i = width - 1; i >= 0; --i) *p++ = h[(v >> (i * 4)) & 15]; return p; }
static void logf(const char *msg, u64 a, u64 b, u64 c, int mode)
{
    char line[192], *p = line;
    p = put(p, msg);
    if (mode == 1) { p = put(p, " cc="); p = putdec(p, a); p = put(p, "."); p = putdec(p, b); p = put(p, " luid="); p = puthex(p, c, 16); }
    else if (mode == 2) { p = put(p, " luid="); p = puthex(p, a, 16); p = put(p, " valid="); p = putdec(p, b); }
    else if (mode == 3) { p = put(p, " attr="); p = putdec(p, a); p = put(p, " -> "); p = putdec(p, b); }
    *p++ = '\n';
    if (g_log) { unsigned int w = 0; WriteFile(g_log, line, (unsigned int)(p - line), &w, 0); }
}

/* ---- Vulkan LUID query ---- */
typedef struct { u32 sType; void *pNext; } VkBase;
static void query_vulkan(void)
{
    HMODULE vk = LoadLibraryA("vulkan-1.dll");
    if (!vk) return;
    typedef void *(__stdcall *PFN_gipa)(void *, const char *);
    typedef int (__stdcall *PFN_ci)(const void *, const void *, void **);
    typedef int (__stdcall *PFN_epd)(void *, u32 *, void **);
    typedef void (__stdcall *PFN_gpdp2)(void *, void *);
    typedef void (__stdcall *PFN_di)(void *, const void *);
    PFN_gipa gipa = (PFN_gipa)GetProcAddress(vk, "vkGetInstanceProcAddr");
    if (!gipa) return;
    PFN_ci vkCreateInstance = (PFN_ci)gipa(0, "vkCreateInstance");
    if (!vkCreateInstance) return;
    struct { u32 sType; const void *pNext; const char *app; u32 av; const char *eng; u32 ev; u32 api; } ai =
        { 0, 0, "nvcuda-lite", 1, "nvcuda-lite", 1, (1u << 22) | (1u << 12) };
    struct { u32 sType; const void *pNext; u32 flags; const void *ai; u32 lc; const char *const *ln; u32 ec; const char *const *en; } ci =
        { 1, 0, 0, &ai, 0, 0, 0, 0 };
    void *inst = 0;
    if (vkCreateInstance(&ci, 0, &inst) != 0 || !inst) return;
    PFN_epd epd = (PFN_epd)gipa(inst, "vkEnumeratePhysicalDevices");
    PFN_gpdp2 gpdp2 = (PFN_gpdp2)gipa(inst, "vkGetPhysicalDeviceProperties2");
    PFN_di di = (PFN_di)gipa(inst, "vkDestroyInstance");
    u32 n = 0; void *devs[16];
    if (epd && gpdp2 && epd(inst, &n, 0) == 0 && n) {
        u32 i;
        if (n > 16) n = 16;
        epd(inst, &n, devs);
        for (i = 0; i < n; ++i) {
            struct { u32 sType; void *pNext; unsigned char deviceUUID[16]; unsigned char driverUUID[16]; unsigned char deviceLUID[8]; u32 deviceNodeMask; u32 deviceLUIDValid; } idp;
            unsigned char buf[2048];
            mset(&idp, 0, sizeof(idp)); idp.sType = 1000071004;
            mset(buf, 0, sizeof(buf));
            *(u32 *)buf = 1000059001;
            *(void **)(buf + 8) = &idp;
            gpdp2(devs[i], buf);
            u32 vendor = *(u32 *)(buf + 24);
            const char *name = (const char *)(buf + 36);
            if (vendor == 0x10DE) {
                scpy(g_name, name, sizeof(g_name));
                mcpy(g_uuid, idp.deviceUUID, 16); g_uuid_valid = 1;
                if (idp.deviceLUIDValid) { mcpy(&g_luid, idp.deviceLUID, 8); g_luid_valid = 1; }
                break;
            }
        }
    }
    if (di) di(inst, 0);
}

static void init_once(void)
{
    static int done;
    if (done) return;
    done = 1;
    char tmp[256];
    if (GetEnvironmentVariableA("NVCUDA_LITE_LOG", tmp, sizeof(tmp)) && tmp[0]) {
        g_log = CreateFileA(tmp, 4, 3, 0, 4, 0x80, 0);
    }
    if (GetEnvironmentVariableA("NVCUDA_LITE_CC", tmp, sizeof(tmp)) && tmp[0]) {
        int maj = 0, min = 0, i = 0;
        while (tmp[i] >= '0' && tmp[i] <= '9') { maj = maj * 10 + (tmp[i] - '0'); ++i; }
        if (tmp[i] == '.') { ++i; while (tmp[i] >= '0' && tmp[i] <= '9') { min = min * 10 + (tmp[i] - '0'); ++i; } g_cc_major = maj; g_cc_minor = min; }
    }
    query_vulkan();
    if (GetEnvironmentVariableA("NVCUDA_LITE_LUID", tmp, sizeof(tmp)) && slen(tmp) == 16) {
        u64 v = 0; int i;
        for (i = 0; i < 16; ++i) {
            char ch = tmp[i]; u32 d;
            if (ch >= '0' && ch <= '9') d = ch - '0';
            else if (ch >= 'a' && ch <= 'f') d = ch - 'a' + 10;
            else if (ch >= 'A' && ch <= 'F') d = ch - 'A' + 10;
            else { v = 0; break; }
            v = (v << 4) | d;
        }
        if (i == 16) { g_luid = v; g_luid_valid = 1; }
    }
    logf("nvcuda-lite-mfg loaded:", g_cc_major, g_cc_minor, g_luid, 1);
}

API cuInit(u32 flags) { init_once(); return 0; }
API cuDriverGetVersion(int *v) { init_once(); if (v) *v = 13000; return 0; }
API cuDeviceGetCount(int *c) { init_once(); if (c) *c = 1; return 0; }
API cuDeviceGet(int *d, int ordinal) { init_once(); if (ordinal != 0) return 101; if (d) *d = 0; return 0; }
API cuDeviceGetName(char *name, int len, int dev) { init_once(); if (!name || len <= 0) return 1; scpy(name, g_name, (size_t)len); return 0; }
API cuDeviceComputeCapability(int *major, int *minor, int dev) { init_once(); if (major) *major = g_cc_major; if (minor) *minor = g_cc_minor; return 0; }
API cuDeviceGetLuid(char *luid, unsigned *nodeMask, int dev)
{
    init_once();
    logf("cuDeviceGetLuid:", g_luid, g_luid_valid, 0, 2);
    if (!g_luid_valid) return 801;
    if (luid) mcpy(luid, &g_luid, 8);
    if (nodeMask) *nodeMask = 1;
    return 0;
}
API cuDeviceGetUuid(void *uuid, int dev) { init_once(); if (!g_uuid_valid) return 801; mcpy(uuid, g_uuid, 16); return 0; }
API cuDeviceGetUuid_v2(void *uuid, int dev) { return cuDeviceGetUuid(uuid, dev); }
API cuDeviceTotalMem_v2(size_t *bytes, int dev) { init_once(); if (bytes) *bytes = (size_t)10 << 30; return 0; }
API cuDeviceGetAttribute(int *pi, int attrib, int dev)
{
    int v = 0;
    init_once();
    switch (attrib) {
    case 75: v = g_cc_major; break;
    case 76: v = g_cc_minor; break;
    case 16: v = 68; break;
    case 1: v = 1024; break;
    case 8: v = 49152; break;
    case 10: v = 32; break;
    case 13: v = 1710000; break;
    case 33: v = 0x0A; break;
    case 83: v = 1; break;
    default: v = 0; break;
    }
    if (pi) *pi = v;
    logf("cuDeviceGetAttribute:", (u64)attrib, (u64)v, 0, 3);
    return 0;
}
API cuCtxGetDevice(int *d) { init_once(); if (d) *d = 0; return 0; }
API cuCtxGetCurrent(void **c) { init_once(); if (c) *c = g_ctx; return 0; }
API cuCtxSetCurrent(void *c) { init_once(); return 0; }
API cuCtxPushCurrent_v2(void *c) { init_once(); return 0; }
API cuCtxPopCurrent_v2(void **c) { init_once(); if (c) *c = g_ctx; return 0; }
API cuCtxPushCurrent(void *c) { return cuCtxPushCurrent_v2(c); }
API cuCtxPopCurrent(void **c) { return cuCtxPopCurrent_v2(c); }
API cuDevicePrimaryCtxRetain(void **c, int dev) { init_once(); if (c) *c = g_ctx; return 0; }
API cuDevicePrimaryCtxRelease_v2(int dev) { init_once(); return 0; }
API cuDevicePrimaryCtxRelease(int dev) { return cuDevicePrimaryCtxRelease_v2(dev); }
API cuCtxCreate_v2(void **c, u32 flags, int dev) { init_once(); if (c) *c = g_ctx; return 0; }
API cuCtxDestroy_v2(void *c) { init_once(); return 0; }
API cuCtxSynchronize(void) { init_once(); return 0; }
API cuGetExportTable(const void **t, const void *id) { init_once(); return 801; }
API cuGetErrorString(int e, const char **s) { static const char b[] = "nvcuda-lite-mfg error"; if (s) *s = b; return 0; }
API cuGetErrorName(int e, const char **s) { return cuGetErrorString(e, s); }
API cuGetProcAddress(const char *sym, void **pfn, int ver, u64 flags)
{
    HMODULE self;
    void *p;
    init_once();
    self = GetModuleHandleA("nvcuda.dll");
    p = self ? GetProcAddress(self, sym) : 0;
    if (!p && self) {
        char v2[128];
        int i = 0;
        while (sym && sym[i] && i < 120) { v2[i] = sym[i]; ++i; }
        v2[i++] = '_'; v2[i++] = 'v'; v2[i++] = '2'; v2[i] = 0;
        p = GetProcAddress(self, v2);
    }
    if (pfn) *pfn = p;
    return p ? 0 : 500;
}
API cuGetProcAddress_v2(const char *sym, void **pfn, int ver, u64 flags, int *status)
{
    int r = cuGetProcAddress(sym, pfn, ver, flags);
    if (status) *status = (r == 0) ? 0 : 1;
    return r;
}
/* MFGUnlocker ampere_cuda_program::Validate preflight stubs. No execution. */
API cuModuleLoadData(void **module, const void *image) { init_once(); if (module) *module = &g_dummy; return 0; }
API cuModuleLoadDataEx(void **module, const void *image, u32 n, void *opts, void *vals) { return cuModuleLoadData(module, image); }
API cuModuleGetFunction(void **function, void *module, const char *name) { init_once(); if (!module || !name || !name[0]) return 1; if (function) *function = &g_dummy; return 0; }
API cuFuncLoad(void *function) { init_once(); return function ? 0 : 1; }
API cuModuleUnload(void *module) { init_once(); return 0; }
BOOL WINAPI DllMain(void *h, u32 reason, void *res) { if (reason == 1) init_once(); return 1; }
