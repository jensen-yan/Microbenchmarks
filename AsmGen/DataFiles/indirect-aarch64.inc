// AAPCS64 arguments: rounds, first input byte, end of period, output cursor.
.macro cnc_indirect name, sites, targets
.p2align 5
.globl \name
\name:
    mov x4, x1
0:
.set Lind_site, 0
.rept \sites
    ldrb w6, [x4], #1
    adr x7, 1f
    add x7, x7, x6, lsl #4
    br x7
.p2align 4
1:
.set Lind_id, Lind_site * \targets
.rept \targets
.p2align 4
    mov w6, #Lind_id
    str w6, [x3], #4
    b 2f
.set Lind_id, Lind_id + 1
.endr
2:
.set Lind_site, Lind_site + 1
.endr
    cmp x4, x2
    csel x4, x1, x4, eq
    subs x0, x0, #1
.if \sites * (48 + 16 * \targets) + 32 <= 1048576
    b.ne 0b
.else
    b.eq 3f
    b 0b
3:
.endif
    mov x0, x3
    ret
.endm
