/* cinema_aeabi.S — 32-bit integer division helpers for freestanding Cortex-A5 mods (no hardware divide).
 * EABI: __aeabi_uidiv / __aeabi_uidivmod (r0 = q, r1 = r), __aeabi_idiv / __aeabi_idivmod (signed, C rounding
 * toward zero, remainder takes the dividend's sign). Division by zero returns q = 0xffffffff, r = n (no trap). */
.syntax unified
.thumb
.section .text

.balign 4
.global __aeabi_uidivmod
.hidden __aeabi_uidivmod
.global __aeabi_uidiv
.hidden __aeabi_uidiv
.thumb_func
__aeabi_uidivmod:
.thumb_func
__aeabi_uidiv:
    push {r4, lr}
    movs r2, #0
    movs r3, #0
    movs r4, #32
1:  lsls r0, r0, #1
    adcs r3, r3, r3
    lsls r2, r2, #1
    cmp r3, r1
    blo 2f
    subs r3, r3, r1
    adds r2, r2, #1
2:  subs r4, r4, #1
    bne 1b
    mov r0, r2
    mov r1, r3
    pop {r4, pc}

.balign 4
.global __aeabi_idivmod
.hidden __aeabi_idivmod
.global __aeabi_idiv
.hidden __aeabi_idiv
.thumb_func
__aeabi_idivmod:
.thumb_func
__aeabi_idiv:
    push {r4, r5, r6, lr}
    mov r4, r0
    eor r5, r0, r1
    cmp r0, #0
    it lt
    rsblt r0, r0, #0
    cmp r1, #0
    it lt
    rsblt r1, r1, #0
    bl __aeabi_uidivmod
    cmp r5, #0
    it lt
    rsblt r0, r0, #0
    cmp r4, #0
    it lt
    rsblt r1, r1, #0
    pop {r4, r5, r6, pc}

.section .note.GNU-stack,"",%progbits
