.macro tt_init
    mov $1, %r8d
    xor %ecx, %ecx
    xor %eax, %eax
.endm
.macro tt_done
    ret
.endm
.macro tt_cond dst
    test %r8d, %r8d
    jnz \dst
.endm
.macro tt_nt dst
    test %r8d, %r8d
    jz \dst
.endm
.macro tt_jump dst
    jmp \dst
.endm
.macro tt_ind dst
    lea \dst(%rip), %r9
    jmp *%r9
.endm
.macro tt_change dst
    lea \dst(%rip), %r9
    add %rdx, %r9
    jmp *%r9
.endm
.macro tt_call dst
    call \dst
.endm
.macro tt_ret
    ret
.endm
.macro tt_read
    movzbl (%rsi,%rcx), %r10d
    inc %ecx
    and $1023, %ecx
.endm
.macro tt_bit dst
    test %r10d, %r10d
    jnz \dst
.endm
.macro tt_count
    inc %eax
.endm
.macro tt_loop dst
    dec %rdi
    jz 1f
    jmp \dst
1:
.endm
