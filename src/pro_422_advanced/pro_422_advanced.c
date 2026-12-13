/* pro_422_advanced.c -> Pro422Advanced.mod ("Pro 422 Advanced"). Sony A7 III (ILCE-7M3 FW 4.04), SMOD v2 + submenu.
 * EXPERIMENTAL (cinema-update). Replaces "Pro 422 Bitrate" in the experimental pack only (never ship both: they
 * patch the same rows).
 *
 * One submenu row per NTSC XAVC S mode: Stock, or High 4:2:2 10-bit at one of the caps generated in
 * gen_p422a_table.py (only stock rows or camera-verified Pro 422 combinations; "422 100M" = stock HRD + 4:2:2,
 * not camera-tested). Defaults = the production Pro 422 Bitrate behaviour (4K 200, HD 194, HD 60p 194 + v7h,
 * 120p 200). Modes left on "Stock" keep the exact 4.04 bytes.
 *
 * Safety (same chain as Pro 422 Bitrate, plus a standby gate):
 *   - LIRO header at PA 0x035c6000 must match 4.04; G+0x3c (0x6433ccac) read only, must be 0 for ON.
 *   - 6K 24p/30p lockout: its signature block 0x63957624 (never written here) must be stock.
 *   - Every block must hold one of its known variants (stock or a known Pro 422 variant), else nothing is written.
 *   - Every write is read back; any failure rolls back everything written in this call.
 *   - Never writes 0x6433ccac, 0x635d6106, 0x63957d66, 0x63957fe2, 0x63957624, 0x63689922 (checked by the generator).
 *   - Option changes while ON (cfg reason 2) are refused while Sony reports movie recording
 *     (WrapperSettingUtil::isMovieRecording, fingerprint-checked; a failed query counts as recording).
 *   - v7h changing either way logs p4a_cycle (1 = now on, 0 = now off): power switch OFF 5 s -> ON is needed.
 * Log: /tmp_bt/mods/pro_422_advanced.log.
 */
#include <stdint.h>
#include "p422a_table.h"

#define LOG_PATH   "/tmp_bt/mods/pro_422_advanced.log"
#define PHYS_DELTA 0x60000000u
#define AVCAM_PHYS 0x035c6000u
#define G3C_PHYS   (0x6433ccacu - PHYS_DELTA)
#define SIXK_SIG   (0x63957624u - PHYS_DELTA)

extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
extern const uint32_t p4a_vu_api[] __attribute__((visibility("hidden")));

static const uint8_t LIRO_HDR[16] = { 0x0a, 0x00, 0x00, 0xea, 0x4f, 0x52, 0x49, 0x4c,
                                      0x04, 0x00, 0x00, 0x00, 0x44, 0x60, 0x5c, 0x63 };
static const uint8_t SIXK_STOCK[4] = { 0x01, 0x4b, 0x7b, 0x44 };
static const uint8_t ISREC_FP[16] = { 0x80, 0xb5, 0x16, 0x22, 0x00, 0xaf, 0x03, 0x23,
                                      0xbd, 0xe8, 0x80, 0x40, 0x71, 0xf6, 0x0d, 0xbb };

static inline long sc3(long n, long a, long b, long c)
{
    register long r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static inline long sc6(long n, long a, long b, long c, long d, long e, long f)
{
    register long r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c,
                  r3 __asm__("r3") = d, r4 __asm__("r4") = e, r5 __asm__("r5") = f;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r3), "r"(r4), "r"(r5), "r"(r7) : "memory");
    return r0;
}

static int pread_all(int fd, uint32_t pa, uint8_t *buf, uint32_t n)
{
    uint32_t got = 0;
    while (got < n) {
        int r = (int)sc6(180, fd, (long)(buf + got), (long)(n - got), 0, (long)(pa + got), 0);
        if (r <= 0) return -1;
        got += (uint32_t)r;
    }
    return 0;
}

static int pwrite_all(int fd, uint32_t pa, const uint8_t *buf, uint32_t n)
{
    uint32_t put = 0;
    while (put < n) {
        int r = (int)sc6(181, fd, (long)(buf + put), (long)(n - put), 0, (long)(pa + put), 0);
        if (r <= 0) return -1;
        put += (uint32_t)r;
    }
    return 0;
}

static int mem_eq(const uint8_t *a, const uint8_t *b, uint32_t n)
{
    for (uint32_t i = 0; i < n; i++)
        if (a[i] != b[i]) return 0;
    return 1;
}

static void log_line(const char *tag, uint32_t v)
{
    char buf[48];
    int n = 0;
    while (tag[n] && n < 30) { buf[n] = tag[n]; n++; }
    buf[n++] = ' ';
    for (int s = 28; s >= 0; s -= 4) {
        unsigned d = (v >> s) & 0xfu;
        buf[n++] = (char)(d < 10u ? '0' + d : 'a' + d - 10u);
    }
    buf[n++] = '\n';
    int fd = (int)sc3(5, (long)LOG_PATH, 0x441, 0644);
    if (fd >= 0) { sc3(4, fd, (long)buf, n); sc3(6, fd, 0, 0); }
}

/* 1 = Sony reports movie recording (or the query cannot be trusted), 0 = standby. UI thread only. */
static int recording_now(void)
{
    const volatile uint8_t *p = (const volatile uint8_t *)(uintptr_t)(p4a_vu_api[0] & ~1u);
    for (int i = 0; i < 16; i++)
        if (p[i] != ISREC_FP[i]) { log_line("p4a_qfp_bad", (uint32_t)i); return 1; }
    uint32_t (*is_rec)(uint32_t, uint32_t) = (uint32_t (*)(uint32_t, uint32_t))p4a_vu_api[0];
    return is_rec(0u, 0u) ? 1 : 0;
}

/* Wanted variant of every block for the given option bytes (all stock when on == 0). Out-of-range option bytes
 * fall back to the mode's default. Returns a bitmask of modes with a non-stock choice. */
static uint32_t plan(int on, const volatile uint8_t *opt, uint8_t *want)
{
    uint32_t mask = 0;
    for (int b = 0; b < P4A_N_BLOCKS; b++) want[b] = 0;
    if (!on) return 0;
    for (int m = 0; m < P4A_N_MODES; m++) {
        uint8_t o = opt[m] < P4A_NOPT[m] ? opt[m] : P4A_DEFAULT[m];
        const p4a_opt_t *po = &P4A_OPT[m * P4A_MAX_OPTS + o];
        for (int k = 0; k < 5; k++) want[P4A_MODE_BLK[m][k]] = po->var[k];
        if (o) mask |= 1u << m;
        if (po->v7h)
            for (int b = P4A_V7H_FIRST; b < P4A_N_BLOCKS; b++) want[b] = 1;
    }
    return mask;
}

static int apply(int on)
{
    const volatile uint8_t *opt = __smod_bss;
    int fd = (int)sc3(5, (long)"/dev/mem", 2 /* O_RDWR */, 0);
    if (fd < 0) { log_line("p4a_open_err", (uint32_t)(-fd)); return -1; }

    uint8_t hdr[16];
    if (pread_all(fd, AVCAM_PHYS, hdr, 16) < 0 || !mem_eq(hdr, LIRO_HDR, 16)) {
        log_line("p4a_liro_bad", 0); sc3(6, fd, 0, 0); return -2;
    }
    uint8_t g3c = 0xff;
    if (pread_all(fd, G3C_PHYS, &g3c, 1) < 0) { log_line("p4a_g3c_err", 0); sc3(6, fd, 0, 0); return -3; }
    if (on && g3c != 0u) { log_line("p4a_g3c_nonzero", g3c); sc3(6, fd, 0, 0); return -4; }
    uint8_t sig[4];
    if (pread_all(fd, SIXK_SIG, sig, 4) < 0) { log_line("p4a_6k_err", 0); sc3(6, fd, 0, 0); return -5; }
    if (!mem_eq(sig, SIXK_STOCK, 4)) {
        log_line("p4a_6k_on", ((uint32_t)sig[0] << 24) | ((uint32_t)sig[1] << 16) | ((uint32_t)sig[2] << 8) | sig[3]);
        sc3(6, fd, 0, 0);
        return -8;
    }

    uint8_t want[P4A_N_BLOCKS], cur[P4A_N_BLOCKS];
    uint32_t mask = plan(on, opt, want);
    uint8_t buf[P4A_MAX_LEN];
    /* 1. Classify every block before writing anything. */
    for (int b = 0; b < P4A_N_BLOCKS; b++) {
        const p4a_blk_t *k = &P4A_BLK[b];
        if (pread_all(fd, k->va - PHYS_DELTA, buf, k->len) < 0) {
            log_line("p4a_pread_err", (uint32_t)b); sc3(6, fd, 0, 0); return -5;
        }
        cur[b] = 0xff;
        for (int v = 0; v < k->nvar; v++)
            if (mem_eq(buf, P4A_POOLB + k->off + v * k->len, k->len)) { cur[b] = (uint8_t)v; break; }
        if (cur[b] == 0xff) { log_line("p4a_unexpected", k->va); sc3(6, fd, 0, 0); return -6; }
    }
    int v7h_was = cur[P4A_V7H_FIRST] != 0, v7h_will = want[P4A_V7H_FIRST] != 0;

    /* 2. Write what differs, read back, roll back everything on any failure. */
    int written = 0, fail = -1;
    for (int b = 0; b < P4A_N_BLOCKS; b++) {
        if (cur[b] == want[b]) continue;
        const p4a_blk_t *k = &P4A_BLK[b];
        const uint8_t *w = P4A_POOLB + k->off + want[b] * k->len;
        if (pwrite_all(fd, k->va - PHYS_DELTA, w, k->len) < 0 || pread_all(fd, k->va - PHYS_DELTA, buf, k->len) < 0 ||
            !mem_eq(buf, w, k->len)) { fail = b; break; }
        written++;
    }
    if (fail >= 0) {
        for (int b = 0; b <= fail; b++) {
            if (cur[b] == want[b]) continue;
            const p4a_blk_t *k = &P4A_BLK[b];
            pwrite_all(fd, k->va - PHYS_DELTA, P4A_POOLB + k->off + cur[b] * k->len, k->len);
        }
        log_line("p4a_write_fail", (uint32_t)fail);
        sc3(6, fd, 0, 0);
        return -7;
    }
    uint8_t g3c2 = 0xff;
    if (pread_all(fd, G3C_PHYS, &g3c2, 1) < 0 || (on && g3c2 != 0u)) {
        log_line("p4a_g3c_after", g3c2); sc3(6, fd, 0, 0); return -9;
    }
    sc3(6, fd, 0, 0);
    uint32_t opts = 0;
    for (int m = 0; m < P4A_N_MODES; m++) opts |= (uint32_t)(opt[m] & 0xfu) << (4 * m);
    log_line(on ? "p4a_on" : "p4a_off", ((uint32_t)written << 24) | (mask << 16) | (opts & 0xffffu));
    log_line("p4a_opts", opts);
    /* v7h has 2 RTOS .text patches: both directions need power switch OFF 5 s -> ON (I-cache). 1 = on, 0 = off */
    if (v7h_was != v7h_will) log_line("p4a_cycle", (uint32_t)v7h_will);
    return 0;
}

/* Lifecycle entry: the core calls it with r0 = 1 (ON) / 0 (OFF). */
__attribute__((used)) int p4a_life(int on)
{
    if (on && recording_now()) { log_line("p4a_rec_refused", 1); return -10; }
    return apply(on);
}

/* An option changed while ON: apply the new plan, unless recording. */
__attribute__((used)) void p4a_cfg(int reason)
{
    if (reason != 2) return;
    if (recording_now()) { log_line("p4a_rec_deferred", 1); return; }
    apply(1);
}
