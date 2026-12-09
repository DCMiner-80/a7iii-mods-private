/* RecipeLab: Direct 1:1 port of voxivoid/recipe-lab-sony-pmca (77 recipes, 12 brands)
 * for Sony A7 III (ILCE-7M3 FW 4.04) Mod Loader v2 (SMOD v2 + ACTION + RLC1).
 *
 * Activated from MENU -> Mods -> Recipe Lab:
 * - Closes MENU automatically back to Live View.
 * - Left / Right : previous / next recipe (applies live via native viewUnified2 APIs).
 * - Up / Down    : jump to previous / next Brand Group (Sony, Fuji Sim, Kodak, ...).
 * - Center       : lock chosen recipe & disarm key capture (recipe persists across reboot).
 * - MENU         : disarm key capture & open MENU normally.
 * - Draws a compact translucent RGBA4444 pill banner on OSD_A (0x22A80000) & OSD_B (0x22B16000).
 */
#include <stdint.h>
#include "recipe_lab_data.h"

#define RL_MAGIC        0x524c4142u /* "RLAB" */

/* Event IDs (verified on ILCE-7M3 4.04) */
/* Key event IDs, ILCE-7M3 4.04: the d-pad block is 0x62..0xa2 (suffix 2 = press, 1 = release).
 * Observed in sony-a7m3 QEMU running stock 4.04 (Enter->0x62, Up->0x72, Down->0x82, Right->0x92,
 * Left unmatched by the old table) and backed by the eMMC image: 0x...52 occurs 89 times, while
 * 0x...62/82/92/a2 occur 5-6k times each. The old table (0x52..0x92, MENU 0x102) was one row low.
 * MENU is 0x15010112 (confirmed in QEMU: menu_disarm). core.bin's post_menu_key() posts
 * 0x15010102 after an action starts; the hook retags that one post to 0x15010112. */
#define KEY_ENTER_PRESS 0x15010062u
#define KEY_ENTER_REL   0x15010061u
#define KEY_UP_PRESS    0x15010072u
#define KEY_UP_REL      0x15010071u
#define KEY_DOWN_PRESS  0x15010082u
#define KEY_DOWN_REL    0x15010081u
#define KEY_RIGHT_PRESS 0x15010092u
#define KEY_RIGHT_REL   0x15010091u
#define KEY_LEFT_PRESS  0x150100a2u
#define KEY_LEFT_REL    0x150100a1u
#define KEY_MENU_EVENT  0x15010112u
#define KEY_CORE_MENU_POST 0x15010102u

/* A7 III 4.04 OSD geometry (E0793: 640x480 RGBA4444, pitch 0x500) */
#define OSD_W           640u
#define OSD_H           480u
#define OSD_BYTES       (OSD_W * OSD_H * 2u) /* 0x96000 */
#define OSD_A_PA        0x22a80000u
#define OSD_B_PA        0x22b16000u
#define BANNER_X        30u
#define BANNER_Y        38u
#define BANNER_W        580u
#define BANNER_H        28u

/* Reference addresses in reference_layout_ilce7m3.txt (viewUnified2.so base = 0x1436c000).
 * Every word in vu_api falls inside viewUnified2.so's reference range, so pack_mod_v2.py
 * emits RLC1 entries and core.bin relocates them at load time against /proc/self/maps.
 *
 * NOTE: PLT entries in viewUnified2.so are ARM mode (bit 0 = 0).
 *       Internal functions (ParamInt_ctor, getModelSingleton) are Thumb mode (bit 0 = 1).
 */
#define VU_REF_BASE     0x1436c000u

typedef void *(*fn_new_t)(uint32_t size);
typedef void  (*fn_plist_ctor_t)(void *self, uint32_t flag);
typedef void  (*fn_plist_add_t)(void *self, uint32_t key, void *param);
typedef void  (*fn_pint_ctor_t)(void *self, int32_t val);
typedef int   (*fn_req_exec_t)(const char *model, uint32_t cmd_id, void *plist);
typedef void *(*fn_get_model_t)(void);
typedef int   (*fn_model_set_t)(void *model, uint32_t item_id, uint32_t val);

struct vu_api_table {
    uint32_t op_new;            /* +0x15867c ARM PLT _Znwj */
    uint32_t plist_ctor;        /* +0x15d230 ARM PLT ParamList::ParamList(int) */
    uint32_t plist_add;         /* +0x15c7b8 ARM PLT ParamList::add(ulong, ParamBase*) */
    uint32_t req_exec;          /* +0x15aa58 ARM PLT CmnViewModelIfWrapper::requestModelExecute */
    uint32_t pint_ctor;         /* +0x1617cd Thumb   ParamInt::ParamInt(int) */
    uint32_t get_model;         /* +0x161951 Thumb   getModelSingleton() */
    uint32_t model_name;        /* +0x63fc55 rodata  "@M00B" */
};

extern const struct vu_api_table rl_vu_api __attribute__((visibility("hidden")));

struct rl_state {
    uint32_t magic;
    uint32_t armed;
    uint32_t skip_first_menu;
    uint32_t swallow_enter_rel;
    uint32_t idx;
    uint32_t osd_a;
    uint32_t osd_b;
    uint32_t osd_mapped;
    uint32_t keeper;      /* 1 while the banner keeper thread runs */
    uint32_t kstack;      /* keeper thread stack (mmap'd once, 64 KiB) */
    uint32_t idle;        /* keeper ticks (50 ms) since the last d-pad press while armed */
    uint32_t mode_evt;    /* first 0x11012xxx (dial position) event seen since on(); a different one = dial turned */
    uint32_t evt_n;       /* armed-event trace: distinct IDs logged since on() */
    uint32_t evt_seen[128]; /* armed-event trace: those IDs (each logged once, max EVT_TRACE_MAX) */
};

_Static_assert(sizeof(struct rl_state) <= 576, "rl_state must fit --bss 576 (build script)");
extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
#define RL_STATE ((volatile struct rl_state *)__smod_bss)

extern uint32_t rl_original_event_push(void *mgr, void *ev, uint32_t notify)
    __attribute__((visibility("hidden")));
/* clone(CLONE_VM|FS|FILES|SIGHAND|THREAD|SYSVSEM) running entry() on stack_top (trampoline .S). */
extern long rl_spawn_thread(void (*entry)(void), uint32_t stack_top)
    __attribute__((visibility("hidden")));

/* ---------------- Freestanding Linux ARM syscalls ---------------- */

static long sc3(long n, long a, long b, long c) {
    register long r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static long sc6(long n, long a, long b, long c, long d, long e, long f) {
    register long r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c,
                  r3 __asm__("r3") = d, r4 __asm__("r4") = e, r5 __asm__("r5") = f;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r3), "r"(r4), "r"(r5), "r"(r7) : "memory");
    return r0;
}

static void log_line(const char *tag, uint32_t v) {
    char buf[48];
    int n = 0;
    while (tag[n] && n < 24) { buf[n] = tag[n]; n++; }
    buf[n++] = ' ';
    for (int s = 28; s >= 0; s -= 4) {
        unsigned d = (v >> s) & 0xfu;
        buf[n++] = (char)(d < 10u ? '0' + d : 'a' + d - 10u);
    }
    buf[n++] = '\n';
    int fd = (int)sc3(5, (long)"/tmp_bt/mods/recipe_lab.log", 0x441, 0644);
    if (fd >= 0) {
        sc3(4, fd, (long)buf, n);
        sc3(6, fd, 0, 0);
    }
}

/* ---------------- OSD buffer discovery (/proc/self/maps + /dev/mem fallback) ---------------- */

static uint32_t parse_hex(const char *p, int *len) {
    uint32_t v = 0;
    int i = 0;
    for (;;) {
        char c = p[i];
        uint32_t d;
        if (c >= '0' && c <= '9') d = (uint32_t)(c - '0');
        else if (c >= 'a' && c <= 'f') d = (uint32_t)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') d = (uint32_t)(c - 'A' + 10);
        else break;
        v = (v << 4) | d;
        i++;
    }
    *len = i;
    return v;
}

static void find_osd_maps(volatile struct rl_state *s) {
    /* Re-find the camera's OSD maps on every call: switching to movie and back can unmap/move them,
     * and a cached address then points at nothing (crash on OFF after a movie round trip, 2026-12-07).
     * Our own /dev/mem maps stay valid and are kept. */
    if (!(s->osd_mapped & 1u)) s->osd_a = 0u;
    if (!(s->osd_mapped & 2u)) s->osd_b = 0u;
    int fd = (int)sc3(5, (long)"/proc/self/maps", 0, 0);
    if (fd >= 0) {
        char buf[2048];
        int fill = 0;
        for (;;) {
            int r = (int)sc3(3, fd, (long)(buf + fill), (long)(sizeof(buf) - 1u - (unsigned)fill));
            if (r <= 0) break;
            fill += r;
            buf[fill] = '\0';
            int pos = 0;
            for (int i = 0; i < fill; i++) {
                if (buf[i] != '\n') continue;
                buf[i] = '\0';
                const char *line = buf + pos;
                int n1 = 0;
                uint32_t lo = parse_hex(line, &n1);
                if (n1 > 0 && line[n1] == '-') {
                    for (int k = n1; line[k]; k++) {
                        if (line[k] == '2' && line[k+1] == '2' && line[k+2] == 'a' &&
                            line[k+3] == '8' && line[k+4] == '0' && line[k+5] == '0' &&
                            line[k+6] == '0' && line[k+7] == '0') s->osd_a = lo;
                        if (line[k] == '2' && line[k+1] == '2' && line[k+2] == 'b' &&
                            line[k+3] == '1' && line[k+4] == '6' && line[k+5] == '0' &&
                            line[k+6] == '0' && line[k+7] == '0') s->osd_b = lo;
                    }
                }
                pos = i + 1;
            }
            if (pos == 0 && fill == (int)sizeof(buf) - 1) fill = 0;
            else {
                int rem = fill - pos;
                for (int i = 0; i < rem; i++) buf[i] = buf[pos + i];
                fill = rem;
            }
        }
        sc3(6, fd, 0, 0);
    }
    /* Fallback: map A7 III 4.04 OSD_A / OSD_B via /dev/mem if not already mapped in im.elf */
    if (!s->osd_a || !s->osd_b) {
        int mfd = (int)sc3(5, (long)"/dev/mem", 0x101002, 0);
        if (mfd >= 0) {
            if (!s->osd_a) {
                long m = sc6(192, 0, (long)OSD_BYTES, 3, 1, mfd, (long)(OSD_A_PA >> 12));
                if (!(m < 0 && m > -4096)) { s->osd_a = (uint32_t)m; s->osd_mapped |= 1u; }
            }
            if (!s->osd_b) {
                long m = sc6(192, 0, (long)OSD_BYTES, 3, 1, mfd, (long)(OSD_B_PA >> 12));
                if (!(m < 0 && m > -4096)) { s->osd_b = (uint32_t)m; s->osd_mapped |= 2u; }
            }
            sc3(6, mfd, 0, 0);
        }
    }
}

/* ---------------- Native A7 III 4.04 Recipe Applier ---------------- */

static void *make_param_int(const volatile struct vu_api_table *api, int32_t val) {
    fn_new_t op_new = (fn_new_t)(uintptr_t)api->op_new;
    fn_pint_ctor_t pint_ctor = (fn_pint_ctor_t)(uintptr_t)api->pint_ctor;
    void *p = op_new(0x14u);
    if (p) pint_ctor(p, val);
    return p;
}

static void *make_param_list(const volatile struct vu_api_table *api) {
    fn_new_t op_new = (fn_new_t)(uintptr_t)api->op_new;
    fn_plist_ctor_t plist_ctor = (fn_plist_ctor_t)(uintptr_t)api->plist_ctor;
    void *pl = op_new(0x14u);
    if (pl) plist_ctor(pl, 0u);
    return pl;
}

static void apply_recipe(uint32_t idx) {
    if (idx >= RL_NUM_RECIPES) return;
    const RecipeEntry *r = &RL_RECIPES[idx];
    const volatile struct vu_api_table *api = &rl_vu_api;
    fn_plist_add_t plist_add = (fn_plist_add_t)(uintptr_t)api->plist_add;
    fn_req_exec_t req_exec = (fn_req_exec_t)(uintptr_t)api->req_exec;
    fn_get_model_t get_model = (fn_get_model_t)(uintptr_t)api->get_model;
    const char *mname = (const char *)(uintptr_t)api->model_name;

    /* 1. Picture Effect (cmd 0x5b, key 0x2b4): always set (0 = Off for Creative Style recipes) */
    {
        void *pl = make_param_list(api);
        if (pl) {
            void *p_pe = make_param_int(api, (int32_t)r->pe);
            if (p_pe) plist_add(pl, 0x2b4u, p_pe);
            req_exec(mname, 0x5bu, pl);
        }
    }

    /* 2. Creative Style (cmd 0x26): 0x17f=style, 0x182=con, 0x185=sat, 0x188=sharp */
    {
        void *pl = make_param_list(api);
        if (pl) {
            int32_t sat = (r->style == 6u || r->style == 14u) ? 0 : (int32_t)r->sat;
            void *p_st = make_param_int(api, (int32_t)r->style);
            void *p_cn = make_param_int(api, (int32_t)r->con);
            void *p_sa = make_param_int(api, sat);
            void *p_sh = make_param_int(api, (int32_t)r->sharp);
            if (p_st) plist_add(pl, 0x17fu, p_st);
            if (p_cn) plist_add(pl, 0x182u, p_cn);
            if (p_sa) plist_add(pl, 0x185u, p_sa);
            if (p_sh) plist_add(pl, 0x188u, p_sh);
            req_exec(mname, 0x26u, pl);
        }
    }

    /* 3. White Balance (cmd 0x12): 0x136=mode, 0x13f=kelvin/100, 0x139=ab, 0x13c=-gm */
    if (r->wb_mode != 0u) {
        void *pl = make_param_list(api);
        if (pl) {
            void *p_md = make_param_int(api, (int32_t)r->wb_mode);
            void *p_ab = make_param_int(api, (int32_t)r->ab);
            void *p_gm = make_param_int(api, -(int32_t)r->gm);
            if (p_md) plist_add(pl, 0x136u, p_md);
            if (r->wb_mode == 14u && r->kelvin100 >= 25u && r->kelvin100 <= 99u) {
                void *p_k = make_param_int(api, (int32_t)r->kelvin100);
                if (p_k) plist_add(pl, 0x13fu, p_k);
            }
            if (p_ab) plist_add(pl, 0x139u, p_ab);
            if (p_gm) plist_add(pl, 0x13cu, p_gm);
            req_exec(mname, 0x12u, pl);
        }
    }

    /* 4. DRO (Model->vtable[+0x44](0x27, val)): 0=Off, 1=Auto, 2..6=Lv1..Lv5 */
    {
        void *model = get_model();
        if (model) {
            uint32_t *vt = *(uint32_t **)model;
            if (vt && vt[0x44u / 4u]) {
                fn_model_set_t mset = (fn_model_set_t)(uintptr_t)vt[0x44u / 4u];
                uint32_t dro_val = (r->dro == 0u) ? 0u : (r->dro == 6u ? 1u : (uint32_t)r->dro + 1u);
                mset(model, 0x27u, dro_val);
            }
        }
    }
}

/* ---------------- Compact 5x7 font & translucent OSD pill banner ---------------- */

static const uint8_t *glyph5x7(char c) {
    if (c >= 'a' && c <= 'z') c = (char)(c - 'a' + 'A');
    static const uint8_t g_space[5]  = {0x00,0x00,0x00,0x00,0x00};
    static const uint8_t g_amp[5]    = {0x36,0x49,0x55,0x22,0x50};
    static const uint8_t g_lparen[5] = {0x00,0x1c,0x22,0x41,0x00};
    static const uint8_t g_rparen[5] = {0x00,0x41,0x22,0x1c,0x00};
    static const uint8_t g_lbrack[5] = {0x00,0x7f,0x41,0x41,0x00};
    static const uint8_t g_rbrack[5] = {0x00,0x41,0x41,0x7f,0x00};
    static const uint8_t g_slash[5]  = {0x20,0x10,0x08,0x04,0x02};
    static const uint8_t g_colon[5]  = {0x00,0x36,0x36,0x00,0x00};
    static const uint8_t g_dash[5]   = {0x08,0x08,0x08,0x08,0x08};
    static const uint8_t g_plus[5]   = {0x08,0x08,0x3e,0x08,0x08};
    static const uint8_t g_dot[5]    = {0x00,0x60,0x60,0x00,0x00};
    static const uint8_t g_lt[5]     = {0x08,0x14,0x22,0x41,0x00};
    static const uint8_t g_gt[5]     = {0x41,0x22,0x14,0x08,0x00};
    static const uint8_t g_digits[10][5] = {
        {0x3e,0x51,0x49,0x45,0x3e}, {0x00,0x42,0x7f,0x40,0x00},
        {0x42,0x61,0x51,0x49,0x46}, {0x21,0x41,0x45,0x4b,0x31},
        {0x18,0x14,0x12,0x7f,0x10}, {0x27,0x45,0x45,0x45,0x39},
        {0x3c,0x4a,0x49,0x49,0x30}, {0x01,0x71,0x09,0x05,0x03},
        {0x36,0x49,0x49,0x49,0x36}, {0x06,0x49,0x49,0x29,0x1e},
    };
    static const uint8_t g_alpha[26][5] = {
        {0x7e,0x11,0x11,0x11,0x7e}, {0x7f,0x49,0x49,0x49,0x36},
        {0x3e,0x41,0x41,0x41,0x22}, {0x7f,0x41,0x41,0x22,0x1c},
        {0x7f,0x49,0x49,0x49,0x41}, {0x7f,0x09,0x09,0x09,0x01},
        {0x3e,0x41,0x49,0x49,0x7a}, {0x7f,0x08,0x08,0x08,0x7f},
        {0x00,0x41,0x7f,0x41,0x00}, {0x20,0x40,0x41,0x3f,0x01},
        {0x7f,0x08,0x14,0x22,0x41}, {0x7f,0x40,0x40,0x40,0x40},
        {0x7f,0x02,0x0c,0x02,0x7f}, {0x7f,0x04,0x08,0x10,0x7f},
        {0x3e,0x41,0x41,0x41,0x3e}, {0x7f,0x09,0x09,0x09,0x06},
        {0x3e,0x41,0x51,0x21,0x5e}, {0x7f,0x09,0x19,0x29,0x46},
        {0x46,0x49,0x49,0x49,0x31}, {0x01,0x01,0x7f,0x01,0x01},
        {0x3f,0x40,0x40,0x40,0x3f}, {0x1f,0x20,0x40,0x20,0x1f},
        {0x3f,0x40,0x38,0x40,0x3f}, {0x63,0x14,0x08,0x14,0x63},
        {0x07,0x08,0x70,0x08,0x07}, {0x61,0x51,0x49,0x45,0x43},
    };
    if (c >= 'A' && c <= 'Z') return g_alpha[c - 'A'];
    if (c >= '0' && c <= '9') return g_digits[c - '0'];
    if (c == '&') return g_amp;
    if (c == '(') return g_lparen;
    if (c == ')') return g_rparen;
    if (c == '[') return g_lbrack;
    if (c == ']') return g_rbrack;
    if (c == '/') return g_slash;
    if (c == ':') return g_colon;
    if (c == '-') return g_dash;
    if (c == '+') return g_plus;
    if (c == '.') return g_dot;
    if (c == '<') return g_lt;
    if (c == '>') return g_gt;
    return g_space;
}

static void draw_char_2x(volatile uint16_t *fb, uint32_t x, uint32_t y, char c, uint16_t col) {
    const uint8_t *g = glyph5x7(c);
    for (uint32_t cx = 0; cx < 5u; cx++) {
        uint8_t bits = g[cx];
        for (uint32_t ry = 0; ry < 7u; ry++) {
            if (!((bits >> ry) & 1u)) continue;
            uint32_t px = x + cx * 2u;
            uint32_t py = y + ry * 2u;
            fb[py * OSD_W + px] = col;
            fb[py * OSD_W + px + 1u] = col;
            fb[(py + 1u) * OSD_W + px] = col;
            fb[(py + 1u) * OSD_W + px + 1u] = col;
        }
    }
}

/* Banner rows of this OSD map still mapped in this process? msync(MS_ASYNC) (144 on ARM EABI) returns
 * -ENOMEM only when part of the range is not mapped (camera 2026-12-07: mincore rejected the live map, so
 * no banner). Any other error means "cannot tell" and counts as mapped (the pre-check behaviour). */
static long osd_chk(uint32_t addr) {
    uint32_t lo = (addr + BANNER_Y * OSD_W * 2u) & ~0xfffu;
    uint32_t hi = (addr + (BANNER_Y + BANNER_H) * OSD_W * 2u - 1u) & ~0xfffu;
    return sc3(144, (long)lo, (long)(hi - lo + 0x1000u), 1 /* MS_ASYNC */);
}

static int osd_ok(uint32_t addr) {
    return addr && osd_chk(addr) != -12;
}

static void render_banner_to(uint32_t addr, const char *text, int clear) {
    if (!osd_ok(addr)) return;
    volatile uint16_t *fb = (volatile uint16_t *)addr;
    for (uint32_t y = BANNER_Y; y < BANNER_Y + BANNER_H; y++) {
        for (uint32_t x = BANNER_X; x < BANNER_X + BANNER_W; x++) {
            uint16_t c = 0x0000u;
            if (!clear) {
                int border = (y == BANNER_Y || y == BANNER_Y + BANNER_H - 1u ||
                              x == BANNER_X || x == BANNER_X + BANNER_W - 1u);
                c = border ? 0xfc2fu : 0x112cu;
            }
            fb[y * OSD_W + x] = c;
        }
    }
    if (clear) return;
    uint32_t len = 0;
    while (text[len]) len++;
    uint32_t tw = len * 12u;
    uint32_t sx = BANNER_X + (BANNER_W > tw ? (BANNER_W - tw) / 2u : 4u);
    uint32_t sy = BANNER_Y + 7u;
    for (uint32_t i = 0; i < len && sx + 10u < BANNER_X + BANNER_W; i++, sx += 12u) {
        uint16_t col = (text[i] == '<' || text[i] == '>' || text[i] == '[' || text[i] == ']') ? 0xfc2fu : 0xffffu;
        draw_char_2x(fb, sx, sy, text[i], col);
    }
}

static int append_uint(char *buf, int n, uint32_t v) {
    char tmp[10];
    int k = 0;
    do {
        uint32_t q = 0;
        while (v >= 10u) { v -= 10u; q++; }
        tmp[k++] = (char)('0' + (int)v);
        v = q;
    } while (v && k < 10);
    while (k > 0) buf[n++] = tmp[--k];
    return n;
}

static void draw_banner(volatile struct rl_state *s) {
    if (s->idx >= RL_NUM_RECIPES) return;
    const RecipeEntry *r = &RL_RECIPES[s->idx];
    const char *grp = RL_GROUP_NAMES[r->group];
    char msg[52];
    int n = 0;
    msg[n++] = '<'; msg[n++] = ' ';
    msg[n++] = '[';
    for (int i = 0; grp[i] && n < 14; i++) msg[n++] = grp[i];
    msg[n++] = ']'; msg[n++] = ' ';
    for (int i = 0; r->name[i] && n < 38; i++) msg[n++] = r->name[i];
    msg[n++] = ' '; msg[n++] = '(';
    n = append_uint(msg, n, s->idx + 1u);
    msg[n++] = '/';
    n = append_uint(msg, n, RL_NUM_RECIPES);
    msg[n++] = ')'; msg[n++] = ' '; msg[n++] = '>';
    msg[n] = '\0';
    render_banner_to(s->osd_a, msg, 0);
    render_banner_to(s->osd_b, msg, 0);
}

static void clear_banner(volatile struct rl_state *s) {
    render_banner_to(s->osd_a, "", 1);
    render_banner_to(s->osd_b, "", 1);
}

/* ---------------- Banner keeper thread ----------------
 * On the shooting screen the camera repaints its OSD plane a few seconds after every key
 * (measured in QEMU on 4.04: the banner survives ~2-3 s at 0x22a80000, then is wiped), so a
 * banner drawn only from the key handler disappears. While armed, a small thread checks six
 * border pixels every 50 ms and redraws the banner only when the camera has painted over it.
 * It exits as soon as the mod is disarmed (lock, MENU, OFF); off() waits for it. */
#define KEEPER_STACK    0x10000u
#define KEEPER_POLL_NS  50000000L

static int banner_intact(uint32_t addr) {
    if (!osd_ok(addr)) return 1;
    volatile const uint16_t *fb = (volatile const uint16_t *)addr;
    const uint32_t x0 = BANNER_X, x1 = BANNER_X + BANNER_W - 1u, xm = BANNER_X + BANNER_W / 2u;
    const uint32_t y0 = BANNER_Y, y1 = BANNER_Y + BANNER_H - 1u;
    return fb[y0 * OSD_W + x0] == 0xfc2fu && fb[y0 * OSD_W + x1] == 0xfc2fu &&
           fb[y1 * OSD_W + x0] == 0xfc2fu && fb[y1 * OSD_W + x1] == 0xfc2fu &&
           fb[y0 * OSD_W + xm] == 0xfc2fu && fb[y1 * OSD_W + xm] == 0xfc2fu;
}

/* Auto-lock: while armed, a key press the mod does not use, or AUTOLOCK_TICKS keeper ticks (~10 s) without a
 * d-pad press, locks the current look (same as Enter: banner off, look kept). The armed state crashed the
 * camera in M mode (HANDOFF 4.17); locked never did. */
#define AUTOLOCK_TICKS 200u
#define EVT_TRACE_MAX 128u
static void auto_lock(volatile struct rl_state *s, const char *why, uint32_t v) {
    if (!s->armed) return;
    s->armed = 0u;
    s->skip_first_menu = 0u;
    clear_banner(s);
    log_line(why, v);
}

static int keeper_should_run(volatile struct rl_state *s) {
    return s->magic == RL_MAGIC && s->armed;
}

static void rl_keeper(void) {
    volatile struct rl_state *s = RL_STATE;
    uint32_t all[2] = {0xffffffffu, 0xffffffffu};
    sc6(175, 0 /* SIG_BLOCK */, (long)all, 0, 8, 0, 0); /* process signals never land on this thread */
    for (;;) {
        while (keeper_should_run(s)) {
            if (!banner_intact(s->osd_a) || !banner_intact(s->osd_b)) {
                draw_banner(s);
                if (!keeper_should_run(s)) clear_banner(s); /* disarmed while drawing */
            }
            long ts[2] = {0, KEEPER_POLL_NS};
            sc3(162, (long)ts, 0, 0);
            if (keeper_should_run(s)) {
                ++s->idle;
                if (s->idle % 20u == 0u) log_line("sec", s->idle / 20u);   /* trace timing marker, ~1 s */
                if (s->idle >= AUTOLOCK_TICKS) auto_lock(s, "autolock_idle", s->idx);
            }
        }
        s->keeper = 0u;
        __sync_synchronize();
        /* Re-armed between the loop test and the store above: keep running unless a new keeper took over. */
        if (!keeper_should_run(s) || !__sync_bool_compare_and_swap(&s->keeper, 0u, 1u)) break;
    }
}

static void keeper_start(volatile struct rl_state *s) {
    if (!s->osd_a && !s->osd_b) return;
    if (!s->kstack) {
        long m = sc6(192, 0, (long)KEEPER_STACK, 3 /* RW */, 0x22 /* PRIVATE|ANON */, -1, 0);
        if (m < 0 && m > -4096) { log_line("keeper_nomem", (uint32_t)(-m)); return; }
        s->kstack = (uint32_t)m;
    }
    if (!__sync_bool_compare_and_swap(&s->keeper, 0u, 1u)) return; /* already running */
    long tid = rl_spawn_thread(rl_keeper, (s->kstack + KEEPER_STACK - 16u) & ~7u);
    if (tid < 0) { s->keeper = 0u; log_line("keeper_err", (uint32_t)(-tid)); return; }
    log_line("keeper_on", (uint32_t)tid);
}

static void keeper_wait(volatile struct rl_state *s) {
    for (int i = 0; i < 40 && s->keeper; i++) {   /* <= 400 ms; the thread polls every 50 ms */
        long ts[2] = {0, 10000000L};
        sc3(162, (long)ts, 0, 0);
    }
}

/* ---------------- EventManager::push hook & lifecycle ---------------- */

uint32_t rl_event_push(void *mgr, void *ev, uint32_t notify) {
    volatile struct rl_state *s = RL_STATE;
    if (s->magic == RL_MAGIC && ev) {
        uint32_t id = *(const volatile uint32_t *)((uintptr_t)ev + 4u);
        if (s->evt_n < EVT_TRACE_MAX) {
            /* Diagnostic: the first time each event ID is seen while armed (finds the mode-dial ID
             * among the camera's steady background events). */
            uint32_t k = 0u;
            while (k < s->evt_n && s->evt_seen[k] != id) k++;
            if (k == s->evt_n) {
                s->evt_seen[k] = id;
                s->evt_n = k + 1u;
                log_line("evt", id);
            }
        }
        if (!s->armed) {
            if (s->swallow_enter_rel && id == KEY_ENTER_REL) {
                s->swallow_enter_rel = 0u;
                return 0u;
            }
            return rl_original_event_push(mgr, ev, notify);
        }
        if ((id & 0xfffff000u) == 0x11012000u) {
            /* Mode dial (camera log 2026-12-07): every arm posts one 0x11012xxx (M: 0x11012002); turning the
             * dial posts a different one right after 0x15070050. Switching to movie while armed restarted
             * the camera, so a changed dial position locks at once. */
            if (!s->mode_evt) s->mode_evt = id;
            else if (id != s->mode_evt) auto_lock(s, "autolock_dial", id);
        } else if (id == 0x15070050u) {
            /* First event of a mode-dial turn, before the 0x11012xxx position event. */
            auto_lock(s, "autolock_dial", id);
        }
        if (!s->armed) return rl_original_event_push(mgr, ev, notify);
        if (id == KEY_LEFT_PRESS || id == KEY_RIGHT_PRESS || id == KEY_UP_PRESS || id == KEY_DOWN_PRESS)
            s->idle = 0u;
        if (id == KEY_CORE_MENU_POST) {
            /* core.bin posts 0x15010102 right after starting the action to close MENU, but the
             * A7 III 4.04 MENU key is 0x15010112. Retag only that first post (skip_first_menu is
             * set by on() and the core posts synchronously after it); later 0x15010102 events are
             * some other real input and pass through untouched. Never a disarm. */
            if (s->skip_first_menu) {
                *(volatile uint32_t *)((uintptr_t)ev + 4u) = KEY_MENU_EVENT;
                log_line("menu_close", s->idx);
            }
            s->skip_first_menu = 0u;
            return rl_original_event_push(mgr, ev, notify);
        }
        if (id == KEY_MENU_EVENT) {
            s->skip_first_menu = 0u;
            s->armed = 0u;
            clear_banner(s);
            log_line("menu_disarm", s->idx);
            return rl_original_event_push(mgr, ev, notify);
        }
        if (id == KEY_LEFT_PRESS) {
            s->skip_first_menu = 0u;
            s->idx = (s->idx == 0u) ? (RL_NUM_RECIPES - 1u) : (s->idx - 1u);
            apply_recipe(s->idx);
            draw_banner(s);
            log_line("recipe", s->idx);
            return 0u;
        }
        if (id == KEY_RIGHT_PRESS) {
            s->skip_first_menu = 0u;
            s->idx = (s->idx + 1u >= RL_NUM_RECIPES) ? 0u : (s->idx + 1u);
            apply_recipe(s->idx);
            draw_banner(s);
            log_line("recipe", s->idx);
            return 0u;
        }
        if (id == KEY_UP_PRESS) {
            s->skip_first_menu = 0u;
            uint32_t g = RL_RECIPES[s->idx].group;
            g = (g == 0u) ? (RL_NUM_GROUPS - 1u) : (g - 1u);
            s->idx = RL_GROUP_START[g];
            apply_recipe(s->idx);
            draw_banner(s);
            log_line("group_prev", s->idx);
            return 0u;
        }
        if (id == KEY_DOWN_PRESS) {
            s->skip_first_menu = 0u;
            uint32_t g = RL_RECIPES[s->idx].group;
            g = (g + 1u >= RL_NUM_GROUPS) ? 0u : (g + 1u);
            s->idx = RL_GROUP_START[g];
            apply_recipe(s->idx);
            draw_banner(s);
            log_line("group_next", s->idx);
            return 0u;
        }
        if (id == KEY_LEFT_REL || id == KEY_RIGHT_REL ||
            id == KEY_UP_REL || id == KEY_DOWN_REL) {
            return 0u;
        }
        if (id == KEY_ENTER_PRESS) {
            s->armed = 0u;
            s->swallow_enter_rel = 1u;
            clear_banner(s);
            log_line("lock", s->idx);
            return 0u;
        }
        if (id == 0x15070300u || id == 0x15070190u) {
            draw_banner(s);
        }
        if ((id & 0xffff000fu) == 0x15010002u) {
            /* Any other key press while armed (dials, shutter, REC, other buttons): lock and pass it on. */
            auto_lock(s, "autolock_key", id);
        }
    }
    return rl_original_event_push(mgr, ev, notify);
}

void rl_life(int on) {
    volatile struct rl_state *s = RL_STATE;
    if (!on) {
        uint32_t was_armed = s->armed;
        s->armed = 0u;
        keeper_wait(s);
        if (was_armed) {
            /* Locked mods already cleared their banner; only an armed one draws, and then re-find the
             * maps first so a stale address is never written. */
            find_osd_maps(s);
            clear_banner(s);
        }
        /* Back to the camera's factory look on OFF (user choice 2026-12-08): recipe 0 "FACTORY (ST)" =
         * Standard 0/0/0, Auto WB, Picture Effect Off, DRO Auto. The chosen recipe idx is kept for the next ON. */
        apply_recipe(0u);
        log_line("rl_off", s->idx);
        return;
    }
    /* Default to Classic Chrome (idx 11) on first launch; keep last chosen recipe on re-arm */
    uint32_t init_idx = (s->magic == RL_MAGIC && s->idx < RL_NUM_RECIPES) ? s->idx : 11u;
    s->magic = 0u;
    __sync_synchronize();
    s->armed = 1u;
    s->skip_first_menu = 1u;
    s->swallow_enter_rel = 0u;
    s->idx = init_idx;
    s->idle = 0u;
    s->evt_n = 0u;
    s->mode_evt = 0u;
    find_osd_maps(s);
    log_line("osd", (s->osd_a & 0xfffff000u) | (s->osd_mapped & 3u)); /* map address; bits 0-1 = own /dev/mem maps */
    log_line("osd_chk", s->osd_a ? (uint32_t)osd_chk(s->osd_a) : 0xffffffffu);
    apply_recipe(s->idx);
    draw_banner(s);
    __sync_synchronize();
    s->magic = RL_MAGIC;
    __sync_synchronize();
    keeper_start(s);
    log_line("rl_on", (s->idx << 16) | (s->osd_a ? 1u : 0u));
    __sync_synchronize();
}
