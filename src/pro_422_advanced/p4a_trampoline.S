.syntax unified
.thumb
.section .text
/* viewUnified2.so 4.04 (ref base 0x1436c000), relocated by RLC1:
 *   +0x2eddb3 Thumb WrapperSettingUtil::isMovieRecording (see docs/CINEMA_UPDATE_RESEARCH.md §1) */
.balign 4
.global p4a_vu_api
.hidden p4a_vu_api
p4a_vu_api:
    .word 0x14659db3
.balign 4
.global p4a_trampoline_end
.hidden p4a_trampoline_end
.thumb_func
p4a_trampoline_end:
    bx lr
    .balign 4
.section .note.GNU-stack,"",%progbits
