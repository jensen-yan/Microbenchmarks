.text
#ifdef __APPLE__
#define NAME _dependent_adds
#else
#define NAME dependent_adds
#endif
.globl NAME
.balign 128
NAME:
#ifdef __x86_64__
    mov $1, %ecx
    xor %eax, %eax
0:
.rept 128
    add %rcx, %rax
.endr
    dec %rdi
    jnz 0b
#else
    mov x1, #1
    mov x2, #0
0:
.rept 128
    add x2, x2, x1
.endr
    subs x0, x0, #1
    b.ne 0b
    mov x0, x2
#endif
    ret
#ifdef __ELF__
.section .note.GNU-stack,"",%progbits
#endif
