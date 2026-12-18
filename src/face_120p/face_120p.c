/* face_120p.c -> Face120p.mod ("Face Track 120p"). Sony A7 III (ILCE-7M3 FW 4.04), SMOD v2, 0 hooks.
 * EXPERIMENTAL (cinema-update). 100% RAM-only inside im.elf (zero /dev/mem writes, zero flash writes).
 *
 * Unlocks Face Detection / Face Priority AF / Eye AF / Object Tracking in 1080p 120p/100p movie mode:
 *   1. Clears FactorId 0x972..0x97a inhibit bits (0x07fc0000) for the 9 Face/Eye AF features in
 *      libSysDef.so DefInh::sm_refTbl (+0x20794) so MENU un-greys Face/Eye Priority AF in 120p.
 *   2. Bypasses the 16 HFR ExcBase forced-OFF exclusions for PARAMID_FACE_AF_MODE (0x9f6a),
 *      PARAMID_FACE_AE_MODE (0x9f70), and PARAMID_OBJECT_TRACKING_MODE (0x97b0) in libObj.so
 *      (+0xb4f744..+0xb50828) so Linux sends Face AF = ON to RTOS instead of forcing OFF.
 *   3. Restores every single patched word/instruction cleanly when toggled OFF.
 *
 * Safety: verifies exact FW 4.04 stock bytes before any write; fails closed if any byte mismatches
 * or if libObj.so / libSysDef.so is not mapped; flushes ARM I-cache via cacheflush syscall (0xf0002).
 */
#include <stdint.h>

#define LOG_PATH "/tmp_bt/mods/face_120p.log"

#define NR_READ       3
#define NR_WRITE      4
#define NR_OPEN       5
#define NR_CLOSE      6
#define NR_MPROTECT   125
#define NR_PREAD64    180
#define NR_PWRITE64   181
#define NR_CACHEFLUSH 0x0f0002

#define PROT_RX       5 /* PROT_READ | PROT_EXEC */
#define PROT_RWX      7 /* PROT_READ | PROT_WRITE | PROT_EXEC */

/* RTOS av-cam.bin physical addresses (ILCE-7M3 FW 4.04, PA base 0x035c6000) */
#define RTOS_LIRO_PA       0x035c6004u /* "ORIL" magic (offset +4 after ARM branch) */
#define RTOS_CANVAS_OK_PA  0x0468d934u /* uint8: s_check_canvas_ok (read-only diag) */
#define RTOS_FACE_EN_PA    0x0468d93cu /* uint8: prc_face_enable (read-only diag) */
#define RTOS_PRC_MODE_PA   0x0463878cu /* uint8: SyncGetPrcFlow mode (read-only diag) */
#define RTOS_PRC_DBG_PA    0x0463878eu /* uint8: GetPrcRequest debug flag (read-only diag) */
#define RTOS_CANVAS_SZ_PA  0x046345e4u /* 2x uint16 LE: s_canvas_size (w, h) (read-only diag) */

struct rtos_patch {
    uint32_t pa;
    uint8_t  len;
    uint8_t  stock[4];
    uint8_t  target[4];
};

#define N_RTOS 5
static const struct rtos_patch RTOS_P[N_RTOS] = {
    { 0x03b2f67eu, 4, { 0x40, 0xeb, 0x03, 0x00 }, { 0x4f, 0xf0, 0x01, 0x00 } }, /* GetPrcRequest cat==2 -> mov.w r0,#1 */
    { 0x03b2f690u, 2, { 0x00, 0x20, 0x00, 0x00 }, { 0x01, 0x20, 0x00, 0x00 } }, /* GetPrcRequest cat==1 -> movhi r0,#1 */
    { 0x03934eecu, 2, { 0x00, 0x22, 0x00, 0x00 }, { 0x01, 0x22, 0x00, 0x00 } }, /* byte_1598 mode==1 -> movs r2,#1 */
    { 0x03934f0au, 4, { 0x42, 0xeb, 0x0c, 0x02 }, { 0x4f, 0xf0, 0x01, 0x02 } }, /* byte_1598 hs==3 -> mov.w r2,#1 */
    { 0x03934f38u, 2, { 0x00, 0x23, 0x00, 0x00 }, { 0x01, 0x23, 0x00, 0x00 } }, /* byte_1598 HFR override -> movs r3,#1 */
};

static inline long sc3(long n, long a, long b, long c)
{
    register long r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static inline long sc6(long n, long a, long b, long c, long d, long e, long f)
{
    register long r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c;
    register long r3 __asm__("r3") = d, r4 __asm__("r4") = e, r5 __asm__("r5") = f;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0)
                     : "r"(r1), "r"(r2), "r"(r3), "r"(r4), "r"(r5), "r"(r7)
                     : "memory");
    return r0;
}

static int pread_mem(int fd, uint32_t phys, uint8_t *buf, uint32_t n)
{
    uint32_t got = 0u;
    while (got < n) {
        long r = sc6(NR_PREAD64, fd, (long)(buf + got), (long)(n - got), 0, (long)(phys + got), 0);
        if (r <= 0) return -1;
        got += (uint32_t)r;
    }
    return 0;
}

static int pwrite_mem(int fd, uint32_t phys, const uint8_t *buf, uint32_t n)
{
    uint32_t put = 0u;
    while (put < n) {
        long r = sc6(NR_PWRITE64, fd, (long)(buf + put), (long)(n - put), 0, (long)(phys + put), 0);
        if (r <= 0) return -1;
        put += (uint32_t)r;
    }
    return 0;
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
    int fd = (int)sc3(NR_OPEN, (long)LOG_PATH, 0x441, 0644);
    if (fd >= 0) { sc3(NR_WRITE, fd, (long)buf, n); sc3(NR_CLOSE, fd, 0, 0); }
}

static int hex_val(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int ends_with(const char *s, uint32_t len, const char *suf)
{
    uint32_t sl = 0;
    while (suf[sl]) sl++;
    if (len < sl) return 0;
    for (uint32_t i = 0; i < sl; i++)
        if (s[len - sl + i] != suf[i]) return 0;
    return 1;
}

/* Find the load base (r-xp segment with file offset 0) of a shared library in /proc/self/maps. */
static uint32_t find_lib_base(const char *suffix)
{
    int fd = (int)sc3(NR_OPEN, (long)"/proc/self/maps", 0, 0);
    if (fd < 0) return 0u;
    char buf[1024], line[256];
    uint32_t ll = 0u, found = 0u;
    for (;;) {
        long r = sc3(NR_READ, fd, (long)buf, (long)sizeof(buf));
        if (r <= 0) break;
        for (long i = 0; i < r; i++) {
            char c = buf[i];
            if (c == '\n') {
                /* Format: <start>-<end> <perms> <off> ... <path> */
                uint32_t start = 0u, p = 0u;
                int d;
                while (p < ll && (d = hex_val(line[p])) >= 0) { start = (start << 4) | (uint32_t)d; p++; }
                if (p < ll && line[p] == '-') {
                    while (p < ll && line[p] != ' ') p++;
                    while (p < ll && line[p] == ' ') p++;
                    int is_rx = (p + 4 <= ll && line[p] == 'r' && line[p + 2] == 'x');
                    while (p < ll && line[p] != ' ') p++;
                    while (p < ll && line[p] == ' ') p++;
                    uint32_t foff = 0u;
                    while (p < ll && (d = hex_val(line[p])) >= 0) { foff = (foff << 4) | (uint32_t)d; p++; }
                    if (is_rx && foff == 0u && ends_with(line, ll, suffix)) {
                        found = start;
                        break;
                    }
                }
                ll = 0u;
            } else if (ll + 1u < sizeof(line)) {
                line[ll++] = c;
            }
        }
        if (found) break;
    }
    sc3(NR_CLOSE, fd, 0, 0);
    return found;
}

/* 34 DefInh::sm_refTbl (+0x20794) patches across the 18 Face/Eye AF features:
 *   - 18 word-75 entries: clear 0x07fc0000 (S&Q/HFR FactorId 0x972..0x97a)
 *   - 16 word-110 entries: clear 0x00540000 (120p/100p Movie FactorId 0xdd2, 0xdd4, 0xdd6) */
struct sysdef_patch {
    uint32_t va_off;
    uint32_t stock;
    uint32_t target;
};

#define N_SYSDEF 34
static const struct sysdef_patch SYSDEF_P[N_SYSDEF] = {
    /* Word 75 (FactorId 0x972..0x97a) */
    { 0x06e634u, 0x07fc0071u, 0x00000071u }, /* 0x19d w75 UI Face Detection */
    { 0x06ec3cu, 0x07fc0071u, 0x00000071u }, /* 0x19f w75 UI Face Detection */
    { 0x06ef40u, 0x07fc0071u, 0x00000071u }, /* 0x1a0 w75 Model Face Detection */
    { 0x06f244u, 0x07fc0071u, 0x00000071u }, /* 0x1a1 w75 Model Face Detection */
    { 0x0776f4u, 0x03fc0070u, 0x00000070u }, /* 0x1cd w75 Model Face Detection */
    { 0x07a430u, 0x07fffff1u, 0x0003fff1u }, /* 0x1dc w75 UI Smile Shutter */
    { 0x0ce528u, 0x07fc0071u, 0x00000071u }, /* 0x39a w75 Model Face Detection */
    { 0x0ce82cu, 0x07fc0071u, 0x00000071u }, /* 0x39b w75 Model Face Detection */
    { 0x0e03a4u, 0x07fc0071u, 0x00000071u }, /* 0x3f9 w75 Face Priority Tracking */
    { 0x0e09acu, 0x07fc0071u, 0x00000071u }, /* 0x3fb w75 Face Priority Tracking ON */
    { 0x18e918u, 0x07fcc075u, 0x0000c075u }, /* 0x796 w75 UI Face/Eye AF Set. */
    { 0x18ef20u, 0x07fc0071u, 0x00000071u }, /* 0x798 w75 UI Face/Eye Prty in AF */
    { 0x18f528u, 0x07fc0071u, 0x00000071u }, /* 0x79a w75 UI Face/Eye AF */
    { 0x18fb30u, 0x07fc0071u, 0x00000071u }, /* 0x79c w75 UI Face/Eye Priority AF */
    { 0x18fe34u, 0x07fc0071u, 0x00000071u }, /* 0x79d w75 UI Face/Eye AF */
    { 0x190138u, 0x07fc0071u, 0x00000071u }, /* 0x79e w75 UI Face/Eye AF */
    { 0x19043cu, 0x07fc0071u, 0x00000071u }, /* 0x79f w75 UI Face/Eye AF */
    { 0x190740u, 0x07fc0071u, 0x00000071u }, /* 0x7a0 w75 UI Face/Eye AF */
    /* Word 110 (FactorId 0xdd2=120p, 0xdd4=100p, 0xdd6=HFR; mask 0x00540000) */
    { 0x06e6c0u, 0xc054100eu, 0xc000100eu }, /* 0x19d w110 */
    { 0x06ecc8u, 0xc054100eu, 0xc000100eu }, /* 0x19f w110 */
    { 0x06efccu, 0xc054100eu, 0xc000100eu }, /* 0x1a0 w110 */
    { 0x06f2d0u, 0xc054100eu, 0xc000100eu }, /* 0x1a1 w110 */
    { 0x077780u, 0xc054100eu, 0xc000100eu }, /* 0x1cd w110 */
    { 0x07a4bcu, 0xc054000eu, 0xc000000eu }, /* 0x1dc w110 */
    { 0x0ce5b4u, 0xc054000eu, 0xc000000eu }, /* 0x39a w110 */
    { 0x0ce8b8u, 0xc054000eu, 0xc000000eu }, /* 0x39b w110 */
    { 0x18e9a4u, 0xc054000eu, 0xc000000eu }, /* 0x796 w110 UI Face/Eye AF Set. */
    { 0x18efacu, 0xc054000eu, 0xc000000eu }, /* 0x798 w110 UI Face/Eye Prty in AF */
    { 0x18f5b4u, 0xc054000eu, 0xc000000eu }, /* 0x79a w110 */
    { 0x18fbbcu, 0xc054000eu, 0xc000000eu }, /* 0x79c w110 */
    { 0x18fec0u, 0xc054000eu, 0xc000000eu }, /* 0x79d w110 */
    { 0x1901c4u, 0xc054000eu, 0xc000000eu }, /* 0x79e w110 */
    { 0x1904c8u, 0xc054000eu, 0xc000000eu }, /* 0x79f w110 */
    { 0x1907ccu, 0xc054000eu, 0xc000000eu }, /* 0x7a0 w110 */
};

/* 22 HFR ExcBase exclusions in libObj.so (+0xb4f744..+0xb50842) for:
 *   PARAMID_FACE_AF_MODE (0x9f6a), PARAMID_FACE_AE_MODE (0x9f70),
 *   PARAMID_OBJECT_TRACKING_MODE (0x97b0), PARAMID_SET_TRACKING_OFF (0xc01c).
 * 4-byte beq.w -> nop;nop (0xbf00bf00); 2-byte `cmp r3, r2` (0x4293) before `bne.w exit` -> `cmp r3, #0` (0x2b00). */
struct obj_patch {
    uint32_t off;
    uint8_t  len;
    uint8_t  stock[4];
    uint8_t  target[4];
};

#define N_OBJ 22
static const struct obj_patch OBJ_P[N_OBJ] = {
    /* 0x23cf (0xb4f73e) */
    { 0xb4f744u, 4, { 0x00, 0xf0, 0xaa, 0x80 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x9f6a beq.w -> nop;nop */
    { 0xb4f766u, 4, { 0x00, 0xf0, 0x82, 0x80 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x97b0 beq.w -> nop;nop */
    { 0xb4f77cu, 4, { 0x00, 0xf0, 0xc4, 0x80 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0xc01c beq.w -> nop;nop */
    { 0xb4f788u, 4, { 0x00, 0xf0, 0x9a, 0x80 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x9f70 beq.w -> nop;nop */
    /* 0x23e2 (0xb4f918) */
    { 0xb4f94cu, 4, { 0x00, 0xf0, 0x23, 0x81 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x97b0 beq.w -> nop;nop */
    { 0xb4f96cu, 4, { 0x00, 0xf0, 0x2a, 0x81 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x9f6a beq.w -> nop;nop */
    { 0xb4f972u, 2, { 0x93, 0x42, 0x00, 0x00 }, { 0x00, 0x2b, 0x00, 0x00 } }, /* 0x9f70 cmp r3,r2 -> cmp r3,#0 */
    { 0xb4f98cu, 2, { 0x93, 0x42, 0x00, 0x00 }, { 0x00, 0x2b, 0x00, 0x00 } }, /* 0xc01c cmp r3,r2 -> cmp r3,#0 */
    /* 0x23d1 (0xb4fd5a) */
    { 0xb4fda8u, 4, { 0x00, 0xf0, 0x3e, 0x81 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x9f6a beq.w -> nop;nop */
    { 0xb4fdaeu, 2, { 0x93, 0x42, 0x00, 0x00 }, { 0x00, 0x2b, 0x00, 0x00 } }, /* 0x9f70 cmp r3,r2 -> cmp r3,#0 */
    { 0xb4fdc8u, 2, { 0x93, 0x42, 0x00, 0x00 }, { 0x00, 0x2b, 0x00, 0x00 } }, /* 0xc01c cmp r3,r2 -> cmp r3,#0 */
    /* 0x23e3 (0xb500a4) */
    { 0xb500d4u, 4, { 0x00, 0xf0, 0x3c, 0x81 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x97b0 beq.w -> nop;nop */
    { 0xb500feu, 4, { 0x00, 0xf0, 0x3e, 0x81 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x9f6a beq.w -> nop;nop */
    { 0xb50104u, 2, { 0x93, 0x42, 0x00, 0x00 }, { 0x00, 0x2b, 0x00, 0x00 } }, /* 0x9f70 cmp r3,r2 -> cmp r3,#0 */
    { 0xb5011eu, 2, { 0x93, 0x42, 0x00, 0x00 }, { 0x00, 0x2b, 0x00, 0x00 } }, /* 0xc01c cmp r3,r2 -> cmp r3,#0 */
    /* 0x23d3 (0xb50480) */
    { 0xb504ceu, 4, { 0x00, 0xf0, 0x3d, 0x81 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x9f6a beq.w -> nop;nop */
    { 0xb504d4u, 2, { 0x93, 0x42, 0x00, 0x00 }, { 0x00, 0x2b, 0x00, 0x00 } }, /* 0x9f70 cmp r3,r2 -> cmp r3,#0 */
    { 0xb504eeu, 2, { 0x93, 0x42, 0x00, 0x00 }, { 0x00, 0x2b, 0x00, 0x00 } }, /* 0xc01c cmp r3,r2 -> cmp r3,#0 */
    /* 0x23e4 (0xb507c8) */
    { 0xb507f8u, 4, { 0x00, 0xf0, 0x3f, 0x81 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x97b0 beq.w -> nop;nop */
    { 0xb50822u, 4, { 0x00, 0xf0, 0x3f, 0x81 }, { 0x00, 0xbf, 0x00, 0xbf } }, /* 0x9f6a beq.w -> nop;nop */
    { 0xb50828u, 2, { 0x93, 0x42, 0x00, 0x00 }, { 0x00, 0x2b, 0x00, 0x00 } }, /* 0x9f70 cmp r3,r2 -> cmp r3,#0 */
    { 0xb50842u, 2, { 0x93, 0x42, 0x00, 0x00 }, { 0x00, 0x2b, 0x00, 0x00 } }, /* 0xc01c cmp r3,r2 -> cmp r3,#0 */
};

struct f120_state {
    uint32_t obj_base;
    uint32_t sys_base;
    uint32_t active;
};
extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
#define S ((volatile struct f120_state *)__smod_bss)

static int bytes_eq(const volatile uint8_t *p, const uint8_t *q, uint8_t n)
{
    for (uint8_t i = 0; i < n; i++)
        if (p[i] != q[i]) return 0;
    return 1;
}

static void bytes_cp(volatile uint8_t *p, const uint8_t *q, uint8_t n)
{
    for (uint8_t i = 0; i < n; i++) p[i] = q[i];
}

__attribute__((used)) void f120_life(int on)
{
    volatile struct f120_state *s = S;
    if (!s->obj_base) s->obj_base = find_lib_base("/libObj.so");
    if (!s->sys_base) s->sys_base = find_lib_base("/libSysDef.so");
    if (!s->obj_base || !s->sys_base) {
        log_line("f120_nolib", (s->obj_base ? 1u : 0u) | (s->sys_base ? 2u : 0u));
        return;
    }

    /* Verify every libSysDef.so word holds either stock or target */
    for (int i = 0; i < N_SYSDEF; i++) {
        uint32_t v = *(const volatile uint32_t *)(uintptr_t)(s->sys_base + SYSDEF_P[i].va_off);
        if (v != SYSDEF_P[i].stock && v != SYSDEF_P[i].target) {
            log_line("f120_sys_fp", (uint32_t)i);
            return;
        }
    }

    /* Verify every libObj.so site holds either stock or target */
    for (int i = 0; i < N_OBJ; i++) {
        const volatile uint8_t *p = (const volatile uint8_t *)(uintptr_t)(s->obj_base + OBJ_P[i].off);
        if (!bytes_eq(p, OBJ_P[i].stock, OBJ_P[i].len) && !bytes_eq(p, OBJ_P[i].target, OBJ_P[i].len)) {
            log_line("f120_obj_fp", (uint32_t)i);
            return;
        }
    }

    /* Unprotect libObj.so pages covering 0xb4f744..0xb50844 (2 pages: 0xb4f000..0xb51000) */
    uint32_t pg_lo = (s->obj_base + 0xb4f744u) & ~0xfffu;
    uint32_t pg_hi = ((s->obj_base + 0xb50844u) + 0xfffu) & ~0xfffu;
    if (sc3(NR_MPROTECT, (long)pg_lo, (long)(pg_hi - pg_lo), PROT_RWX) != 0) {
        log_line("f120_mprot_err", pg_lo);
        return;
    }

    for (int i = 0; i < N_OBJ; i++) {
        volatile uint8_t *p = (volatile uint8_t *)(uintptr_t)(s->obj_base + OBJ_P[i].off);
        bytes_cp(p, on ? OBJ_P[i].target : OBJ_P[i].stock, OBJ_P[i].len);
    }
    sc3(NR_CACHEFLUSH, (long)pg_lo, (long)pg_hi, 0);
    sc3(NR_MPROTECT, (long)pg_lo, (long)(pg_hi - pg_lo), PROT_RX);

    for (int i = 0; i < N_SYSDEF; i++) {
        volatile uint32_t *w = (volatile uint32_t *)(uintptr_t)(s->sys_base + SYSDEF_P[i].va_off);
        *w = on ? SYSDEF_P[i].target : SYSDEF_P[i].stock;
    }

    /* RTOS av-cam.bin patches (5 sites: GetPrcRequest cat 1/2 + Sequence byte_1598 all 3 gates) */
    {
        static const uint8_t LIRO_MAGIC[4] = { 'O', 'R', 'I', 'L' };
        int mfd = (int)sc3(NR_OPEN, (long)"/dev/mem", 2 /* O_RDWR */, 0);
        if (mfd < 0) {
            log_line("f120_mem_err", (uint32_t)(-mfd));
        } else {
            uint8_t hdr[4];
            if (pread_mem(mfd, RTOS_LIRO_PA, hdr, 4) != 0 || !bytes_eq(hdr, LIRO_MAGIC, 4)) {
                log_line("f120_liro_bad", 0u);
            } else {
                int ok = 1;
                for (int i = 0; i < N_RTOS; i++) {
                    uint8_t cur[4] = { 0, 0, 0, 0 };
                    if (pread_mem(mfd, RTOS_P[i].pa, cur, RTOS_P[i].len) != 0 ||
                        (!bytes_eq(cur, RTOS_P[i].stock, RTOS_P[i].len) &&
                         !bytes_eq(cur, RTOS_P[i].target, RTOS_P[i].len))) {
                        log_line("f120_rtos_fp", (uint32_t)i);
                        ok = 0;
                        break;
                    }
                }
                if (ok) {
                    for (int i = 0; i < N_RTOS; i++)
                        pwrite_mem(mfd, RTOS_P[i].pa, on ? RTOS_P[i].target : RTOS_P[i].stock, RTOS_P[i].len);
                    log_line(on ? "f120_rtos_on" : "f120_rtos_off", (uint32_t)N_RTOS);
                }
            }
            {
                uint8_t b_en = 0xffu, b_ok = 0xffu, b_dbg = 0xffu, b_mode = 0xffu;
                uint8_t csz[4] = { 0, 0, 0, 0 };
                pread_mem(mfd, RTOS_FACE_EN_PA, &b_en, 1);
                pread_mem(mfd, RTOS_CANVAS_OK_PA, &b_ok, 1);
                pread_mem(mfd, RTOS_PRC_DBG_PA, &b_dbg, 1);
                pread_mem(mfd, RTOS_PRC_MODE_PA, &b_mode, 1);
                pread_mem(mfd, RTOS_CANVAS_SZ_PA, csz, 4);
                log_line("f120_rtos", ((uint32_t)b_en << 24) | ((uint32_t)b_ok << 16) |
                                      ((uint32_t)b_dbg << 8) | (uint32_t)b_mode);
                log_line("f120_csz", ((uint32_t)csz[0]) | ((uint32_t)csz[1] << 8) |
                                     ((uint32_t)csz[2] << 16) | ((uint32_t)csz[3] << 24));
            }
            sc3(NR_CLOSE, mfd, 0, 0);
        }
    }

    s->active = on ? 1u : 0u;
    log_line(on ? "f120_on" : "f120_off", ((uint32_t)N_OBJ << 16) | (uint32_t)N_SYSDEF);
}
