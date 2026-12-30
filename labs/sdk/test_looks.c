// Portable C11 host test for the unified ABI v1 service extension, dynamic arena_alloc,
// built-in S5 camera eligibility hooks, and simultaneous v1 OSD hook access.
#include "s5_camera_hooks.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

extern int s5p_plugin_init(const s5p_host_api_t *api, s5p_hooks_t *hooks);

enum { SIZE = 5856, NODES = 729, ARENA_CAP = 65536 };
static _Alignas(4) uint8_t files[3][SIZE];
static const char *file_names[3] = {"sample_32.BIN", "sample_33.BIN", "dup_32.BIN"};
static unsigned file_count = 2;

static _Alignas(16) uint8_t arena[ARENA_CAP];
static uint32_t arena_used = 0;
static S5uHandler g_colour_owner = NULL;
static uint8_t g_live_photo_style = 0;

static uint8_t mock_get_photo_style(void) { return g_live_photo_style; }

static uint32_t checksum(const uint8_t *p, uint32_t size) {
    uint32_t crc = 0xffffffffu;
    while (size--) {
        crc ^= *p++;
        for (int i = 0; i < 8; ++i)
            crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0u);
    }
    return ~crc;
}

static void put32(uint8_t *p, uint32_t value) {
    for (unsigned i = 0; i < 4; ++i) p[i] = (uint8_t)(value >> (8 * i));
}

static void make_file(unsigned i, unsigned style) {
    uint8_t *p = files[i];
    memset(p, 0, SIZE);
    memcpy(p, "LUT1", 4);
    p[4] = 1;
    p[6] = (uint8_t)style;
    p[7] = 1;
    put32(p + 8, SIZE - 16);
    p[16] = 7;
    p[17] = 15;
    for (unsigned j = 0; j < 2 * NODES; ++j)
        put32(p + 24 + 4 * j, style * 4096u + j);
    put32(p + 12, checksum(p + 16, SIZE - 16));
}

static int mock_name(const char *folder, unsigned i, char *dst, unsigned cap) {
    assert(strcmp(folder, "LOOK") == 0);
    if (i >= file_count) return 0;
    assert(strlen(file_names[i]) < cap);
    strcpy(dst, file_names[i]);
    return 1;
}

static const uint8_t *mock_read(const char *folder, unsigned i, unsigned size) {
    assert(!strcmp(folder, "LOOK") && i < file_count && size == SIZE);
    return files[i];
}

static void *mock_arena_alloc(uint32_t bytes, uint32_t align) {
    if (align < 4u) align = 4u;
    uintptr_t base = (uintptr_t)arena;
    uintptr_t cur = base + arena_used;
    uintptr_t aligned = (cur + align - 1u) & ~(uintptr_t)(align - 1u);
    uint32_t off = (uint32_t)(aligned - base);
    uint32_t sz = (bytes + 3u) & ~3u;
    if (off + sz > ARENA_CAP) return NULL;
    memset(arena + off, 0, sz);
    arena_used = off + sz;
    return arena + off;
}

static int mock_register_colour(S5uHandler fn) {
    if (!fn) return S5P_ERR_BAD_HDR;
    if (g_colour_owner) return S5P_ERR_CONFLICT;
    g_colour_owner = fn;
    return S5P_OK;
}

static const S5uCoreService g_core_svc = {mock_arena_alloc, {mock_name, mock_read, checksum}};
static const S5uPortService g_colour_svc = {mock_register_colour};

static const void *mock_query_service(uint32_t id, uint32_t version) {
    if (id == S5U_SVC_CORE && version == S5U_SVC_CORE_VER) return &g_core_svc;
    if (id == COLOUR_TABLE && version == COLOUR_VERSION) return &g_colour_svc;
    return NULL;
}

static void reset_init(s5p_v35_init_t *ext) {
    memset(ext, 0, sizeof(*ext));
    ext->ext_magic = S5P_V35_EXT_MAGIC;
    ext->ext_version = S5P_V35_EXT_VER;
    ext->query_service = mock_query_service;
}

int main(int argc, char **argv) {
    assert(argc == 2);
    int single = !strcmp(argv[1], "single");
    assert(single || !strcmp(argv[1], "multiple"));

    s5p_host_api_t api;
    memset(&api, 0, sizeof(api));
    api.abi_ver = S5P_ABI_VER;
    api.camera_id = S5P_CAM_DC_S5_FW29;
    api.get_photo_style = mock_get_photo_style;

    // 0. Released 3.1.1 (api_minor = 7), AREA 14 init (11), and legacy (3) must ALL be
    // rejected cleanly WITHOUT dereferencing past s5p_hooks_t!
    s5p_hooks_t plain_hooks;
    memset(&plain_hooks, 0, sizeof(plain_hooks));
    for (uint8_t legacy_minor = 0; legacy_minor <= 15; ++legacy_minor) {
        api.api_minor = legacy_minor;
        assert(s5p_plugin_init(&api, &plain_hooks) == S5P_ERR_BAD_ABI);
    }

    // Wrong magic must also be rejected cleanly even with api_minor == S5P_API_MINOR_V35.
    api.api_minor = S5P_API_MINOR_V35;
    s5p_v35_init_t ext;
    reset_init(&ext);
    ext.ext_magic = 0xDEADBEEFu;
    assert(s5p_plugin_init(&api, &ext.hooks) == S5P_ERR_BAD_ABI);

    make_file(0, 32);
    make_file(1, 33);
    make_file(2, 32);

    // 1. Corrupt file must fail init without claiming port or leaking arena
    files[0][24] ^= 1;
    file_count = 1;
    arena_used = 0;
    g_colour_owner = NULL;
    reset_init(&ext);
    assert(s5p_plugin_init(&api, &ext.hooks) != S5P_OK);
    assert(g_colour_owner == NULL && arena_used == 0);
    files[0][24] ^= 1;

    // 2. Dynamic arena allocation: 1 file allocates ~4.4 KiB even in multi-slot build!
    file_count = 1;
    arena_used = 0;
    g_colour_owner = NULL;
    reset_init(&ext);
    assert(s5p_plugin_init(&api, &ext.hooks) == S5P_OK);
    assert(g_colour_owner != NULL);
    assert(ext.hooks.on_osd_paint != NULL);
    uint32_t used_one = arena_used;
    assert(used_one > 4000u && used_one < 5000u);

    // 3. Duplicate style 32 rejects style 32 while keeping valid style 33 (in multiple mode)
    if (!single) {
        file_count = 3;
        arena_used = 0;
        g_colour_owner = NULL;
        reset_init(&ext);
        assert(s5p_plugin_init(&api, &ext.hooks) == S5P_OK);
        assert(arena_used == used_one);
        ColourTable tmp = {0};
        ColourEvent ev32 = {32, 0, 1, 1};
        ColourEvent ev33 = {33, 0, 1, 1};
        assert(!g_colour_owner(&ev32, &tmp));
        assert(g_colour_owner(&ev33, &tmp) == 1);
    }

    // 4. Two valid files allocate 2x in multiple mode, 1x in single mode
    file_count = 2;
    arena_used = 0;
    g_colour_owner = NULL;
    reset_init(&ext);
    assert(s5p_plugin_init(&api, &ext.hooks) == S5P_OK);
    assert(arena_used == (single ? used_one : 2u * used_one));

    // 5. Built-in S5 camera eligibility hooks + AREA 14 veto + v1 OSD paint hook
    for (unsigned style = 32; style <= 33; ++style) {
        for (unsigned path = 0; path < 2; ++path) {
            S5ColourSnapshot snap;
            memset(&snap, 0, sizeof(snap));
            snap.selected = (uint8_t)style;
            snap.base = 10u;
            snap.settings[8] = 10u;
            snap.settings[40] = 22u;
            snap.path = (uint8_t)path;
            S5ColourStage stage;
            memset(&stage, 0, sizeof(stage));
            stage.data.mode = 0u;
            int applied = s5_camera_dispatch_colour(g_colour_owner, &snap, &stage);
            if (single && style == 33) {
                assert(!applied);
                continue;
            }
            assert(applied == 1);
            assert(stage.type == (path ? 15u : 7u));
            assert(stage.data.mode == 7u);
            for (unsigned j = 0; j < NODES; ++j)
                assert(stage.data.node[j] == style * 4096u + path * NODES + j);

            // AREA 14 active grade veto
            snap.grade_active = 1u;
            stage.data.mode = 0u;
            assert(!s5_camera_dispatch_colour(g_colour_owner, &snap, &stage));
        }
    }

    // Verify v1 OSD hook paints ONLY when live selected style (get_photo_style) matches active look,
    // even when info->photo_style reports the V-Log base (10) as on real DC-S5 hardware.
    uint8_t fb[32 * 32];
    memset(fb, 0, sizeof(fb));
    s5p_osd_t osd = {fb, 32, 32, 32, 1, 0};
    s5p_clip_info_t info;
    memset(&info, 0, sizeof(info));
    info.photo_style = 10u; // V-Log base (0x08CC1864)
    // Re-activate style 32 explicitly
    ColourEvent ev32 = {32, 1, 1, 1};
    ColourTable ct = {0};
    assert(g_colour_owner(&ev32, &ct) == 1);
    g_live_photo_style = 10u; // V-Log selected (not style 32) -> must NOT paint stale badge
    ext.hooks.on_osd_paint(&osd, &info);
    assert(fb[4 * 32 + 4] == 0u);
    g_live_photo_style = 32u; // My Photo Style 2 selected -> paints badge
    ext.hooks.on_osd_paint(&osd, &info);
    assert(fb[4 * 32 + 4] == 2u);

    // Same-style AREA 14 veto via camera hook must also clear OSD badge (H2)
    {
        S5ColourSnapshot snap;
        memset(&snap, 0, sizeof(snap));
        snap.selected = 32u;
        snap.base = 10u;
        snap.settings[8] = 10u;
        snap.settings[40] = 22u;
        snap.path = 1u;
        snap.grade_active = 1u;
        S5ColourStage stage;
        memset(&stage, 0, sizeof(stage));
        assert(!s5_camera_dispatch_colour(g_colour_owner, &snap, &stage));
        memset(fb, 0, sizeof(fb));
        ext.hooks.on_osd_paint(&osd, &info);
        assert(fb[4 * 32 + 4] == 0u);
    }

    // Re-activate style 32, then non-matching select_look clears g_last_active_style
    assert(g_colour_owner(&ev32, &ct) == 1);
    ev32.available = 0;
    assert(!g_colour_owner(&ev32, &ct));
    memset(fb, 0, sizeof(fb));
    ext.hooks.on_osd_paint(&osd, &info);
    assert(fb[4 * 32 + 4] == 0u);

    printf("PASS unified ABI v1 + arena_alloc (%u B/look) + S5 hooks + OSD + veto\n", used_one);
    return 0;
}
