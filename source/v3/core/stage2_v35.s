.section __S5U,__text,regular,pure_instructions
.thumb

/* v3.5 ISP_BACK 3D LUT builder post-hook trampolines (caves 0x070DD1B0 / 0x070DD1B8).
 * Reached via BL from 0x06753920 (photo) and 0x0651E8DA (view/video).
 * Preserves r0-r3, r12, lr (24 B, 8-byte SP aligned) across
 * _cam_v35_lut_stage_hook(r0=settings, r1=out, r2=path). */
.align 2
.globl _cam_v35_lut_photo_hook_asm
_cam_v35_lut_photo_hook_asm:
    push {r0, r1, r2, r3, r12, lr}
    movs r2, #0
    bl _cam_v35_lut_stage_hook
    pop {r0, r1, r2, r3, r12, lr}
    bx lr

.align 2
.globl _cam_v35_lut_view_hook_asm
_cam_v35_lut_view_hook_asm:
    push {r0, r1, r2, r3, r12, lr}
    movs r2, #1
    bl _cam_v35_lut_stage_hook
    pop {r0, r1, r2, r3, r12, lr}
    bx lr

/* OSD compositor flip trampoline (cave 0x070DD1A8). The compositor calls
 * 0x072892B4 with r0=surface. Paint that exact ping-pong surface before the
 * stock flip, then tail-call the original function. Kept separate from the
 * dirty hook cave at 0x070DD1A0 and LUT caves at 0x070DD1B0/0x070DD1B8. */
.align 2
.globl _cam_osd_flip_hook_asm
_cam_osd_flip_hook_asm:
    push {r0, r1, r2, r3, r12, lr}
    bl _cam_v11_osd_flip_hook
    pop {r0, r1, r2, r3, r12, lr}
    ldr.w pc, 9f
.balign 4
9:  .word 0x072892B5
