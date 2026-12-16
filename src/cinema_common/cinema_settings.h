/* cinema_settings.h — read-only access to Sony's settings store (libbackup.so Backup_get_datasize / Backup_read)
 * for Cinema mods running inside im.elf. ILCE-7M3 4.04 only.
 *
 * Camera-confirmed 2026-12-16 (research/tenbit/bkset_probe, NTSC):
 *   0x01070c9a  movie frame rate, libObj RecFrameRate enum: 0 60P, 2 30P, 3 24P, 4 120P (1 60I / 5 240P unused here)
 *   0x01070c9c  file format: 1 XAVC S HD, 6 XAVC S 4K
 *   0x01070c9e  bitrate class: 0x0a 50M, 0x0e 100M (other values not seen)
 * PAL was not tested: the values could mean 25p/50p/100p there, so callers must say so.
 *
 * libbackup.so is located in /proc/self/maps (r-xp, file offset 0) and both functions must hold their 4.04 bytes;
 * no other libbackup function (writes, resets, sync) is ever resolved.
 */
#ifndef CINEMA_SETTINGS_H
#define CINEMA_SETTINGS_H
#include <stdint.h>
#include "cinema_sys.h"

#define CSET_ID_FPS     0x01070c9au
#define CSET_ID_FORMAT  0x01070c9cu
#define CSET_ID_BITRATE 0x01070c9eu
#define CSET_UNKNOWN    0xffu

#define CSET_OFF_DSIZE  0x1174u
#define CSET_OFF_READ   0x1204u

static const uint8_t CSET_FP_DSIZE[24] = { 0x80, 0xb5, 0x84, 0xb0, 0x02, 0xaf, 0x07, 0xf1, 0x08, 0x03, 0x4f, 0xf0,
                                           0xff, 0x32, 0x07, 0x49, 0x43, 0xf8, 0x04, 0x2d, 0x01, 0x32, 0x00, 0x90 };
static const uint8_t CSET_FP_READ[24]  = { 0x80, 0xb5, 0x84, 0xb0, 0x02, 0xaf, 0x07, 0xf1, 0x08, 0x03, 0x4f, 0xf0,
                                           0xff, 0x32, 0x43, 0xf8, 0x04, 0x2d, 0x04, 0x32, 0x8d, 0xe8, 0x03, 0x00 };

typedef int (*cset_dsize_fn)(uint32_t id);
typedef int (*cset_read_fn)(uint32_t id, void *buf);

/* Base of the r-xp, offset-0 mapping of a library whose path ends in "/<name>" (0 = not mapped). Read-only scan. */
static inline uint32_t cs_find_lib_text(const char *name)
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
            int n1 = 0, k = 0;
            uint32_t lo = cs_parse_hex(line, &n1);
            /* path = last word; must be ".../<name>" exactly */
            int end = i - pos, st = end;
            while (st > 0 && line[st - 1] != ' ' && line[st - 1] != '/') st--;
            while (name[k] && line[st + k] == name[k]) k++;
            if (!found && n1 > 0 && !name[k] && st + k == end && st > 0 && line[st - 1] == '/' &&
                cs_has(line, " r-xp 00000000 "))
                found = lo;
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

/* libbackup.so base if mapped and both functions hold their 4.04 bytes, else 0. Calls nothing. */
static inline uint32_t cset_libbackup(void)
{
    uint32_t base = cs_find_lib_text("libbackup.so");
    if (!base) return 0u;
    const volatile uint8_t *a = (const volatile uint8_t *)(uintptr_t)(base + CSET_OFF_DSIZE);
    const volatile uint8_t *b = (const volatile uint8_t *)(uintptr_t)(base + CSET_OFF_READ);
    for (int i = 0; i < 24; i++)
        if (a[i] != CSET_FP_DSIZE[i] || b[i] != CSET_FP_READ[i]) return 0u;
    return base;
}

/* One-byte setting through Backup_read; CSET_UNKNOWN on any failure. base from cset_libbackup(). */
static inline uint32_t cset_read_u8(uint32_t base, uint32_t id)
{
    uint8_t v[64];
    for (int i = 0; i < 64; i++) v[i] = 0u;
    cset_read_fn rd = (cset_read_fn)(uintptr_t)(base + CSET_OFF_READ + 1u);
    return rd(id, v) == 1 ? v[0] : CSET_UNKNOWN;
}

/* Display labels (NTSC names). NULL = unknown value: show "--". */
static inline const char *cset_fps_label(uint32_t v)
{
    return v == 0u ? "60p" : v == 2u ? "30p" : v == 3u ? "24p" : v == 4u ? "120p" : (const char *)0;
}
static inline const char *cset_format_label(uint32_t v) { return v == 1u ? "HD" : v == 6u ? "4K" : (const char *)0; }
static inline const char *cset_bitrate_label(uint32_t v)
{
    return v == 0x0au ? "50M" : v == 0x0eu ? "100M" : (const char *)0;
}

/* Pro 422 row index (4k24 4k30 hd24 hd30 hd60 hd120) for the current mode, -1 if not one of the six. */
static inline int cset_p422_index(uint32_t fmt, uint32_t fps)
{
    if (fmt == 6u) return fps == 3u ? 0 : fps == 2u ? 1 : -1;
    if (fmt == 1u) return fps == 3u ? 2 : fps == 2u ? 3 : fps == 0u ? 4 : fps == 4u ? 5 : -1;
    return -1;
}

#endif
