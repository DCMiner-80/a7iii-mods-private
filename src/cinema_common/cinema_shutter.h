/* cinema_shutter.h — shutter angle <-> shutter speed, integer only (no FPU needed).
 *
 *   exposure = angle / (360 * capture_fps)
 *
 * Capture fps is given in milli-fps (23976 = 23.976p, 119880 = 119.88p). For S&Q pass the CAPTURE rate, not the
 * playback rate. Candidate shutter speeds are Sony's nominal 1/3-stop values 1/8000 ... 1/4 (as fractions 1/den).
 * A candidate longer than one frame interval (effective angle > 360 deg) is never chosen: that is the camera's own
 * movie limit and this code does not try to get around it.
 *
 * Nominal vs. real: Sony labels are nominal (1/60, 1/125 ...). The exact durations the sensor uses are not read
 * here, so "effective angle" is computed from the nominal value. See docs/CINEMA_UPDATE_RESEARCH.md §2.
 */
#ifndef CINEMA_SHUTTER_H
#define CINEMA_SHUTTER_H
#include <stdint.h>

static const uint16_t CS_DENS[] = {
    8000, 6400, 5000, 4000, 3200, 2500, 2000, 1600, 1250, 1000, 800, 640, 500, 400, 320, 250,
    200, 160, 125, 100, 80, 60, 50, 40, 30, 25, 20, 15, 13, 10, 8, 6, 5, 4,
};
#define CS_N_DENS ((int)(sizeof(CS_DENS) / sizeof(CS_DENS[0])))

/* Angle presets in tenths of a degree (172.8 deg -> 1728). */
static const uint16_t CS_ANGLES_X10[] = { 450, 900, 1440, 1728, 1800, 2160, 2700, 3600 };
#define CS_N_ANGLES ((int)(sizeof(CS_ANGLES_X10) / sizeof(CS_ANGLES_X10[0])))
#define CS_DEFAULT_ANGLE_IDX 4   /* 180 deg */

/* Effective angle in tenths of a degree for exposure 1/den at fps_milli, rounded to nearest.
 * angle = 360 * fps / den = 360 * fps_milli / (1000 * den); x10 -> 3600 * fps_milli / (1000 * den). */
static inline uint32_t cs_angle_x10(uint32_t fps_milli, uint32_t den)
{
    /* 32-bit only (no __aeabi_uldivmod on the camera): fps_milli <= 240000 -> n <= 864e6, den <= 8000 -> d <= 8e6. */
    uint32_t n = 3600u * fps_milli;
    uint32_t d = 1000u * den;
    return (n + d / 2u) / d;
}

/* Result of a pick. ok = 0 when no allowed shutter exists (fps out of range). */
typedef struct {
    int      ok;
    uint16_t den;            /* chosen shutter 1/den */
    uint32_t eff_x10;        /* effective angle, tenths of a degree */
    uint32_t req_x10;        /* requested angle, tenths of a degree */
} cs_pick_t;

/* Closest allowed shutter speed. Distance is measured in angle; on a tie the shorter exposure wins
 * (it never exceeds the request). fps_milli must be 1000..240000. */
static inline cs_pick_t cs_pick(uint32_t fps_milli, uint32_t req_x10)
{
    cs_pick_t p = { 0, 0, 0, req_x10 };
    if (fps_milli < 1000u || fps_milli > 240000u || req_x10 == 0u || req_x10 > 3600u) return p;
    uint32_t best_d = 0xffffffffu;
    for (int i = 0; i < CS_N_DENS; i++) {
        uint32_t eff = cs_angle_x10(fps_milli, CS_DENS[i]);
        if (eff > 3600u) continue;                         /* longer than a frame: not allowed */
        uint32_t d = eff > req_x10 ? eff - req_x10 : req_x10 - eff;
        if (d < best_d || (d == best_d && eff < p.eff_x10)) {
            best_d = d;
            p.ok = 1;
            p.den = CS_DENS[i];
            p.eff_x10 = eff;
        }
    }
    return p;
}

#endif
