.option norvc
.option norelax
.macro tt_init
    mv t6, ra
    li t1, 1
    li t2, 0
    li t3, 0
.endm
.macro tt_done
    mv a0, t3
    mv ra, t6
    ret
.endm
.macro tt_cond dst
    bnez t1, \dst
.endm
.macro tt_nt dst
    beqz t1, \dst
.endm
.macro tt_jump dst
    jal zero, \dst
.endm
.macro tt_ind dst
    lla t5, \dst
    jr t5
.endm
.macro tt_change dst
    lla t5, \dst
    add t5, t5, a2
    jr t5
.endm
.macro tt_call dst
    jal ra, \dst
.endm
.macro tt_ret
    ret
.endm
.macro tt_read
    add t0, a1, t2
    lbu t4, 0(t0)
    addi t2, t2, 1
    andi t2, t2, 1023
.endm
.macro tt_bit dst
    bnez t4, \dst
.endm
.macro tt_count
    addi t3, t3, 1
.endm
.macro tt_loop dst
    addi a0, a0, -1
    beqz a0, 1f
    tt_jump \dst
1:
.endm
