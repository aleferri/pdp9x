; =====================================================================
; The two-word float, from the 18-bit family's own layout:
;
;   low word    17..9  mantissa 8..0
;                8..0  exponent, two's complement
;   high word      17  the mantissa's sign
;               16..0  mantissa 25..9
;
; A 27-bit mantissa carrying its own sign, and a 9-bit exponent, both two's
; complement.  Normalised means bit 26 differs from bit 25, the ordinary rule
; for a signed fraction, which puts the magnitude in [1/2,1).  Zero is the
; all-zero pair -- what an uninitialised variable already reads as -- and the
; one value the rule cannot express, so it is tested for and not looped on.
;
; Working form leaves the mantissa exactly where it is.  Clearing the low nine
; bits of the low word turns the pair into the mantissa scaled by 2^9, a
; thirty-six bit signed value the shifts and adds already written work on, and
; unpacking costs no shifting at all.  The scale is accounted for once, in
;
; It also leaves nine spare bits under the mantissa, which is where an add
; puts its guard bits: truncating the smaller operand before a subtraction
; costs up to an ulp and cancellation then magnifies it -- measured in the
; Python model at fifteen ulp with none.
;
; Normalised, the pair's magnitude lies in [2^34, 2^35), so the test is that
; bit 35 differs from bit 34: the top two bits of the high word.
; =====================================================================

; Variables go above arithlib's, which end at 0x336, and the code above its
; code, which ends at 0x1F1B3 with 588 words of that page still free.
        .org    0x400
FAH:    .dd    0                ; the accumulator float, packed
FAL:    .dd    0
FBH:    .dd    0                ; the operand float, packed
FBL:    .dd    0
FE:     .dd    0                ; working exponent, signed, one word
FMH:    .dd    0                ; working mantissa, signed, thirty-six bits,
FML:    .dd    0                ;   already scaled by 2^9
FSE:    .dd    0                ; somewhere to park a second one
FSH:    .dd    0
FSL:    .dd    0
FT:     .dd    0
FEXP:   .dd    511              ; 0o777, the exponent field
FMSK:   .dd   -512              ; and its complement, the mantissa's low bits
FE256:  .dd    256              ; the exponent's sign bit
FM512:  .dd   -512
FNEMAX: .dd   -256             ; the exponent's limits, as addends
FNEMIN: .dd    256
FCNT:   .dd    0                ; how far the smaller operand has to come down
FN37:   .dd   -37               ; past which it vanishes under the larger
C9:     .dd    9
FC27:    .dd    27
FC26:    .dd    26
C36:    .dd    36
FC2:     .dd    2
XE:     .dd    0                ; an extended value: exponent and 36-bit magnitude
XMH:    .dd    0
XML:    .dd    0
YE:     .dd    0
YMH:    .dd    0
YML:    .dd    0
PX:     .dd    0                ; the fourth accumulator word XMUL needs
XTOP:   .dd    0x10000
XM17:   .dd    0x1FFFF          ; the high word without its top bit
FJ:     .dd    0                ; the power of ten to scale by, signed
FJNEG:  .dd    0                ; and whether it was negative
FJP:    .dd    0                ; the power being tried
FJI:    .dd    0                ; its index, 2^FJI = FJP
FC64:   .dd    64
FC6:    .dd    6
FP10P:  .dd    FP10             ; the table lives with the code, not the cells
FK:     .dd    0                ; the decimal exponent
FC59:   .dd    59               ; 59/196 is log10(2) to one part in a hundred
FC196:  .dd    196              ; thousand, and e*59 stays inside a word
FC7:    .dd    7
FKNEG:  .dd    0
FM196:  .dd   -196
FC35:   .dd    35
FE6H:   .dd    3                ; a million, as a thirty-six bit pair
FE6L:   .dd    213568
FE7H:   .dd    38               ; and ten million
FE7L:   .dd    38528          ; bit 34 of the pair is bit 16 of the high word
FSGN:   .dd    0                ; the product's sign, counted not xored
PH:     .dd    0                ; the 54-bit product, three words
PM:     .dd    0
PL:     .dd    0

; The library sits in a page of its own, taken off the top of the arena.  A
; direct CAL cannot cross a page, and this file calls nothing outside itself
; and is called from focal.s through a handful of pointers, so the two sets do
; not need to share one.  That gives back the 506 words it had taken from the
; page arithlib and the interpreter share, and leaves this one nearly empty for
; the reading and whatever else the type wants.
        .org    0x1E000

; FUNPK: FAH, FAL -> FE and the pair FMH, FML.  No shifting: the mantissa is
;        already in place once the exponent is masked off.
FUNPK:  LAC     FAL
        AND     FEXP
        DAC     FE
        AND     FE256           ; nine bits is not a boundary the machine sign
        SKNZ                    ; extends, so it is done by hand
        JMP     .epos
        LAC     FE
        TAD     FM512
        DAC     FE
.epos:  LAC     FAL
        AND     FMSK
        DAC     FML
        LAC     FAH
        DAC     FMH
        RET

; FUNPKB: the same for the operand float, into FSE and FSH, FSL.
FUNPKB: LAC     FBL
        AND     FEXP
        DAC     FSE
        AND     FE256
        SKNZ
        JMP     .bpos
        LAC     FSE
        TAD     FM512
        DAC     FSE
.bpos:  LAC     FBL
        AND     FMSK
        DAC     FSL
        LAC     FBH
        DAC     FSH
        RET

; FNORM: FE with FMH, FML -> FAH, FAL, normalised.  Zero in gives zero out, and
;        so does underflow -- denormals would cost a second normalisation rule
;        for values no FOCAL program can print.  Overflow returns zero with L
;        set, since no pair can stand for "too large" and nothing restores L
;        across a call.
FNORM:  LAC     FMH
        SKNZ
        JMP     .lowonly
        JMP     .loop
.lowonly:
        LAC     FML
        SKNZ
        JMP     .zero
.loop:  LAC     FMH
        RAL                     ; L <- bit 35, and bit 34 lands in the sign
        SKM
        JMP     .b34zero
        SKNL                    ; bit 34 set: normalised when bit 35 is clear
        JMP     .up
        JMP     .done
.b34zero:
        SKL                     ; bit 34 clear: normalised when bit 35 is set
        JMP     .up
        JMP     .done
.up:    CAL     FSHL
        LAC     FE
        TAD     MONE
        DAC     FE
        JMP     .loop
.done:  LAC     FE              ; the range is checked once, at the end
        TAD     FNEMAX
        SKM
        JMP     .over
        LAC     FE
        TAD     FNEMIN
        SKNM                    ; skip when FE is at or above the floor
        JMP     .zero
        LAC     FML
        AND     FMSK
        DAC     FT
        LAC     FE
        AND     FEXP
        TAD     FT
        DAC     FAL
        LAC     FMH
        DAC     FAH
        CLL
        RET
.zero:  CLA
        DAC     FAH
        DAC     FAL
        CLL
        RET
.over:  CLA
        DAC     FAH
        DAC     FAL
        STL
        RET

; FSHL: the working pair doubles.
FSHL:   CLL
        LAC     FML
        RAL
        DAC     FML
        LAC     FMH
        RAL
        DAC     FMH
        RET

; FSHR: it halves, sign preserved.  The bit leaving the high word has to arrive
;       at the top of the low one, which is what the link is for.
FSHR:   CLL
        LAC     FMH
        RAR                     ; L <- bit 0 of the high word
        LAC     FML
        RAR                     ; and enters at the top of the low word
        DAC     FML
        LAC     FMH
        SRA                     ; the high word halves, keeping its sign
        DAC     FMH
        RET

; FSSHR: the parked pair FSH, FSL halves, sign preserved.
FSSHR:  CLL
        LAC     FSH
        RAR                     ; L <- bit 0 of the high word
        LAC     FSL
        RAR                     ; and enters at the top of the low one
        DAC     FSL
        LAC     FSH
        SRA
        DAC     FSH
        RET

; FSWAP: exchange the working triple with the parked one.
FSWAP:  LAC     FE
        DAC     FT
        LAC     FSE
        DAC     FE
        LAC     FT
        DAC     FSE
        LAC     FMH
        DAC     FT
        LAC     FSH
        DAC     FMH
        LAC     FT
        DAC     FSH
        LAC     FML
        DAC     FT
        LAC     FSL
        DAC     FML
        LAC     FT
        DAC     FSL
        RET

; FNEGS: the parked pair changes sign, thirty-six bits at a time.
FNEGS:  LAC     FSL
        CMA
        DAC     FSL
        LAC     FSH
        CMA
        DAC     FSH
        CLL
        LAC     FSL
        TAD     ONE
        DAC     FSL
        SKL
        RET
        LAC     FSH
        IAC
        DAC     FSH
        RET

; FADD: FAH, FAL <- FAH, FAL + FBH, FBL.
;
; The exponents are brought together by halving the smaller operand, which is
; where the nine bits under the mantissa earn their keep: truncating it to the
; mantissa before the add costs up to an ulp, and a subtraction that cancels
; then magnifies that -- fifteen ulp in the model.
;
; Both are halved once more before adding, because two normalised mantissas can
; sum to 2^35 and the pair is signed: the room has to be made first, and FNORM
; takes it back.
FADD:   LAC     FAH
        SKNZ
        JMP     .aiszero
        JMP     .bothlive
.aiszero:
        LAC     FAL
        SKNZ
        JMP     .takeb
.bothlive:
        LAC     FBH
        SKNZ
        JMP     .maybeb
        JMP     .work
.maybeb:
        LAC     FBL
        SKNZ
        RET                     ; B is zero, so A stands
.work:  CAL     FUNPK
        CAL     FUNPKB
        LAC     FSE             ; put the larger exponent in FE
        CIA
        TAD     FE
        SKM
        JMP     .aligned
        CAL     FSWAP
.aligned:
        LAC     FSE             ; how far the smaller one has to come down
        CIA
        TAD     FE
        DAC     FCNT
        TAD     FN37
        SKM
        JMP     .packa          ; B vanishes under A
        LAC     FCNT
        SKNZ
        JMP     .noshift
.shift: CAL     FSSHR
        LAC     FCNT
        TAD     MONE
        DAC     FCNT
        SKNZ
        JMP     .noshift
        JMP     .shift
.noshift:
        CAL     FSHR            ; room for the carry, given back by FNORM
        CAL     FSSHR
        LAC     FE
        IAC
        DAC     FE
        CLL
        LAC     FML
        TAD     FSL
        DAC     FML
        GLK                     ; the carry into the high word
        TAD     FMH
        TAD     FSH
        DAC     FMH
        CAL     FNORM
        RET
.takeb: LAC     FBH             ; A was zero
        DAC     FAH
        LAC     FBL
        DAC     FAL
        CLL
        RET
.packa: CAL     FNORM           ; A stands, but go through FNORM so that the
        RET                     ; result is packed the one way

; FSUB: FAH, FAL <- FAH, FAL - FBH, FBL.
FSUB:   LAC     FBH
        SKNZ
        JMP     .maybezero
        JMP     .doit
.maybezero:
        LAC     FBL
        SKNZ
        RET                     ; subtracting zero leaves A alone
.doit:  CAL     FUNPKB
        CAL     FNEGS
        LAC     FSE             ; repack B negated, then add
        AND     FEXP
        DAC     FT
        LAC     FSL
        AND     FMSK
        TAD     FT
        DAC     FBL
        LAC     FSH
        DAC     FBH
        CAL     FADD
        RET

; FDN9: the working pair comes down nine places, undoing the scale, so that the
;       mantissa sits as a plain 27-bit magnitude: nine bits in the high word
;       and eighteen in the low one.  Used only where the scale is in the way.
FDN9:   LAC     C9
        DAC     FCNT
.loop:  CAL     FSHR
        LAC     FCNT
        TAD     MONE
        DAC     FCNT
        SKNZ
        RET
        JMP     .loop

FSDN9:  LAC     C9
        DAC     FCNT
.loop:  CAL     FSSHR
        LAC     FCNT
        TAD     MONE
        DAC     FCNT
        SKNZ
        RET
        JMP     .loop

; FMUL: FAH, FAL <- FAH, FAL * FBH, FBL.
;
; The magnitudes multiply and the sign is applied afterwards, the arrangement
; MUL36 and DIV36 already use.  The product of two 27-bit magnitudes is 54
; bits, held in three words, and the top 36 of those are the result: dropping
; the low eighteen is the truncation that would happen anyway, and taking them
; at a word boundary costs no shifting.
;
; A pair standing for p/2^18 makes the exponent FE + FSE + 1, since FNORM reads
; its input as a mantissa scaled by 2^9.
FMUL:   LAC     FAH
        SKNZ
        JMP     .azero
        JMP     .bcheck
.azero: LAC     FAL
        SKNZ
        JMP     .zero
.bcheck:
        LAC     FBH
        SKNZ
        JMP     .bzero
        JMP     .work
.bzero: LAC     FBL
        SKNZ
        JMP     .zero
.work:  CAL     FUNPK
        CAL     FUNPKB
        CLA                     ; the sign of the product
        DAC     FSGN
        LAC     FMH
        SKM
        JMP     .apos
        CAL     FNEGM
        LAC     FSGN
        IAC
        DAC     FSGN
.apos:  LAC     FSH
        SKM
        JMP     .bpos
        CAL     FNEGS
        LAC     FSGN
        IAC
        DAC     FSGN
.bpos:  CAL     FDN9            ; the multiplicand becomes a plain 27-bit
                                ; magnitude, since it is what gets added into
                                ; the accumulator.  The multiplier stays in
                                ; working form: its top bit then sits at 34, so
                                ; twenty-seven rotations emit bits 26..0 and no
                                ; others -- scaling it down first left the low
                                ; nine inside the pair, never to come out, and
                                ; the product came back 512 times too small.
        CLA                     ; the 54-bit accumulator
        DAC     PH
        DAC     PM
        DAC     PL
        LAC     FC27
        DAC     FCNT
.loop:  CLL                     ; the accumulator doubles
        LAC     PL
        RAL
        DAC     PL
        LAC     PM
        RAL
        DAC     PM
        LAC     PH
        RAL
        DAC     PH
        CLL                     ; the multiplier's top bit leaves the pair
        LAC     FSL
        RAL
        DAC     FSL
        LAC     FSH
        RAL
        DAC     FSH
        SKL
        JMP     .noadd
        CLL                     ; add the multiplicand into the low two words
        LAC     PL
        TAD     FML
        DAC     PL
        GLK
        TAD     PM
        DAC     PM
        SKL                     ; a carry out of the middle word
        JMP     .nocarry
        LAC     PH
        IAC
        DAC     PH
.nocarry:
        CLL
        LAC     PM
        TAD     FMH
        DAC     PM
        GLK
        TAD     PH
        DAC     PH
.noadd: LAC     FCNT
        TAD     MONE
        DAC     FCNT
        SKNZ
        JMP     .done
        JMP     .loop
.done:  LAC     FSGN            ; one negative operand, not two.  The sign goes
        AND     ONE             ; on the whole fifty-four bits, before the low
        SKNZ                    ; word is dropped: negating the truncation
        JMP     .signed         ; instead differs by an ulp on some results
        CAL     FNEGP
.signed:
        LAC     PH              ; the top thirty-six bits are the result
        DAC     FMH
        LAC     PM
        DAC     FML
        LAC     FE
        TAD     FSE
        IAC
        DAC     FE
        CAL     FNORM
        RET
.zero:  CLA
        DAC     FAH
        DAC     FAL
        CLL
        RET

; FNEGP: the fifty-four bit accumulator changes sign.
FNEGP:  LAC     PL
        CMA
        DAC     PL
        LAC     PM
        CMA
        DAC     PM
        LAC     PH
        CMA
        DAC     PH
        CLL
        LAC     PL
        TAD     ONE
        DAC     PL
        SKL
        RET
        CLL
        LAC     PM
        TAD     ONE             ; TAD, not IAC: only TAD writes the carry, and
        DAC     PM             ; the next word needs it
        SKL
        RET
        LAC     PH
        IAC
        DAC     PH
        RET

; FNEGM: the working pair changes sign.
FNEGM:  LAC     FML
        CMA
        DAC     FML
        LAC     FMH
        CMA
        DAC     FMH
        CLL
        LAC     FML
        TAD     ONE
        DAC     FML
        SKL
        RET
        LAC     FMH
        IAC
        DAC     FMH
        RET

; FDIV: FAH, FAL <- FAH, FAL / FBH, FBL, with L set when the divisor was zero.
;
; Restoring division on the magnitudes, twenty-seven steps, the shape DIV36
; already uses.  The dividend is halved once first so that the first subtraction
; cannot overflow the signed pair, which costs one place of the quotient and is
; given back in the exponent.
;
; A zero divisor is reported in L and nowhere else: every pair is a valid
; quotient, so no value can stand for "no answer" -- the same reason the
; integer divide says it there.
FDIV:   LAC     FBH
        SKNZ
        JMP     .bmaybe
        JMP     .blive
.bmaybe:
        LAC     FBL
        SKNZ
        JMP     .divzero
.blive: LAC     FAH
        SKNZ
        JMP     .amaybe
        JMP     .work
.amaybe:
        LAC     FAL
        SKNZ
        JMP     .azero
.work:  CAL     FUNPK
        CAL     FUNPKB
        CLA
        DAC     FSGN
        LAC     FMH
        SKM
        JMP     .apos
        CAL     FNEGM
        LAC     FSGN
        IAC
        DAC     FSGN
.apos:  LAC     FSH
        SKM
        JMP     .bpos
        CAL     FNEGS
        LAC     FSGN
        IAC
        DAC     FSGN
.bpos:  CAL     FSDN9           ; both come down to plain 27-bit magnitudes:
        CAL     FDN9            ; the loop compares them, so they have to be on
                                ; the same scale
                                ; The loop needs the remainder below the
                                ; divisor to start with, and two normalised
                                ; mantissas can be either way round.  Halving
                                ; the dividend would guarantee it and drop its
                                ; low bit -- an ulp on a quarter of the results
                                ; -- so instead one subtraction is taken before
                                ; the loop.  Their ratio is under two, so that
                                ; whole part is a single bit, and the loop's
                                ; twenty-seven doublings carry it to its place.
        CAL     FNEGS           ; the divisor is subtracted every step, so it
                                ; is negated once here instead
        CLA                     ; the quotient builds in PM, PL
        DAC     PM
        DAC     PL
        CLL                     ; the whole part, before any doubling
        LAC     FML
        TAD     FSL
        DAC     FT
        GLK
        TAD     FMH
        TAD     FSH
        SKNM
        JMP     .frac
        DAC     FMH
        LAC     FT
        DAC     FML
        LAC     PL
        IAC
        DAC     PL
.frac:  LAC     FC26
        DAC     FCNT
.loop:  CLL                     ; the quotient doubles
        LAC     PL
        RAL
        DAC     PL
        LAC     PM
        RAL
        DAC     PM
        CAL     FSHL            ; and so does the remainder
        CLL                     ; remainder minus divisor, kept only if it fits
        LAC     FML
        TAD     FSL
        DAC     FT
        GLK
        TAD     FMH
        TAD     FSH
        SKNM
        JMP     .nofit
        DAC     FMH             ; it fits: keep the difference and set the bit
        LAC     FT
        DAC     FML
        LAC     PL
        IAC
        DAC     PL
.nofit: LAC     FCNT
        TAD     MONE
        DAC     FCNT
        SKNZ
        JMP     .done
        JMP     .loop
.done:  LAC     PM
        DAC     FMH
        LAC     PL
        DAC     FML
        LAC     FSE             ; the quotient is a plain 27-bit value where
        CIA                     ; FNORM reads one scaled by 2^9, and the
        TAD     FE              ; scale, so the difference lands in the
        TAD     C9              ; exponent
        DAC     FE
        LAC     FSGN
        AND     ONE
        SKNZ
        JMP     .signed
        CAL     FNEGM
.signed:
        CAL     FNORM
        RET
.azero: CLA
        DAC     FAH
        DAC     FAL
        CLL
        RET
.divzero:
        CLA
        DAC     FAH
        DAC     FAL
        STL
        RET

; =====================================================================
; Printing carries nine bits more than the format does.  Steele and White's
; result holds with seven extra bits when the powers of ten are exact and
; rounded once, and the working pair has nine spare under the mantissa -- but
; only if nothing normalises back to 27 between steps, which is why the
; scaling has a multiply of its own.
;
; An extended value is an exponent word and a 36-bit magnitude normalised with
; its top bit at 34.  Both operands positive: only magnitudes are scaled.
; =====================================================================

; XMUL: the extended pair XE, XMH, XML times YE, YMH, YML, into XE, XMH, XML.
;       The product is seventy bits, so the accumulator is four words and the
;       top thirty-six of them are the answer.
XMUL:   CLA
        DAC     PX
        DAC     PH
        DAC     PM
        DAC     PL
        LAC     C36
        DAC     FCNT
.loop:  CLL                     ; the accumulator doubles
        LAC     PL
        RAL
        DAC     PL
        LAC     PM
        RAL
        DAC     PM
        LAC     PH
        RAL
        DAC     PH
        LAC     PX
        RAL
        DAC     PX
        CLL                     ; the multiplier's top bit leaves its pair
        LAC     YML
        RAL
        DAC     YML
        LAC     YMH
        RAL
        DAC     YMH
        SKL
        JMP     .noadd
        CLL                     ; add the multiplicand into the low two words
        LAC     PL
        TAD     XML
        DAC     PL
        GLK
        TAD     PM
        DAC     PM
        SKL
        JMP     .c1
        CLL
        LAC     PH
        TAD     ONE
        DAC     PH
        SKL
        JMP     .c1
        LAC     PX
        IAC
        DAC     PX
.c1:    CLL
        LAC     PM
        TAD     XMH
        DAC     PM
        GLK
        TAD     PH
        DAC     PH
        SKL
        JMP     .noadd
        LAC     PX
        IAC
        DAC     PX
.noadd: LAC     FCNT
        TAD     MONE
        DAC     FCNT
        SKNZ
        JMP     .done
        JMP     .loop
.done:  LAC     FC2             ; the accumulator's two free top places are
        DAC     FCNT            ; taken up first, so that the thirty-six bits
.up2:   CLL                     ; read out are the ones the model truncates at
        LAC     PL              ; rather than two above them
        RAL
        DAC     PL
        LAC     PM
        RAL
        DAC     PM
        LAC     PH
        RAL
        DAC     PH
        LAC     PX
        RAL
        DAC     PX
        LAC     FCNT
        TAD     MONE
        DAC     FCNT
        SKNZ
        JMP     .take
        JMP     .up2
.take:  LAC     PX
        DAC     XMH
        LAC     PH
        DAC     XML
        LAC     XE
        TAD     YE
        TAD     MONE
        DAC     XE
        JMP     XNORM

; XNORM: shift the extended magnitude until its top bit sits at 34.
XNORM:  LAC     XMH
        SKNZ
        JMP     .low
        JMP     .test
.low:   LAC     XML
        SKNZ
        RET                     ; zero stays zero
.test:  LAC     XMH             ; above 2^35 it has to come down, which the
        SKM                     ; first version of this could not do at all:
        JMP     .notbig         ; reading two bits lower made that reachable and
        CLL                     ; the results came out wild
        LAC     XMH
        RAR
        LAC     XML
        RAR
        DAC     XML
        LAC     XMH
        RAR
        AND     XM17
        DAC     XMH
        LAC     XE
        IAC
        DAC     XE
        JMP     XNORM
.notbig:
        LAC     XMH
        AND     XTOP            ; bit 34, the place the top bit belongs
        SKNZ
        JMP     .up
        RET
.up:    CLL
        LAC     XML
        RAL
        DAC     XML
        LAC     XMH
        RAL
        DAC     XMH
        LAC     XE
        TAD     MONE
        DAC     XE
        JMP     XNORM

; FSCALE: the extended value in XE, XMH, XML times ten to the FJ, which is
;         signed.  The table holds 10^0 then 10^(2^i) and its reciprocal in
;         pairs, so an index is a power and a sign, and the decomposition is
;         seven multiplies at worst.
;
; A single table of every power would be one rounding instead of seven, which
; is the condition Steele and White's bound is stated under -- but that is 155
; entries of three words against the 588 free in this page.  Seven digits need
; about 24 bits and the extended mantissa carries 36, so the slack pays for the
; roundings; the check against Dragon4 is what says so.
FSCALE: LAC     FJ
        SKNZ
        RET                     ; nothing to do
        SKM
        JMP     .pos
        CIA                     ; work with the magnitude, remember the sign
        DAC     FJ
        CLA
        IAC
        DAC     FJNEG
        JMP     .start
.pos:   CLA
        DAC     FJNEG
.start: LAC     FC64            ; from the largest power down
        DAC     FJP
        LAC     FC6
        DAC     FJI
.step:  LAC     FJP             ; while the power still fits in what is left
        CIA
        TAD     FJ
        SKM                     ; negative means it does not fit
        JMP     .apply
        JMP     .next
.apply: LAC     FJP             ; take it off and multiply by that entry
        CIA
        TAD     FJ
        DAC     FJ
        LAC     FJI             ; index = 1 + 2i + sign, three words each.
        SHA                     ; SHA and not RAL: RAL brings the link in at the
        TAD     ONE             ; bottom, and the link is whatever the last add
        TAD     FJNEG           ; left there
        DAC     FT
        SHA                     ; times three
        TAD     FT
        DAC     FT
        LIX     FT
        LAC     (FP10P) , X
        DAC     YE
        INX
        LAC     (FP10P) , X
        DAC     YMH
        INX
        LAC     (FP10P) , X
        DAC     YML
        CAL     XMUL
        JMP     .step
.next:  LAC     FJI
        SKNZ
        RET                     ; the units power was the last
        TAD     MONE
        DAC     FJI
        LAC     FJP             ; and the power halves with it
        SRA
        DAC     FJP
        JMP     .step

; FPRINT: FAH, FAL -> the seven digit integer in XMH, XML, its decimal exponent
;         in FK, and FSGN set when the value was negative.  The value stands
;         for 0.<digits> times ten to the FK.
;
; The decimal exponent is computed from the binary one rather than searched
; for: the value lies in [2^(e-1), 2^e), so its decimal exponent is one of two,
; and one comparison settles which.  59/196 approximates log10(2) to 1e-5 and
; keeps the product inside a word for every exponent the format has.
FPRINT: CLA
        DAC     FSGN
        LAC     FAH
        SKNZ
        JMP     .zmaybe
        JMP     .live
.zmaybe:
        LAC     FAL
        SKNZ
        JMP     .zero
.live:  CAL     FUNPK           ; FE and the pair, the pair scaled by 2^9
        LAC     FMH
        SKM
        JMP     .pos
        CAL     FNEGM
        CLA
        IAC
        DAC     FSGN
.pos:   LAC     FMH             ; into the extended form printing carries
        DAC     XMH
        LAC     FML
        DAC     XML
        LAC     FE
        DAC     XE
        LAC     FE              ; k = e*59/196 + 1.  Multiplying by 59 and
        SKM                     ; dividing by 196 are the only things this file
        JMP     .kpos           ; wanted from arithlib, and both are by a
        CIA                     ; constant, so they are done here instead and
        DAC     FT              ; the library depends on nothing outside itself
        CLA
        IAC
        DAC     FKNEG
        JMP     .kmul
.kpos:  DAC     FT
        CLA
        DAC     FKNEG
.kmul:  LAC     FT              ; 59 = 64 - 4 - 1
        SHA
        SHA
        SHA
        SHA
        SHA
        SHA
        DAC     FK
        LAC     FT
        SHA
        SHA
        CIA
        TAD     FK
        DAC     FK
        LAC     FT
        CIA
        TAD     FK
        DAC     FT              ; FT = |e| * 59
        CLA                     ; and divided by 196 by taking it off
        DAC     FK
.kdiv:  LAC     FT
        TAD     FM196
        SKM
        JMP     .ktake
        JMP     .kneg
.ktake: DAC     FT
        LAC     FK
        IAC
        DAC     FK
        JMP     .kdiv
.kneg:  LAC     FKNEG
        SKNZ
        JMP     .kdone
        LAC     FK
        CIA
        DAC     FK
.kdone: LAC     FK
        IAC
        DAC     FK
.try:   LAC     XE              ; keep the unscaled value to start each attempt
        DAC     FSE
        LAC     XMH
        DAC     FSH
        LAC     XML
        DAC     FSL
        LAC     FK              ; scale by ten to the seven minus k
        CIA
        TAD     FC7
        DAC     FJ
        CAL     FSCALE
        LAC     FC35            ; and bring the mantissa down to an integer
        CIA
        TAD     XE
        CIA
        DAC     FCNT
        SKM
        JMP     .down
        JMP     .big
.down:  LAC     FCNT
        SKNZ
        JMP     .cmp
.dloop: CAL     XSHR
        LAC     FCNT
        TAD     MONE
        DAC     FCNT
        SKNZ
        JMP     .cmp
        JMP     .dloop
.big:   CLA                     ; the exponent ran past the pair: too large
        DAC     XMH
        DAC     XML
.cmp:   LAC     XMH             ; below a million?
        CIA
        TAD     FE6H
        SKNZ
        JMP     .lowword
        SKM
        JMP     .toosmall
        JMP     .hicheck
.lowword:                       ; The low words are eighteen bit quantities and
        CLL                     ; their difference does not fit eighteen bits
        LAC     XML             ; with a sign: 213568 - 66859 is 146709, which
        CIA                     ; reads as negative and sent a value below a
        TAD     FE6L            ; million through as though it were above.  The
        SKNZ                    ; carry is the unsigned answer and the sign is
        JMP     .hicheck        ; not, so L decides: set means FE6L >= XML.
        SKL
        JMP     .hicheck        ; clear: XML is the larger, so n is above
        JMP     .toosmall
.hicheck:
        LAC     XMH             ; ten million or more?
        CIA
        TAD     FE7H            ; FE7H - XMH: negative means the value is past it
        SKNZ
        JMP     .hilow          ; equal, so the low words decide
        SKM
        JMP     .done
        JMP     .toobig
.hilow: CLL                     ; the same, against ten million
        LAC     XML
        CIA
        TAD     FE7L
        SKNZ
        JMP     .toobig         ; exactly ten million is out of range
        SKL
        JMP     .toobig         ; clear: XML is the larger
        JMP     .done
.toosmall:
        LAC     FK
        TAD     MONE
        DAC     FK
        JMP     .restore
.toobig:
        LAC     FK
        IAC
        DAC     FK
.restore:
        LAC     FSE             ; put the unscaled value back and try again
        DAC     XE
        LAC     FSH
        DAC     XMH
        LAC     FSL
        DAC     XML
        JMP     .try
.done:  RET
.zero:  CLA
        DAC     XMH
        DAC     XML
        IAC
        DAC     FK
        RET

; XSHR: the extended pair halves, unsigned -- it holds a magnitude here.
XSHR:   CLL
        LAC     XMH
        RAR
        LAC     XML
        RAR
        DAC     XML
        CLL
        LAC     XMH
        RAR
        DAC     XMH
        RET

; FFROMI: the thirty-six bit integer in MDH, MDL becomes the float in FAH, FAL.
;         FNORM reads its pair as a mantissa scaled by 2^9, so an integer with
;         the exponent set to thirty-five stands for itself, and the
;         normalising and the range checks are already written.
FFROMI: LAC     MDH
        DAC     FMH
        LAC     MDL
        DAC     FML
        LAC     FC35
        DAC     FE
        CAL     FNORM
        RET

; FTOI: the float in FAH, FAL becomes the thirty-six bit integer in MDH, MDL,
;       truncated toward zero -- which is FITR, and is not what dropping bits
;       off a two's complement value does, so the sign comes off first.
FTOI:   LAC     FAH
        SKNZ
        JMP     .zmaybe
        JMP     .live
.zmaybe:
        LAC     FAL
        SKNZ
        JMP     .zero
.live:  CAL     FUNPK
        CLA
        DAC     FSGN
        LAC     FMH
        SKM
        JMP     .pos
        CAL     FNEGM
        CLA
        IAC
        DAC     FSGN
.pos:   LAC     FC35            ; thirty-five minus the exponent is how far the
        CIA                     ; pair has to come down to be an integer
        TAD     FE
        CIA
        DAC     FCNT
        SKM
        JMP     .down
        JMP     .big            ; the exponent is past the pair: too large
.down:  LAC     FCNT
        SKNZ
        JMP     .sign
.dloop: CAL     FMSHR
        LAC     FCNT
        TAD     MONE
        DAC     FCNT
        SKNZ
        JMP     .sign
        JMP     .dloop
.sign:  LAC     FSGN
        SKNZ
        JMP     .store
        CAL     FNEGM
.store: LAC     FMH
        DAC     MDH
        LAC     FML
        DAC     MDL
        CLL
        RET
.big:   CLA                     ; nothing sensible to give back, so say so in L
        DAC     MDH
        DAC     MDL
        STL
        RET
.zero:  CLA
        DAC     MDH
        DAC     MDL
        CLL
        RET

; FMSHR: the working pair halves, unsigned -- it holds a magnitude here.
FMSHR:  CLL
        LAC     FMH
        RAR
        LAC     FML
        RAR
        DAC     FML
        CLL
        LAC     FMH
        RAR
        DAC     FMH
        RET
