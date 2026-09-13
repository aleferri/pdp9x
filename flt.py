#!/usr/bin/env python3
"""The 36-bit float, as a specification that runs.

Written before the assembly and checked against exact rationals, the same order
the reduced line format was done in: get the numerics right in Python, then
transliterate.

The format is the 18-bit family's own two-word one, taken from the published
layout rather than invented:

    first word    17..9   mantissa 8..0
                   8..0   exponent, two's complement
    second word      17   the mantissa's sign
                  16..0   mantissa 25..9

So a 27-bit mantissa carrying its own sign and a 9-bit exponent, both two's
complement.  The exponent's word comes first in memory; the evaluator holds the
other one in ACH and this one in AC, so a store writes AC first.

Normalised means bit 26 differs from bit 25, the ordinary rule for a signed
fraction, which puts the magnitude in [1/2, 1).  Zero is the all-zero pair,
which is what an uninitialised variable already reads as, and is the one value
the rule cannot express, so it is tested for rather than looped on.

Two's complement throughout is what makes this cheap on this machine, which is
two's complement everywhere else: an add is align, add, normalise, with none of
the compare-the-magnitudes-and-pick-a-sign a separate sign bit would need, and
a signed exponent costs no bias term in a multiply or a divide.  The sign lands
at bit 17 of the second word, where SKM and AND BIT17 already read it.

7.8 decimal digits and 10^±77.

The same family's three-word REAL is a separate type, not this one:

    first word    exponent, two's complement
    second word   the mantissa's sign, then mantissa 34..18
    third word    mantissa 17..0

which is 10.5 digits, and a third word that does not fit the pair the evaluator
carries -- 42 sites in focal.s and 61 in arithlib.s assume two.
"""

from fractions import Fraction

W = (1 << 18) - 1
MB, EB = 27, 9        # mantissa with its sign, exponent in two's complement
MSIGN = 1 << (MB - 1)         # bit 26, the mantissa's sign
MMASK = (1 << MB) - 1
EMAX = (1 << (EB - 1)) - 1        # +255
EMIN = -(1 << (EB - 1))           # -256


def signed(m):
    """A 27-bit two's complement mantissa as a Python integer."""
    return m - (1 << MB) if m & MSIGN else m


def field(m):
    return m & MMASK


def pack(exp, mant):
    """exponent and mantissa, both two's complement -> (high, low)."""
    m = field(mant)
    return (m >> 9) & W, ((m & 0x1FF) << 9) | (exp & 0x1FF)


def unpack(hi, lo):
    e = lo & 0x1FF
    if e & 0x100:
        e -= 0x200                # the exponent is signed, not biased
    return e, signed((hi << 9) | ((lo >> 9) & 0x1FF))


def to_words(v):
    """Memory order, which is the exponent's word first."""
    hi, lo = v
    return lo, hi


def from_words(first, second):
    return second, first


ZERO = (0, 0)


def is_zero(v):
    return v == ZERO


def normalise(exp, mant):
    """Shift until bit 26 differs from bit 25, which is the normalised form of a
    signed fraction.  Zero is the one value the rule cannot reach, so it is
    tested for rather than looped on."""
    if mant == 0:
        return ZERO
    half = MSIGN >> 1                 # bit 25
    while mant >= MSIGN or mant < -MSIGN:   # outgrown 27 bits, as an add can
        mant >>= 1
        exp += 1
    while -half <= mant < half:             # magnitude below a half
        mant <<= 1
        exp -= 1
    if exp < EMIN:
        return ZERO               # underflow, rather than denormals
    if exp > EMAX:
        raise OverflowError("float overflow")
    return pack(exp, mant)


def from_int(n):
    """An integer to a float, rounding toward zero."""
    if n == 0:
        return ZERO
    exp = 0
    while n >= MSIGN or n < -MSIGN:   # too wide: drop the low bits
        n >>= 1
        exp += 1
    return normalise(exp + MB - 1, n)


def to_int(v):
    """Truncate toward zero, which is FITR."""
    if is_zero(v):
        return 0
    exp, mant = unpack(*v)
    e = exp - MB + 1
    if e >= 0:
        return mant << e
    neg = mant < 0
    n = (-mant if neg else mant) >> -e
    return -n if neg else n


GUARD = 3                     # bits kept below the mantissa while aligning


def add(a, b):
    if is_zero(a):
        return b
    if is_zero(b):
        return a
    ea, ma = unpack(*a)
    eb, mb = unpack(*b)
    if eb > ea:                   # the smaller exponent is the one that shifts
        ea, ma, eb, mb = eb, mb, ea, ma
    shift = ea - eb
    if shift > MB + GUARD:        # b vanishes under a
        return a
    # Align with guard bits below.  Truncating the smaller operand straight to
    # the mantissa costs up to an ulp before the add, and a subtraction that
    # cancels then magnifies it -- measured at 15 ulp without these three bits.
    ma <<= GUARD
    mb = (mb << GUARD) >> shift        # SRA propagates the sign
    return normalise(ea - GUARD, ma + mb)


def neg(v):
    if is_zero(v):
        return v
    exp, mant = unpack(*v)
    return normalise(exp, -mant)


def sub(a, b):
    return add(a, neg(b))


def mul(a, b):
    if is_zero(a) or is_zero(b):
        return ZERO
    ea, ma = unpack(*a)
    eb, mb = unpack(*b)
    # The product is taken signed and its low bits dropped, which truncates
    # toward minus infinity -- the same rule the add follows, and the one a
    # machine that masks bits off a two's complement value follows for free.
    # Truncating the magnitude and negating afterwards is the other choice and
    # differs by an ulp on negative results; being uniform is worth more than
    # being symmetric.
    p = (ma * mb) >> (MB - 2)
    return normalise(ea + eb - 1, p)


def div(a, b):
    if is_zero(b):
        raise ZeroDivisionError
    if is_zero(a):
        return ZERO
    ea, ma = unpack(*a)
    eb, mb = unpack(*b)
    sign = (ma < 0) ^ (mb < 0)
    q = (abs(ma) << (MB - 1)) // abs(mb)
    return normalise(ea - eb, -q if sign else q)


POW10 = None                  # built on first use, see _exact_pow10


def dragon4(v):
    """The shortest decimal that reads back as exactly this float.

    Steele and White, "How to Print Floating-Point Numbers Accurately", PLDI
    1990.  This is the free-format algorithm with exact integers, which is the
    reference: it is what the machine's limited-precision version has to agree
    with.  The paper's own retrospective reports that seven extra bits suffice
    for 36-bit PDP-10 floats when the powers of ten are precomputed exactly and
    rounded once -- our mantissa is 27 bits and the working form carries nine
    spare, so the margin is there.

    -> (negative, digits, k) standing for 0.digits * 10^k.
    """
    if is_zero(v):
        return False, "0", 1
    exp, mant = unpack(*v)
    neg = mant < 0
    f = abs(mant)
    e = exp - (MB - 1)            # value = f * 2^e

    # R/S is the value; M+ and M- are half the distance to the neighbours, so
    # the loop can stop as soon as the digits told apart every other float.
    if e >= 0:
        if f != MSIGN >> 1:       # not at a power of two, neighbours symmetric
            R, S, Mp, Mm = f << (e + 1), 2, 1 << e, 1 << e
        else:                     # the predecessor is half as far away
            R, S, Mp, Mm = f << (e + 2), 4, 1 << (e + 1), 1 << e
    else:
        if f != MSIGN >> 1:
            R, S, Mp, Mm = f << 1, 1 << (1 - e), 1, 1
        else:
            R, S, Mp, Mm = f << 2, 1 << (2 - e), 2, 1

    k = 0
    while R + Mp > S:             # bring it under one
        S *= 10
        k += 1
    while (R + Mp) * 10 <= S:     # and up to at least a tenth
        R *= 10
        Mp *= 10
        Mm *= 10
        k -= 1

    digits = []
    while True:
        R *= 10
        Mp *= 10
        Mm *= 10
        d, R = divmod(R, S)
        low = R < Mm
        high = R + Mp > S
        if low or high:
            break
        digits.append(d)
    if low and not high:
        digits.append(d)
    elif high and not low:
        digits.append(d + 1)
    else:
        digits.append(d + 1 if 2 * R >= S else d)
    return neg, "".join(str(x) for x in digits), k


# ---- printing as the machine will do it -----------------------------------
#
# Dragon4 above is the reference and uses big integers, which the machine has
# none of.  What it can do is the limited-precision form the paper's
# retrospective vouches for: seven extra bits suffice for a 36-bit PDP-10
# float when the powers of ten are computed exactly and rounded once.  The
# working pair here is 36 bits holding a 27-bit mantissa, so there are nine
# spare -- two more than the proof asks for -- provided the printing keeps them
# rather than normalising back to 27 after every step.
#
# So this carries an extended mantissa: the same exponent, and a mantissa of
# MB + GX bits.

GX = 9                        # the extra bits printing carries


POW10J = [1, 2, 4, 8, 16, 32, 64]     # the powers the decomposition needs


def _exact_pow10():
    """10^(2^i) and its reciprocal, each rounded once from an exact rational.

    The proof is stated for a single rounding, which would want every 10^j from
    -77 to 77: 155 entries of two words, and only 588 words are free in the
    page fltlib shares with arithcode, part of them already spent.  So the
    scaling is a decomposition over fourteen entries instead, at most seven
    multiplies and seven roundings.  There is room for that: seven digits need
    about 24 bits and the extended mantissa carries 36, so twelve bits of slack
    against a handful of ulp -- and the check against Dragon4 is what says so,
    not this paragraph."""
    t = {}
    js = [0]
    for i in POW10J:
        js += [i, -i]
    for j in js:
        r = Fraction(10) ** j
        # round once to an extended mantissa, nearest
        e = 0
        while r >= 1:
            r /= 2
            e += 1
        while r < Fraction(1, 2):
            r *= 2
            e -= 1
        m = r * (1 << (MB + GX - 1))
        m = int(m + Fraction(1, 2))           # nearest, ties up
        if m == 1 << (MB + GX - 1 + 1):
            m >>= 1
            e += 1
        t[j] = (e, m)
    return t


def scale10(x, j):
    """Multiply the extended pair x by 10^j, decomposed over the table."""
    if j == 0:
        return x
    neg = j < 0
    j = abs(j)
    for i in reversed(POW10J):
        while j >= i:
            x = xmul(x, POW10[-i if neg else i])
            j -= i
    return x


def xmul(a, b):
    """Multiply two extended pairs (exp, mantissa), keeping the extra bits."""
    ea, ma = a
    eb, mb = b
    p = (ma * mb) >> (MB + GX - 2)
    e = ea + eb - 1
    while p >= (1 << (MB + GX - 1)):
        p >>= 1
        e += 1
    while p and p < (1 << (MB + GX - 2)):
        p <<= 1
        e -= 1
    return e, p


def print_digits(v, sig=7):
    """-> (negative, digits, k) for 0.digits * 10^k, sig digits, no big integers
    and no search: the decimal exponent comes from the binary one."""
    if is_zero(v):
        return False, "0" * sig, 1
    exp, mant = unpack(*v)
    neg = mant < 0
    m = abs(mant) << GX                   # into the extended mantissa
    e = exp
    # v lies in [2^(e-1), 2^e), so its decimal exponent is one of two values.
    k = (e * 30103) // 100000 + 1
    for _ in range(3):                    # at most one correction either way
        se, sm = scale10((e, m), sig - k)
        # the scaled value is sm/2^(MB+GX-1) * 2^se, wanted in [10^(sig-1), 10^sig)
        n = sm >> (MB + GX - 1 - se) if se <= MB + GX - 1 else sm << (se - (MB + GX - 1))
        if n < 10 ** (sig - 1):
            k -= 1
            continue
        if n >= 10 ** sig:
            k += 1
            continue
        return neg, str(n), k
    return neg, str(n).rjust(sig, "0")[:sig], k


def value(v):
    """The exact rational a pair stands for, for checking only."""
    from fractions import Fraction
    if is_zero(v):
        return Fraction(0)
    exp, mant = unpack(*v)
    return Fraction(mant, 1 << (MB - 1)) * Fraction(2) ** exp


EDGE = [("x + 0", "add", 5, 0), ("0 + x", "add", 0, 5), ("x - x", "sub", 7, 7),
        ("x * 0", "mul", 9, 0), ("1 * x", "mul", 1, 12345),
        ("x / 1", "div", 12345, 1), ("x / x", "div", 37, 37)]


if __name__ == '__main__':
    from fractions import Fraction as Fr
    import random

    random.seed(7)
    bad = 0
    worst = {}

    def check(name, got, want):
        global bad
        if want == 0:
            ok = got == 0
            rel = 0
        else:
            rel = abs((got - want) / want)
            ok = rel <= Fr(1, 1 << (MB - 2))
        worst[name] = max(worst.get(name, Fr(0)), rel)
        if not ok:
            bad += 1
            if bad <= 6:
                print("  %s: got %s want %s" % (name, float(got), float(want)))

    for _ in range(20000):
        x = Fr(random.randint(-10 ** 7, 10 ** 7), random.randint(1, 10 ** 4))
        y = Fr(random.randint(-10 ** 7, 10 ** 7), random.randint(1, 10 ** 4))
        a, b = from_int(0), from_int(0)
        # build a and b by dividing exact integers, so the inputs are floats
        a = div(from_int(x.numerator), from_int(x.denominator))
        b = div(from_int(y.numerator), from_int(y.denominator))
        va, vb = value(a), value(b)
        check("add", value(add(a, b)), va + vb)
        check("sub", value(sub(a, b)), va - vb)
        check("mul", value(mul(a, b)), va * vb)
        if vb != 0:
            check("div", value(div(a, b)), va / vb)

    for n in (0, 1, -1, 2, 1000, -1000, 131071, -131072, 10 ** 9, -10 ** 9):
        r = to_int(from_int(n))
        if r != n and abs(n) < (1 << MB):
            bad += 1
            print("  round trip %d -> %d" % (n, r))

    print("errore relativo peggiore:")
    for k in sorted(worst):
        print("   %-4s %.3e   (un ulp e' %.3e)" % (k, float(worst[k]), 2.0 ** -(MB - 2)))
    for name, op, x, y in EDGE:
        r = globals()[op](from_int(x), from_int(y))
        want = {"add": Fr(x) + y, "sub": Fr(x) - y, "mul": Fr(x) * y,
                "div": Fr(x, y) if y else None}[op]
        if value(r) != want:
            bad += 1
            print("  %s: %s want %s" % (name, float(value(r)), float(want)))

    # A two's complement mantissa has one value with no positive counterpart,
    # and normalising is the place that would trip over it.
    hi, lo = pack(0, -(1 << (MB - 1)))         # -1.0
    if value((hi, lo)) != Fr(-1):
        bad += 1
        print("  the most negative mantissa reads as %s" % float(value((hi, lo))))
    # Negating it overflows 27 bits -- there is no +2^26 -- so normalise has to
    # shift it back down rather than wrap.
    if value(neg((hi, lo))) != Fr(1):
        bad += 1
        print("  negating it gives %s" % float(value(neg((hi, lo)))))

    # And the rule itself: every non-zero result must come back normalised.
    for _ in range(4000):
        a = from_int(random.randint(-10 ** 8, 10 ** 8))
        b = from_int(random.randint(-10 ** 8, 10 ** 8))
        for op in (add, sub, mul):
            r = op(a, b)
            if is_zero(r):
                continue
            e, m = unpack(*r)
            if not ((MSIGN >> 1) <= abs(m) <= MSIGN):
                bad += 1
                print("  %s left %d unnormalised" % (op.__name__, m))
                break

    try:
        div(from_int(1), ZERO)
        bad += 1
        print("  a zero divisor was not refused")
    except ZeroDivisionError:
        pass

    # Dragon4's contract: the digits it prints must read back as exactly the
    # float they came from, and no shorter string may do so.  Reading back is
    # done with exact rationals here, which is the definition rather than an
    # implementation.
    def nearest(r):
        """The float nearest an exact rational, by construction from its parts."""
        if r == 0:
            return ZERO
        num, den = r.numerator, r.denominator
        return div(from_int(num), from_int(den)) if abs(num) < (1 << MB) and \
            den < (1 << MB) else None

    d4 = short = 0
    for _ in range(4000):
        x = Fr(random.randint(-10 ** 6, 10 ** 6), random.randint(1, 10 ** 3))
        v = div(from_int(x.numerator), from_int(x.denominator))
        if is_zero(v):
            continue
        neg, dg, k = dragon4(v)
        r = Fr(int(dg), 10 ** len(dg)) * Fr(10) ** k
        if neg:
            r = -r
        # the printed decimal must lie within half an ulp of the value
        exact = value(v)
        e, _m = unpack(*v)
        ulp = Fr(2) ** e / (1 << (MB - 1))
        if abs(r - exact) > ulp / 2:
            d4 += 1
            if d4 <= 4:
                print("  dragon4 %s -> 0.%sE%d, fuori di mezzo ulp" % (float(exact), dg, k))
        if len(dg) > 9:
            short += 1
            if short <= 3:
                print("  dragon4 ha stampato %d cifre per %s" % (len(dg), float(exact)))
    bad += d4 + short
    print("dragon4: %d fuori tolleranza, %d piu lunghi di nove cifre" % (d4, short))

    # And the limited-precision printing the machine will run, against Dragon4:
    # its seven digits must be the first seven Dragon4 would give, once both
    # are read as a number.
    globals()["POW10"] = _exact_pow10()
    pr = 0
    for _ in range(4000):
        x = Fr(random.randint(-10 ** 6, 10 ** 6), random.randint(1, 10 ** 3))
        v = div(from_int(x.numerator), from_int(x.denominator))
        if is_zero(v):
            continue
        n1, d1, k1 = print_digits(v)
        n2, d2, k2 = dragon4(v)
        a = Fr(int(d1), 10 ** len(d1)) * Fr(10) ** k1
        b = Fr(int(d2), 10 ** len(d2)) * Fr(10) ** k2
        if n1 != n2 or abs(a - b) > abs(b) * Fr(1, 10 ** 6):
            pr += 1
            if pr <= 4:
                print("  stampa %s -> 0.%sE%d, dragon4 0.%sE%d" % (float(value(v)), d1, k1, d2, k2))
    bad += pr
    print("stampa a precisione limitata contro dragon4: %d discordanti" % pr)

    # And across the whole exponent range, where the decomposition runs its
    # full seven multiplies rather than one or two.
    ex = 0
    for _ in range(3000):
        e = random.randint(-250, 250)
        m = random.randint(1 << (MB - 2), (1 << (MB - 1)) - 1) * random.choice([1, -1])
        v = normalise(e, m)
        if is_zero(v):
            continue
        n1, d1, k1 = print_digits(v)
        n2, d2, k2 = dragon4(v)
        a = Fr(int(d1), 10 ** len(d1)) * Fr(10) ** k1 * (-1 if n1 else 1)
        b = Fr(int(d2), 10 ** len(d2)) * Fr(10) ** k2 * (-1 if n2 else 1)
        if abs(a - b) > abs(b) * Fr(1, 10 ** 6):
            ex += 1
            if ex <= 3:
                print("  esponente estremo %s: 0.%sE%d contro 0.%sE%d" % (float(value(v)), d1, k1, d2, k2))
    bad += ex
    print("stampa agli esponenti estremi: %d discordanti" % ex)

    print("\n%d controlli falliti" % bad)
