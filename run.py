#!/usr/bin/env python3
import struct
import sys
import time

from sim import CPU, MEMSZ, Halt, STACK_PAGE, SP_MASK, A, W, SKEAE


def load(path):
    d = open(path, 'rb').read()
    mem = [0] * MEMSZ
    assert len(d) % 4 == 0, "binary is not a whole number of 32-bit units"
    for i in range(0, len(d), 4):
        mem[i // 4] = struct.unpack('>I', d[i:i + 4])[0] & W
    return mem, len(d) // 4


# ---------------------------------------------------------------- unit tests
def asm_word(op, ind=0, idx=0, r=0, addr=0):
    return (op << 14) | (ind << 13) | (idx << 12) | (r << 11) | addr


def g3(d, ifield, mask):
    return 0x3C000 | (2 << 12) | (d << 11) | (ifield << 9) | mask


# Operate group 0, built the way the assembler does: bit 11 picks the register,
# the rest are the microoperations.  They moved down one when IXC stopped being
# an opcode of its own, so spell them rather than writing the bit numbers here.
G0BIT = {"CLA": 10, "CLL": 9, "CMA": 8, "CML": 7,
         "RAL": 6, "RAR": 5, "SHA": 4, "SRA": 3, "IAC": 2, "HLT": 0}


def g0(*ops, ix=0):
    w = 0x3C000 | (ix << 11)
    for o in ops:
        w |= 1 << G0BIT[o]
    return w


FAIL = []


def check(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s  %s" % (name, detail))
        FAIL.append(name)


def t_stack_involution():
    """PSH m ; POP m must be the identity for every mask, SP included."""
    for mask in range(16):
        c = CPU()
        c.ac, c.ix, c.l, c.pc, c.sp = 0o123456, 0o765432, 1, 0o1000, 0o7000
        before = (c.ac, c.ix, c.l, c.pc, c.sp)
        c.m[0o1000] = g3(0, 0, mask)
        c.m[0o1001] = g3(1, 0, mask)
        c.step()
        c.step()
        after = (c.ac, c.ix, c.l, c.pc, c.sp)
        exp = (before[0], before[1], before[2], 0o1002, before[4])
        if mask & 2:                      # LPC popped -> pc comes from stack
            exp = (before[0], before[1], before[2], 0o1001, before[4])
        check("PSH/POP mask=%X involution" % mask, after == exp,
              "%s vs %s" % (oct_t(after), oct_t(exp)))


def oct_t(t):
    return tuple(oct(x) for x in t)


def t_sp_transfer():
    c = CPU()
    c.sp = 0o7000
    c.ac = 0o1234
    c.pc = 0
    c.m[0] = g3(0, 0, 0b1000)     # PSH AC
    c.m[1] = g3(1, 0, 0b0001)     # POP SP
    c.step()
    c.step()
    check("PSH AC; POP SP sets SP<-AC", c.sp == 0o1234, oct(c.sp))

    c = CPU()
    c.sp = 0o1234
    c.pc = 0
    c.m[0] = g3(0, 0, 0b0001)     # PSH SP
    c.m[1] = g3(1, 0, 0b1000)     # POP AC
    c.step()
    c.step()
    check("PSH SP; POP AC reads SP into AC", c.ac == 0o1234 and c.sp == 0o1234,
          "ac=%s sp=%s" % (oct(c.ac), oct(c.sp)))


def t_cal_ret():
    """CAL pushes PC alone.  L used to ride in bit 17 of that word; it is a
    register of its own now, so a subroutine that wants the caller's L intact
    saves it, and one that does not costs nothing for the privilege."""
    c = CPU()
    c.sp = 0o7000
    c.pc = 0o100
    c.l = 1
    c.m[0o100] = (8 << 14) | 0o200        # CAL 200
    c.m[0o200] = g0("CLL")
    c.m[0o201] = g3(1, 0, 0b0010)         # RET
    c.step()
    check("CAL jumps", c.pc == 0o200, oct(c.pc))
    check("CAL pushes PC alone", c.m[c.saddr()] == 0o101, oct(c.m[c.saddr()]))
    c.step()
    c.step()
    check("RET restores PC", c.pc == 0o101, oct(c.pc))
    check("RET leaves L to the callee", c.l == 0, c.l)

    # And L saved across a call by the subroutine that dirties it.
    c = CPU()
    c.sp = 0o7000
    c.pc = 0o100
    c.l = 1
    c.m[0o100] = (8 << 14) | 0o200
    c.m[0o200] = g3(0, 0, 0b10000)        # PSH L
    c.m[0o201] = g0("CLL")
    c.m[0o202] = g3(1, 0, 0b10000)        # POP L
    c.m[0o203] = g3(1, 0, 0b0010)         # RET
    for _ in range(5):
        c.step()
    check("a callee can save and restore L", c.l == 1 and c.pc == 0o101,
          (c.l, oct(c.pc)))


def t_group0_register():
    """Operate group 0 works on the register bit 11 names, and IXC is only a
    spelling of IAC with that bit set."""
    c = CPU()
    c.pc = 0o100
    c.ac = 5
    c.ix = 5
    c.m[0o100] = g0("IAC")
    c.m[0o101] = g0("IAC", ix=1)
    c.step()
    c.step()
    check("IAC leaves IX alone", (c.ac, c.ix) == (6, 6), (c.ac, c.ix))
    check("INX is IAC with the register bit", g0("IAC", ix=1) == 0x3C804,
          hex(g0("IAC", ix=1)))

    for name, ops, before, after in (
            ("CLA on IX", ("CLA",), 0o777, 0),
            ("CMA IAC on IX negates", ("CMA", "IAC"), 2, W - 1),
            ("SHA on IX", ("SHA",), 3, 6),
            ("SRA on IX sign extends", ("SRA",), W, W)):
        c = CPU()
        c.pc = 0o100
        c.ix = before
        c.ac = 0o123456                      # must not move
        c.m[0o100] = g0(*ops, ix=1)
        c.step()
        check(name, c.ix == after and c.ac == 0o123456, (oct(c.ix), oct(c.ac)))

    # The link has no register, so the bit must not change what CLL and CML do.
    for ix in (0, 1):
        c = CPU()
        c.pc = 0o100
        c.l = 0
        c.m[0o100] = g0("CLL", "CML", ix=ix)
        c.step()
        check("CML ignores the register bit, r=%d" % ix, c.l == 1, c.l)


def t_rmw():
    """ISZ and DSZ are one opcode with direct addressing only: bit 13 is the
    direction and bit 12 says whether to skip when the result comes out zero."""
    def word(down, skip, addr):
        return (10 << 14) | (down << 13) | (skip << 12) | addr

    for name, down, skip, before, after, skips in (
            ("INC", 0, 0, 5, 6, False),
            ("INC at -1 does not skip", 0, 0, W, 0, False),
            ("ISZ", 0, 1, 5, 6, False),
            ("ISZ at -1 skips", 0, 1, W, 0, True),
            ("DEC", 1, 0, 5, 4, False),
            ("DEC at 1 does not skip", 1, 0, 1, 0, False),
            ("DSZ", 1, 1, 5, 4, False),
            ("DSZ at 1 skips", 1, 1, 1, 0, True)):
        c = CPU()
        c.pc = 0o100
        c.m[0o100] = word(down, skip, 0o200)
        c.m[0o200] = before
        c.step()
        check(name, c.m[0o200] == after and (c.pc == 0o102) == skips,
              (oct(c.m[0o200]), oct(c.pc)))

    # Twelve bits of address and no modes left, so the reach is the zero page
    # and the screen: check the whole field addresses.
    c = CPU()
    c.pc = 0o100
    c.m[0o100] = word(0, 0, 0o7777)
    c.m[0o7777] = 3
    c.step()
    check("the whole 12-bit field addresses", c.m[0o7777] == 4, c.m[0o7777])


def t_skeae():
    """An arithmetic element is optional, so opcode 13 is undefined without one
    and a program must not execute it.  SKEAE is the one word every machine
    decodes: it does not skip when no element is fitted."""
    c = CPU()
    c.pc = 0o100
    c.ac = 0
    c.m[0o100] = SKEAE
    c.m[0o101] = (15 << 14) | (1 << 10) | (1 << 2)    # CLA IAC
    c.step()
    check("SKEAE does not skip without an element", c.pc == 0o101, oct(c.pc))
    c.step()
    check("and the word after it runs", c.ac == 1, c.ac)

    c = CPU()
    c.pc = 0o200
    c.m[0o200] = SKEAE
    c.m[0o201] = 0x24000 | 0o300                      # JMP, the no-element path
    c.m[0o300] = (15 << 14) | (1 << 10) | (1 << 8)    # CLA CMA
    c.step()
    c.step()
    check("the guard jumps to the fallback", c.pc == 0o300, oct(c.pc))
    c.step()
    check("and the fallback runs", c.ac == W, oct(c.ac))


def t_irq_transparency():
    """An IRQ between TAD and SKL must not perturb the main program."""
    for fire in (False, True):
        c = CPU()
        c.sp = 0o7000
        c.pc = 0o100
        c.i = 1
        c.m[2] = 0o400                       # the timer is device 2
        c.m[0o100] = asm_word(0, addr=0o50)  # TAD 50
        c.m[0o101] = 0x3D000 | 2             # SKL
        c.m[0o102] = 0                       # (skipped or not)
        c.m[0o50] = 1
        c.ac = W                             # AC = -1, TAD 1 -> carry
        # handler clobbers AC, IX, L then returns
        c.m[0o400] = g3(0, 0, 0b11100)       # PSH AC,IX,L -- entry saves only
                                             # PC, so the handler saves L in
                                             # the mask it was pushing anyway
        c.m[0o401] = g0("CLL", "CML")        # L = 1
        c.m[0o402] = g0("CLL")               # L = 0
        c.m[0o403] = g3(1, 0, 0b11100)       # POP AC,IX,L
        c.m[0o404] = g3(1, 2, 0b0010)        # RTI: PC alone
        c.step()                             # TAD -> AC=0, L=1
        if fire:
            c.req[2] = True
            c.check_irq()
            for _ in range(5):
                c.step()
            c.req[2] = False
        check("IRQ transparency (fire=%s): L" % fire, c.l == 1, c.l)
        check("IRQ transparency (fire=%s): AC" % fire, c.ac == 0, oct(c.ac))
        check("IRQ transparency (fire=%s): I" % fire, c.i == 1, c.i)
        c.step()                             # SKL
        check("IRQ transparency (fire=%s): PC" % fire, c.pc == 0o103, oct(c.pc))


def t_interrupt_mask():
    """Device n drives vector entry n, and the mask gates each device on its
    own without touching the others."""
    c = CPU()
    c.i = 1
    c.req[3] = True
    c.req[5] = True
    c.m[3] = 0o400
    c.m[5] = 0o500
    check("device 3 and device 5 request independently",
          c.req[3] and c.req[5])
    check("lower device number wins", c.check_irq() and c.pc == 0o400)
    c.pc = 0o1000
    c.i = 1
    c.imask &= ~(1 << 3)
    check("masking one leaves the other through",
          c.check_irq() and c.pc == 0o500)
    c.pc = 0o1000
    c.i = 1
    c.imask &= ~(1 << 5)
    check("masking both silences the pair", not c.check_irq())
    c.imask = 0xFF
    check("a masked request is hidden, not lost", c.check_irq())

    c = CPU()
    c.i = 1
    c.req[2] = True
    c.m[2] = 0o400
    check("device n takes vector entry n", c.check_irq() and c.pc == 0o400)
    c = CPU()
    c.i = 1
    c.req[2] = True
    c.imask &= ~(1 << 2)
    check("a masked request is not taken", not c.check_irq())


def t_skip_polarity():
    c = CPU()
    c.pc = 0
    c.ac = 0
    c.l = 1
    c.i = 0
    c.m[0] = 0x3D000 | 0b011      # SKZ + SKL, OR
    c.step()
    check("G2 OR of two true conditions skips", c.pc == 2, c.pc)
    c.pc = 0
    c.m[0] = 0x3D000 | (1 << 11) | 0b011   # N + Z + L  => NOR
    c.step()
    check("G2 with N over 2 conditions is NOR (documented gotcha)",
          c.pc == 1, c.pc)


def run_tests():
    print("CPU unit tests")
    t_stack_involution()
    t_sp_transfer()
    t_cal_ret()
    t_group0_register()
    t_rmw()
    t_skeae()
    t_irq_transparency()
    t_interrupt_mask()
    t_skip_polarity()
    print()


# ---------------------------------------------------------------- sieve
def run_sieve(path, iters=None, timer=0):
    mem, n = load(path)
    c = CPU(mem)
    c.reset()
    if iters is not None:
        import subprocess, re
        out = subprocess.run(['casmeleon', '-lang=pdp9x.casm', '-byteSize=32',
                              'asm/sieve.s'], capture_output=True, text=True).stdout
        sym = {m.group(1): int(m.group(2)) // 4
               for m in re.finditer(r'(\w+)@(\d+)', out)}
        c.m[sym['NITER']] = (-iters) & W
    if timer:
        c.timer_period = timer
    t0 = time.time()
    st = c.run()
    dt = time.time() - t0
    return c, st, dt


if __name__ == '__main__':
    run_tests()
    print("Sieve")
    c, st, dt = run_sieve('bin/sieve.bin', timer=997)
    print("  status      :", st)
    print("  output      :", c.out)
    print("  ticks       :", c.m[9])
    print("  stack low   : 0x%X" % (STACK_PAGE | c.sp))
    print("  instructions: %d" % c.instrs)
    print("  mem cycles  : %d" % c.cycles)
    print("  wall        : %.2fs" % dt)
    if FAIL:
        print("\n%d unit test failures" % len(FAIL))
        sys.exit(1)
