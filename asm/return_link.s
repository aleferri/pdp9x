; L and the return link, after they were separated.
;
; L used to ride in bit 17 of the word CAL pushes, which filled that word
; exactly.  A callee could reach down the stack and set the caller's L by
; ORing that bit into the saved return word -- the trick this program used to
; demonstrate.  L is a register of its own now, so:
;
;   - a call does not preserve it.  A callee that dirties L and wants to give
;     it back saves it, PSH L on the way in and POP L on the way out;
;   - a callee that means to report something in L simply leaves it set, which
;     makes L a perfectly good boolean return value;
;   - the return address is a plain PC, so bumping it to skip a word after the
;     call still works, and is now the only thing that word is good for.

        .dd     RESET   ; 0 reset
        .dd     STOP    ; 1 blitter
        .dd     STOP    ; 2 timer
        .dd     STOP    ; 3 keyboard
        .dd     STOP    ; 4 leds
        .dd     STOP    ; 5 spare
        .dd     STOP    ; 6 spare
        .dd     STOP    ; 7 spare
RES:    .dd    0

        .org    0x100
RESET:  CLL                     ; L = 0 going in
        CAL     REPORT          ; the callee reports by leaving L set
        SKL
        HLT
        CLA
        IAC
        DAC     RES             ; 1 = a boolean came back in L

        STL                     ; L = 1 going in
        CAL     KEEPL           ; this one dirties L and gives it back
        SKL
        HLT
        LAC     RES
        IAC
        DAC     RES             ; 2 = the callee preserved the caller's L

        CAL     SKIPRET
        HLT                     ; must be skipped
        LAC     RES
        IAC
        DAC     RES             ; 3 = the skip return still works
        HLT

REPORT: STL                     ; nothing to restore: L is the result
        RET

KEEPL:  PSH     L               ; keep the caller's, then use L freely
        CLL
        CML
        CLL
        POP     L
        RET

SKIPRET:
        POP     AC              ; the return address, and nothing else in it
        IAC
        PSH     AC
        RET

STOP:   HLT
