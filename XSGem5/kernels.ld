/* AM's startup calls _trm_init with a short jal. Keep both ahead of the chains. */
SECTIONS {
    .am.entry : { KEEP(*(entry)) *(.text._trm_init) }
    ASSERT(_start == ORIGIN(ram), "Raw image must start at AM entry")
    ASSERT(_stack_top >= ADDR(.text) + SIZEOF(.text), "AM stack overlaps code")
} INSERT BEFORE .text;
