/* cinema_geom.h — framing-guide geometry on the A7 III movie OSD plane (640x480 RGBA4444).
 * Pure integer C, no syscalls: compiled into the HUD mod and into the host tests.
 *
 * CALIBRATION ASSUMPTION (not camera-measured yet, see docs/CINEMA_UPDATE_RESEARCH.md §4):
 *   the 640x480 plane covers the whole 3:2 panel, so one OSD pixel is 9/8 as wide as it is tall, and the
 *   16:9 movie image fills the width: 640 x 405 rows starting at row 37 (centred, 37.5 rounded down).
 *   In these units a guide of aspect A (width/height) is 360*A pixels wide at full image height, or
 *   720/A rows tall at full image width. Change CG_IMG_* / CG_K_* if the camera test shows an offset.
 */
#ifndef CINEMA_GEOM_H
#define CINEMA_GEOM_H
#include <stdint.h>

#define CG_OSD_W   640
#define CG_OSD_H   480
#define CG_IMG_X   0
#define CG_IMG_Y   37
#define CG_IMG_W   640
#define CG_IMG_H   405
#define CG_K_W     360   /* guide width  = CG_K_W * num / den   (full image height) */
#define CG_K_H     720   /* guide height = CG_K_H * den / num   (full image width)  */

typedef struct { int16_t x, y, w, h; } cg_rect_t;

/* Guide ids (also the order of the HUD options). */
enum {
    CG_GUIDE_NONE = 0,
    CG_GUIDE_239,
    CG_GUIDE_235,
    CG_GUIDE_43,
    CG_GUIDE_11,
    CG_GUIDE_45,
    CG_GUIDE_916,
    CG_GUIDE_COUNT
};

static inline int cg_guide_ratio(int id, int *num, int *den)
{
    switch (id) {
    case CG_GUIDE_239: *num = 239; *den = 100; return 1;
    case CG_GUIDE_235: *num = 235; *den = 100; return 1;
    case CG_GUIDE_43:  *num = 4;   *den = 3;   return 1;
    case CG_GUIDE_11:  *num = 1;   *den = 1;   return 1;
    case CG_GUIDE_45:  *num = 4;   *den = 5;   return 1;
    case CG_GUIDE_916: *num = 9;   *den = 16;  return 1;
    default: return 0;
    }
}

/* Integer division rounded to nearest (positive operands only). */
static inline int cg_div_round(int a, int b) { return (a + b / 2) / b; }

/* Centred guide rectangle inside the image area. Returns 0 for "no guide". The rectangle never leaves the
 * image area: wider-than-16:9 ratios use the full width, narrower ones the full height. */
static inline int cg_guide_rect(int id, cg_rect_t *r)
{
    int num, den;
    if (!cg_guide_ratio(id, &num, &den)) return 0;
    if (num * 9 >= den * 16) {                 /* A >= 16:9 -> letterbox */
        int h = cg_div_round(CG_K_H * den, num);
        if (h > CG_IMG_H) h = CG_IMG_H;
        r->x = CG_IMG_X;
        r->w = CG_IMG_W;
        r->h = (int16_t)h;
        r->y = (int16_t)(CG_IMG_Y + (CG_IMG_H - h) / 2);
    } else {                                   /* A < 16:9 -> pillarbox */
        int w = cg_div_round(CG_K_W * num, den);
        if (w > CG_IMG_W) w = CG_IMG_W;
        r->y = CG_IMG_Y;
        r->h = CG_IMG_H;
        r->w = (int16_t)w;
        r->x = (int16_t)(CG_IMG_X + (CG_IMG_W - w) / 2);
    }
    return 1;
}

static inline void cg_image_rect(cg_rect_t *r)
{
    r->x = CG_IMG_X; r->y = CG_IMG_Y; r->w = CG_IMG_W; r->h = CG_IMG_H;
}

#endif
