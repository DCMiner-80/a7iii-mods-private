/* cinema_hud.c -> CinemaHUD.mod ("Cinema HUD"). Sony A7 III (ILCE-7M3 FW 4.04), SMOD v2 with a submenu.
 * EXPERIMENTAL (cinema-update branch). Display only: draws via Sony's GPU GraphicsEngine::postRender callback
 * inside Sony's offscreen GLES frame BEFORE the Display Transfer blit into 0xfe33a000 (zero blink, zero
 * /dev/mem writes, zero .text hooks).
 *
 * Features (only what stock firmware lacks):
 *   - Recording red frame (thin / medium / thick, optional blink) while the camera reports MOVIE RECORDING.
 *   - Social guides 1:1, 4:5, 9:16 (yellow outline).
 *
 * How it works:
 *   - Registers hud_post_render_cb in Sony's built-in GraphicsEngine::postRender slot (gfxeng + 0x22c / +0x231)
 *     only after verifying the exact 16-byte FW 4.04 fingerprint of postRender() and that slot +0x22c is free.
 *   - On every UI frame, Sony's renderer calls hud_post_render_cb() right before eglSwapBuffers -> Display
 *     Transfer. We emit thin GPU rectangles via GraphicsContext3DOGL::fillRect(), so our overlay is composited
 *     atomically with Sony's own icons into 0xfe33a000.
 *   - A lightweight keeper thread (10 Hz) maps the movie plane READ-ONLY (PROT_READ) solely for menu/playback
 *     detection (overlay_busy) and queries WrapperSettingUtil::isMovieRecording (4 Hz). Never writes /dev/mem.
 */
#include <stdint.h>
#include "../cinema_common/cinema_sys.h"
#include "../cinema_common/cinema_geom.h"
#include "../cinema_common/cinema_draw.h"

#define HUD_LOG    "/tmp_bt/mods/cinema_hud.log"
#define HUD_MAGIC  0x48554433u   /* "HUD3" (GPU postRender layout) */

/* Submenu option bytes at __smod_bss + 0 (pack: --submenu-bss-off 0), in item order. */
enum { CFG_FRAME, CFG_BLINK, CFG_SOCIAL, CFG_N };
#define STATE_OFF 16u

/* GraphicsEngine postRender callback slot offsets (verified in ILCE-7M3 FW 4.04 libObj.so +0x5e1426). */
#define GFXENG_POST_CB_OFF 0x22cu
#define GFXENG_POST_EN_OFF 0x231u
#define CANVAS_IN_SCENE_OFF 0x404u

extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
extern long hud_spawn_thread(void (*entry)(void), uint32_t stack_top) __attribute__((visibility("hidden")));
/* viewUnified2.so API table (RLC1): [0] WrapperSettingUtil::isMovieRecording */
extern const uint32_t hud_vu_api[] __attribute__((visibility("hidden")));
/* libObj.so API table (RLC1): [0] sys_getInstance, [1] postRender (fp only), [2] ux_get_canvas,
 * [3] ux_set_scissor, [4] ux_begin_scene, [5] ux_end_scene, [6] GraphicsContext3DOGL::fillRect */
extern const uint32_t hud_obj_api[] __attribute__((visibility("hidden")));

typedef struct {
    uint8_t frame_t;        /* 0 = none, else border px */
    uint8_t social;         /* cg guide id, 0 = none */
} hud_desc_t;

typedef struct {
    uint8_t r, g, b, a;     /* CColor verified at libObj.so +0x80add2 */
} hud_gpu_color_t;

typedef struct {
    int16_t x, y, w, h;     /* Rect16 verified at libObj.so +0x80ae42 */
} hud_gpu_rect_t;

struct hud_state {
    uint32_t magic;
    uint32_t on;            /* 1 between on() and off() */
    uint32_t keeper;        /* 1 while the keeper thread runs */
    uint32_t kstack;
    uint32_t plane_pa;      /* movie plane PA seen in maps (0 = none) */
    uint32_t plane_va;      /* our own READ-ONLY map of plane_pa (overlay_busy only) */
    uint32_t map_pa[2], map_va[2];
    uint32_t rec;           /* last answer of the recording query (0/1) */
    uint32_t busy;          /* Sony overlay (menu) heuristic */
    uint32_t tick;
    uint32_t last_q_ms, last_scan_ms;
    hud_desc_t want;        /* desired elements for hud_post_render_cb */
    uint8_t  pad[2];
    uint32_t q_ok;          /* 1 = isMovieRecording holds the 4.04 bytes */
    uint32_t pr_ok;         /* 1 = postRender holds the 4.04 bytes */
    uint32_t gfxeng;        /* GraphicsEngine* where we registered postRender callback */
    uint32_t prev_pr_cb;    /* chained previous postRender callback (0 if none) */
    uint32_t pr_in_chain;   /* 1 while hud_post_render_cb is linked in the postRender chain */
    uint32_t win_ms, win_left;
    uint32_t pr_calls, pr_drawn, pr_in_scene;
};
_Static_assert(sizeof(struct hud_state) + STATE_OFF <= 16 + 256, "hud_state must fit the BSS");
#define S ((volatile struct hud_state *)(__smod_bss + STATE_OFF))
#define CFG(i) (__smod_bss[(i)])

/* First 16 bytes of WrapperSettingUtil::isMovieRecording in viewUnified2.so 4.04 (sha256 f561a1e5...):
 * push {r7,lr}; movs r2,#0x16; add r7,sp,#0; movs r3,#3; pop.w {r7,lr}; b.w isInhOn@plt. */
static const uint8_t ISREC_FP[16] = { 0x80, 0xb5, 0x16, 0x22, 0x00, 0xaf, 0x03, 0x23,
                                      0xbd, 0xe8, 0x80, 0x40, 0x71, 0xf6, 0x0d, 0xbb };

/* First 16 bytes of ux::gfxeng::GraphicsEngine::postRender in libObj.so 4.04 (+0x5e1426):
 * ldrb.w r3,[r0,#0x231]; push {r4,r5,r7,lr}; mov r5,r0; add r7,sp,#0; cbz r3,+0x26; ldr.w r3,[r0,#0x22c] */
static const uint8_t POSTRENDER_FP[16] = { 0x90, 0xf8, 0x31, 0x32, 0xb0, 0xb5, 0x05, 0x46,
                                           0x00, 0xaf, 0x9b, 0xb1, 0xd0, 0xf8, 0x2c, 0x32 };

static uint32_t fp_match(uint32_t fn_addr, const uint8_t *expected)
{
    const volatile uint8_t *p = (const volatile uint8_t *)(uintptr_t)(fn_addr & ~1u);
    for (int i = 0; i < 16; i++)
        if (p[i] != expected[i]) return 0u;
    return 1u;
}

/* ---------------- GPU drawing (runs inside GraphicsEngine::postRender) ---------------- */

static int frame_px(uint8_t opt) { return opt == 1 ? 2 : opt == 2 ? 4 : opt == 3 ? 8 : 0; }

static void gpu_fill_rect(void *canvas, int x, int y, int w, int h, const hud_gpu_color_t *col)
{
    if (w <= 0 || h <= 0) return;
    hud_gpu_rect_t r = { (int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h };
    void (*fn)(void *, const hud_gpu_color_t *, const hud_gpu_rect_t *) =
        (void (*)(void *, const hud_gpu_color_t *, const hud_gpu_rect_t *))hud_obj_api[6];
    fn(canvas, col, &r);
}

static void gpu_outline(void *canvas, int x, int y, int w, int h, int t, const hud_gpu_color_t *col)
{
    if (t <= 0 || w <= 0 || h <= 0) return;
    if (t * 2 >= w || t * 2 >= h) {
        gpu_fill_rect(canvas, x, y, w, h, col);
        return;
    }
    gpu_fill_rect(canvas, x, y, w, t, col);
    gpu_fill_rect(canvas, x, y + h - t, w, t, col);
    gpu_fill_rect(canvas, x, y + t, t, h - 2 * t, col);
    gpu_fill_rect(canvas, x + w - t, y + t, t, h - 2 * t, col);
}

/* Built-in Sony GraphicsEngine::postRender callback (runs on Sony's UI thread right before eglSwapBuffers).
 * Must stay hidden so &hud_post_render_cb is pure PC-relative under -fpie (never a GOT load). */
__attribute__((used))
void hud_post_render_cb(void)
{
    volatile struct hud_state *s = S;
    uint32_t prev = s->prev_pr_cb;
    if (prev) ((void (*)(void))prev)();
    if (!s->on) return;
    s->pr_calls++;
    if (!s->plane_pa || s->busy) return;
    uint8_t ft = s->want.frame_t;
    uint8_t soc = s->want.social;
    if (!(ft | soc)) return;

    void *(*get_canvas)(void) = (void *(*)(void))hud_obj_api[2];
    void *canvas = get_canvas();
    if (!canvas) return;

    uint8_t in_scene = (*(const volatile uint8_t *)((const uint8_t *)canvas + CANVAS_IN_SCENE_OFF)) & 1u;
    s->pr_in_scene |= (1u << in_scene);

    void (*set_scissor)(int16_t, int16_t, uint16_t, uint16_t) =
        (void (*)(int16_t, int16_t, uint16_t, uint16_t))hud_obj_api[3];
    void (*begin_scene)(const void *) = (void (*)(const void *))hud_obj_api[4];
    void (*end_scene)(void) = (void (*)(void))hud_obj_api[5];

    set_scissor(0, 0, CD_W, CD_H);
    if (!in_scene) begin_scene((const void *)0);

    cg_rect_t r;
    if (soc && cg_guide_rect(soc, &r)) {
        const hud_gpu_color_t yellow = { 0xffu, 0xe8u, 0x00u, 0xffu };
        gpu_outline(canvas, r.x, r.y, r.w, r.h, 2, &yellow);
    }
    if (ft) {
        const hud_gpu_color_t red = { 0xffu, 0x00u, 0x00u, 0xffu };
        gpu_outline(canvas, 0, 0, CD_W, CD_H, (int)ft, &red);
    }

    if (!in_scene) end_scene();
    s->pr_drawn++;
}

/* ---------------- Sony overlay heuristic (read-only /dev/mem check) ----------------
 * In live view the image area of the plane is almost all transparent. A menu / Fn panel / playback screen paints
 * it opaque. 48 sample points (chosen off every line this mod draws) with alpha >= 8 that are not one of our
 * colours: 36 or more = Sony is showing something big, so the HUD stops drawing until it goes away. */
#define BUSY_MIN 36
static int is_ours(uint16_t px)
{
    return px == CD_RED || px == CD_YELLOW;
}

static int overlay_busy(volatile const uint16_t *fb)
{
    int n = 0;
    for (int j = 0; j < 6; j++) {
        int y = CG_IMG_Y + 21 + 67 * j;
        for (int i = 0; i < 8; i++) {
            int x = 47 + 79 * i;
            uint16_t px = fb[y * CD_W + x];
            if ((px & 0xfu) >= 8u && !is_ours(px)) n++;
        }
    }
    return n >= BUSY_MIN;
}

/* ---------------- one keeper step (also called directly by the Unicorn test) ---------------- */

static uint32_t own_map_ro(volatile struct hud_state *s, uint32_t pa)
{
    for (int i = 0; i < 2; i++)
        if (s->map_va[i] && s->map_pa[i] == pa) return s->map_va[i];
    for (int i = 0; i < 2; i++) {
        if (s->map_va[i]) continue;
        uint32_t va = cs_map_pa(pa, CS_OSD_BYTES, 1 /* PROT_READ only: never write /dev/mem */);
        if (!va) { cs_log(HUD_LOG, "hud_map_err", pa); return 0u; }
        s->map_pa[i] = pa;
        s->map_va[i] = va;
        return va;
    }
    return 0u;
}

/* Every 10 s for the first 2 minutes after ON or after a recording starts: log GPU postRender counters. */
static void pr_log(volatile struct hud_state *s, uint32_t now)
{
    if (!s->win_left) return;
    if (!s->win_ms) {
        s->win_ms = now ? now : 1u;
        s->pr_calls = s->pr_drawn = 0u;
        return;
    }
    if (now - s->win_ms < 10000u) return;
    uint32_t c = s->pr_calls > 0xffffu ? 0xffffu : s->pr_calls;
    uint32_t d = s->pr_drawn > 0xffffu ? 0xffffu : s->pr_drawn;
    cs_log(HUD_LOG, s->rec ? "hud_pr_rec" : "hud_pr", (c << 16) | d);
    cs_log(HUD_LOG, "hud_pr_sc", s->pr_in_scene);
    s->win_ms = now ? now : 1u;
    s->pr_calls = s->pr_drawn = 0u;
    s->win_left--;
}

__attribute__((used)) void hud_step(uint32_t now)
{
    volatile struct hud_state *s = S;
    s->tick++;

    /* 1. Which plane is shown (every 500 ms). Mapped READ-ONLY solely for overlay_busy(). */
    if (!s->last_scan_ms || now - s->last_scan_ms >= 500u) {
        s->last_scan_ms = now ? now : 1u;
        uint32_t pa = cs_find_movie_plane();
        if (pa != s->plane_pa) {
            s->plane_pa = pa;
            s->plane_va = pa ? own_map_ro(s, pa) : 0u;
            if (!pa) { s->want.frame_t = 0u; s->want.social = 0u; }
            cs_log(HUD_LOG, "hud_plane", pa);
        }
    }
    volatile const uint16_t *fb = (volatile const uint16_t *)(uintptr_t)s->plane_va;

    /* 2. Recording state (4 Hz, movie plane only, 4.04 bytes only). */
    if (fb && s->q_ok && (!s->last_q_ms || now - s->last_q_ms >= 250u)) {
        s->last_q_ms = now ? now : 1u;
        uint32_t (*is_rec)(uint32_t, uint32_t) = (uint32_t (*)(uint32_t, uint32_t))hud_vu_api[0];
        uint32_t r = is_rec(0u, 0u) ? 1u : 0u;
        if (r != s->rec) {
            s->rec = r;
            if (r) { s->win_left = 12u; s->win_ms = 0u; }
            cs_log(HUD_LOG, "hud_rec", r);
        }
    }
    pr_log(s, now);
    if (!fb) return;

    /* 3. Sony menu / playback on the plane: stop drawing until it goes away. */
    int busy = overlay_busy(fb);
    if (busy != (int)s->busy) { s->busy = (uint32_t)busy; cs_log(HUD_LOG, "hud_busy", (uint32_t)busy); }
    if (busy) { s->want.frame_t = 0u; s->want.social = 0u; return; }

    /* 4. Wanted picture (picked up atomically by hud_post_render_cb on every Sony GPU frame). */
    uint8_t ft = 0u;
    if (s->rec && s->on) {
        int blink_off = CFG(CFG_BLINK) && ((now / 500u) & 1u);
        if (!blink_off) ft = (uint8_t)frame_px(CFG(CFG_FRAME));
    }
    uint8_t soc = (uint8_t)(s->on && CFG(CFG_SOCIAL) && CFG(CFG_SOCIAL) <= 3u ? CG_GUIDE_11 + CFG(CFG_SOCIAL) - 1u : 0u);
    s->want.frame_t = ft;
    s->want.social = soc;
}

/* ---------------- keeper thread ---------------- */

#define KEEPER_STACK 0x10000u

static void hud_keeper(void)
{
    volatile struct hud_state *s = S;
    uint32_t all[2] = { 0xffffffffu, 0xffffffffu };
    cs_sc6(CS_NR_RTSIGMASK, 0 /* SIG_BLOCK */, (long)all, 0, 8, 0, 0);
    while (s->magic == HUD_MAGIC && s->on) {
        hud_step(cs_now_ms());
        cs_sleep_ms(50);
    }
    s->keeper = 0u;
    __sync_synchronize();
}

static void pr_register(volatile struct hud_state *s)
{
    if (!s->pr_ok) return;
    void *(*get_inst)(void) = (void *(*)(void))hud_obj_api[0];
    uint8_t *ge = (uint8_t *)get_inst();
    if (!ge) { cs_log(HUD_LOG, "hud_pr_null", 0u); return; }
    volatile uint32_t *cb_slot = (volatile uint32_t *)(ge + GFXENG_POST_CB_OFF);
    volatile uint8_t  *en_slot = (volatile uint8_t  *)(ge + GFXENG_POST_EN_OFF);
    uint32_t my_cb = (uint32_t)(uintptr_t)&hud_post_render_cb;
    s->gfxeng = (uint32_t)(uintptr_t)ge;
    if (!s->pr_in_chain) {
        uint32_t cur = *cb_slot;
        if (cur != my_cb) {
            s->prev_pr_cb = cur;
            __sync_synchronize();
            *cb_slot = my_cb;
        }
        s->pr_in_chain = 1u;
    }
    __sync_synchronize();
    *en_slot = 1u;
    cs_log(HUD_LOG, "hud_pr_reg", s->gfxeng);
}

static void pr_unregister(volatile struct hud_state *s)
{
    if (!s->gfxeng || !s->pr_in_chain) return;
    uint8_t *ge = (uint8_t *)(uintptr_t)s->gfxeng;
    volatile uint32_t *cb_slot = (volatile uint32_t *)(ge + GFXENG_POST_CB_OFF);
    volatile uint8_t  *en_slot = (volatile uint8_t  *)(ge + GFXENG_POST_EN_OFF);
    uint32_t my_cb = (uint32_t)(uintptr_t)&hud_post_render_cb;
    if (*cb_slot == my_cb) {
        uint32_t prev = s->prev_pr_cb;
        if (!prev) *en_slot = 0u;
        __sync_synchronize();
        *cb_slot = prev;
        s->prev_pr_cb = 0u;
        s->pr_in_chain = 0u;
    }
}

__attribute__((used)) void hud_life(int on)
{
    volatile struct hud_state *s = S;
    if (!on) {
        s->on = 0u;
        s->want.frame_t = 0u;
        s->want.social = 0u;
        __sync_synchronize();
        pr_unregister(s);
        for (int i = 0; i < 40 && s->keeper; i++) cs_sleep_ms(10);
        s->rec = 0u;
        cs_log(HUD_LOG, "hud_off", s->keeper);
        return;
    }
    if (s->magic != HUD_MAGIC) {
        for (uint32_t i = 0; i < sizeof(struct hud_state); i++) ((volatile uint8_t *)s)[i] = 0u;
        s->magic = HUD_MAGIC;
    }
    if (!s->q_ok) {
        s->q_ok = fp_match(hud_vu_api[0], ISREC_FP);
        cs_log(HUD_LOG, "hud_qfp", s->q_ok);
    }
    if (!s->pr_ok) {
        s->pr_ok = fp_match(hud_obj_api[1], POSTRENDER_FP);
        cs_log(HUD_LOG, "hud_prfp", s->pr_ok);
    }
    s->rec = 0u;
    s->want.frame_t = 0u;
    s->want.social = 0u;
    s->last_q_ms = s->last_scan_ms = 0u;
    s->win_left = 12u; s->win_ms = 0u;
    s->pr_calls = s->pr_drawn = s->pr_in_scene = 0u;
    s->on = 1u;
    __sync_synchronize();
    pr_register(s);
    cs_log(HUD_LOG, "hud_on", ((uint32_t)CFG(CFG_FRAME) << 8) | ((uint32_t)CFG(CFG_BLINK) << 4) | CFG(CFG_SOCIAL));
    if (!s->kstack) {
        long m = cs_sc6(CS_NR_MMAP2, 0, (long)KEEPER_STACK, 3, 0x22 /* PRIVATE|ANON */, -1, 0);
        if (cs_is_err(m)) { cs_log(HUD_LOG, "hud_nomem", (uint32_t)(-m)); return; }
        s->kstack = (uint32_t)m;
    }
    if (!__sync_bool_compare_and_swap(&s->keeper, 0u, 1u)) return;
    long tid = hud_spawn_thread(hud_keeper, (s->kstack + KEEPER_STACK - 16u) & ~7u);
    if (tid < 0) { s->keeper = 0u; cs_log(HUD_LOG, "hud_keeper_err", (uint32_t)(-tid)); return; }
    cs_log(HUD_LOG, "hud_keeper", (uint32_t)tid);
}

/* Option changed while ON (reason 2): the keeper reads the option bytes every step; this only logs. */
__attribute__((used)) void hud_cfg(int reason)
{
    cs_log(HUD_LOG, "hud_cfg", ((uint32_t)reason << 16) | ((uint32_t)CFG(CFG_FRAME) << 8) |
                               ((uint32_t)CFG(CFG_BLINK) << 4) | CFG(CFG_SOCIAL));
}
