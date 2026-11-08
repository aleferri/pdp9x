#!/usr/bin/env python3
"""Check the float routines in asm/fltlib.s against the model in flt.py.

The assembly is driven through the simulator and the result compared with what
flt.py says, or with the property the routine has to satisfy where a re-modelled
reference would only restate the implementation.
"""
import os, struct, sys, subprocess, re, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sim import MEMSZ, W
from machine import Machine
import flt
from fractions import Fraction as Fr

flt.POW10 = flt._exact_pow10()   # flt.py builds it in its own main, not on import

out = subprocess.run(['casmeleon','-lang=../pdp9x.casm','-byteSize=32','ft.s'],
                     cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)),'asm'), capture_output=True, text=True).stdout
S = {m.group(1): int(m.group(2))//4 for m in re.finditer(r'(\w+)@(\d+)', out)}
d = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'asm','ft.bin'),'rb').read()

def run_norm(e, mant):
    mem=[0]*MEMSZ
    for i in range(0,len(d),4): mem[i//4]=struct.unpack('>I',d[i:i+4])[0]&W
    mem[S['FE']]  = e & W
    mem[S['FMH']] = (mant >> 18) & W
    mem[S['FML']] = mant & W
    m=Machine(mem); m.reset(); m.run(limit=300000)
    return m.m[S['FAH']], m.m[S['FAL']]

# The property, not a re-modelled reference: the working pair stands for
# m / 2^(9+26) * 2^e, and FNORM must give the normalised pair whose value is
# that truncated toward zero -- or zero when it underflows.
def want_value(e, m):
    return Fr(m, 1 << 35) * Fr(2) ** e

def run_op(entry, a, b):
    """Run one of the entry points with A and B loaded, and read A back."""
    mem=[0]*MEMSZ
    for i in range(0,len(d),4): mem[i//4]=struct.unpack('>I',d[i:i+4])[0]&W
    mem[S['FAH']], mem[S['FAL']] = a[0] & W, a[1] & W
    mem[S['FBH']], mem[S['FBL']] = b[0] & W, b[1] & W
    m=Machine(mem); m.reset(); m.pc = S[entry]
    m.run(limit=60000)
    return m.m[S['FAH']], m.m[S['FAL']]


def run_unpk(fah, fal):
    mem=[0]*MEMSZ
    for i in range(0,len(d),4): mem[i//4]=struct.unpack('>I',d[i:i+4])[0]&W
    mem[S['FAH']] = fah & W
    mem[S['FAL']] = fal & W
    m=Machine(mem); m.reset(); m.run(limit=300000)
    return m.m[S['FE']], m.m[S['FMH']], m.m[S['FML']]


bad = n = 0
random.seed(3)
for _ in range(1500):
    mant = random.randint(-(1 << 34), (1 << 34))
    e    = random.randint(-200, 200)
    n += 1
    got = run_norm(e, mant)
    v = want_value(e, mant)
    gv = flt.value(got)
    if v == 0:
        ok = got == flt.ZERO
    else:
        # Dropping the low bits of a two's complement value truncates toward
        # minus infinity, not toward zero -- which is what masking does, and
        # what the model does too.  So the property is one ulp and normalised,
        # not a direction.
        ok = abs(v - gv) <= abs(v) * Fr(1, 1 << 25)
        if ok and got != flt.ZERO:
            _, m2 = flt.unpack(*got)
            ok = (flt.MSIGN >> 1) <= abs(m2) <= flt.MSIGN     # normalised
    if not ok:
        bad += 1
        if bad <= 5:
            print("  e=%d m=%d -> %s, vale %.6g atteso %.6g" % (e, mant, got, float(gv), float(v)))
print("FNORM su valori non normalizzati: %d casi, %d sbagliati" % (n, bad))

if bad:
    sys.exit(1)


# FADD and FSUB against the model, which is itself checked against exact
# rationals.  The inputs are built by dividing integers so that they are
# ordinary floats rather than round numbers.
def rnd_float():
    x = Fr(random.randint(-10 ** 7, 10 ** 7), random.randint(1, 10 ** 4))
    return flt.div(flt.from_int(x.numerator), flt.from_int(x.denominator))


for name, entry, op in (("FADD", "FTADD", flt.add), ("FSUB", "FTSUB", flt.sub),
                        ("FMUL", "FTMUL", flt.mul),
                        ("FDIV", "FTDIV", flt.div)):
    bad = n = 0
    random.seed(11)
    cases = [(rnd_float(), rnd_float()) for _ in range(700)]
    if name == "FDIV":
        cases = [(a, b) for a, b in cases if not flt.is_zero(b)]
    cases += [(flt.ZERO, flt.from_int(5)), (flt.from_int(5), flt.ZERO),
              (flt.ZERO, flt.ZERO), (flt.from_int(7), flt.from_int(7)),
              (flt.from_int(7), flt.from_int(-7)),
              (flt.from_int(10 ** 7), flt.div(flt.from_int(1), flt.from_int(10 ** 6)))]
    if name == "FDIV":
        cases = [(a, b) for a, b in cases if not flt.is_zero(b)]
        cases += [(flt.from_int(1), flt.from_int(1)), (flt.from_int(-6), flt.from_int(3)),
                  (flt.from_int(1), flt.from_int(3))]
    for a, b in cases:
        n += 1
        got = run_op(entry, a, b)
        want = op(a, b)
        if got != want:
            bad += 1
            if bad <= 4:
                print("  %s(%.8g, %.8g) -> %.8g atteso %.8g" %
                      (name, float(flt.value(a)), float(flt.value(b)),
                       float(flt.value(got)), float(flt.value(want))))
    print("%s: %d casi, %d differenti" % (name, n, bad))
    if bad:
        sys.exit(1)


# XMUL, the extended multiply the printing scales with: it keeps thirty-six
# bits of mantissa where the format's own operations normalise back to
# twenty-seven, which is what the nine guard bits are for.
def run_xmul(a, b):
    mem = [0] * MEMSZ
    for i in range(0, len(d), 4):
        mem[i // 4] = struct.unpack('>I', d[i:i + 4])[0] & W
    mem[S['XE']], mem[S['XMH']], mem[S['XML']] = a[0] & W, (a[1] >> 18) & W, a[1] & W
    mem[S['YE']], mem[S['YMH']], mem[S['YML']] = b[0] & W, (b[1] >> 18) & W, b[1] & W
    m = Machine(mem)
    m.reset()
    m.pc = S['FTXMUL']
    m.run(limit=20000)        # XMUL is about 800 instructions, not 600000
    e = m.m[S['XE']]
    return (e - 262144 if e > 131071 else e), (m.m[S['XMH']] << 18) | m.m[S['XML']]


bad = n = 0
random.seed(4)
cs = [(random.randint(-200, 200), random.randint(1 << 34, (1 << 35) - 1))
      for _ in range(200)]
cs += [(0, 1 << 34), (0, (1 << 35) - 1)]
for i in range(0, len(cs) - 1, 2):
    a, b = cs[i], cs[i + 1]
    n += 1
    got, want = run_xmul(a, b), flt.xmul(a, b)
    if got != want:
        bad += 1
        if bad <= 4:
            print("  XMUL(%s, %s) -> %s atteso %s" % (a, b, got, want))
print("XMUL: %d casi, %d differenti" % (n, bad))
if bad:
    sys.exit(1)


# FSCALE: the same value times ten to a signed power, decomposed over the
# table.  Seven multiplies at worst, and the slack in the extended mantissa is
# what pays for the seven roundings.
def run_scale(x, j):
    mem = [0] * MEMSZ
    for i in range(0, len(d), 4):
        mem[i // 4] = struct.unpack('>I', d[i:i + 4])[0] & W
    mem[S['XE']], mem[S['XMH']], mem[S['XML']] = x[0] & W, (x[1] >> 18) & W, x[1] & W
    mem[S['FJ']] = j & W
    m = Machine(mem)
    m.reset()
    m.pc = S['FTSCAL']
    m.run(limit=40000)
    e = m.m[S['XE']]
    return (e - 262144 if e > 131071 else e), (m.m[S['XMH']] << 18) | m.m[S['XML']]


bad = n = 0
random.seed(9)
for _ in range(150):
    x = (random.randint(-60, 60), random.randint(1 << 34, (1 << 35) - 1))
    j = random.randint(-77, 77)
    n += 1
    got, want = run_scale(x, j), flt.scale10(x, j)
    if got != want:
        bad += 1
        if bad <= 4:
            print("  FSCALE(%s, %d) -> %s atteso %s" % (x, j, got, want))
print("FSCALE: %d casi, %d differenti" % (n, bad))
if bad:
    sys.exit(1)


# FPRINT: the whole of printing -- the decimal exponent from the binary one,
# the scale, the integer, and the correction when the estimate is one out.
def run_print(v):
    mem = [0] * MEMSZ
    for i in range(0, len(d), 4):
        mem[i // 4] = struct.unpack('>I', d[i:i + 4])[0] & W
    mem[S['FAH']], mem[S['FAL']] = v
    m = Machine(mem)
    m.reset()
    m.pc = S['FTPRN']
    m.run(limit=200000)
    k = m.m[S['FK']]
    return ((m.m[S['XMH']] << 18) | m.m[S['XML']]), (k - 262144 if k > 131071 else k), \
        bool(m.m[S['FSGN']])


bad = n = 0
random.seed(13)
for _ in range(250):
    e = random.randint(-200, 200)
    mm = random.randint(1 << (flt.MB - 2), (1 << (flt.MB - 1)) - 1) * random.choice([1, -1])
    v = flt.normalise(e, mm)
    if flt.is_zero(v):
        continue
    n += 1
    got = run_print(v)
    wn, wd, wk = flt.print_digits(v)
    if got != (int(wd), wk, wn):
        bad += 1
        if bad <= 4:
            print("  FPRINT %.8g -> %s atteso (%s, %s, %s)" % (float(flt.value(v)), got, wd, wk, wn))
print("FPRINT: %d casi, %d differenti" % (n, bad))
if bad:
    sys.exit(1)


# The conversions both ways.  FFROMI needs no arithmetic of its own: an integer
# with the exponent set to thirty-five already stands for itself in the form
# FNORM reads, so the normalising and the range checks come for free.
def run_fromi(x):
    mem = [0] * MEMSZ
    for i in range(0, len(d), 4):
        mem[i // 4] = struct.unpack('>I', d[i:i + 4])[0] & W
    v = x & ((1 << 36) - 1)
    mem[S['MDH']], mem[S['MDL']] = (v >> 18) & W, v & W
    m = Machine(mem)
    m.reset()
    m.pc = S['FTFROMI']
    m.run(limit=60000)
    return m.m[S['FAH']], m.m[S['FAL']]


def run_toi(v):
    mem = [0] * MEMSZ
    for i in range(0, len(d), 4):
        mem[i // 4] = struct.unpack('>I', d[i:i + 4])[0] & W
    mem[S['FAH']], mem[S['FAL']] = v
    m = Machine(mem)
    m.reset()
    m.pc = S['FTTOI']
    m.run(limit=60000)
    x = (m.m[S['MDH']] << 18) | m.m[S['MDL']]
    return x - (1 << 36) if x >> 35 else x


random.seed(21)
ints = [0, 1, -1, 7, -7, 131071, -131072, 10 ** 6, -10 ** 6,
        (1 << 25) - 1, -(1 << 25)]
ints += [random.randint(-(1 << 25), (1 << 25)) for _ in range(150)]
bad = 0
for x in ints:
    if run_fromi(x) != flt.from_int(x):
        bad += 1
        if bad <= 3:
            print("  FFROMI(%d) -> %s atteso %s" % (x, run_fromi(x), flt.from_int(x)))
print("FFROMI: %d casi, %d differenti" % (len(ints), bad))
b2 = 0
for x in ints:
    v = flt.from_int(x)
    if run_toi(v) != flt.to_int(v):
        b2 += 1
        if b2 <= 3:
            print("  FTOI(%d) -> %d atteso %d" % (x, run_toi(v), flt.to_int(v)))
print("FTOI:   %d casi, %d differenti" % (len(ints), b2))
if bad or b2:
    sys.exit(1)


# A zero divisor: no pair can stand for "no answer" when every pair is a valid
# quotient, so FDIV says so in L, the same way the integer divide does.
mem = [0] * MEMSZ
for i in range(0, len(d), 4):
    mem[i // 4] = struct.unpack('>I', d[i:i + 4])[0] & W
a = flt.from_int(5)
mem[S['FAH']], mem[S['FAL']] = a
mem[S['FBH']], mem[S['FBL']] = flt.ZERO
m = Machine(mem)
m.reset()
m.pc = S['FTDIV']
m.run(limit=400000)
if m.l != 1 or (m.m[S['FAH']], m.m[S['FAL']]) != flt.ZERO:
    print("  un divisore nullo non e' stato segnalato: L=%d, %s" %
          (m.l, (m.m[S['FAH']], m.m[S['FAL']])))
    sys.exit(1)
print("divisore nullo: segnalato in L")
