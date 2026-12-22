# ADR-0004: Hybrid retrieval with exact identifiers, phrase coverage and RRF

Status: accepted

**Decision.** Fuse exact identifier hits, BM25, phrase matches and vectors with reciprocal rank fusion; add a
phrase-coverage bonus.
**Why (measured).** On the Roadster manual, "torque for the bolt securing the seat belt upper anchor point" was
answered by a step inside "Trim - B-pillar - LH". BM25 + vectors ranked titles containing "Seat Belt" higher, and
RRF favoured chunks present in several weak lists. The coverage bonus (share of the question's word pairs present in
the chunk) moved the correct step to rank 1. Applicability boosts were reduced to ±3–5 % after they outranked
relevance.
