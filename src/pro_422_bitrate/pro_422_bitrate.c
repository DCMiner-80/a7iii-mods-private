/*
 * Pro422Bitrate.mod — Sony A7 III (ILCE-7M3 FW 4.04) SMOD v2 Toggle Mod
 *
 * 100% RAM-only, 100% .rodata encoder-table patches (30 blocks, 108 bytes total),
 * zero .text code patches, zero hooks, zero forbidden addresses.
 *
 * Covers all 6 NTSC XAVC S high-bitrate modes:
 *   - 4K 24p 100M  -> High 4:2:2 10-bit coding @ 150 Mb/s (CPB 08/06)
 *   - 4K 30p 100M  -> High 4:2:2 10-bit coding @ 150 Mb/s (CPB 08/06)
 *   - HD 24p 50M   -> High 4:2:2 10-bit coding @ 194 Mb/s (CPB 08/06)
 *   - HD 30p 50M   -> High 4:2:2 10-bit coding @ 194 Mb/s (CPB 08/06)
 *   - HD 60p 50M   -> High 4:2:2 10-bit coding @ 194 Mb/s (CPB 08/06)
 *   - HD 120p 100M -> High 4:2:2 10-bit coding @ 200 Mb/s (CPB 08/06)
 *
 * Safety invariants:
 *   - Verifies LIRO magic header at PA 0x035c6000 before any read/write.
 *   - Reads G+0x3c (VA 0x6433ccac, PA 0x0433ccac) and refuses ON unless it is 0x00.
 *     NEVER writes G+0x3c or any forbidden address (0x635d6106, 0x63957d66, 0x63957fe2).
 *   - Verifies every block holds exact 4.04 stock (or target) before writing.
 *   - Reads every written block back; rolls back all written blocks on any failure.
 *   - Logs to /tmp_bt/mods/pro_422_bitrate.log.
 *   - Before writing, logs p422_pre_on / p422_pre_off <mask>: bit i set = block i already held the 4:2:2 target
 *     (read-only; answers whether the patches survived a warm power cycle, 2026-12-08).
 */

#include <stdint.h>
#include "p422_blocks.h"

#define O_RDONLY    0
#define O_WRONLY    1
#define O_RDWR      2
#define O_CREAT     64
#define O_APPEND    1024

#define NR_write    4
#define NR_open     5
#define NR_close    6
#define NR_pread64  180
#define NR_pwrite64 181

#define PHYS_DELTA  0x60000000u
#define AVCAM_PHYS  0x035c6000u
#define G3C_PHYS    (0x6433ccacu - PHYS_DELTA)

static const uint8_t LIRO_HDR[16] = {
    0x0a, 0x00, 0x00, 0xea, 0x4f, 0x52, 0x49, 0x4c,
    0x04, 0x00, 0x00, 0x00, 0x44, 0x60, 0x5c, 0x63
};

static inline long sc3(long n, long a, long b, long c)
{
    register long r7 __asm__("r7") = n;
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    register long r2 __asm__("r2") = c;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static inline long sc6(long n, long a, long b, long c, long d, long e, long f)
{
    register long r7 __asm__("r7") = n;
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    register long r2 __asm__("r2") = c;
    register long r3 __asm__("r3") = d;
    register long r4 __asm__("r4") = e;
    register long r5 __asm__("r5") = f;
    __asm__ volatile("svc #0"
                     : "+r"(r0)
                     : "r"(r1), "r"(r2), "r"(r3), "r"(r4), "r"(r5), "r"(r7)
                     : "memory");
    return r0;
}

static int sys_open(const char *p, int flags, int mode)
{
    return (int)sc3(NR_open, (long)p, flags, mode);
}

static void sys_close(int fd)
{
    sc3(NR_close, fd, 0, 0);
}

static int pread_all(int fd, uint32_t phys, uint8_t *buf, uint32_t n)
{
    uint32_t got = 0;
    while (got < n) {
        int r = (int)sc6(NR_pread64, fd, (long)(buf + got), (long)(n - got),
                         0, (long)(phys + got), 0);
        if (r <= 0) return -1;
        got += (uint32_t)r;
    }
    return 0;
}

static int pwrite_all(int fd, uint32_t phys, const uint8_t *buf, uint32_t n)
{
    uint32_t put = 0;
    while (put < n) {
        int r = (int)sc6(NR_pwrite64, fd, (long)(buf + put), (long)(n - put),
                         0, (long)(phys + put), 0);
        if (r <= 0) return -1;
        put += (uint32_t)r;
    }
    return 0;
}

static int mem_eq(const uint8_t *a, const uint8_t *b, uint32_t n)
{
    for (uint32_t i = 0; i < n; i++) {
        if (a[i] != b[i]) return 0;
    }
    return 1;
}

static void log_line(const char *tag, uint32_t val)
{
    char buf[64];
    int p = 0;
    while (tag[p] && p < 44) {
        buf[p] = tag[p];
        p++;
    }
    buf[p++] = ' ';
    for (int sh = 28; sh >= 0; sh -= 4) {
        uint32_t d = (val >> sh) & 0xfu;
        buf[p++] = (char)(d < 10 ? ('0' + d) : ('a' + d - 10));
    }
    buf[p++] = '\n';

    int fd = sys_open("/tmp_bt/mods/pro_422_bitrate.log", O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd >= 0) {
        sc3(NR_write, fd, (long)buf, p);
        sys_close(fd);
    }
}

/*
 * SMOD v2 lifecycle entry point:
 *   on != 0 -> apply all 30 blocks (6 NTSC modes)
 *   on == 0 -> restore all 30 blocks back to exact 4.04 stock bytes
 * Returns 0 on success, negative error code on refusal/failure.
 */
__attribute__((visibility("default")))
int p422_life(void *bss, int on)
{
    (void)bss;
    int fd = sys_open("/dev/mem", O_RDWR, 0);
    if (fd < 0) {
        log_line("open_err", (uint32_t)(-fd));
        return -1;
    }

    /* 1. Verify LIRO header at PA 0x035c6000 */
    uint8_t hdr[16];
    if (pread_all(fd, AVCAM_PHYS, hdr, 16) < 0 || !mem_eq(hdr, LIRO_HDR, 16)) {
        log_line("liro_bad", 0);
        sys_close(fd);
        return -2;
    }

    /* 2. Read G+0x3c (never written); refuse ON unless it is 0x00 */
    uint8_t g3c = 0xff;
    if (pread_all(fd, G3C_PHYS, &g3c, 1) < 0) {
        log_line("g3c_read_err", 0);
        sys_close(fd);
        return -3;
    }
    if (on && g3c != 0x00) {
        log_line("g3c_nonzero", g3c);
        sys_close(fd);
        return -4;
    }

    /* 2b. Lockout: the "6K 24p/30p" mod shares the HD encoder rows and is incompatible with v7h.
     *     Its signature block (0x63957624, never written by this mod) must be stock, else refuse ON and OFF. */
    {
        static const uint8_t SIXK_SIG_STOCK[4] = { 0x01, 0x4b, 0x7b, 0x44 };
        uint8_t sig[4];
        if (pread_all(fd, 0x63957624u - PHYS_DELTA, sig, 4) < 0) {
            log_line("sixk_sig_err", 0);
            sys_close(fd);
            return -5;
        }
        if (!mem_eq(sig, SIXK_SIG_STOCK, 4)) {
            log_line("p422_6k_on", ((uint32_t)sig[0] << 24) | ((uint32_t)sig[1] << 16) | ((uint32_t)sig[2] << 8) | sig[3]);
            sys_close(fd);
            return -8;
        }
    }

    /* 3. Inspect all 198 blocks (30 Pro 422 + 168 v7h APS-C 1080p 60p oversampled) before writing anything */
    uint8_t prev[TOTAL_BYTES];
    uint8_t need[N_BLOCKS];
    uint32_t pre_cnt = 0; /* count of blocks already holding TARGET before this call */
    for (int i = 0; i < N_BLOCKS; i++) {
        uint32_t pa  = BLK[i].va - PHYS_DELTA;
        uint32_t off = BLK[i].off;
        uint32_t len = BLK[i].len;
        if (pread_all(fd, pa, prev + off, len) < 0) {
            log_line("pread_err", (uint32_t)i);
            sys_close(fd);
            return -5;
        }
        int is_stock  = mem_eq(prev + off, STOCK_BYTES + off, len);
        int is_target = mem_eq(prev + off, TARGET_BYTES + off, len);
        if (!is_stock && !is_target) {
            log_line("unexpected_blk", BLK[i].va);
            sys_close(fd);
            return -6;
        }
        if (is_target) pre_cnt++;
        if (on) {
            need[i] = is_target ? 0 : 1;
        } else {
            need[i] = is_stock ? 0 : 1;
        }
    }

    /* 3b. Read-only state report: count of blocks already patched before this call (0xc6 = all 198). */
    log_line(on ? "p422_pre_on" : "p422_pre_off", pre_cnt);

    /* 4. Apply writes with rollback on any write or read-back failure */
    int written = 0;
    int fail_idx = -1;
    for (int i = 0; i < N_BLOCKS; i++) {
        if (!need[i]) continue;
        uint32_t pa  = BLK[i].va - PHYS_DELTA;
        uint32_t off = BLK[i].off;
        uint32_t len = BLK[i].len;
        const uint8_t *want = on ? (TARGET_BYTES + off) : (STOCK_BYTES + off);
        uint8_t rb[MAX_BLK_LEN];
        if (pwrite_all(fd, pa, want, len) < 0 ||
            pread_all(fd, pa, rb, len) < 0 ||
            !mem_eq(rb, want, len)) {
            fail_idx = i;
            break;
        }
        written++;
    }

    if (fail_idx >= 0) {
        for (int j = 0; j <= fail_idx; j++) {
            if (!need[j]) continue;
            pwrite_all(fd, BLK[j].va - PHYS_DELTA, prev + BLK[j].off, BLK[j].len);
        }
        log_line("write_fail_rb", (uint32_t)fail_idx);
        sys_close(fd);
        return -7;
    }

    /* 5. Final G+0x3c safety check */
    uint8_t g3c_after = 0xff;
    if (pread_all(fd, G3C_PHYS, &g3c_after, 1) < 0 || (on && g3c_after != 0x00)) {
        log_line("g3c_after_bad", g3c_after);
        sys_close(fd);
        return -8;
    }

    log_line(on ? "p422_on" : "p422_off", (uint32_t)written);
    sys_close(fd);
    return 0;
}
