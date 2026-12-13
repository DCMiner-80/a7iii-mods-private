/* cinema_sys.h — freestanding Linux ARM syscalls and OSD-plane discovery for Cinema mods (im.elf process).
 *
 * Movie OSD plane (camera-verified 2026-12-08, HANDOFF §4.32): in movie mode im.elf shows one 640x480x2 plane
 * mapped from /dev/mem at a PA >= 0xfe000000 (0xfe33a000 on the test camera). We find it in /proc/self/maps and
 * draw through OUR OWN read-write /dev/mem map of that PA, made once per PA and never unmapped, so a stale plane
 * can only receive pixels nobody sees; it can never fault inside im.elf.
 *
 * Every helper here is read-only with respect to Sony state except the own OSD map writes done by the caller.
 */
#ifndef CINEMA_SYS_H
#define CINEMA_SYS_H
#include <stdint.h>

#define CS_NR_READ      3
#define CS_NR_WRITE     4
#define CS_NR_OPEN      5
#define CS_NR_CLOSE     6
#define CS_NR_NANOSLEEP 162
#define CS_NR_RTSIGMASK 175
#define CS_NR_MMAP2     192
#define CS_NR_CLOCKGET  263

#define CS_O_RDONLY_SYNC 0x101000
#define CS_O_RDWR_SYNC   0x101002
#define CS_O_LOGAPPEND   0x441      /* O_WRONLY|O_CREAT|O_APPEND */

static inline long cs_sc3(long n, long a, long b, long c)
{
    register long r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static inline long cs_sc6(long n, long a, long b, long c, long d, long e, long f)
{
    register long r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c,
                  r3 __asm__("r3") = d, r4 __asm__("r4") = e, r5 __asm__("r5") = f;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r3), "r"(r4), "r"(r5), "r"(r7) : "memory");
    return r0;
}

static inline int cs_is_err(long r) { return r < 0 && r > -4096; }

static inline void cs_sleep_ms(long ms)
{
    long ts[2] = { ms / 1000, (ms % 1000) * 1000000L };
    cs_sc3(CS_NR_NANOSLEEP, (long)ts, 0, 0);
}

/* Monotonic milliseconds (wraps after ~49 days; differences stay correct). */
static inline uint32_t cs_now_ms(void)
{
    long ts[2] = { 0, 0 };
    cs_sc3(CS_NR_CLOCKGET, 1 /* CLOCK_MONOTONIC */, (long)ts, 0);
    return (uint32_t)ts[0] * 1000u + (uint32_t)(ts[1] / 1000000L);
}

/* "tag xxxxxxxx\n" appended to path. */
static inline void cs_log(const char *path, const char *tag, uint32_t v)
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
    int fd = (int)cs_sc3(CS_NR_OPEN, (long)path, CS_O_LOGAPPEND, 0644);
    if (fd >= 0) {
        cs_sc3(CS_NR_WRITE, fd, (long)buf, n);
        cs_sc3(CS_NR_CLOSE, fd, 0, 0);
    }
}

static inline uint32_t cs_parse_hex(const char *p, int *len)
{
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

static inline int cs_has(const char *line, const char *needle)
{
    for (int q = 0; line[q]; q++) {
        int k = 0;
        while (needle[k] && line[q + k] == needle[k]) k++;
        if (!needle[k]) return 1;
    }
    return 0;
}

#define CS_MOVIE_PA_MIN 0xfe000000u
#define CS_OSD_BYTES    0x96000u

/* PA of the movie OSD plane im.elf has mapped right now (rw /dev/mem map of exactly 640x480x2 at a PA in the
 * display area), or 0 when none (photo mode, playback, menu screens that unmap it). Read-only scan. */
static inline uint32_t cs_find_movie_plane(void)
{
    uint32_t found = 0u;
    int fd = (int)cs_sc3(CS_NR_OPEN, (long)"/proc/self/maps", 0, 0);
    if (fd < 0) return 0u;
    char buf[2048];
    int fill = 0;
    for (;;) {
        int r = (int)cs_sc3(CS_NR_READ, fd, (long)(buf + fill), (long)(sizeof(buf) - 1u - (unsigned)fill));
        if (r <= 0) break;
        fill += r;
        buf[fill] = '\0';
        int pos = 0;
        for (int i = 0; i < fill; i++) {
            if (buf[i] != '\n') continue;
            buf[i] = '\0';
            const char *line = buf + pos;
            int n1 = 0;
            uint32_t lo = cs_parse_hex(line, &n1);
            if (n1 > 0 && line[n1] == '-') {
                int nh = 0, no = 0;
                uint32_t hi = cs_parse_hex(line + n1 + 1, &nh);
                int k = n1 + 1 + nh;
                while (line[k] == ' ') k++;
                int kp = k;
                while (line[k] && line[k] != ' ') k++;
                while (line[k] == ' ') k++;
                uint32_t off = cs_parse_hex(line + k, &no);
                if (line[kp] == 'r' && line[kp + 1] == 'w' && hi - lo == CS_OSD_BYTES &&
                    off >= CS_MOVIE_PA_MIN && cs_has(line + k, "/dev/mem"))
                    found = off;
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
    cs_sc3(CS_NR_CLOSE, fd, 0, 0);
    return found;
}

/* mmap of /dev/mem at a page-aligned PA. prot 1 = read-only, 3 = read-write. Returns VA or 0. */
static inline uint32_t cs_map_pa(uint32_t pa, uint32_t bytes, int prot)
{
    int fd = (int)cs_sc3(CS_NR_OPEN, (long)"/dev/mem", prot == 1 ? CS_O_RDONLY_SYNC : CS_O_RDWR_SYNC, 0);
    if (fd < 0) return 0u;
    long m = cs_sc6(CS_NR_MMAP2, 0, (long)bytes, prot, 1 /* MAP_SHARED */, fd, (long)(pa >> 12));
    cs_sc3(CS_NR_CLOSE, fd, 0, 0);
    if (cs_is_err(m) || !m) return 0u;
    return (uint32_t)m;
}

#endif
