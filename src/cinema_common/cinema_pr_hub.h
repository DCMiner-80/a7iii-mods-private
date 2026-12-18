/* cinema_pr_hub.h — shared, reload-safe, cycle-proof GraphicsEngine::postRender dispatcher.
 *
 * Why this exists (camera crash root cause, 2026-12-18):
 *   1. Sony's GraphicsEngine::postRender (libObj.so +0x5e1426) loads [ge+0x22c] twice without a
 *      second null check, so clearing [ge+0x22c] back to 0 causes a blx-0 SIGSEGV race.
 *   2. mlv2_core's load_code() re-reads a mod's .text and zeros its entire BSS on every ON toggle.
 *      If mods chain [ge+0x22c] through per-mod BSS (prev_pr_cb / pr_in_chain), toggling Mod A
 *      OFF -> ON after Mod B registered wipes Mod A's pr_in_chain and creates an infinite cycle
 *      (A -> B -> A -> ... -> stack overflow -> camera restart), AND overwrites live .text while
 *      postRender is executing it.
 *
 * Solution:
 *   Allocate ONE permanent 4 KiB RWX hub page (never unmapped, never touched by load_code()) and
 *   install its 28-byte Thumb-1 dispatcher at [ge+0x22c] once. Each GPU mod owns a fixed slot:
 *     slot 0: Cinema HUD
 *     slot 1: Recipe Lab
 *     slot 2: Film Sims 3D
 *     slot 3: Arrivederci Cinema
 *   - On ON:  publish hub->slots[slot] = my_cb (single aligned 32-bit store).
 *   - On OFF: clear   hub->slots[slot] = 0     (single aligned 32-bit store) + 20 ms drain.
 *   Inside the hub dispatcher, each slot is loaded ONCE into r3, checked for 0, and called via
 *   blx r3 — so clearing a slot can NEVER cause blx 0, NEVER create a cycle, and guarantees the
 *   mod's .text/BSS is completely disconnected before mlv2_core can ever reload it.
 */
#ifndef CINEMA_PR_HUB_H
#define CINEMA_PR_HUB_H

#include <stdint.h>

#define PR_HUB_MAGIC      0x31485250u  /* "PRH1" */
#define PR_HUB_CODE_OFF   0x40u
#define PR_HUB_SLOT_HUD   0u
#define PR_HUB_SLOT_RL    1u
#define PR_HUB_SLOT_FS3D  2u
#define PR_HUB_SLOT_AC    3u
#define PR_HUB_MAX_SLOTS  8u

#define PR_GFXENG_CB_OFF  0x22cu
#define PR_GFXENG_EN_OFF  0x231u

struct pr_hub {
    uint32_t magic;
    uint32_t prev_cb;
    uint32_t slots[PR_HUB_MAX_SLOTS];
};

static inline long pr_sc3(long nr, long a, long b, long c) {
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    register long r2 __asm__("r2") = c;
    register long r7 __asm__("r7") = nr;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static inline long pr_sc6(long nr, long a, long b, long c, long d, long e, long f) {
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    register long r2 __asm__("r2") = c;
    register long r3 __asm__("r3") = d;
    register long r4 __asm__("r4") = e;
    register long r5 __asm__("r5") = f;
    register long r7 __asm__("r7") = nr;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r3), "r"(r4), "r"(r5), "r"(r7) : "memory");
    return r0;
}

static inline void pr_cacheflush(uint32_t start, uint32_t end) {
    pr_sc3(0x0f0002L, (long)start, (long)end, 0);
}

static inline void pr_nap_20ms(void) {
    long ts[2] = { 0L, 20000000L };
    pr_sc3(162L, (long)ts, 0, 0);
}

static inline volatile struct pr_hub *pr_hub_find(uint8_t *ge) {
    if (!ge) return (volatile struct pr_hub *)0;
    uint32_t cur = *(const volatile uint32_t *)(ge + PR_GFXENG_CB_OFF);
    if (cur >= 0x00010000u && (cur & 0xfffu) == (PR_HUB_CODE_OFF | 1u)) {
        volatile struct pr_hub *h = (volatile struct pr_hub *)(uintptr_t)(cur & ~0xfffu);
        if (h->magic == PR_HUB_MAGIC) return h;
    }
    return (volatile struct pr_hub *)0;
}

static inline volatile struct pr_hub *pr_hub_get_or_create(uint8_t *ge) {
    if (!ge) return (volatile struct pr_hub *)0;
    volatile struct pr_hub *h = pr_hub_find(ge);
    if (h) return h;

    /* Allocate one permanent 4 KiB RWX page for the shared dispatcher. */
    long m = pr_sc6(192L /* mmap2 */, 0, 4096, 7 /* PROT_READ|WRITE|EXEC */,
                    0x22 /* MAP_PRIVATE|MAP_ANONYMOUS */, -1, 0);
    if ((m < 0 && m > -4096) || !m) return (volatile struct pr_hub *)0;

    h = (volatile struct pr_hub *)(uintptr_t)m;
    h->magic = PR_HUB_MAGIC;
    h->prev_cb = *(const volatile uint32_t *)(ge + PR_GFXENG_CB_OFF);
    for (uint32_t i = 0u; i < PR_HUB_MAX_SLOTS; i++) h->slots[i] = 0u;

    /* 28-byte pure Thumb-1 dispatcher at hub_page + 0x40:
     *   push {r4,r5,r6,lr}; mov r4,pc; lsrs r4,#8; lsls r4,#8; adds r5,r4,#4; movs r6,#9;
     *   loop: ldr r3,[r5,#0]; adds r5,#4; cmp r3,#0; beq skip; blx r3;
     *   skip: subs r6,#1; bne loop; pop {r4,r5,r6,pc} */
    static const uint16_t code[14] = {
        0xb570u, 0x467cu, 0x0a24u, 0x0224u, 0x1d25u, 0x2609u,
        0x682bu, 0x3504u, 0x2b00u, 0xd000u, 0x4798u, 0x3e01u, 0xd1f8u, 0xbd70u
    };
    volatile uint16_t *dst = (volatile uint16_t *)(uintptr_t)((uint32_t)m + PR_HUB_CODE_OFF);
    for (uint32_t i = 0u; i < 14u; i++) dst[i] = code[i];
    __sync_synchronize();
    pr_cacheflush((uint32_t)m + PR_HUB_CODE_OFF, (uint32_t)m + PR_HUB_CODE_OFF + sizeof(code));

    *(volatile uint32_t *)(ge + PR_GFXENG_CB_OFF) = ((uint32_t)m + PR_HUB_CODE_OFF) | 1u;
    __sync_synchronize();
    *(volatile uint8_t *)(ge + PR_GFXENG_EN_OFF) = 1u;
    __sync_synchronize();
    return h;
}

static inline int pr_hub_register(uint8_t *ge, uint32_t slot, uint32_t cb_thumb) {
    if (!ge || slot >= PR_HUB_MAX_SLOTS) return 0;
    volatile struct pr_hub *h = pr_hub_get_or_create(ge);
    if (!h) return 0;
    h->slots[slot] = cb_thumb;
    __sync_synchronize();
    *(volatile uint8_t *)(ge + PR_GFXENG_EN_OFF) = 1u;
    __sync_synchronize();
    return 1;
}

static inline void pr_hub_unregister(uint8_t *ge, uint32_t slot) {
    if (!ge || slot >= PR_HUB_MAX_SLOTS) return;
    volatile struct pr_hub *h = pr_hub_find(ge);
    if (!h) return;
    h->slots[slot] = 0u;
    __sync_synchronize();
    pr_nap_20ms(); /* drain any in-flight postRender call before returning to mlv2_core */
}

#endif /* CINEMA_PR_HUB_H */
