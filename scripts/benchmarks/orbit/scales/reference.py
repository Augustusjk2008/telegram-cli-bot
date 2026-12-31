"""The reference program of the Scales question. It is an answer like any other, on the standard library alone.

All weights together are a guess with an uncertainty, a normal distribution of n dimensions. Every weighing cuts off the side
that it rules out, and the distribution is fitted again until all weighings and the known range of the weights agree with it
(expectation propagation). After an opening with single parcels, each weighing is the one that says most about the loads of
the trucks as they would leave now. In the end a search looks for the loading with the lowest expected imbalance.
"""

import math
import random

ROOT, WIDTH = math.sqrt(2), math.sqrt(2 * math.pi)
# The distribution that the weights were drawn from: its decline, its end, its mean and its variance.
DECLINE, LARGEST, MEAN, VARIANCE = 1000.0, 5000.5, 966.1, 829_252.0
# How well a normal distribution stands for the chance that a weighing is a surprise, and for the size of an error.
SURPRISE, SIZE = 0.39, 2 / math.pi


def solve(n, shares, limit, weigh):
    r = random.Random(n * 1000 + limit)
    parts = [share / sum(shares) for share in shares]
    trucks = len(parts)
    guess = [MEAN] * n
    spread = [[VARIANCE if i == j else 0.0 for j in range(n)] for i in range(n)]
    # What is known, piece by piece: first the distribution of every parcel, then a side for every weighing.
    facts = [([float(i == j) for j in range(n)], 1 / VARIANCE, MEAN / VARIANCE) for i in range(n)]

    def refit(k):
        """Take a fact out of the picture, look at it exactly, and put it back as well as a normal distribution can."""
        signs, sure, pull = facts[k]
        along = [math.sumprod(row, signs) for row in spread] if k >= n else spread[k]
        wide, middle = math.sumprod(along, signs), math.sumprod(guess, signs)
        if wide < 1e-6:
            return
        rest = 1 / wide - sure
        if rest * wide < 1e-6:
            return
        var = 1 / rest
        mid, sd = (middle / wide - pull) * var, math.sqrt(var)
        if k < n:
            mid -= var / DECLINE
            low, high = (0.5 - mid) / sd, (LARGEST - mid) / sd
            if low > 12 or high < -12:
                return
            ends = (low, high) if low > 0 else (-high, -low)
            mass = 0.5 * (math.erfc(ends[0] / ROOT) - math.erfc(ends[1] / ROOT))
            a, b = (math.exp(-x * x / 2) / WIDTH / mass if abs(x) < 38 else 0.0 for x in (low, high))
            new_mid, new_var = mid + sd * (a - b), var * (1 + low * a - high * b - (a - b) ** 2)
        else:
            z = mid / sd
            ratio = math.exp(-z * z / 2) / WIDTH / (0.5 * math.erfc(-z / ROOT)) if z > -25 else -z - 1 / z
            new_mid, new_var = mid + sd * ratio, var * (1 - ratio * (ratio + z))
        new_var = min(max(new_var, var * 1e-5), var)
        new_sure, new_pull = 1 / new_var - rest, new_mid / new_var - (middle / wide - pull)
        blend(along, wide, middle, new_sure - sure, new_pull - pull)
        facts[k] = signs, new_sure, new_pull

    def blend(along, wide, middle, more, pull):
        under = 1 + more * wide
        step, shrink = (pull - more * middle) / under, more / under
        guess[:] = [g + step * x for g, x in zip(guess, along)]
        for i, x in enumerate(list(along)):
            if x:
                x *= shrink
                spread[i] = [s - x * y for s, y in zip(spread[i], along)]

    def view(place):
        """For every truck: how far it is from its goal, how unsure that is, and what every parcel has to do with it."""
        sides = [[(t == own) - part for own in place] for t, part in enumerate(parts)]
        ties = [[math.sumprod(row, side) for row in spread] for side in sides]
        return ties, [math.sumprod(side, guess) for side in sides], [max(math.sumprod(*pair), 1.0) for pair in zip(sides, ties)]

    def improve(place, steps, hot, cold):
        """Moves and exchanges, first with some courage. The cost is about the expected imbalance."""
        place = list(place)
        ties, off, unsure = view(place)
        cost = [math.sqrt(o * o + SIZE * u) for o, u in zip(off, unsure)]
        total = best = sum(cost)
        kept, heat, cool = list(place), hot * total, (cold / hot) ** (1 / steps)
        rnd = r.random
        for _ in range(steps):
            heat *= cool
            i = int(rnd() * n)
            s = place[i]
            if rnd() < 0.3:
                j, t = -1, int(rnd() * trucks)
                if t == s:
                    continue
                more, own = guess[i], spread[i][i]
                us, ut = unsure[s] - 2 * ties[s][i] + own, unsure[t] + 2 * ties[t][i] + own
            else:
                j = int(rnd() * n)
                t = place[j]
                if t == s:
                    continue
                more, own = guess[i] - guess[j], spread[i][i] + spread[j][j] - 2 * spread[i][j]
                us, ut = unsure[s] - 2 * (ties[s][i] - ties[s][j]) + own, unsure[t] + 2 * (ties[t][i] - ties[t][j]) + own
            os, ot = off[s] - more, off[t] + more
            cs, ct = math.sqrt(os * os + SIZE * max(us, 0.0)), math.sqrt(ot * ot + SIZE * max(ut, 0.0))
            worse = cs + ct - cost[s] - cost[t]
            if worse <= 0 or rnd() < math.exp(-worse / heat):
                change = spread[i] if j < 0 else [a - b for a, b in zip(spread[i], spread[j])]
                ties[s] = [a - b for a, b in zip(ties[s], change)]
                ties[t] = [a + b for a, b in zip(ties[t], change)]
                place[i] = t
                if j >= 0:
                    place[j] = s
                off[s], off[t], unsure[s], unsure[t], cost[s], cost[t] = os, ot, us, ut, cs, ct
                total += worse
                if total < best - 1e-6:
                    best, kept = total, list(place)
        return best, kept

    def choose(place, tries):
        """The weighing that says most about the trucks: hard to foresee, and tied to what is unsure about them."""
        ties, _, unsure = view(place)
        worth = [[0.0] * n for _ in range(n)]
        for tie, u in zip(ties, unsure):
            each = [x / math.sqrt(u) for x in tie]
            for i, x in enumerate(tie):
                worth[i] = [a + x * b for a, b in zip(worth[i], each)]
        top, chosen = -1.0, None
        for _ in range(tries):
            s, t = r.sample(range(trucks), 2)
            signs = [float((own == s) - (own == t)) for own in place]
            if 1.0 not in signs or -1.0 not in signs:
                i, j = r.sample(range(n), 2)
                signs = [float((k == i) - (k == j)) for k in range(n)]
            along = [math.sumprod(row, signs) for row in spread]
            tied = [math.sumprod(row, signs) for row in worth]
            q, v, m = math.sumprod(along, signs), math.sumprod(tied, signs), math.sumprod(guess, signs)
            now = math.exp(-SURPRISE * m * m / q) * v / q if q > 0 else 0.0
            for _ in range(6):
                before = now
                for i in r.sample(range(n), n):
                    old = signs[i]
                    pick = None
                    for new in (-1.0, 0.0, 1.0):
                        if new != old:
                            d = new - old
                            q2 = q + 2 * d * along[i] + d * d * spread[i][i]
                            if q2 > 1e-6:
                                m2 = m + d * guess[i]
                                value = math.exp(-SURPRISE * m2 * m2 / q2) * (v + 2 * d * tied[i] + d * d * worth[i][i]) / q2
                                if value > now * 1.0001:
                                    now, pick = value, (d, q2, m2)
                    if pick:
                        d, q2, m2 = pick
                        v += 2 * d * tied[i] + d * d * worth[i][i]
                        q, m = q2, m2
                        signs[i] = old + d
                        along = [a + d * b for a, b in zip(along, spread[i])]
                        tied = [a + d * b for a, b in zip(tied, worth[i])]
                # Exchanges bring the two sides closer together than single parcels can.
                for _ in range(120):
                    i, j = int(r.random() * n), int(r.random() * n)
                    d, e = int(r.random() * 3) - 1 - signs[i], int(r.random() * 3) - 1 - signs[j]
                    if i != j and d and e:
                        m2 = m + d * guess[i] + e * guess[j]
                        q2 = q + 2 * (d * along[i] + e * along[j] + d * e * spread[i][j]) + d * d * spread[i][i] + e * e * spread[j][j]
                        if q2 > 1e-6 and m2 * m2 < 9 * q2:
                            v2 = v + 2 * (d * tied[i] + e * tied[j] + d * e * worth[i][j]) + d * d * worth[i][i] + e * e * worth[j][j]
                            value = math.exp(-SURPRISE * m2 * m2 / q2) * v2 / q2
                            if value > now * 1.0001:
                                now, q, m, v = value, q2, m2, v2
                                signs[i] += d
                                signs[j] += e
                                along = [a + d * b + e * c for a, b, c in zip(along, spread[i], spread[j])]
                                tied = [a + d * b + e * c for a, b, c in zip(tied, worth[i], worth[j])]
                if now < before * 1.01:
                    break
            if now > top and 1.0 in signs and -1.0 in signs:
                top, chosen = now, signs
        return chosen

    def gain(pair):
        i, j = pair
        a, b, both = spread[i][i], spread[j][j], spread[i][j]
        q = a + b - 2 * both
        return math.exp(-SURPRISE * (guess[i] - guess[j]) ** 2 / q) * ((a - both) ** 2 + (b - both) ** 2) / q

    turn, opening = 0, 3 * n // 4
    place = r.choices(range(trucks), parts, k=n)
    singles = r.sample(range(n), n)
    for number in range(limit):
        if number < opening:
            if number < n // 2:
                i, j = singles[2 * number:2 * number + 2]
            else:
                i, j = max(((i, j) for i in range(n) for j in range(i)), key=gain)
            signs = [float((k == i) - (k == j)) for k in range(n)]
        else:
            _, place = improve(place, *((4000, 0.3) if number == opening else (400, 0.05)), 0.01)
            signs = choose(place, 2)
            if signs is None:  # Everything is known.
                break
        said = weigh([i for i in range(n) if signs[i] > 0], [i for i in range(n) if signs[i] < 0])
        if said:
            facts.append(([said * sign for sign in signs], 0.0, 0.0))
            refit(len(facts) - 1)
        else:
            along = [math.sumprod(row, signs) for row in spread]
            blend(along, math.sumprod(along, signs), math.sumprod(guess, signs), 1.0, 0.0)
        for _ in range(max(4, 9000 // limit)):
            turn = (turn + 1) % len(facts)
            refit(turn)
    for _ in range(4):
        for k in range(len(facts)):
            refit(k)
    best = None
    for hot in (0.05, 0.2, 0.5, 1.0):
        found = improve(place if best is None else best[1], 15_000, hot, 0.005)
        if best is None or found[0] < best[0]:
            best = found
    return best[1]
