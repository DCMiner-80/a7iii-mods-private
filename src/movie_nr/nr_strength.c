/*
 * nr_strength.c -> NRMedium.mod ("NR Medium", NR_LEVEL=1) and NRStrong.mod ("NR Strong", NR_LEVEL=2).
 * Sony A7 III (ILCE-7M3 FW 4.04) SMOD v2 toggles. RAM-only, live data RAM only (2 blocks, 16 B),
 * no code patch, no hooks, no power cycle.
 *
 * NR::CalcGnr (luma) and NR::CalcCnr (chroma), Movie case, interpolate every ISO-dependent NR
 * setting against one shared knot table (0x64341c14; 0x64341c24 for index 1). X = gain
 * (256 per stop above base; S-Log3 ISO 3200 = 512). Stock knots (768, 1536, 2048, 2560), so up
 * to ISO 6400 S-Log3 every setting sits at its first (weakest) value.
 *
 * Squeezing the knots makes every ISO above base use Sony's own high-ISO NR settings (luma
 * and chroma, the whole consistent set, values Sony already uses at high ISO):
 *   NR Medium: (0, 1, 2, 65535) -> 3rd-knot settings (stock ISO-25600-class point, x=2048)
 *   NR Strong: (0, 1, 2, 3)     -> 4th-knot settings (stock maximum, x>=2560)
 * At base ISO (gain 0) the first knot still applies (unchanged).
 * The two mods write the same 16 bytes; each refuses (unexpected bytes) while the other is ON.
 * OFF writes the exact stock bytes back.
 */

#include <stdint.h>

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

#define N_BLOCKS    2
#define MAX_LEN     8

typedef struct {
    uint32_t phys;
    uint32_t len;
    uint8_t  orig[MAX_LEN];
    uint8_t  patch[MAX_LEN];
} nr_block_t;

static const uint8_t LIRO_HDR[16] = {
    0x0a, 0x00, 0x00, 0xea, 0x4f, 0x52, 0x49, 0x4c,
    0x04, 0x00, 0x00, 0x00, 0x44, 0x60, 0x5c, 0x63
};

#if NR_LEVEL == 1
#define NR_TAG "nrmd"
#define NR_LOG "/tmp_bt/mods/nr_medium.log"
#define NR_ENTRY nrmd_life
#define K3_LO 0xff
#define K3_HI 0xff
#elif NR_LEVEL == 2
#define NR_TAG "nrst"
#define NR_LOG "/tmp_bt/mods/nr_strong.log"
#define NR_ENTRY nrst_life
#define K3_LO 0x03
#define K3_HI 0x00
#else
#error "NR_LEVEL must be 1 or 2"
#endif

static const nr_block_t BLOCKS[N_BLOCKS] = {
    {
        0x64341c14u - PHYS_DELTA, 8,
        { 0x00, 0x03, 0x00, 0x06, 0x00, 0x08, 0x00, 0x0a },
        { 0x00, 0x00, 0x01, 0x00, 0x02, 0x00, K3_LO, K3_HI }
    },
    {
        0x64341c24u - PHYS_DELTA, 8,
        { 0x00, 0x03, 0x00, 0x06, 0x00, 0x08, 0x00, 0x0a },
        { 0x00, 0x00, 0x01, 0x00, 0x02, 0x00, K3_LO, K3_HI }
    }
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

    int fd = sys_open(NR_LOG, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd >= 0) {
        sc3(NR_write, fd, (long)buf, p);
        sys_close(fd);
    }
}

__attribute__((visibility("default")))
int NR_ENTRY(void *bss, int on)
{
    (void)bss;
    int fd = sys_open("/dev/mem", O_RDWR, 0);
    if (fd < 0) {
        log_line("open_err", (uint32_t)(-fd));
        return -1;
    }

    uint8_t hdr[16];
    if (pread_all(fd, AVCAM_PHYS, hdr, 16) < 0 || !mem_eq(hdr, LIRO_HDR, 16)) {
        log_line("liro_bad", 0);
        sys_close(fd);
        return -2;
    }

    uint8_t g3c = 0xff;
    if (pread_all(fd, G3C_PHYS, &g3c, 1) < 0) {
        log_line("g3c_rd_err", 0);
        sys_close(fd);
        return -3;
    }
    if (on && g3c != 0x00) {
        log_line("g3c_nz", g3c);
        sys_close(fd);
        return -4;
    }

    uint8_t cur[MAX_LEN];
    uint8_t need_write[N_BLOCKS];
    uint32_t pre_cnt = 0;
    for (int i = 0; i < N_BLOCKS; i++) {
        uint32_t len = BLOCKS[i].len;
        if (pread_all(fd, BLOCKS[i].phys, cur, len) < 0) {
            log_line("rd_err", (uint32_t)i);
            sys_close(fd);
            return -5;
        }
        int is_orig = mem_eq(cur, BLOCKS[i].orig, len);
        int is_patch = mem_eq(cur, BLOCKS[i].patch, len);
        if (is_patch) pre_cnt++;
        if (!is_orig && !is_patch) {
            log_line("unexpected_blk", (uint32_t)i);
            sys_close(fd);
            return -6;
        }
        need_write[i] = on ? (uint8_t)(!is_patch) : (uint8_t)(!is_orig);
    }
    log_line(on ? NR_TAG "_pre_on" : NR_TAG "_pre_off", pre_cnt);

    uint8_t wrote[N_BLOCKS];
    for (int i = 0; i < N_BLOCKS; i++) wrote[i] = 0;
    uint32_t written_cnt = 0;

    for (int i = 0; i < N_BLOCKS; i++) {
        if (!need_write[i]) continue;
        const uint8_t *want = on ? BLOCKS[i].patch : BLOCKS[i].orig;
        uint32_t len = BLOCKS[i].len;

        if (pwrite_all(fd, BLOCKS[i].phys, want, len) < 0 ||
            pread_all(fd, BLOCKS[i].phys, cur, len) < 0 ||
            !mem_eq(cur, want, len)) {
            log_line("wr_fail", (uint32_t)i);
            for (int j = i; j >= 0; j--) {
                if (wrote[j] || j == i) {
                    const uint8_t *prev = on ? BLOCKS[j].orig : BLOCKS[j].patch;
                    pwrite_all(fd, BLOCKS[j].phys, prev, BLOCKS[j].len);
                }
            }
            sys_close(fd);
            return -7;
        }
        wrote[i] = 1;
        written_cnt++;
    }

    sys_close(fd);
    log_line(on ? NR_TAG "_on" : NR_TAG "_off", written_cnt);
    return 0;
}
