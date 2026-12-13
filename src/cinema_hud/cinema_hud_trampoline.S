.syntax unified
.thumb
.section .text

/* viewUnified2.so (ILCE-7M3 4.04, ref base 0x1436c000) API table, relocated by RLC1 at load time.
 *   +0x2eddb3 Thumb  WrapperSettingUtil::isMovieRecording(ViewBaseProduct*)
 *             (r2 = 0x16, r3 = 3; tail-call to isInhOn +0x2edccd, which ignores r0/r1) */
.balign 4
.global hud_vu_api
.hidden hud_vu_api
hud_vu_api:
    .word 0x14659db3

.balign 4
.global hud_trampoline_end
.hidden hud_trampoline_end
.thumb_func
hud_trampoline_end:
    bx lr
    .balign 4

/* hud_spawn_thread(entry, stack_top): clone(CLONE_VM|FS|FILES|SIGHAND|THREAD|SYSVSEM) as in Recipe Lab. */
.balign 4
.global hud_spawn_thread
.hidden hud_spawn_thread
.thumb_func
hud_spawn_thread:
    push {r4, r7, lr}
    mov r4, r0
    movw r0, #0x0f00
    movt r0, #0x0005
    movs r2, #0
    movs r3, #0
    movs r7, #120
    svc #0
    cmp r0, #0
    bne 1f
    blx r4
    movs r0, #0
    movs r7, #1
    svc #0
1:  pop {r4, r7, pc}
    .balign 4

.section .note.GNU-stack,"",%progbits
