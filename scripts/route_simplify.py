"""Candidate geometry for a single open chain. All coordinates in mil.

The caller must supply a board-specific admissibility test including the full
width, keepouts and clearance. Never writes a PCB or changes width/layer.
"""
from math import dist, copysign
from route_audit import turn


def clean(points):
    out = []
    for p in points:
        if out and dist(out[-1], p) < .00001:
            continue
        while len(out) >= 2 and turn(out[-2], out[-1], p) < .00001:
            out.pop()
        out.append(p)
    return out


def options(a, b):
    """Generate straight segments, diagonal offsets and beveled elbows."""
    dx, dy = b[0]-a[0], b[1]-a[1]
    x, y = abs(dx), abs(dy)
    sx, sy = copysign(1, dx), copysign(1, dy)
    d = min(x, y)
    if d == 0 or abs(x-y) < .00011:
        yield [a, b]
        return
    def pt(i, j):
        return round(a[0]+i*sx, 4), round(a[1]+j*sy, 4)
    yield [a, pt(d, d), b]
    yield [a, pt(x-d, y-d), b]
    for f in (.5, .25, .75, .125, .875):
        i, j = (x-d)*f, (y-d)*f
        yield [a, pt(i, j), pt(i+d, j+d), b]
        cut = d*f
        yield [a, pt(x-cut, 0), pt(x, cut), b]
        yield [a, pt(0, y-cut), pt(cut, y), b]


def cost(pts):
    # Penalize changes of heading, acute corners and short zigzags.
    length = sum(map(dist, pts, pts[1:]))
    score = length
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        t = turn(a, b, c)
        if t > .01:
            score += 18 + (75 if t > 89.99 else (16 if abs(t-45) > .01 else 0))
    return score


def simplify(points, allowed, max_setback=40, *, required=()):
    """Prefer long shortcuts. Fall back to local bevels in tight channels.

    allowed(candidate, replaced) must check the entire proposed subpath.
    Endpoints are immutable. Split paths at branches, vias and pads first.
    required contains (center, radius) pairs for additional mandatory contacts.
    Use an inscribed disk inside the pad's copper or split the path at the pad.
    """
    contacts = tuple(required)
    if any(r < 0 for _, r in contacts):
        raise ValueError("contact radius must be nonnegative")
    if len(points) < 3 or points[0] == points[-1]:
        return points[:]
    pts = clean(points)
    for _ in range(3):
        i, changed = 0, False
        while i < len(pts)-2:
            for j in range(len(pts)-1, i+1, -1):
                old = pts[i:j+1]
                if old[0] == old[-1]:
                    continue
                left, right = pts[max(0,i-1):i], pts[j+1:j+2]
                score = cost(left+old+right)
                best = None
                for candidate in options(old[0], old[-1]):
                    if any(dist(a,b) < .01 for a,b in zip(candidate, candidate[1:])):
                        continue
                    value = cost(left+candidate+right)
                    if value < score-.001 and allowed(candidate, old):
                        best, score = candidate, value
                if best:
                    pts[i:j+1] = best
                    changed = True
                    break
            i += 1
        pts = clean(pts)
        if not changed:
            break
    i = 1
    while i+1 < len(pts):
        a, b, c = pts[i-1:i+2]
        if abs(turn(a,b,c)-90) < .01:
            def step(p, d):
                return tuple(round(x+(y-x)*d/dist(b,p),4) for x,y in zip(b,p))
            d = min(max_setback, .48*min(dist(a,b), dist(b,c)))
            while d >= .35:
                m, n = step(a,d), step(c,d)
                if allowed([a,m,n,c], [a,b,c]):
                    pts[i:i+1] = [m,n]
                    i += 1
                    break
                d *= .65
        i += 1
    if pts[0] != points[0] or pts[-1] != points[-1]:
        raise ValueError("endpoint drift")
    if pts != list(points):
        for center, r in contacts:
            if not any(distance_to_edge(center, a, b) <= r for a,b in zip(pts, pts[1:])):
                return points[:]
        if not allowed(pts, points):
            return points[:]
    return pts


def distance_to_edge(p, a, b):
    x, y = b[0]-a[0], b[1]-a[1]
    if not (x or y):
        return dist(p, a)
    u = ((p[0]-a[0])*x + (p[1]-a[1])*y) / (x*x+y*y)
    u = min(1., max(0., u))
    return dist(p, (a[0]+u*x, a[1]+u*y))
