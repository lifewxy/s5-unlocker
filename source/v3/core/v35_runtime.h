// Host-side service registry compiled into S5UCORE.BIN.
// Include once with S5U_V35_TYPES before struct s5u_host_bundle, and once with S5U_V35_IMPL after.

#ifdef S5U_V35_TYPES
#ifndef S5U_V35_TYPES_INCLUDED
#define S5U_V35_TYPES_INCLUDED

#define S5U_V35_CODE S5U_CODE
#include "s5_camera_hooks.h"

typedef struct {
    s5p_host_t *host;
    uint8_t *cur_image;
    uint32_t cur_payload_size;
    uint8_t in_init;
    uint8_t has_colour;
    uint8_t claimed_in_init;
    uint8_t pad;
    S5uCoreService core_svc;
    S5uPortService colour_svc;
    S5uHandler colour_owner;
} S5uV35Runtime;

#endif
#endif

#ifdef S5U_V35_IMPL
#ifndef S5U_V35_IMPL_INCLUDED
#define S5U_V35_IMPL_INCLUDED

static S5U_CODE S5uV35Runtime *s5u_v35_rt_from_host(s5p_host_t *host) {
    return &((struct s5u_host_bundle *)(void *)host)->v35;
}

static S5U_CODE int s5u_v35_in_cur_payload(const S5uV35Runtime *rt, uintptr_t p) {
    if (!rt->in_init || !rt->cur_image || !(p & 1u)) return 0;
    uintptr_t start = (uintptr_t)rt->cur_image;
    uintptr_t addr = p - 1u;
    return rt->cur_payload_size >= 2u && addr >= start && (addr - start) <= (rt->cur_payload_size - 2u);
}

static S5U_CODE uint32_t s5u_v35_crc32(const uint8_t *data, uint32_t size) {
    return s5p_crc32(data, size);
}

static S5U_CODE S5uV35Runtime *s5u_v35_active_rt(void) {
    struct s5u_mutable_region *mem = (struct s5u_mutable_region *)(uintptr_t)S5U_MUTABLE_CACHED;
    return &mem->plugin_host.b.v35;
}

static S5U_CODE void *s5u_v35_arena_alloc_rt(S5uV35Runtime *rt, uint32_t bytes, uint32_t align) {
    if (!rt->in_init || !rt->host || !rt->host->arena || bytes == 0u) return NULL;
    if (align < 4u) align = 4u;
    if ((align & (align - 1u)) != 0u) return NULL;

    // Align relative to actual arena base address, not just cursor offset.
    uintptr_t base_addr = (uintptr_t)rt->host->arena;
    uintptr_t cur_addr = base_addr + (uintptr_t)rt->host->arena_cursor;
    uintptr_t aligned_addr = (cur_addr + (uintptr_t)(align - 1u)) & ~(uintptr_t)(align - 1u);
    if (aligned_addr < cur_addr) return NULL;
    uint32_t off = (uint32_t)(aligned_addr - base_addr);
    uint32_t sz = (bytes + 3u) & ~3u;
    if (off < rt->host->arena_cursor || sz < bytes || sz > rt->host->arena_size ||
        off > rt->host->arena_size - sz) {
        return NULL;
    }
    uint8_t *ptr = rt->host->arena + off;
    for (uint32_t i = 0u; i < sz; ++i) ptr[i] = 0u;
    rt->host->arena_cursor = off + sz;
    return ptr;
}

static S5U_CODE void *s5u_v35_arena_alloc(uint32_t bytes, uint32_t align) {
    return s5u_v35_arena_alloc_rt(s5u_v35_active_rt(), bytes, align);
}

static S5U_CODE int s5u_v35_reg_colour(S5uHandler fn) {
    S5uV35Runtime *rt = s5u_v35_active_rt();
    if (!rt->has_colour || !s5u_v35_in_cur_payload(rt, (uintptr_t)fn)) return S5P_ERR_BAD_HDR;
    if (rt->colour_owner) return S5P_ERR_CONFLICT;
    rt->colour_owner = fn;
    rt->claimed_in_init = 1u;
    return S5P_OK;
}

S5U_CODE const void *s5u_v35_query_service(uint32_t id, uint32_t version) {
    S5uV35Runtime *rt = s5u_v35_active_rt();
    if (!rt->in_init) return NULL;
    if (id == S5U_SVC_CORE && version == S5U_SVC_CORE_VER &&
        rt->core_svc.assets.name && rt->core_svc.assets.read) {
        return &rt->core_svc;
    }
    if (id == COLOUR_TABLE && version == COLOUR_VERSION && rt->has_colour) {
        return &rt->colour_svc;
    }
    return NULL;
}

S5U_CODE void s5u_v35_setup(
    s5p_host_t *host,
    int (*asset_name)(const char *, unsigned, char *, unsigned),
    const uint8_t *(*asset_read)(const char *, unsigned, unsigned),
    uint32_t enable_colour
) {
    S5uV35Runtime *rt = s5u_v35_rt_from_host(host);
    rt->host = host;
    rt->cur_image = NULL;
    rt->cur_payload_size = 0u;
    rt->in_init = 0u;
    rt->has_colour = (uint8_t)(enable_colour != 0u);
    rt->claimed_in_init = 0u;
    rt->core_svc.arena_alloc = s5u_v35_arena_alloc;
    rt->core_svc.assets.name = asset_name;
    rt->core_svc.assets.read = asset_read;
    rt->core_svc.assets.crc32 = s5u_v35_crc32;
    rt->colour_svc.register_handler = s5u_v35_reg_colour;
    rt->colour_owner = NULL;
}

S5U_CODE void s5u_v35_begin_init(s5p_host_t *host, uint8_t *image, uint32_t payload_size) {
    S5uV35Runtime *rt = s5u_v35_rt_from_host(host);
    rt->host = host;
    rt->cur_image = image;
    rt->cur_payload_size = payload_size;
    rt->in_init = 1u;
    rt->claimed_in_init = 0u;
}

S5U_CODE void s5u_v35_end_init(s5p_host_t *host, int ok) {
    S5uV35Runtime *rt = s5u_v35_rt_from_host(host);
    if (!ok && rt->claimed_in_init) {
        rt->colour_owner = NULL;
    }
    rt->in_init = 0u;
    rt->cur_image = NULL;
    rt->cur_payload_size = 0u;
    rt->claimed_in_init = 0u;
}

S5U_CODE int s5u_v35_dispatch_colour(s5p_host_t *host, const S5ColourSnapshot *in, S5ColourStage *out) {
    S5uV35Runtime *rt = s5u_v35_rt_from_host(host);
    return s5_camera_dispatch_colour(rt->colour_owner, in, out);
}

#endif
#endif
