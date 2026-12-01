NAME := frontend
SRCS := guest.c kernels.S
INC_DIR += $(GEM5_INCLUDE) .
LDFLAGS := $(LDFLAGS) -T $(dir $(lastword $(MAKEFILE_LIST)))kernels.ld
include $(AM_HOME)/Makefile.app
