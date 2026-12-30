// S5 Unlocker 3.2 extension contract on top of ABI v1 (S5P_ABI_VER == 1).
// Offline/portable header: zero firmware addresses or direct device calls.
//
// Legacy 3.1/3.1.1 plugins continue to receive persistent &host->api unchanged
// (api_minor == 7 on 3.1.1, or 11 during AREA14 init).
//
// Plugins using the unified 3.2 services set S5P_CAP_V35_EXT (bit 14, non-exclusive) in their .S5P header.
// On a 3.2+ core, s5p_plugin_init(api, hooks) receives:
//   - api: persistent &host->api with api_minor temporarily raised to S5P_API_MINOR_V35 (0x80)
//   - hooks: s5p_v35_init_t (s5p_hooks_t followed by S5P_V35_EXT_MAGIC, version, query_service)
//
// On an older 3.1/3.1.1 core (api_minor == 7), s5p_v35_query() sees api_minor < 0x80
// and immediately returns NULL without reading past s5p_host_api_t or s5p_hooks_t.
#pragma once

#include "s5p_abi.h"

#define S5P_CAP_V35_EXT       (1u << 14)   /* Shared/non-exclusive: requests v3.5 init context */
#define S5P_API_MINOR_V35     0x80u        /* Well above 3.1.1 (7), AREA14 (11), and 1.x probes */
#define S5P_V35_EXT_MAGIC     0x35333553u  /* "S535" */
#define S5P_V35_EXT_VER       1u

#define S5U_SVC_CORE          0x434F5245u  /* "CORE": init-time arena_alloc + SD asset reader */
#define S5U_SVC_CORE_VER      1u

typedef struct {
    // Init-only SD folder iterator on the active drive. Returns 1 entry, 0 end, -1 error.
    int (*name)(const char *folder, unsigned index, char *dst, unsigned cap);
    // Init-only exact-length file read. Borrowed aligned bytes valid until next call or return.
    const uint8_t *(*read)(const char *folder, unsigned index, unsigned exact);
    uint32_t (*crc32)(const uint8_t *data, uint32_t len);
} S5uAssets;

typedef struct {
    // Init-only bump allocator carved from the shared plugin arena.
    // Automatically rolled back if s5p_plugin_init() returns non-zero.
    void *(*arena_alloc)(uint32_t bytes, uint32_t align);
    S5uAssets assets;
} S5uCoreService;

typedef int (*S5uHandler)(const void *event, void *result);

typedef struct {
    // Claim exclusive ownership of this service port until cold boot.
    // Returns S5P_OK (0), S5P_ERR_CONFLICT (-7), or S5P_ERR_BAD_HDR (-2).
    int (*register_handler)(S5uHandler fn);
} S5uPortService;

// Extended init-time hooks envelope (mirrors colour_init_t in sdk/colour.h).
// Valid only during s5p_plugin_init(); api remains the persistent &host->api pointer.
typedef struct {
    s5p_hooks_t hooks;
    uint32_t ext_magic;
    uint32_t ext_version;
    const void *(*query_service)(uint32_t id, uint32_t version);
} s5p_v35_init_t;

static inline const void *s5p_v35_query(
    const s5p_host_api_t *api,
    const s5p_hooks_t *hooks,
    uint32_t id,
    uint32_t version
) {
    if (!api || !hooks || api->abi_ver != S5P_ABI_VER || api->api_minor < S5P_API_MINOR_V35) {
        return NULL;
    }
    const s5p_v35_init_t *ext = (const s5p_v35_init_t *)(const void *)hooks;
    if (ext->ext_magic != S5P_V35_EXT_MAGIC || ext->ext_version != S5P_V35_EXT_VER || !ext->query_service) {
        return NULL;
    }
    return ext->query_service(id, version);
}
