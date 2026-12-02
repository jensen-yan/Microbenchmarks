/* AAPCS64; only caller-saved registers. At 4 B the target is the next insn. */
.macro cnc_btb name, sites, spacing, conditional
.balign 128
\name:
    mov w1, #1
0:
.rept \sites - 1
.if \conditional
    cbnz w1, 1f
.else
    b 1f
.endif
.rept (\spacing - 4) / 4
    nop
.endr
1:
.endr
    sub x0, x0, #1
.if (\sites - 1) * \spacing + 4 <= 1048576
    cbnz x0, 0b
.else
    cbz x0, 2f
    b 0b
2:
.endif
    ret
.endm

.macro cnc_pattern name, sites
.balign 128
\name:
    mov w16, wzr
    mov x12, xzr
0:
    mov w14, wzr
.rept \sites
    ldr x15, [x1, w14, uxtw #3]
    add w14, w14, #1
    ldr w13, [x15, w16, uxtw #2]
    cbz w13, 1f
    add x12, x12, #1
1:
.endr
    add w16, w16, #1
    cmp w16, w2
    csel w16, wzr, w16, eq
    sub x0, x0, #1
    cbnz x0, 0b
    mov x0, x12
    ret
.endm

.macro cnc_ras_outer name, child
.balign 128
\name:
    str x30, [sp, #-16]!
0:
    bl \child
    sub x0, x0, #1
    cbnz x0, 0b
    ldr x30, [sp], #16
    ret
.endm

.macro cnc_ras_callee name, child
.balign 128
\name:
.ifnb \child
    str x30, [sp, #-16]!
    bl \child
    ldr x30, [sp], #16
.endif
    ret
.endm
