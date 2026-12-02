.macro tt_init
    mov x9, x30
    mov x3, #1
    mov x4, #0
    mov x5, #0
.endm
.macro tt_done
    mov x0, x5
    mov x30, x9
    ret
.endm
.macro tt_cond dst
    cbnz x3, \dst
.endm
.macro tt_nt dst
    cbz x3, \dst
.endm
.macro tt_jump dst
    b \dst
.endm
.macro tt_ind dst
    adr x6, \dst
    br x6
.endm
.macro tt_change dst
    adr x6, \dst
    add x6, x6, x2
    br x6
.endm
.macro tt_call dst
    bl \dst
.endm
.macro tt_ret
    ret
.endm
.macro tt_read
    ldrb w7, [x1, x4]
    add x4, x4, #1
    and x4, x4, #1023
.endm
.macro tt_bit dst
    cbnz w7, \dst
.endm
.macro tt_count
    add x5, x5, #1
.endm
.macro tt_loop dst
    subs x0, x0, #1
    b.eq 1f
    b \dst
1:
.endm
