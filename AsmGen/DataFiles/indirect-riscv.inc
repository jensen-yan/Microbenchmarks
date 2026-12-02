// (rounds, first input byte, end of one input period, output cursor) -> end cursor
// 16-byte target slots. Keep jalr's source away from x1/x5 (link registers).
.macro cnc_indirect name, sites, targets
.option push
.option norvc
.option norelax
.p2align 5
.globl \name
\name:
    mv a4, a1
0:
.set .Lind_site, 0
.rept \sites
    lbu t2, 0(a4)
    addi a4, a4, 1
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
    sub t2, a4, a1
    sltu t1, a4, a2
    neg t1, t1
    and t2, t2, t1
    add a4, a1, t2
    addi a0, a0, -1
    beqz a0, 3f
    j 0b
3:
    mv a0, a3
    ret
.option pop
.endm
