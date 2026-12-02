# Propagation after H-1B: why a better peer graph does not help

Written 2026-09-11, after H-1B closed, as the reason the remaining propagation
variants (TNIC hidden peers, attention-conditioned propagation, directed
customer-supplier links) were held rather than queued. It is a re-reading of
an already computed result: no new returns were computed.

The propagation family has been tested twice and closed twice: H-1A was invalid
as specified (the signal was constant within industry-date), and H-1B failed
with all three placebos matching the primary. TNIC peers, attention-conditioned
propagation and customer-supplier links are the same hypothesis with a
different edge-drawing rule.

## The specific reason a better graph does not help

This is the part worth writing down, because it is easy to misread H-1B as
"FF48 was the wrong peer graph, so try TNIC."

H-1B's construction **worked**. Of 104,808 announcer-events with two or more
eligible peers, 100.00 % produced more than one distinct signal; signal sd was
358.5 bp. Two peers of the same announcer genuinely received different
predictions. The instrument did what it was built to do.

Then:

| run | net excess | t |
|---|---|---|
| primary | −152.0 bp | −9.72 |
| P1 sign inversion | −179.7 bp | −14.94 |
| **P2 shuffled announcers** — destroys the A→B pairing | **−153.5 bp** | −10.28 |
| **P3 unrelated industries** — peers drawn from elsewhere | **−153.4 bp** | −10.18 |

Destroying the pairing entirely moved the result by 1.5 bp. Drawing peers from
unrelated industries moved it by 1.4 bp.

**Whatever produced −152 bp was common to all four runs, so it was not the
A→B relationship.** The graph was not the failing component. All four runs
select on extreme `|signal|`, and the quintile profile is U-shaped — Q1 −58.7,
Q2 −5.4, Q3 +5.0, Q4 +2.8, Q5 −44.3 bp gross, worst at both extremes. That is
*consistent with* extreme-value selection on a noisy estimated residual picking
high-volatility observations at both tails. It was explicitly **not
demonstrated** in the 1B write-up and must not be asserted now.

The consequence for the family is direct. Any propagation variant that
(a) estimates a noisy per-pair loading or expected return and (b) ranks on the
extremes of that estimate will reproduce the same artifact **whatever graph
drew the edges**. Swapping FF48 for TNIC changes (a)'s inputs and leaves (b)
untouched.

## What would actually justify reactivating this family

Not a new graph. The burden is a specification whose placebos **would not**
match, which means one of:

- a signal that is not a ranking on the extremes of a noisy estimate; or
- a design that isolates and controls the extreme-selection artifact, with the
  control specified before returns; or
- a demonstrated diagnosis of what produced the common −152 bp, which the 1B
  write-up deliberately left open.

The third is the cheapest and is a **non-return diagnostic on results that
already exist**. If this family is ever worth another look, that diagnosis —
not a fourth edge-drawing rule — is the thing to do first.

## Note on the verdict ladder

H-1B recorded a weakness in its own gates: the PREDICTIVE gate passed on
Spearman +0.0073 and a Q5−Q1 spread of +14.4 bp against a 122 bp cost, because
those conditions were written as sign tests with **no magnitude floor**. Any
future preregistration needs magnitude thresholds, not just signs. That lesson
was deliberately not retrofitted to 1B.
