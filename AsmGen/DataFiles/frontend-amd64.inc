/* SysV AMD64. Fixed-width short branches preserve the requested PC stride. */
/* xor establishes ZF once per lap; none of the forward branches changes it. */
.macro cnc_btb name, sites, spacing, conditional
.balign 128
\name:
0:
    xor %eax, %eax
.rept \sites - 1
.if \conditional
    .byte 0x74, \spacing - 2  /* je rel8 */
.else
    .byte 0xeb, \spacing - 2  /* jmp rel8 */
.endif
    .fill \spacing - 2, 1, 0x90
.endr
    dec %rdi
    jnz 0b
    ret
.endm

.macro cnc_pattern name, sites
.balign 128
\name:
    xor %ecx, %ecx            /* offset into each pattern */
    xor %r8d, %r8d            /* count of ones */
    xor %r9d, %r9d            /* zero for wraparound */
0:
    xor %r11d, %r11d
.rept \sites
    mov (%rsi,%r11,8), %r10
    inc %r11
    mov (%r10,%rcx,4), %eax
    test %eax, %eax
    jz 1f
    inc %r8
1:
.endr
    inc %ecx
    cmp %edx, %ecx
    cmove %r9d, %ecx
    dec %rdi
    jnz 0b
    mov %r8, %rax
    ret
.endm

.macro cnc_ras_outer name, child
.balign 128
\name:
0:
    call \child
    dec %rdi
    jnz 0b
    ret
.endm

.macro cnc_ras_callee name, child
.balign 128
\name:
.ifnb \child
    call \child
.endif
    ret
.endm
