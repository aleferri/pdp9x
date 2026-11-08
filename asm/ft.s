        .org    0
        .dd     START
        .include "arithlib.s"
        .include "fltlib.s"
        .include "pow10.s"
        .org    0x1F800
; Driven from fltcheck.py, which patches the JMP at OPSEL to whichever routine
; is under test, loads the cells it reads and reads back the ones it writes.
START:  CAL     FNORM
        HLT
FTADD:  CAL     FADD
        HLT
FTSUB:  CAL     FSUB
        HLT
FTMUL:  CAL     FMUL
        HLT
FTDIV:  CAL     FDIV
        HLT
FTXMUL: CAL     XMUL
        HLT
FTSCAL: CAL     FSCALE
        HLT
FTPRN:  CAL     FPRINT
        HLT
FTFROMI: CAL    FFROMI
        HLT
FTTOI:  CAL     FTOI
        HLT
