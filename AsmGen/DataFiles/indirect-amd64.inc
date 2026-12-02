// SysV arguments: rounds, first input byte, end of period, output cursor.
.macro cnc_indirect name, sites, targets
.p2align 5
.globl \name
\name:
    mov %rsi, %r8
0:
.set .Lind_site, 0
.rept \sites
    movzbl (%r8), %eax
    inc %r8
    lea 1f(%rip), %r9
    shl $4, %eax
    add %rax, %r9
    jmp *%r9
.p2align 4
1:
.set .Lind_id, .Lind_site * \targets
.rept \targets
.p2align 4
    movl $.Lind_id, (%rcx)
    jmp 2f
.set .Lind_id, .Lind_id + 1
.endr
2:
    add $4, %rcx
.set .Lind_site, .Lind_site + 1
.endr
    cmp %rdx, %r8
    cmove %rsi, %r8
    dec %rdi
    jnz 0b
    mov %rcx, %rax
    ret
.endm
