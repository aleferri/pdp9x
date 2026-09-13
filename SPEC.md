# 18-bit accumulator machine — architecture specification

An 18-bit word, accumulator-oriented machine in the PDP-4/7/9/15 line, with a
hardware stack, a single index register and a four-entry interrupt vector.

Status: consistent with `sim.py`, `machine.py` and `pdp9x.casm`. Every claim
about behaviour in this document is exercised by `run.py` or by one of the
sample programs.

---

## 1. Programming model

| Register | Width | Notes |
|---|---|---|
| `AC` | 18 | Accumulator |
| `IX` | 18 | Index register; also a second ALU destination |
| `L` | 1 | Link: carry from `TAD`, overflow from `TAS`, shift input/output |
| `PC` | 17 | Program counter |
| `SP` | 12 | Stack pointer, confined to page 1 |
| `I` | 1 | Interrupt enable |

Internal, not program visible: `IR`, `AR[16:0]`, `DI`, `DO`, `T`.

Memory is 131072 words of 18 bits, word addressed. There is no byte
addressing and no unaligned access.

### Two's complement

Negative numbers are two's complement. `TAD` is an unsigned add that reports
carry out in `L`; `TAS` is the same addition reporting signed overflow in `L`.
The pair gives two different comparison predicates, which matters — see §9.

---

## 2. Instruction formats

Opcodes 0–7 (memory reference with a register selector):

```
17..14  13   12   11    10..0
 op(4)   I    X    r    addr(11)
```

Opcodes 8–11 (control and read-modify-write):

```
17..14  13   12   11..0
 op(4)   I    X    addr(12)
```

Opcode 14 is `IOT`, opcode 15 is `OPR`; both use bits 13..0 as a
device or microinstruction field.

`r` selects the register the operation reads and writes: `r=0` is `AC`,
`r=1` is `IX`. It applies uniformly to all eight opcodes 0–7, not only to the
load/store/compare group.

### Addressing modes

`mm` is the pair `{I, X}` in bits 13 and 12. The two bits are independent, not
an enumerated selector.

| mm | Mode | Effective address |
|---|---|---|
| `00` | direct | `addr` zero extended |
| `01` | indexed | `addr + IX` |
| `10` | indirect | `M[addr]` |
| `11` | indirect indexed | `M[addr] + IX` |

`addr` is 11 bits (zero page 0..2047) for opcodes 0–7 and 12 bits (0..4095)
for opcodes 8–11.

**Exception, `CAL` and `JMP` only.** For those two opcodes `mm = 00` does not
mean direct; it means PC-page relative:

```
EA = { PC[16:12], addr[11:0] }
```

The five high bits come from the page of the **instruction itself**, not from
`PC` after the increment. A `JMP` in the last word of a page therefore targets
its own page, not the next one. `ISZ` and `DSZ` keep plain direct addressing,
so `10xx` decodes as PC-page when bit 1 of the opcode is clear and as zero
page when it is set.

The effective address is always truncated to 17 bits. This is load bearing:
biased pointers rely on the wrap (§9).

---

## 3. Opcode map

| Code | `r=0` | `r=1` | Effect |
|---|---|---|---|
| `0000` | `TAD` | `TADX` | reg ← reg + M; `L` ← carry out |
| `0001` | `TAS` | `TASX` | reg ← reg + M; `L` ← signed overflow |
| `0010` | `AND` | `ANDX` | reg ← reg ∧ M |
| `0011` | `XOR` | `XORX` | reg ← reg ⊕ M |
| `0100` | `DAC` | `DIX` | M ← reg |
| `0101` | `LAC` | `LIX` | reg ← M |
| `0110` | `SAD` | `SXD` | skip if reg ≠ M |
| `0111` | `IOR` | `IORX` | reg ← reg ∨ M |
| `1000` | `CAL` | | push {L, PC}; PC ← EA |
| `1001` | `JMP` | | PC ← EA |
| `1010` | `INC` `ISZ` `DEC` `DSZ` | | M ← M ± 1, skipping on zero or not; direct only |
| `1011` | — | | free |
| `1100` | — | | free |
| `1101` | reserved | | an arithmetic element, if one is fitted |
| `1110` | `IOT` | | |
| `1111` | `OPR` | | |

`ISZ` and `DSZ` do not touch `L`. This is deliberate: loop counters must not
destroy the flag a comparison just produced.

`SAD`/`SXD` skip on **inequality**. There is no skip-on-equality, so the
common "loop while equal" shape costs an extra jump:

```
        SAD     LIMIT           ; skip while different
        JMP     done
        JMP     loop
```

---

## 4. OPR, opcode 1111

Bits 13:12 select the group.

### Group 0 — a register, the link, and halt

```
17..14  13..12  11   10..0
 1111     00     r   microoperations
```

`r` is the same register selector, in the same bit, as in opcodes 0–7: `r=0`
names `AC`, `r=1` names `IX`. One wire drives the register mux for the whole
instruction set.

| Bit | Mnemonic | Effect |
|---|---|---|
| 10 | `CLA` | `R` ← 0 |
| 9 | `CLL` | `L` ← 0 |
| 8 | `CMA` | `R` ← ¬`R` |
| 7 | `CML` | `L` ← ¬`L` |
| 6 | `RAL` | rotate {`L`,`R`} left one |
| 5 | `RAR` | rotate {`L`,`R`} right one |
| 4 | `SHA` | `R` ← `R` << 1, zero fill |
| 3 | `SRA` | `R` ← `R` >> 1, sign extend |
| 2 | `IAC` | `R` ← `R` + 1 |
| 1 | free | |
| 0 | `HLT` | halt |

`R` is whichever register `r` named. `CLL`, `CML` and `HLT` have no register
and ignore `r`.

Each operation that names a register has a second mnemonic for `r=1`, formed by
turning the `A` into an `X`:

| `r=0` | `r=1` |
|---|---|
| `CLA` | `CLX` |
| `CMA` | `CMX` |
| `RAL` | `RXL` |
| `RAR` | `RXR` |
| `SHA` | `SHX` |
| `SRA` | `SRX` |
| `IAC` | `INX` |

`IAC` is the one that does not fall out of the rule cleanly — the `A` is in the
middle — so it gets `INX`, which reads as what it does. `IXC` is accepted as an
alias for it, since that was the spelling before, and `CIX` and `ONEX` name the
combinations `CMX INX` and `CLX INX`.

There is no separate increment opcode any more. `IXC` used to be bit 2, beside
`IAC`, and once a bit says which register an operation works on, "increment
`IX`" is `IAC` with that bit set — the opcode bought nothing.

The measurement that used to argue for two increment opcodes — 800 of 824
explicit increments in the console driver target `IX` — now argues for the
register bit instead, and gets the same result for one bit rather than one
opcode. What it buys beyond the increment is everything else: clearing `IX`,
negating it, shifting it, none of which had an encoding before.

Execution order when bits are combined: clear, then complement, then
increment, then shift or rotate, then halt. Placing the increment before the
shift makes `CIA` = `CMA` + `IAC` a two's complement negate, and
`CLA IAC RAL` a way to build small constants without touching memory. Because
one register is selected for the whole word, a combination cannot touch `AC`
and `IX` together — which the old `ONEX`, `CLA` plus `IXC`, accidentally did:
it cleared `AC` and incremented `IX`, and the name means neither. It is now
`CLA IAC` with `r=1`, which is `IX` ← 1.

The assembler also emits the useful combinations as single mnemonics: `CIA`
(`CMA IAC`, two's complement negate), `GLK` (`CLA RAL`, the sign or link bit as
a 0/1 word), `LSR` and `LSL` (`CLL RAR` and `CLL RAL`, logical shifts that put
the lost bit in `L`), `CLC`, `STL`, `CLAL`, `ONEA`, `ONEX`.

`IAC` is `A + 0 + cin=1`, the same ALU path as `ISZ`, so it costs nothing in the
datapath beyond the decode. Like `SHA` and `SRA` it **does not write `L`**,
which keeps it composable with a comparison in flight; if the carry is wanted,
use `TAD` against a constant.

**`SHA` and `SRA` leave `L` untouched.** They are pure arithmetic and compose
freely with a comparison in flight. `RAL` and `RAR` are the only path for a
bit to enter or leave `L`, which makes them the tool for multiple precision and
for testing the sign bit.

An all-zero group 0 word is the canonical `NOP`: one cycle, one memory access,
no side effect.

### Group 1 — skips

```
13..12  11   10..3    2    1    0
  01     N    ----    M    L    Z
```

`Z` is `AC = 0`, `L` is the link set, `M` is `AC` negative. Selected conditions
are OR'd; `N` inverts the result.

These are the conditions the 18-bit family had, in the same shape: DEC put
minus, zero and link on three contiguous bits with one bit inverting, and named
each polarity — `SMA`/`SPA`, `SZA`/`SNA`, `SNL`/`SZL`. Both sets of mnemonics
are accepted here, ours by polarity (`SKZ`/`SKNZ`, `SKL`/`SKNL`, `SKM`/`SKNM`)
and DEC's by name, because the *combinations* are what make an OR'd group worth
having and they are documented under DEC's names: minus or zero is `AC <= 0`,
and its inverse is `AC > 0`. Those two have names of their own, `SKLE` and
`SKGT`, because the assembler emits one word per mnemonic.

With `N` set over more than one condition the result is a NOR, not "neither
condition individually". `N` with an empty mask is an unconditional skip.

Skip-on-interrupts-enabled used to sit on bit 2. It was ours — DEC had no such
thing — and it is now `SKI`/`SKNI` in the IO group under device 0, with the
processor's other state.

### Group 2 — stack

```
13..12  11   10..9    8..5    4    3     2    1    0
  10     D   I field  ----    L   AC    IX   PC   SP
```

`D = 0` is push, `D = 1` is pop. Bits 4..0 are a register mask, one bit per
architectural register.

`I field`: `00` leave `I` alone, `01` clear it, `10` set it, `11` reserved.
The field is honoured even with an empty mask, so `EI` and `DI` cost no extra
encoding.

`PC` is pushed alone and `L` is pushed alone, each in a word of its own. They
used to travel as one word, `L` in bit 17 and `PC` in bits 16..0, which filled
it exactly — and that is the reason the pair kept turning up as a constraint
whenever anything else wanted a bit. `L` and `SP` are stored zero extended;
`SP` is truncated to 12 bits on the way back.

What follows from separating them: **`CAL` does not preserve `L`.** A callee
that dirties it and means to give it back says `PSH L` on the way in and
`POP L` on the way out, and one that means to report something leaves it set,
which makes `L` a serviceable boolean return. `asm/return_link.s` demonstrates
both, and the skip return that bumps the saved `PC`.

An **interrupt** is no exception. Entry pushes `PC` and nothing else, and
`RTI` pops `PC` and nothing else. Entry does not touch `L`, so the handler's
first instruction still sees the interrupted program's link — it goes in the
same mask as `AC` and `IX`, which the handler was pushing anyway, so saving it
costs a bit in an existing word rather than a word and a cycle on every
interrupt:

```
KBDISR: PSH     AC , IX , L
        ...
        POP     AC , IX , L
        RTI
```

Saving `L` in hardware was the first shape this took, on the reasoning that an
interrupt is involuntary and a handler cannot save what is lost. The second
half is false: entry writes `PC`, clears `I` and loads the vector, and leaves
`L` alone.

**Order.** Push walks the mask from bit 0 up to bit 3; pop walks it from bit 3
down to bit 0. The invariant that follows is the reason for the asymmetry:

```
PSH m ; POP m  ≡  NOP     for every mask m, SP included
```

`run.py` checks this for all thirty-two masks. Because `SP` is at the low end,
`POP AC|SP` restores `SP` only after `AC` has been read.

On `POP SP` the popped value wins over the increment.

Transfers between registers fall out of composition, so no `PAX`/`PXA` style
instructions are needed:

| Sequence | Effect |
|---|---|
| `PSH IX ; POP AC` | `AC` ← `IX` |
| `PSH AC ; POP SP` | `SP` ← `AC`, truncated to the stack page |
| `POP LPC` | return, restoring `L` |

Useful aliases: `RET` = `POP LPC`, `RTI` = `POP LPC` with `I field = 10`.

### Group 3

Reserved, and undefined.  An arithmetic element does **not** go here: the
PDP-9's own Type 177 is opcode 13, `13 << 14` being `0640000`, its base word.

---

## 4a. Opcode 10 — increment or decrement a cell

```
17..14  13    12     11..0
 1010   DIR   SKIP   addr(12)
```

`DIR` is 0 to increment and 1 to decrement; `SKIP` skips the next word when the
result comes out zero. `INC` `ISZ` `DEC` `DSZ` are the four spellings.

**Direct only.** This was two opcodes with four addressing modes each, and of
the 54 sites in this repo all 54 were direct — every executed one landed in the
zero page, which is all a 12-bit field can reach — and 41 threw the skip away
with a `NOP`. So the mode bits say what to do, one opcode does the work, and 11
is free.

The plain word is `INC`, since four uses in five wanted the increment without
the skip. Which means an `ISZ` **assembled before this reads as `INC`**: the
encoding changed, not only the spelling.

`INC` and `DEC` are a cycle shorter for having no branch to resolve; the
microcode gives them a sequence of their own, chosen by the map, because `CC`
has all four of its encodings spent and there was no room for *zero and bit 12*.

## 4b. Opcode 13 — extended arithmetic element

Reserved for an `MQ` register and the multiply, divide, normalise and long
shifts that come with it, at the opcode the Type 177 used, so its encodings drop
in unchanged. **Undefined without an element**, and a program must not execute
it. One word every machine decodes:

| | | |
|---|---|---|
| `SKEAE` | step op `2`, which the Type 177 leaves free | skip when an element is fitted |

```
        SKEAE
        JMP     SLOW            ; no element: the long way round
```

The microword is the reason an element would be a separate block rather than
part of the core: `RDST` has all eight encodings spent, so `MQ` cannot be named
as a destination, and `ALU` has all sixteen, so there is no function left for a
multiply step.

## 5. Stack

Full descending, fixed to page 1:

```
address = { 000001, SP[11:0] }
```

`SP` is 12 bits and resets to 0, so the first push lands at `0x1FFF` and the
stack grows down. Push is `SP ← SP−1` then write; pop is read then `SP ← SP+1`.

Two properties follow from the width, and both are the point of choosing 12
bits over 18:

- **No bootstrap.** The reset value is the natural end of the page, not a
  lucky address. There is no chicken-and-egg where setting `SP` requires a
  valid `SP`.
- **It cannot escape.** Overflow wraps inside page 1 and overwrites the stack
  itself; it can never reach ROM, code or device registers. `POP SP` truncates,
  so a corrupted word on the stack cannot aim the pointer outside the page.

Cost: depth is capped at 4096 words and the stack cannot be relocated.

---

## 6. Interrupts

Vector table at words 0..7, entries are **indirect** — each word holds the
address of the handler. **Device *n* takes vector entry *n***, so the IOT
device field and the vector index are the same number.

| Word | Device |
|---|---|
| 0 | the processor: reset |
| 1..7 | peripherals |

Device 0 is the processor itself, which is why entry 0 is reset rather than an
interrupt, and why bit 0 of the interrupt mask is spare. Priority is device
order, lowest number first. Requests are sampled at exactly one point,
the fetch of the next instruction, which makes every instruction atomic with
respect to interrupts — including a multi-register `PSH`, whose mask dispatch
never crosses the decision point.

On acceptance of a request from device *n*:

```
push {L, PC_next}
I ← 0
PC ← M[n]
```

which is `CAL` with the target taken from the vector. Reset does **not** push:
`I ← 0`, `SP ← 0`, `PC ← M[0]`.

`I` is not saved. `L` plus a 17-bit `PC` fill a word exactly, so there is no
room; the handler is responsible for the state of `I` on return. Because `RTI`
restores `PC` and sets `I` in one instruction, there is no window between the
two and no delayed-enable hack is needed.

A routine shared between mainline and handler can decide its own return:

```
        SKNI                    ; skip if interrupts are off
        RET                     ; called from the mainline
        RTI                     ; called from inside a handler
```

The one case this cannot distinguish is a mainline that has executed `DI`,
since `DI` and interrupt entry produce the same observable state. Document it:
critical sections do not call shared routines.

`POP LPC` restores `L`, which makes `L` callee-saved by default — but not
unconditionally. The stacked word is ordinary memory in page 1, and a
subroutine can rewrite it before returning (§9).

---

## 7. IOT, opcode 1110

```
17..14  13..11  10..8   7..4    3     2      1      0
 1110   dev(3)  sub(3)  ----   CLA  IOP4   IOP2   IOP1
```

Eight devices, eight subdevices each.

**Device 7 is the processor itself**, and its only register is the interrupt
mask. The mask is CPU state, not device state: eight bits, **one per device**,
saying whether that peripheral is let through.

Mask and vector line up one for one: eight devices, eight entries, device *n*
at entry *n*. A narrower vector would also work — several devices would share
an entry and the handler would poll their status flags to find the source — but
with the processor occupying device 0 the two fit exactly, so no polling is
needed and there is no mapping table to get wrong.

| | |
|---|---|
| `IMRD` | `AC` ← mask |
| `IMWR` | mask ← `AC` |
| `IMSET` | let the lines set in `AC` through |
| `IMCLR` | mask the lines set in `AC` |

Masking hides a request, it does not clear it: the gating sits between the
device and the vector, so a peripheral that is holding a transfer keeps holding
it and is delivered the moment the bit reopens. `run.py` checks this, along
with two devices sharing a vector and one of them being masked out.

`I` and the mask answer different questions — `I` is whether to be interrupted
at all, the mask is by whom — and only `I` lives in the operate group, which
does enough already. Without a mask a driver that momentarily cannot accept one
more interrupt from its own device has only `DI`, which silences the whole
machine. Measured on the keyboard driver, whose queue fills during input:
global `DI` left the CPU uninterruptible for 42.6% of the run in one unbroken
window of 3271 instructions, against 33.4% and 2485 with the mask, and the
remainder is now only the inside of handlers.

- `IOP1` tests a device flag and skips. It never moves data.
- `IOP2` moves device → `AC`.
- `IOP4` moves `AC` → device.
- `CLA` clears `AC` before the transfer, so `CLA|IOP2` reads into a clean
  accumulator.

Everything that is a pulse or a flag belongs here rather than in memory, for
three reasons that showed up while writing the console driver:

1. A register where the written value is irrelevant is a command, not memory.
2. A memory-mapped status poll costs two instructions, three memory accesses,
   and destroys `AC`. `IOP1` costs one instruction and touches nothing.
3. A wild pointer cannot issue an `IOT`. It can very easily write a
   memory-mapped command register.

Arrays are the exception and stay in memory: a framebuffer wants indexed
addressing, and putting it behind an address/data register pair would cost an
extra instruction per element.

Current assignment:

| Device | Mnemonics |
|---|---|
| 0 processor | `IMRD`, `IMWR`, `IMSET`, `IMCLR` |
| 1 blitter | `SCROLL`, `SKBSY`, `SKRDY` |
| 2 timer | `TLOAD`, `TARM`, `TACK`, `SKIRQ` |
| 3 keyboard | `KRAW`, `KMOD`, `SKKB`, `KACK` |
| 4 LEDs | `LEDS` |
| 5 test harness | `HTON`, `HTOFF`, `HOUT`, `HACK` |

---

## 8. Datapath and timing

### Buses

| Bus | Sources | Sinks |
|---|---|---|
| `BD[17:0]` | `DO` | `IR`, `DI` |
| A | `AC`, `IX`, `SP`, `T`, `PC` | ALU port A |
| B | `DI`, `IR[11:0]` masked, forced zero | ALU port B |
| R | ALU result, `DI`, `IR[11:0]` masked | `AC`, `IX`, `SP`, `T`, `DO`, `PC` |

The forced zero on B is not optional: it is what lets the ALU pass A through
unchanged for register moves, and what makes `IAC`, `IXC` and `SP ± 1` work
through the adder with carry in.

`AR` is on no bus. It has a four-input mux of its own — ALU result, `PC`,
`DI`, and the concatenation `{PC[16:12], IR[11:0]}` — and its top five bits are
forced to the stack page on a stack access.

Routing it from bus R instead would cost two more microword bits, and not
mainly for the extra bus source: the destination field would have to become a
*set* rather than a value, because a jump loads `PC` and `AR` in the same cycle
and a push loads `SP` and `AR`. The dedicated mux also keeps
`{PC[16:12], IR[11:0]}` out of a general bus, where five other registers would
have to be wired to something only an address ever wants.

Note that `DI` has two destinations that are not the same path: as data it goes
to bus B and the ALU, as an address it goes to the `AR` mux. That is what makes
`mm=10` and `mm=11` different sequences rather than the same one.

`L` is packed into bit 17 whenever `PC` crosses a bus, but it is **loaded
separately** through `mux(ALU_L, DI[17])` with its own enable. The enable is
asserted only when popping `LPC`. Without the separation, `JMP (PTR)` would
load bit 17 of a data word into `L` and silently destroy a comparison in
flight.

The `L` write enable is a function of `CLL | CML | RAL | RAR | TAD | TAS`, not
of group 0 as a whole, because `SHA` and `SRA` do not write it.

`PC + 1` is internal, driven by a `pc_inc` signal shared with the skip logic.

`ISZ` is `A + 0 + cin=1` and `DSZ` is `A + ¬0 + cin=0`, which also covers
`SP ± 1`. No constant injector is needed on bus B, only a force-zero plus the
ALU's invert-B and carry-in.

ALU condition outputs — zero, carry, overflow — go to the control block, which
returns `S[3:0]`.

### Timing

Address is registered in cycle N, the access happens in cycle N+1.

| Component | Cycles |
|---|---|
| opcode fetch | 1 |
| data read or write | 2 |
| indirection (an extra access) | 2 |
| PC loaded other than by increment | +1 |

Execute normally folds into the fetch of the following instruction: the last
microword of a memory reference reads at `AR`, loads `IR`, increments `PC` and
dispatches, while simultaneously driving `DI` through the ALU into `AC` or
`IX`. The fetch uses `BD`, `IR` and the incrementer; the tail uses buses A, B
and R, so nothing collides.

It cannot fold whenever `PC` moves other than by the plain increment: `CAL`,
`JMP`, a taken skip, `POP LPC`, interrupt entry. `ISZ` and `DSZ` pay that only
when they actually skip.

**`SAD` and `SXD` cannot fold either, and cost four cycles whether they skip or
not.** Their result decides where to go next, so the address of the following
fetch is unknown until the comparison has happened. This was found by writing
the microprogram, not by reasoning about the model: `sim.py` had been charging
three. The correction costs 1.6% of the sieve, 0.8% of the console driver and
4.2% of FOCAL, whose scanner compares constantly.

Measured on the samples: CPI 2.7 to 2.8. See `MICROCODE.md` for the
microprogram these figures come from.

### Control

Microcoded: 128 microwords of 36 bits, plus two small map ROMs. `MICROCODE.md`
has the microword format, the sequencer modes and the microprogram.

One dispatch resolves opcode, addressing mode and operate group together,
because the map ROM is indexed by `IR[17:12]` and those two bits below the
opcode are `mm` for opcodes 0 through 11 and the group selector for `OPR`. The
interrupt check costs no cycle either: at the fetch the sequencer forces the
microaddress and suppresses `PCINC` and the `IR` load, so `PC` still points at
the instruction that was discarded. Group 2 is the largest block in state
count and the smallest in cycles: dispatch jumps straight to the state for the
highest priority set bit, each state clears its own bit and re-dispatches on
the residue, so the cost is `popcount(mask)`, not four.

`CAL` and interrupt entry reuse the `PSH LPC` states and add only the `PC`
load.

---

## 9. Idioms worth knowing

**Ordering comparisons.** `SKM` tests the sign directly, and `SKLE`/`SKGT` give
`<= 0` and `> 0`. Two further idioms are worth knowing, because they compare
against an arbitrary limit rather than against zero:

`TAD` against a precomputed negative constant gives an unsigned comparison
against an arbitrary limit, at the cost of one zero-page read:

```
        LAC     K
        TAD     MSIZE1          ; MSIZE1 = -(limit+1)
        SKL                     ; L = 1 when K > limit
```

`TAS` against a bias constant moves the limit onto the sign boundary and gives
the comparison for free, composed with indexing:

```
BIAS  = 2^17 - (limit+1)
base' = (array_base - BIAS) mod 2^17

        CLA
loop:   DAC     (base') , X
        TASX    STEP            ; L = 1 exactly when the index passes the limit
        SKL
        JMP     loop
```

The bias is absorbed by the base pointer because the effective address is
masked to 17 bits. On the sieve this replaced a ten instruction inner loop with
four and cut total cycles by 40 percent. It costs one extra zero-page word for
the biased pointer.

**The index register can hold the loop variable.** `TADX` increments it in
place and `SXD` compares it without going through `AC`, so the reload before
each array access disappears.

**Reading `IX` into `AC`** is `PSH IX ; POP AC`, two instructions, no temporary
in memory.

**Rewriting the return word.** `POP LPC` restores `L` from the stacked word,
so the default is callee-saved. But the word can be edited first, because
`POP AC` reads it as data:

```
SETL:   POP     AC              ; AC = { L_caller, PC_ret }
        IOR     BIT17           ; BIT17 = 0x20000
        PSH     AC
        RET                     ; returns with L = 1
```

`AND` against `0x1FFFF` clears it instead. Four instructions and one constant
per polarity — awkward enough that passing the flag in `AC` is usually better,
but it is available when the caller's calling convention wants `L`.

The same handle gives a **skip return**, the classic PDP idiom for signalling
success out of band:

```
SKIPRET:
        POP     AC
        IAC                     ; bump the packed return address
        PSH     AC
        RET                     ; returns to caller+1
```

The caller places the failure path immediately after the `CAL` and the success
path after that. Note that `IAC` on the packed word carries into bit 17 if
`PC_ret` is `0x1FFFF`, which would corrupt `L`; harmless in practice, but it is
a real edge.

**Shared temporaries need saving.** `PSH AC , IX` saves the registers, not the
zero-page scratch a routine uses. A routine called from both the mainline and
a handler must have its scratch saved explicitly by the handler.

---

## 10. Known gaps

- **No skip on equality.** `SAD`/`SXD` are inequality only; every "loop while
  equal" pays an extra jump. There are free bits in group 1.
- ~~**No skip on sign.**~~ Closed. It was worked around by a `SGNB` subroutine
  that cost six instructions per test and was called 16926 times in two FOCAL
  programs; the sign now has bit 2 of the skip group, vacated by moving
  `SKI`/`SKNI` into the IO group. Converting 32 of the 34 call sites removed
  4.9% of all instructions executed outside the blitter wait. The two that
  remain compare *two* signs against each other and want restructuring rather
  than a skip.
- **Opcodes `1100` and `1101` are unassigned.**
- **Returning `L` from a subroutine is awkward, not impossible** (§9). A
  keep-link bit on pop would make it free, at the cost of one bit and of the
  transparency that makes interrupts invisible.
