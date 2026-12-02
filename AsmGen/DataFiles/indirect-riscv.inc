// (rounds, first input byte, end of one input period, output cursor) -> end cursor
// 16-byte target slots. Keep jalr's source away from x1/x5 (link registers).
.macro cnc_indirect name, sites, targets
.option push
.option norvc
.option norelax
.p2align 5
.globl \name
\name:
    li a6, \sites
    sub a7, a2, a1
    sub a7, a7, a6     // last valid lap start (byte offset)
    li a5, 0
0:
    add a4, a1, a5
.set .Lind_site, 0
.rept \sites
    lbu t2, 0(a4)
.if .Lind_site + 1 < \sites
    addi a4, a4, 1
.endif
    lla t1, 1f
    slli t2, t2, 4
    add t1, t1, t2
    jalr zero, 0(t1)
.p2align 4
1:
.set .Lind_id, .Lind_site * \targets
.rept \targets
.p2align 4
    li t2, .Lind_id
    sw t2, 0(a3)
    j 2f
.set .Lind_id, .Lind_id + 1
.endr
2:
    addi a3, a3, 4
.set .Lind_site, .Lind_site + 1
.endr
    sltu t1, a5, a7
    neg t1, t1
    add a5, a5, a6
    and a5, a5, t1
    addi a0, a0, -1
    // Conservative bound includes the aligned landing slots and loop tail.
.if \sites * (48 + 16 * \targets) + 32 <= 4096
    bnez a0, 0b
.else
    beqz a0, 3f
    j 0b
3:
.endif
    mv a0, a3
    ret
.option pop
.endm
