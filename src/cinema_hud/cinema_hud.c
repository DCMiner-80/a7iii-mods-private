/* cinema_hud.c -> CinemaHUD.mod ("Cinema HUD"). Sony A7 III (ILCE-7M3 FW 4.04), SMOD v2 with a submenu.
 * EXPERIMENTAL (cinema-update branch). Display only: draws on the movie OSD plane, never on recorded pixels.
 *
 * What it draws (movie mode only, i.e. while im.elf shows its /dev/mem movie plane):
 *   - Recording red frame (thin / medium / thick, optional blink) while the camera reports MOVIE RECORDING.
 *   - Framing guides (2.39, 2.35, 4:3 | 1:1, 4:5, 9:16), rule of thirds, centre cross.
 *   - Status line: REC mm:ss / STBY, Pro 422 state + caps read from the live encoder table, Film Sims 3D on.
 *     "On + mode" also shows the Record Setting (e.g. "4K 24p 100M") read from Sony's settings store through
 *     libbackup Backup_read (ids camera-confirmed 2026-12-16, NTSC; see cinema_settings.h), and then the Pro 422
 *     tag only for that mode. Read at most once a second, in standby only, never while Sony shows a menu.
 *
 * Recording state = Sony's own WrapperSettingUtil::isMovieRecording (viewUnified2.so +0x2eddb3), which asks model
 * "@M096" for inhibit factor 0x16 bit 3 and returns 1 when the query fails (fails VISIBLE). Called from the
 * keeper thread at 4 Hz only while the movie plane is mapped. Every 10 ms the keeper also re-draws whatever Sony
 * wiped (see hud_fast); "Rec Detect: Off" never calls it.
 * Other mods' state is read through a read-only /dev/mem map; this mod writes nothing outside its own OSD map.
 * No hooks, so it runs next to Recipe Lab / Film Sims 3D (which share EventManager::push).
 *
 * Unknowns, all checked by the camera test guide (docs/CINEMA_UPDATE_CAMERA_TEST_GUIDE.md):
 *   thread safety of the model query and of Backup_read from the keeper thread (a raw clone that shares the
 *   loader thread's TLS), the image-area calibration (cinema_geom.h), the menu heuristic below, PAL labels.
 */
#include <stdint.h>
#include "../cinema_common/cinema_sys.h"
#include "../cinema_common/cinema_geom.h"
#include "../cinema_common/cinema_draw.h"
#include "../cinema_common/cinema_settings.h"

#define HUD_LOG    "/tmp_bt/mods/cinema_hud.log"
#define HUD_MAGIC  0x48554431u   /* "HUD1" */

/* Submenu option bytes at __smod_bss + 0 (pack: --submenu-bss-off 0), in item order. */
enum { CFG_FRAME, CFG_BLINK, CFG_CINE, CFG_SOCIAL, CFG_THIRDS, CFG_CROSS, CFG_STATUS, CFG_RECQ, CFG_N };
#define STATE_OFF 16u

extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
extern long hud_spawn_thread(void (*entry)(void), uint32_t stack_top) __attribute__((visibility("hidden")));
/* viewUnified2.so API table (relocated by RLC1): [0] WrapperSettingUtil::isMovieRecording */
extern const uint32_t hud_vu_api[] __attribute__((visibility("hidden")));

typedef struct {
    uint8_t frame_t;        /* 0 = none */
    uint8_t cine, social;   /* cg guide ids */
    uint8_t thirds, cross, status;
    char    text[44];
} hud_desc_t;

struct hud_state {
    uint32_t magic;
    uint32_t on;            /* 1 between on() and off() */
    uint32_t keeper;        /* 1 while the keeper thread runs */
    uint32_t kstack;
    uint32_t plane_pa;      /* movie plane PA seen in maps (0 = none) */
    uint32_t plane_va;      /* our own rw map of plane_pa */
    uint32_t map_pa[2], map_va[2];
    uint32_t enc_ro;        /* read-only map of PA 0x03e34000 (Pro 422 rows) */
    uint32_t fs_ro;         /* read-only map of PA 0x04860000 (Film Sims 3D shm) */
    uint32_t rec;           /* last answer of the recording query (0/1) */
    uint32_t rec_since;     /* ms when rec went 1 */
    uint32_t busy;          /* Sony overlay (menu) heuristic */
    uint32_t tick;
    uint32_t last_q_ms, last_scan_ms;
    hud_desc_t drawn;       /* what is on the plane now (for exact erase) */
    uint32_t q_ok;          /* 1 = isMovieRecording holds the 4.04 bytes; 0 = never called */
    uint32_t bk_base;       /* libbackup.so base once checked and usable (0 = mode info unavailable) */
    uint32_t bk_state;      /* 0 = not checked, 1 = usable, 2 = refused (bytes / size / failures) */
    uint32_t bk_fail;       /* consecutive failed reads */
    uint32_t last_mode_ms;
    uint8_t  m_fps, m_fmt, m_br, m_pad;   /* last values read (CSET_UNKNOWN = unknown) */
    uint32_t wipes, fast_ticks;            /* this 10 s window: redraws after a Sony wipe / 10 ms checks */
    uint32_t win_ms, win_left;             /* window start, windows still to log */
    uint32_t diag_ms, diag_done;           /* one-shot OSD buffer diagnostic (experimental, 2026-12-17) */
};
_Static_assert(sizeof(struct hud_state) + STATE_OFF <= 16 + 256, "hud_state must fit the BSS");
#define S ((volatile struct hud_state *)(__smod_bss + STATE_OFF))
#define CFG(i) (__smod_bss[(i)])

/* First 16 bytes of WrapperSettingUtil::isMovieRecording in viewUnified2.so 4.04 (sha256 f561a1e5...):
 * push {r7,lr}; movs r2,#0x16; add r7,sp,#0; movs r3,#3; pop.w {r7,lr}; b.w isInhOn@plt. Any other bytes
 * (other firmware, other library build) and the query is never called: the HUD fails closed to "REC --". */
static const uint8_t ISREC_FP[16] = { 0x80, 0xb5, 0x16, 0x22, 0x00, 0xaf, 0x03, 0x23,
                                      0xbd, 0xe8, 0x80, 0x40, 0x71, 0xf6, 0x0d, 0xbb };

static uint32_t isrec_fingerprint_ok(void)
{
    const volatile uint8_t *p = (const volatile uint8_t *)(uintptr_t)(hud_vu_api[0] & ~1u);
    for (int i = 0; i < 16; i++)
        if (p[i] != ISREC_FP[i]) return 0u;
    return 1u;
}

/* ---------------- read-only state of other mods ---------------- */

#define ENC_PAGE_PA   0x03e34000u
#define FS_SHM_PA     0x04860000u
#define FS_MAGIC      0x5A50434Cu
/* Profile row offsets (in page 0x03e34000) and bitrate word offsets per mode, from p422_blocks.h. */
static const uint16_t P422_AVC[6] = { 0x209, 0x079, 0x5f1, 0x529, 0x461, 0x2d1 }; /* 4k24 4k30 hd24 hd30 hd60 hd120 */
static const uint16_t P422_BR[6]  = { 0x21c, 0x08c, 0x604, 0x53c, 0x474, 0x2e4 };

/* 1 = patched (7a .. 02 01 04 06), 0 = stock (64 .. 01 00 05 07), -1 = neither (other firmware / no map). */
static int p422_row(uint32_t base, int i)
{
    if (!base) return -1;
    const volatile uint8_t *p = (const volatile uint8_t *)(base + P422_AVC[i]);
    if (p[0] == 0x7a && p[2] == 0x02 && p[3] == 0x01 && p[4] == 0x04 && p[5] == 0x06) return 1;
    if (p[0] == 0x64 && p[2] == 0x01 && p[3] == 0x00 && p[4] == 0x05 && p[5] == 0x07) return 0;
    return -1;
}

static uint32_t p422_mbps(uint32_t base, int i)
{
    const volatile uint8_t *p = (const volatile uint8_t *)(base + P422_BR[i]);
    uint32_t w = (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
    uint32_t bps64 = w;                       /* units of 64 b/s */
    return (bps64 * 64u + 500000u) / 1000000u;
}

/* ---------------- text helpers ---------------- */

static int put_s(char *b, int n, int max, const char *s) { while (*s && n < max) b[n++] = *s++; return n; }
static int put_u2(char *b, int n, int max, uint32_t v)
{
    if (n + 2 > max) return n;
    v %= 100u;
    b[n++] = (char)('0' + v / 10u);
    b[n++] = (char)('0' + v % 10u);
    return n;
}
static int put_u(char *b, int n, int max, uint32_t v)
{
    char t[10];
    int k = 0;
    do { t[k++] = (char)('0' + v % 10u); v /= 10u; } while (v && k < 10);
    while (k && n < max) b[n++] = t[--k];
    return n;
}

static void build_status(volatile struct hud_state *s, uint32_t now, char *t, int max)
{
    int n = 0;
    if (!CFG(CFG_RECQ) || !s->q_ok) n = put_s(t, n, max, "REC --");
    else if (s->rec) {
        uint32_t sec = (now - s->rec_since) / 1000u;
        n = put_s(t, n, max, "REC ");
        if (sec >= 3600u) { n = put_u(t, n, max, sec / 3600u); n = put_s(t, n, max, ":"); }
        n = put_u2(t, n, max, (sec / 60u) % 60u);
        n = put_s(t, n, max, ":");
        n = put_u2(t, n, max, sec % 60u);
    } else n = put_s(t, n, max, "STBY");
    int mode = -2;                                /* -2 = mode info not shown */
    if (CFG(CFG_STATUS) == 2u) {
        const char *f = s->bk_state == 1u ? cset_format_label(s->m_fmt) : (const char *)0;
        const char *r = s->bk_state == 1u ? cset_fps_label(s->m_fps) : (const char *)0;
        const char *b = s->bk_state == 1u ? cset_bitrate_label(s->m_br) : (const char *)0;
        n = put_s(t, n, max, "  ");
        n = put_s(t, n, max, f ? f : "--");
        n = put_s(t, n, max, " ");
        n = put_s(t, n, max, r ? r : "--");
        if (b) { n = put_s(t, n, max, " "); n = put_s(t, n, max, b); }
        mode = (f && r) ? cset_p422_index(s->m_fmt, s->m_fps) : -1;
    } else n = put_s(t, n, max, "  FPS --");      /* Status Line "On": no settings read */
    int any = 0, bad = 0;
    for (int i = 0; i < 6; i++) { int r = p422_row(s->enc_ro, i); any |= r == 1; bad |= r < 0; }
    if (mode >= 0) {                              /* known mode: tag only that mode's row */
        int r = p422_row(s->enc_ro, mode);
        if (r < 0) n = put_s(t, n, max, "  P422 ?");
        else if (r == 1) { n = put_s(t, n, max, "  P422 "); n = put_u(t, n, max, p422_mbps(s->enc_ro, mode)); }
    } else if (bad) n = put_s(t, n, max, "  P422 ?");
    else if (any) {
        n = put_s(t, n, max, "  P422");
        if (p422_row(s->enc_ro, 0) == 1) { n = put_s(t, n, max, " 4K"); n = put_u(t, n, max, p422_mbps(s->enc_ro, 0)); }
        if (p422_row(s->enc_ro, 2) == 1) { n = put_s(t, n, max, " HD"); n = put_u(t, n, max, p422_mbps(s->enc_ro, 2)); }
        if (p422_row(s->enc_ro, 5) == 1) { n = put_s(t, n, max, " 120P"); n = put_u(t, n, max, p422_mbps(s->enc_ro, 5)); }
    }
    if (s->fs_ro) {
        const volatile uint32_t *w = (const volatile uint32_t *)(uintptr_t)s->fs_ro;
        if (w[0] == FS_MAGIC && w[2] == 1u) n = put_s(t, n, max, "  FS3D");
    }
    t[n] = '\0';
}

/* ---------------- drawing (same routine erases: colour CD_CLEAR) ---------------- */

/* Status text colour: red while the timer runs ("REC 0..."), white otherwise. */
static uint16_t s_rec_colour(const char *t)
{
    return (t[0] == 'R' && t[1] == 'E' && t[2] == 'C' && t[3] == ' ' && t[4] >= '0' && t[4] <= '9') ? CD_RED
                                                                                                     : CD_WHITE;
}

static int frame_px(uint8_t opt) { return opt == 1 ? 2 : opt == 2 ? 4 : opt == 3 ? 8 : 0; }

static void draw_desc(volatile uint16_t *fb, const volatile hud_desc_t *d, int clear)
{
    cg_rect_t r;
    if (d->cine && cg_guide_rect(d->cine, &r))
        cd_outline(fb, r.x, r.y, r.w, r.h, 2, clear ? CD_CLEAR : CD_WHITE);
    if (d->social && cg_guide_rect(d->social, &r))
        cd_outline(fb, r.x, r.y, r.w, r.h, 2, clear ? CD_CLEAR : CD_YELLOW);
    if (d->thirds) {
        cg_image_rect(&r);
        uint16_t c = clear ? CD_CLEAR : CD_GREY;
        cd_fill(fb, r.x + r.w / 3, r.y, 1, r.h, c);
        cd_fill(fb, r.x + 2 * r.w / 3, r.y, 1, r.h, c);
        cd_fill(fb, r.x, r.y + r.h / 3, r.w, 1, c);
        cd_fill(fb, r.x, r.y + 2 * r.h / 3, r.w, 1, c);
    }
    if (d->cross) {
        cg_image_rect(&r);
        int cx = r.x + r.w / 2, cy = r.y + r.h / 2;
        uint16_t c = clear ? CD_CLEAR : CD_WHITE;
        cd_fill(fb, cx - 15, cy, 31, 1, c);
        cd_fill(fb, cx, cy - 15, 1, 31, c);
    }
    if (d->status && d->text[0]) {
        int len = 0;
        while (d->text[len]) len++;
        int bx = 6, by = CG_IMG_Y + 4, bw = len * 6 + 6, bh = 13;
        if (clear) cd_fill(fb, bx, by, bw, bh, CD_CLEAR);
        else {
            char tmp[44];
            for (int i = 0; i <= len && i < 43; i++) tmp[i] = d->text[i];
            tmp[43] = '\0';
            cd_fill(fb, bx, by, bw, bh, CD_BOXBG);
            cd_text(fb, bx + 3, by + 3, tmp, s_rec_colour(tmp));
        }
    }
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
    return px == CD_RED || px == CD_WHITE || px == CD_GREY || px == CD_YELLOW || px == CD_BOXBG;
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

static void desc_copy(volatile hud_desc_t *dst, const hud_desc_t *src)
{
    dst->frame_t = src->frame_t; dst->cine = src->cine; dst->social = src->social;
    dst->thirds = src->thirds; dst->cross = src->cross; dst->status = src->status;
    for (int i = 0; i < 44; i++) dst->text[i] = src->text[i];
}

static void desc_zero(volatile hud_desc_t *d)
{
    d->frame_t = d->cine = d->social = d->thirds = d->cross = d->status = 0u;
    d->text[0] = '\0';
}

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

/* ---------------- wipe follower (2026-12-16 camera: everything blinked) ----------------
 * Sony repaints the movie plane far more often than the 50 ms step, so between two steps our pixels were gone.
 * Every 10 ms the keeper checks one pixel of each element it drew and redraws all of them at once when any is
 * gone. It only re-writes what is already recorded in s->drawn (no new decisions, no Sony calls). */
static int drawn_intact(volatile const uint16_t *fb, const volatile hud_desc_t *d)
{
    cg_rect_t r;
    if (d->frame_t && (fb[d->frame_t / 2u * CD_W + CD_W / 2] != CD_RED ||
                       fb[(CD_H - 1 - d->frame_t / 2u) * CD_W + CD_W / 3] != CD_RED)) return 0;
    if (d->status && d->text[0]) {              /* box background, top-right corner (no glyph, no frame) */
        int len = 0;
        while (len < 43 && d->text[len]) len++;
        if (fb[(CG_IMG_Y + 5) * CD_W + 6 + len * 6 + 4] != CD_BOXBG) return 0;
    }
    if (d->thirds) {
        cg_image_rect(&r);
        if (fb[(r.y + r.h / 3) * CD_W + r.x + r.w / 6] != CD_GREY) return 0;
    }
    if (d->cross) {
        cg_image_rect(&r);
        if (fb[(r.y + r.h / 2) * CD_W + r.x + r.w / 2 + 10] != CD_WHITE) return 0;
    }
    if (d->cine && cg_guide_rect(d->cine, &r)) {   /* letterbox: top line; pillarbox (4:3): left line */
        int at = r.x > 0 ? (r.y + r.h / 2 + 3) * CD_W + r.x : r.y * CD_W + r.x + r.w / 2 + 3;
        if (fb[at] != CD_WHITE) return 0;
    }
    if (d->social && cg_guide_rect(d->social, &r) && fb[(r.y + r.h / 2 + 3) * CD_W + r.x] != CD_YELLOW) return 0;
    return 1;
}

/* One 10 ms check (keeper; also called by the Unicorn test). */
__attribute__((used)) void hud_fast(uint32_t now)
{
    volatile struct hud_state *s = S;
    (void)now;
    volatile uint16_t *fb = (volatile uint16_t *)(uintptr_t)s->plane_va;
    s->fast_ticks++;
    if (!fb || s->busy || !s->on) return;
    const volatile hud_desc_t *d = &s->drawn;
    if (!(d->frame_t | d->status | d->thirds | d->cross | d->cine | d->social)) return;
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

/* ---------------- one-shot OSD buffer diagnostic (experimental, 2026-12-17) ----------------
 * Question: is the movie OSD double-buffered (every HUD element blinks)? The USB-side probe could not see live view,
 * so once per ON, 3 s after the movie plane appears, the keeper samples the plane and the two 0x96000 areas next to
 * it (read-only maps, reads were safe on the camera) 40 times, ~32 ms apart, and logs:
 *   od_map <pa|rw>   every OSD-sized /dev/mem or /dev/stream map im.elf has now
 *   od_nz<b|p|a>     non-zero words of 9600 read, first sample;  od_sh<b|a> words shared with the plane
 *   od_t <ms>        sampling time;  od_<b|p|a> <hash> per sample;  od_chg <b:8><p:8><a:8> changes
 * Reads only; drawing pauses ~1.3 s once. */
#define OD_N 40u
static void od_maps(void)
{
    int fd = (int)cs_sc3(CS_NR_OPEN, (long)"/proc/self/maps", 0, 0);
    if (fd < 0) return;
    char buf[1024], line[160];
    uint32_t ll = 0;
    for (;;) {
        int r = (int)cs_sc3(CS_NR_READ, fd, (long)buf, sizeof(buf));
        if (r <= 0) break;
        for (int i = 0; i < r; i++) {
            if (buf[i] != '\n') { if (ll < sizeof(line) - 1u) line[ll++] = buf[i]; continue; }
            line[ll] = '\0';
            ll = 0;
            int n1 = 0, nh = 0, no = 0;
            uint32_t lo = cs_parse_hex(line, &n1);
            if (n1 <= 0 || line[n1] != '-') continue;
            uint32_t hi = cs_parse_hex(line + n1 + 1, &nh);
            int k = n1 + 1 + nh;
            while (line[k] == ' ') k++;
            int kp = k;
            while (line[k] && line[k] != ' ') k++;
            while (line[k] == ' ') k++;
            uint32_t off = cs_parse_hex(line + k, &no);
            if (hi - lo == CS_OSD_BYTES)
                cs_log(HUD_LOG, "od_map", (off & ~0xfffu) | (line[kp + 1] == 'w' ? 1u : 0u));
        }
    }
    cs_sc3(CS_NR_CLOSE, fd, 0, 0);
}

static uint32_t od_hash(const volatile uint32_t *w, uint32_t *nz)
{
    uint32_t h = 2166136261u, n = 0;
    if (!w) { *nz = 0; return 0; }
    for (uint32_t i = 0; i < CS_OSD_BYTES / 4u; i += 16u) { uint32_t v = w[i]; h = (h ^ v) * 16777619u; if (v) n++; }
    *nz = n;
    return h;
}

static uint32_t od_shared(const volatile uint32_t *a, const volatile uint32_t *b)
{
    uint32_t n = 0;
    if (!a || !b) return 0;
    for (uint32_t i = 0; i < CS_OSD_BYTES / 4u; i += 16u) { uint32_t x = a[i]; if (x && x == b[i]) n++; }
    return n;
}

static void osd_diag(volatile struct hud_state *s)
{
    uint32_t pa = s->plane_pa;
    const volatile uint32_t *ar[3];
    ar[0] = (const volatile uint32_t *)(uintptr_t)cs_map_pa(pa - CS_OSD_BYTES, CS_OSD_BYTES, 1);
    ar[1] = (const volatile uint32_t *)(uintptr_t)s->plane_va;
    ar[2] = (const volatile uint32_t *)(uintptr_t)cs_map_pa(pa + CS_OSD_BYTES, CS_OSD_BYTES, 1);
    od_maps();
    uint32_t h[3][OD_N], nz[3], dummy, chg[3] = { 0, 0, 0 };
    uint32_t t0 = cs_now_ms();
    for (uint32_t k = 0; k < OD_N; k++) {
        for (uint32_t a = 0; a < 3u; a++) {
            h[a][k] = od_hash(ar[a], k ? &dummy : &nz[a]);
            if (k && h[a][k] != h[a][k - 1u]) chg[a]++;
        }
        cs_sleep_ms(10);
    }
    uint32_t t = cs_now_ms() - t0;
    cs_log(HUD_LOG, "od_nzb", nz[0]); cs_log(HUD_LOG, "od_nzp", nz[1]); cs_log(HUD_LOG, "od_nza", nz[2]);
    cs_log(HUD_LOG, "od_shb", od_shared(ar[0], ar[1])); cs_log(HUD_LOG, "od_sha", od_shared(ar[2], ar[1]));
    cs_log(HUD_LOG, "od_t", t);
    cs_log(HUD_LOG, "od_chg", (chg[0] << 16) | (chg[1] << 8) | chg[2]);
    for (uint32_t k = 0; k < OD_N; k++) {
        cs_log(HUD_LOG, "od_b", h[0][k]); cs_log(HUD_LOG, "od_p", h[1][k]); cs_log(HUD_LOG, "od_a", h[2][k]);
    }
    if (ar[0]) cs_sc3(91 /* munmap */, (long)(uintptr_t)ar[0], CS_OSD_BYTES, 0);
    if (ar[2]) cs_sc3(91 /* munmap */, (long)(uintptr_t)ar[2], CS_OSD_BYTES, 0);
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

    /* 1b. One-shot OSD buffer diagnostic, 3 s after the plane appears (not behind a Sony menu). */
    if (fb && !s->diag_done && !s->busy) {
        if (!s->diag_ms) s->diag_ms = now ? now : 1u;
        else if (now - s->diag_ms >= 3000u) { s->diag_done = 1u; osd_diag(s); }
    }

    /* 2. Recording state (4 Hz, movie plane only, option on). */
    if (fb && CFG(CFG_RECQ) && s->q_ok && (!s->last_q_ms || now - s->last_q_ms >= 250u)) {
        s->last_q_ms = now ? now : 1u;
        uint32_t (*is_rec)(uint32_t, uint32_t) = (uint32_t (*)(uint32_t, uint32_t))hud_vu_api[0];
        uint32_t r = is_rec(0u, 0u) ? 1u : 0u;
        if (r != s->rec) {
            s->rec = r;
            if (r) { s->rec_since = now; s->win_left = 12u; s->win_ms = 0u; }
            cs_log(HUD_LOG, "hud_rec", r);
        }
    } else if ((!CFG(CFG_RECQ) || !s->q_ok) && s->rec) {
        s->rec = 0u;
        cs_log(HUD_LOG, "hud_rec", 0u);
    }
    wipe_log(s, now);
    if (!fb) return;

    /* 3. Sony menu / playback on the plane: stop drawing, forget what was drawn (Sony painted over it). */
    int busy = overlay_busy(fb);
    if (busy != (int)s->busy) { s->busy = (uint32_t)busy; cs_log(HUD_LOG, "hud_busy", (uint32_t)busy); }
    if (busy) { desc_zero(&s->drawn); return; }

    /* 3b. Record Setting (Status Line "On + mode"): 1 Hz, standby only (it cannot change while recording). */
    if (CFG(CFG_STATUS) == 2u && s->bk_state == 1u && !s->rec &&
        (!s->last_mode_ms || now - s->last_mode_ms >= 1000u)) {
        s->last_mode_ms = now ? now : 1u;
        uint32_t f = cset_read_u8(s->bk_base, CSET_ID_FORMAT);
        uint32_t r = cset_read_u8(s->bk_base, CSET_ID_FPS);
        uint32_t b = cset_read_u8(s->bk_base, CSET_ID_BITRATE);
        if (f == CSET_UNKNOWN || r == CSET_UNKNOWN || b == CSET_UNKNOWN) {
            if (++s->bk_fail >= 3u) {               /* stop asking; shown as "-- --" from now on */
                s->bk_state = 2u;
                cs_log(HUD_LOG, "hud_bk_off", s->bk_fail);
            }
        } else s->bk_fail = 0u;
        uint32_t packed = (f << 16) | (r << 8) | b;
        if (packed != (((uint32_t)s->m_fmt << 16) | ((uint32_t)s->m_fps << 8) | s->m_br))
            cs_log(HUD_LOG, "hud_mode", packed);
        s->m_fmt = (uint8_t)f; s->m_fps = (uint8_t)r; s->m_br = (uint8_t)b;
    }

    /* 4. Wanted picture. */
    hud_desc_t want;
    want.frame_t = 0u;
    if (s->rec && s->on) {
        int blink_off = CFG(CFG_BLINK) && ((now / 500u) & 1u);
        if (!blink_off) want.frame_t = (uint8_t)frame_px(CFG(CFG_FRAME));
    }
    want.cine = (uint8_t)(CFG(CFG_CINE) <= 3u ? CFG(CFG_CINE) : 0u);                 /* 0, 2.39, 2.35, 4:3 */
    want.social = (uint8_t)(CFG(CFG_SOCIAL) && CFG(CFG_SOCIAL) <= 3u ? CG_GUIDE_11 + CFG(CFG_SOCIAL) - 1u : 0u);
    want.thirds = CFG(CFG_THIRDS) ? 1u : 0u;
    want.cross = CFG(CFG_CROSS) ? 1u : 0u;
    want.status = CFG(CFG_STATUS) ? 1u : 0u;
    want.text[0] = '\0';
    if (want.status) build_status(s, now, want.text, 43);
    if (!s->on) { want.cine = want.social = want.thirds = want.cross = want.status = 0u; }

    /* 5. Erase elements that changed, then draw everything wanted (Sony repaints the plane, so redraw always). */
    volatile hud_desc_t *d = &s->drawn;
    hud_desc_t gone;
    gone.frame_t = d->frame_t != want.frame_t ? d->frame_t : 0u;
    gone.cine = d->cine != want.cine ? d->cine : 0u;
    gone.social = d->social != want.social ? d->social : 0u;
    gone.thirds = d->thirds && !want.thirds;
    gone.cross = d->cross && !want.cross;
    int text_changed = 0;
    for (int i = 0; i < 44; i++) {
        if (d->text[i] != want.text[i]) { text_changed = 1; break; }
        if (!want.text[i]) break;
    }
    gone.status = d->status && (!want.status || text_changed);
    for (int i = 0; i < 44; i++) gone.text[i] = d->text[i];
    draw_desc(fb, &gone, 1);
    draw_desc(fb, &want, 0);
    desc_copy(d, &want);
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

/* libbackup check, run from on()/cfg() (Sony's calling thread), only once "On + mode" is chosen. */
static void bk_check(volatile struct hud_state *s)
{
    if (s->bk_state || CFG(CFG_STATUS) != 2u) return;
    uint32_t base = cset_libbackup();
    uint32_t why = base ? 0u : 1u;
    if (base) {
        cset_dsize_fn ds = (cset_dsize_fn)(uintptr_t)(base + CSET_OFF_DSIZE + 1u);
        if (ds(CSET_ID_FORMAT) != 1 || ds(CSET_ID_FPS) != 1 || ds(CSET_ID_BITRATE) != 1) why = 2u;
    }
    s->bk_base = why ? 0u : base;
    s->bk_state = why ? 2u : 1u;
    s->m_fmt = s->m_fps = s->m_br = CSET_UNKNOWN;
    cs_log(HUD_LOG, "hud_bk", why);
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
    if (s->bk_state == 2u && s->bk_base) s->bk_state = 1u;   /* read failures last only one ON period */
    s->bk_fail = 0u;
    bk_check(s);
    if (!s->enc_ro) s->enc_ro = cs_map_pa(ENC_PAGE_PA, 0x1000u, 1);
    if (!s->fs_ro) s->fs_ro = cs_map_pa(FS_SHM_PA, 0x1000u, 1);
    s->rec = 0u;
    s->last_q_ms = s->last_scan_ms = s->last_mode_ms = 0u;
    s->win_left = 12u; s->win_ms = 0u;
    s->on = 1u;
    __sync_synchronize();
    cs_log(HUD_LOG, "hud_on", ((uint32_t)CFG(CFG_FRAME) << 28) | ((uint32_t)CFG(CFG_BLINK) << 24) |
                              ((uint32_t)CFG(CFG_CINE) << 20) | ((uint32_t)CFG(CFG_SOCIAL) << 16) |
                              ((uint32_t)CFG(CFG_THIRDS) << 12) | ((uint32_t)CFG(CFG_CROSS) << 8) |
                              ((uint32_t)CFG(CFG_STATUS) << 4) | CFG(CFG_RECQ));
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

/* Option changed while ON (reason 2): the keeper reads the option bytes every step; "On + mode" chosen now
 * runs the one-time libbackup check here (Sony's calling thread). Otherwise it only logs. */
__attribute__((used)) void hud_cfg(int reason)
{
    bk_check(S);
    cs_log(HUD_LOG, "hud_cfg", ((uint32_t)reason << 16) | ((uint32_t)CFG(CFG_FRAME) << 12) |
                               ((uint32_t)CFG(CFG_CINE) << 8) | ((uint32_t)CFG(CFG_SOCIAL) << 4) | CFG(CFG_RECQ));
}
