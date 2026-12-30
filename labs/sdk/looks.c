// Independent port of #74's file semantics on the unified ABI v1 service extension.
// Uses only SDK types, zero camera addresses, dynamic init-time arena allocation,
// and standard v1 hooks (registers both COLOUR_TABLE and a passive OSD hook).
#include "v35_services.h"
#include "colour_port.h"

#ifdef ONE_LOOK
#define FIRST 32u
#define COUNT 1u
#else
#define FIRST 31u
#define COUNT 9u
#endif
#define FOLDER "LOOK"
#define FILE_SIZE 5856u
#define NO_SLOT 0xFFu

typedef struct {
    uint8_t mode[2];
    uint8_t nodes[2][729][3];
} Look;

// Compact runtime state (~28 B BSS instead of 39.4 KiB static LUT array).
static const s5p_host_api_t *g_api;
static Look *g_looks;
static uint8_t g_slot_map[COUNT];
static uint8_t g_loaded_count;
static uint8_t g_last_active_style;

static int slot_for_name(const char *s) {
    unsigned n = 0;
    while (n < 32 && s[n]) ++n;
    if (n < 8 || n == 32) return -1;
    s += n - 7;
    if (s[0] != '_' || s[1] != '3' || s[2] < '1' || s[2] > '9' || s[3] != '.' ||
        (s[4] | 32) != 'b' || (s[5] | 32) != 'i' || (s[6] | 32) != 'n') return -1;
    unsigned i = 30u + (unsigned)(s[2] - '0') - FIRST;
    return i < COUNT ? (int)i : -1;
}

static uint32_t le32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static int validate_file(const S5uAssets *fs, unsigned i, const uint8_t *p) {
    if (!p || le32(p) != 0x3154554cu || p[4] != 1u || p[5] || p[6] != FIRST + i ||
        p[7] != 1u || le32(p + 8) != FILE_SIZE - 16u ||
        le32(p + 12) != fs->crc32(p + 16, FILE_SIZE - 16u)) return 0;
    for (unsigned k = 0; k < 2; ++k)
        if (p[16 + k] != 7u && p[16 + k] != 15u) return 0;
    const uint8_t *src = p + 24;
    for (unsigned k = 0; k < 2; ++k) {
        for (unsigned j = 0; j < 729; ++j, src += 4) {
            if (src[3] || src[2] > 3u) return 0;
        }
    }
    return 1;
}

static void store_file(Look *dst, const uint8_t *p) {
    const uint8_t *src = p + 24;
    for (unsigned k = 0; k < 2; ++k) {
        for (unsigned j = 0; j < 729; ++j, src += 4) {
            for (unsigned b = 0; b < 3; ++b) dst->nodes[k][j][b] = src[b];
        }
    }
    dst->mode[0] = p[16];
    dst->mode[1] = p[17];
}

static int select_look(const void *input, void *output) {
    const ColourEvent *e = input;
    ColourTable *out = output;
    if (!e || !out || !e->vlog || !e->available || e->path > 1u) {
        g_last_active_style = 0u;
        return 0;
    }
    unsigned i = (unsigned)e->style - FIRST;
    if (i >= COUNT) {
        g_last_active_style = 0u;
        return 0;
    }
    uint8_t idx = g_slot_map[i];
    if (idx == NO_SLOT || idx >= g_loaded_count || !g_looks) {
        g_last_active_style = 0u;
        return 0;
    }
    const Look *look = &g_looks[idx];
    if (!look->mode[e->path]) {
        g_last_active_style = 0u;
        return 0;
    }
    for (unsigned n = 0; n < 729; ++n) {
        const uint8_t *p = look->nodes[e->path][n];
        out->node[n] = (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16);
    }
    out->mode = look->mode[e->path];
    g_last_active_style = e->style;
    return 1;
}

// Demonstrates that v3.5 service plugins retain full access to v1 OSD/lifecycle hooks.
// Uses api->get_photo_style() (FW29_FILM_MODE_ADDR) on camera, falling back to info->photo_style in tests.
static void on_osd_paint(const s5p_osd_t *osd, const s5p_clip_info_t *info) {
    if (!osd || !osd->fb || !osd->live_view_clean || !info) return;
    if (osd->w < 16u || osd->h < 16u) return;
    uint8_t cur_style = (g_api && g_api->get_photo_style) ? g_api->get_photo_style() : info->photo_style;
    if (g_last_active_style >= FIRST && g_last_active_style < FIRST + COUNT &&
        cur_style == g_last_active_style) {
        uint8_t idx = g_slot_map[g_last_active_style - FIRST];
        if (idx != NO_SLOT) {
            osd->fb[4u * (uint32_t)osd->pitch + 4u] = 2u;
        }
    }
}

int s5p_plugin_init(const s5p_host_api_t *api, s5p_hooks_t *hooks) {
    const S5uCoreService *core = s5p_v35_query(api, hooks, S5U_SVC_CORE, S5U_SVC_CORE_VER);
    const S5uPortService *colour = s5p_v35_query(api, hooks, COLOUR_TABLE, COLOUR_VERSION);
    if (!core || !core->arena_alloc || !core->assets.name || !core->assets.read ||
        !colour || !colour->register_handler) {
        return S5P_ERR_BAD_ABI;
    }

    g_api = api;
    g_looks = NULL;
    g_loaded_count = 0u;
    g_last_active_style = 0u;
    for (unsigned i = 0; i < COUNT; ++i) g_slot_map[i] = NO_SLOT;

    unsigned seen = 0u, repeated = 0u, file_idx[COUNT];
    for (unsigned n = 0;; ++n) {
        char name[32];
        int rc = core->assets.name(FOLDER, n, name, sizeof(name));
        if (!rc) break;
        if (rc != 1 || n >= 128u) return S5P_ERR_INIT_FAIL;
        int i = slot_for_name(name);
        if (i < 0) continue;
        unsigned bit = 1u << i;
        repeated |= seen & bit;
        seen |= bit;
        file_idx[i] = n;
    }

    // Pass 1: validate files and count exact slots to allocate dynamically.
    unsigned valid_mask = 0u;
    unsigned valid_count = 0u;
    for (unsigned i = 0; i < COUNT; ++i) {
        if ((seen & ~repeated) & (1u << i)) {
            const uint8_t *p = core->assets.read(FOLDER, file_idx[i], FILE_SIZE);
            if (validate_file(&core->assets, i, p)) {
                valid_mask |= (1u << i);
                valid_count++;
            }
        }
    }
    if (!valid_count) return S5P_ERR_INIT_FAIL;

    // Allocate ONLY the RAM needed for the files actually present on the card.
    g_looks = (Look *)core->arena_alloc(valid_count * (uint32_t)sizeof(Look), 4u);
    if (!g_looks) return S5P_ERR_OOM;

    // Pass 2: populate dynamically allocated slots.
    uint8_t next = 0u;
    for (unsigned i = 0; i < COUNT; ++i) {
        if (valid_mask & (1u << i)) {
            const uint8_t *p = core->assets.read(FOLDER, file_idx[i], FILE_SIZE);
            if (!validate_file(&core->assets, i, p)) return S5P_ERR_INIT_FAIL;
            store_file(&g_looks[next], p);
            g_slot_map[i] = next++;
        }
    }
    g_loaded_count = next;

    int rc = colour->register_handler(select_look);
    if (rc != S5P_OK) return rc;

    if (hooks) hooks->on_osd_paint = on_osd_paint;
    return S5P_OK;
}
