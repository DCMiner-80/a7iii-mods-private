/*
 * no_tv_nag.c -> NoTvNag.mod ("Remove NTSC/PAL Banner"). Sony A7 III (ILCE-7M3 FW 4.04) SMOD v2 toggle.
 * RAM-only, inside im.elf only: 2 x 2 bytes of viewUnified2.so code in this process's memory.
 * Nothing on /setting, Backup.bin, flash or the RTOS side; a battery pull (or OFF) restores stock.
 *
 * viewUnified2.so (4.04, sha256 f561a1e5...) has two void functions whose only effect is to show
 * the TV-system caution: message 0x0e87 ("Running on PAL.") or 0x089e ("Running on NTSC."):
 *   +0x283910  (shows it via vtable +0x1bc, then sets the "shown" byte obj+0x151)
 *   +0x2862d4  (shows it via obj+4 vtable +0x68)
 * Both start with "push {r4-r7,lr}; sub sp,#0xc" (f0 b5 83 b0). ON replaces the first halfword with
 * "bx lr" (70 47), so the function returns before showing anything. OFF writes f0 b5 back.
 * The NTSC/PAL Selector menu item itself is not touched.
 *
 * The cold-boot caution appears before the MODS pack is loaded, so ON only stops later showings
 * (e.g. after power switch OFF -> ON, which keeps im.elf and this patch in RAM).
 *
 * Writes go through /proc/self/mem (the same path the MLV2 launcher uses for its viewUnified2 hooks),
 * then the ARM cacheflush syscall. Every byte is verified before writing and read back after.
 */

#include <stdint.h>

#define O_RDONLY    0
#define O_WRONLY    1
#define O_RDWR      2
#define O_CREAT     64
#define O_APPEND    1024

#define NR_read     3
#define NR_write    4
#define NR_open     5
#define NR_close    6
#define NR_pread64  180
#define NR_pwrite64 181
#define NR_cacheflush 0xf0002

#define LOG_PATH "/tmp_bt/mods/no_tv_nag.log"

#define N_BLOCKS 2

/* Bytes after the patched halfword must also match (sub sp,#0xc + the next instruction), so a
 * different viewUnified2.so build is refused. */
typedef struct {
    uint32_t off;
    uint8_t  ctx[8];   /* expected stock bytes at off (first 2 are the patched halfword) */
} blk_t;

static const blk_t BLK[N_BLOCKS] = {
    { 0x283910u, { 0xf0, 0xb5, 0x83, 0xb0, 0x04, 0x46, 0x00, 0xaf } },
    { 0x2862d4u, { 0xf0, 0xb5, 0x83, 0xb0, 0x00, 0xaf, 0xf9, 0x1d } },
};
static const uint8_t PATCH[2] = { 0x70, 0x47 }; /* bx lr */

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

static int sys_open(const char *p, int flags, int mode) { return (int)sc3(NR_open, (long)p, flags, mode); }
static void sys_close(int fd) { sc3(NR_close, fd, 0, 0); }

static int prd(int fd, uint32_t a, uint8_t *buf, uint32_t n)
{
    uint32_t got = 0;
    while (got < n) {
        int r = (int)sc6(NR_pread64, fd, (long)(buf + got), (long)(n - got), 0, (long)(a + got), 0);
        if (r <= 0) return -1;
        got += (uint32_t)r;
    }
    return 0;
}

static int pwr(int fd, uint32_t a, const uint8_t *buf, uint32_t n)
{
    uint32_t put = 0;
    while (put < n) {
        int r = (int)sc6(NR_pwrite64, fd, (long)(buf + put), (long)(n - put), 0, (long)(a + put), 0);
        if (r <= 0) return -1;
        put += (uint32_t)r;
    }
    return 0;
}

static int mem_eq(const uint8_t *a, const uint8_t *b, uint32_t n)
{
    for (uint32_t i = 0; i < n; i++) if (a[i] != b[i]) return 0;
    return 1;
}

static void log_line(const char *tag, uint32_t val)
{
    char buf[64];
    int p = 0;
    while (tag[p] && p < 44) { buf[p] = tag[p]; p++; }
    buf[p++] = ' ';
    for (int sh = 28; sh >= 0; sh -= 4) {
        uint32_t d = (val >> sh) & 0xfu;
        buf[p++] = (char)(d < 10 ? ('0' + d) : ('a' + d - 10));
    }
    buf[p++] = '\n';
    int fd = sys_open(LOG_PATH, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd >= 0) { sc3(NR_write, fd, (long)buf, p); sys_close(fd); }
}

/* Find the base of the "r-xp 00000000 ... /viewUnified2.so" mapping in /proc/self/maps.
 * Line format: "1403a000-14884000 r-xp 00000000 b3:0f 123 /lib/viewUnified2.so". */
static uint32_t find_base(void)
{
    static const char NAME[] = "/viewUnified2.so";
    char buf[1024];
    char line[256];
    int ll = 0;
    uint32_t base = 0;
    int fd = sys_open("/proc/self/maps", O_RDONLY, 0);
    if (fd < 0) return 0;
    for (;;) {
        int r = (int)sc3(NR_read, fd, (long)buf, sizeof(buf));
        if (r <= 0) break;
        for (int i = 0; i < r; i++) {
            char c = buf[i];
            if (c != '\n') { if (ll < (int)sizeof(line) - 1) line[ll++] = c; continue; }
            line[ll] = 0;
            /* name at end of line? */
            int nl = (int)sizeof(NAME) - 1, ok = ll >= nl;
            for (int k = 0; ok && k < nl; k++) if (line[ll - nl + k] != NAME[k]) ok = 0;
            /* perms "r-xp" and offset "00000000" after the range */
            int dash = 0;
            while (dash < ll && line[dash] != '-') dash++;
            int sp = dash;
            while (sp < ll && line[sp] != ' ') sp++;
            if (ok && sp + 14 < ll && line[sp + 1] == 'r' && line[sp + 3] == 'x') {
                int zero = 1;
                for (int k = 0; k < 8; k++) if (line[sp + 6 + k] != '0') zero = 0;
                if (zero) {
                    uint32_t v = 0;
                    int good = dash == 8;
                    for (int k = 0; good && k < 8; k++) {
                        char h = line[k];
                        uint32_t d = (h >= '0' && h <= '9') ? (uint32_t)(h - '0')
                                   : (h >= 'a' && h <= 'f') ? (uint32_t)(h - 'a' + 10) : 99u;
                        if (d > 15) good = 0; else v = (v << 4) | d;
                    }
                    if (good) base = v;
                }
            }
            ll = 0;
        }
        if (base) break;
    }
    sys_close(fd);
    return base;
}

__attribute__((visibility("default")))
int notv_life(void *bss, int on)
{
    (void)bss;
    uint32_t base = find_base();
    if (!base) { log_line("notv_nobase", 0); return -1; }
    log_line("notv_base", base);

    int fd = sys_open("/proc/self/mem", O_RDWR, 0);
    if (fd < 0) { log_line("notv_open_err", (uint32_t)(-fd)); return -2; }

    uint8_t cur[8];
    uint8_t need[N_BLOCKS];
    uint32_t pre = 0;
    for (int i = 0; i < N_BLOCKS; i++) {
        if (prd(fd, base + BLK[i].off, cur, 8) < 0) { log_line("notv_rd_err", (uint32_t)i); sys_close(fd); return -3; }
        int tail_ok = mem_eq(cur + 2, BLK[i].ctx + 2, 6);
        int is_stock = tail_ok && mem_eq(cur, BLK[i].ctx, 2);
        int is_patch = tail_ok && mem_eq(cur, PATCH, 2);
        if (!is_stock && !is_patch) { log_line("notv_unexpected", (uint32_t)i); sys_close(fd); return -4; }
        if (is_patch) pre |= 1u << i;
        need[i] = on ? (uint8_t)!is_patch : (uint8_t)!is_stock;
    }
    log_line(on ? "notv_pre_on" : "notv_pre_off", pre);

    uint32_t wrote = 0;
    for (int i = 0; i < N_BLOCKS; i++) {
        if (!need[i]) continue;
        uint32_t a = base + BLK[i].off;
        const uint8_t *want = on ? PATCH : BLK[i].ctx;
        if (pwr(fd, a, want, 2) < 0 || prd(fd, a, cur, 2) < 0 || !mem_eq(cur, want, 2)) {
            log_line("notv_wr_fail", (uint32_t)i);
            /* undo everything written so far, including a partial write of this block */
            for (int j = i; j >= 0; j--) {
                if (j == i || (wrote & (1u << j))) {
                    const uint8_t *back = on ? BLK[j].ctx : PATCH;
                    pwr(fd, base + BLK[j].off, back, 2);
                    sc3(NR_cacheflush, (long)(base + BLK[j].off), (long)(base + BLK[j].off + 2), 0);
                }
            }
            sys_close(fd);
            return -5;
        }
        sc3(NR_cacheflush, (long)a, (long)(a + 2), 0);
        wrote |= 1u << i;
    }
    sys_close(fd);
    log_line(on ? "notv_on" : "notv_off", wrote);
    return 0;
}
