/* cinema_hud.c -> CinemaHUD.mod ("Cinema HUD"). Sony A7 III (ILCE-7M3 FW 4.04), SMOD v2 with a submenu.
 * EXPERIMENTAL (cinema-update branch). Display only: draws on the movie OSD plane, never on recorded pixels.
 *
 * Slimmed 2026-12-17 (user): only what the stock firmware lacks.
 *   - Recording red frame (thin / medium / thick, optional blink) while the camera reports MOVIE RECORDING.
 *   - Social guides 1:1, 4:5, 9:16 (yellow outline).
 * Removed: status line (REC / STBY / mode / Pro 422 / FS3D text), cine guides, thirds, centre cross (Sony has
 * Grid Line and Marker Display), the libbackup Record Setting read, the read-only Pro 422 / Film Sims 3D maps and
 * the one-shot OSD diagnostic. The mod now maps nothing but the movie plane and never calls libbackup.
 *
 * Recording state = Sony's own WrapperSettingUtil::isMovieRecording (viewUnified2.so +0x2eddb3), which asks model
 * "@M096" for inhibit factor 0x16 bit 3. Called from the keeper thread at 4 Hz only while the movie plane is
 * mapped, and only when its first 16 bytes are the 4.04 bytes (otherwise no red frame, ever: fails closed).
 * Sony clears and redraws the single movie plane in place every ~0.2-0.3 s (camera diagnostic 2026-12-17), so
 * every ~30 ms the keeper re-draws whatever was wiped (hud_fast); a short flicker remains.
 * No hooks, so it runs next to Recipe Lab / Film Sims 3D (which share EventManager::push).
 */
#include <stdint.h>
#include "../cinema_common/cinema_sys.h"
#include "../cinema_common/cinema_geom.h"
#include "../cinema_common/cinema_draw.h"

#define HUD_LOG    "/tmp_bt/mods/cinema_hud.log"
#define HUD_MAGIC  0x48554432u   /* "HUD2" (slim layout) */

/* Submenu option bytes at __smod_bss + 0 (pack: --submenu-bss-off 0), in item order. */
enum { CFG_FRAME, CFG_BLINK, CFG_SOCIAL, CFG_N };
#define STATE_OFF 16u

extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
extern long hud_spawn_thread(void (*entry)(void), uint32_t stack_top) __attribute__((visibility("hidden")));
/* viewUnified2.so API table (relocated by RLC1): [0] WrapperSettingUtil::isMovieRecording */
extern const uint32_t hud_vu_api[] __attribute__((visibility("hidden")));

typedef struct {
    uint8_t frame_t;        /* 0 = none, else border px */
    uint8_t social;         /* cg guide id, 0 = none */
} hud_desc_t;

struct hud_state {
    uint32_t magic;
    uint32_t on;            /* 1 between on() and off() */
    uint32_t keeper;        /* 1 while the keeper thread runs */
    uint32_t kstack;
    uint32_t plane_pa;      /* movie plane PA seen in maps (0 = none) */
    uint32_t plane_va;      /* our own rw map of plane_pa */
    uint32_t map_pa[2], map_va[2];
    uint32_t rec;           /* last answer of the recording query (0/1) */
    uint32_t busy;          /* Sony overlay (menu) heuristic */
    uint32_t tick;
    uint32_t last_q_ms, last_scan_ms;
    hud_desc_t drawn;       /* what is on the plane now (for exact erase) */
    uint8_t  pad[2];
    uint32_t q_ok;          /* 1 = isMovieRecording holds the 4.04 bytes; 0 = never called */
    uint32_t wipes, fast_ticks;            /* this 10 s window: redraws after a Sony wipe / fast checks */
    uint32_t win_ms, win_left;             /* window start, windows still to log */
};
_Static_assert(sizeof(struct hud_state) + STATE_OFF <= 16 + 256, "hud_state must fit the BSS");
#define S ((volatile struct hud_state *)(__smod_bss + STATE_OFF))
#define CFG(i) (__smod_bss[(i)])

/* First 16 bytes of WrapperSettingUtil::isMovieRecording in viewUnified2.so 4.04 (sha256 f561a1e5...):
 * push {r7,lr}; movs r2,#0x16; add r7,sp,#0; movs r3,#3; pop.w {r7,lr}; b.w isInhOn@plt. Any other bytes
 * (other firmware, other library build) and the query is never called: no red frame is ever drawn (fails closed). */
static const uint8_t ISREC_FP[16] = { 0x80, 0xb5, 0x16, 0x22, 0x00, 0xaf, 0x03, 0x23,
                                      0xbd, 0xe8, 0x80, 0x40, 0x71, 0xf6, 0x0d, 0xbb };

static uint32_t isrec_fingerprint_ok(void)
{
    const volatile uint8_t *p = (const volatile uint8_t *)(uintptr_t)(hud_vu_api[0] & ~1u);
    for (int i = 0; i < 16; i++)
        if (p[i] != ISREC_FP[i]) return 0u;
    return 1u;
}

/* ---------------- drawing (same routine erases: colour CD_CLEAR) ---------------- */

static int frame_px(uint8_t opt) { return opt == 1 ? 2 : opt == 2 ? 4 : opt == 3 ? 8 : 0; }

static void draw_desc(volatile uint16_t *fb, const volatile hud_desc_t *d, int clear)
{
    cg_rect_t r;
    if (d->social && cg_guide_rect(d->social, &r))
        cd_outline(fb, r.x, r.y, r.w, r.h, 2, clear ? CD_CLEAR : CD_YELLOW);
    if (d->frame_t) cd_outline(fb, 0, 0, CD_W, CD_H, d->frame_t, clear ? CD_CLEAR : CD_RED);
}

/* ---------------- Sony overlay heuristic ----------------
 * In live view the image area of the plane is almost all transparent. A menu / Fn panel / playback screen paints
 * it opaque. 48 sample points (chosen off every line this mod draws) with alpha >= 8 that are not one of our
 * colours: 36 or more = Sony is showing something big, so the HUD stops drawing until it goes away.
 * NOT camera-verified (test guide step H4). */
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

static void desc_zero(volatile hud_desc_t *d) { d->frame_t = d->social = 0u; }

static uint32_t own_map(volatile struct hud_state *s, uint32_t pa)
{
    for (int i = 0; i < 2; i++)
        if (s->map_va[i] && s->map_pa[i] == pa) return s->map_va[i];
    for (int i = 0; i < 2; i++) {
        if (s->map_va[i]) continue;
        uint32_t va = cs_map_pa(pa, CS_OSD_BYTES, 3);
        if (!va) { cs_log(HUD_LOG, "hud_map_err", pa); return 0u; }
        s->map_pa[i] = pa;
        s->map_va[i] = va;
        return va;
    }
    return 0u;   /* more than two planes seen: never map a third */
}

/* ---------------- wipe follower ----------------
 * Sony clears and redraws the movie plane in place every ~0.2-0.3 s. Between steps the keeper checks one pixel
 * of each element it drew and redraws them at once when any is gone (only what s->drawn records). */
static int drawn_intact(volatile const uint16_t *fb, const volatile hud_desc_t *d)
{
    cg_rect_t r;
    if (d->frame_t && (fb[d->frame_t / 2u * CD_W + CD_W / 2] != CD_RED ||
                       fb[(CD_H - 1 - d->frame_t / 2u) * CD_W + CD_W / 3] != CD_RED)) return 0;
    if (d->social && cg_guide_rect(d->social, &r) && fb[(r.y + r.h / 2 + 3) * CD_W + r.x] != CD_YELLOW) return 0;
    return 1;
}

/* One fast check (keeper; also called by the Unicorn test). */
__attribute__((used)) void hud_fast(uint32_t now)
{
    volatile struct hud_state *s = S;
    (void)now;
    volatile uint16_t *fb = (volatile uint16_t *)(uintptr_t)s->plane_va;
    s->fast_ticks++;
    if (!fb || s->busy || !s->on) return;
    const volatile hud_desc_t *d = &s->drawn;
    if (!(d->frame_t | d->social)) return;
    if (drawn_intact(fb, d)) return;
    draw_desc(fb, d, 0);
    s->wipes++;
}

/* Every 10 s for the first 2 minutes after ON or after a recording starts: "hud_wipes <wipes:16><checks:16>". */
static void wipe_log(volatile struct hud_state *s, uint32_t now)
{
    if (!s->win_left) return;
    if (!s->win_ms) { s->win_ms = now ? now : 1u; s->wipes = s->fast_ticks = 0u; return; }
    if (now - s->win_ms < 10000u) return;
    uint32_t w = s->wipes > 0xffffu ? 0xffffu : s->wipes, t = s->fast_ticks > 0xffffu ? 0xffffu : s->fast_ticks;
    cs_log(HUD_LOG, s->rec ? "hud_wipes_rec" : "hud_wipes", (w << 16) | t);
    s->win_ms = now ? now : 1u;
    s->wipes = s->fast_ticks = 0u;
    s->win_left--;
}

__attribute__((used)) void hud_step(uint32_t now)
{
    volatile struct hud_state *s = S;
    s->tick++;

    /* 1. Which plane is shown (every 500 ms). A plane that is no longer listed is never written again. */
    if (!s->last_scan_ms || now - s->last_scan_ms >= 500u) {
        s->last_scan_ms = now ? now : 1u;
        uint32_t pa = cs_find_movie_plane();
        if (pa != s->plane_pa) {
            cs_log(HUD_LOG, "hud_plane", pa);
            s->plane_pa = pa;
            s->plane_va = pa ? own_map(s, pa) : 0u;
            desc_zero(&s->drawn);          /* new or gone plane: nothing of ours is on it */
        }
    }
    volatile uint16_t *fb = (volatile uint16_t *)(uintptr_t)s->plane_va;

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
    wipe_log(s, now);
    if (!fb) return;

    /* 3. Sony menu / playback on the plane: stop drawing, forget what was drawn (Sony painted over it). */
    int busy = overlay_busy(fb);
    if (busy != (int)s->busy) { s->busy = (uint32_t)busy; cs_log(HUD_LOG, "hud_busy", (uint32_t)busy); }
    if (busy) { desc_zero(&s->drawn); return; }

    /* 4. Wanted picture. */
    hud_desc_t want;
    want.frame_t = 0u;
    if (s->rec && s->on) {
        int blink_off = CFG(CFG_BLINK) && ((now / 500u) & 1u);
        if (!blink_off) want.frame_t = (uint8_t)frame_px(CFG(CFG_FRAME));
    }
    want.social = (uint8_t)(s->on && CFG(CFG_SOCIAL) && CFG(CFG_SOCIAL) <= 3u ? CG_GUIDE_11 + CFG(CFG_SOCIAL) - 1u : 0u);

    /* 5. Erase elements that changed, then draw everything wanted (Sony repaints the plane, so redraw always). */
    volatile hud_desc_t *d = &s->drawn;
    hud_desc_t gone;
    gone.frame_t = d->frame_t != want.frame_t ? d->frame_t : 0u;
    gone.social = d->social != want.social ? d->social : 0u;
    draw_desc(fb, &gone, 1);
    draw_desc(fb, &want, 0);
    d->frame_t = want.frame_t;
    d->social = want.social;
}

/* ---------------- keeper thread ---------------- */

#define KEEPER_STACK 0x10000u

static void hud_keeper(void)
{
    volatile struct hud_state *s = S;
    uint32_t all[2] = { 0xffffffffu, 0xffffffffu };
    cs_sc6(CS_NR_RTSIGMASK, 0 /* SIG_BLOCK */, (long)all, 0, 8, 0, 0);
    uint32_t last = 0u;
    while (s->magic == HUD_MAGIC && s->on) {
        uint32_t now = cs_now_ms();
        if (!last || now - last >= 50u) { hud_step(now); last = now ? now : 1u; }
        else hud_fast(now);
        cs_sleep_ms(10);
    }
    s->keeper = 0u;
    __sync_synchronize();
}

static void erase_all(volatile struct hud_state *s)
{
    /* Only the plane im.elf shows right now, through our own map. */
    if (s->plane_va && s->plane_pa && cs_find_movie_plane() == s->plane_pa)
        draw_desc((volatile uint16_t *)(uintptr_t)s->plane_va, &s->drawn, 1);
    desc_zero(&s->drawn);
}

__attribute__((used)) void hud_life(int on)
{
    volatile struct hud_state *s = S;
    if (!on) {
        s->on = 0u;
        __sync_synchronize();
        for (int i = 0; i < 40 && s->keeper; i++) cs_sleep_ms(10);   /* keeper polls every 50 ms */
        erase_all(s);
        s->rec = 0u;
        cs_log(HUD_LOG, "hud_off", s->keeper);
        return;
    }
    if (s->magic != HUD_MAGIC) {
        for (uint32_t i = 0; i < sizeof(struct hud_state); i++) ((volatile uint8_t *)s)[i] = 0u;
        s->magic = HUD_MAGIC;
    }
    if (!s->q_ok) {
        s->q_ok = isrec_fingerprint_ok();
        cs_log(HUD_LOG, "hud_qfp", s->q_ok);
    }
    s->rec = 0u;
    s->last_q_ms = s->last_scan_ms = 0u;
    s->win_left = 12u; s->win_ms = 0u;
    s->on = 1u;
    __sync_synchronize();
    cs_log(HUD_LOG, "hud_on", ((uint32_t)CFG(CFG_FRAME) << 8) | ((uint32_t)CFG(CFG_BLINK) << 4) | CFG(CFG_SOCIAL));
    if (!s->kstack) {
        long m = cs_sc6(CS_NR_MMAP2, 0, (long)KEEPER_STACK, 3, 0x22 /* PRIVATE|ANON */, -1, 0);
        if (cs_is_err(m)) { cs_log(HUD_LOG, "hud_nomem", (uint32_t)(-m)); return; }
        s->kstack = (uint32_t)m;
    }
    if (!__sync_bool_compare_and_swap(&s->keeper, 0u, 1u)) return;   /* still running from before */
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
