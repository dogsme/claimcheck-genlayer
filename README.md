# ClaimCheck v2: multi-source claim verification with evidence and rechecks

An Intelligent Contract for [GenLayer](https://genlayer.com) that checks
a factual claim against several independent sources, stores the evidence
behind every per-source verdict, and lets anyone dispute the result with
fresh sources.

## Why v2 exists

v1 judged a claim against one page and stored one of three labels. The
GenLayer Portal reviewers rejected it on 13 Dec 2026: too basic, too
similar to existing submissions, no added value. v2 changes the shape
of the answer:

| Reviewer point | v2 answer |
|---|---|
| One page, one label | 2 to 5 source URLs required, enforced on distinct domains |
| No differentiation | Per-source verdict plus a short evidence quote copied from that source, stored on-chain |
| Basic aggregation | Transparent in-code credibility tiers (gov/edu/major wire 3, reference and major press 2, everything else 1) and a weighted -100..100 score |
| Disagreement hidden | `contested` flag when sources genuinely split, whatever the score says |
| One-shot verdict | `recheck_claim` dispute flow: new round, verdict history trail preserved, flips stay visible |

The credibility weights are a public heuristic, not a truth oracle. They
are fixed in code, identical for every submitter, and the raw per-source
verdicts and evidence stay stored so any reader can re-weight them.

## How it works

`submit_claim(claim, source_urls)` runs round 1. `recheck_claim(claim_id,
source_urls)` runs a new round against fresh sources and updates the
current verdict without erasing history.

1. Each validator fetches every source (`gl.nondet.web.render`) and
   judges the claim per source (`gl.nondet.exec_prompt`), returning
   `N|VERDICT|EVIDENCE` lines with a quote of at most 140 characters.
2. `gl.eq_principle.prompt_comparative` requires the same verdict per
   source. The evidence quote is supporting material, not
   consensus-critical: making quote wording consensus-critical caused
   majority-disagree failures in live Studio testing, so equivalence
   binds the verdicts and the quote is stored for audit.
3. Deterministic code weights each source, computes the score
   (SUPPORTED +weight, REFUTED -weight, INCONCLUSIVE dilutes), maps it
   to a label at the +/-34 thresholds, and flags contested splits.
4. Rounds are stored individually. `verdict_history` reads like
   `SUPPORTED(+80) > INCONCLUSIVE(+10)`, so a verdict that moved under
   dispute is visible as a move, not a quiet edit.

Views: `get_claim(id)`, `get_verdict(id)`, `get_round(round_id)`,
`get_claim_rounds(id)`, `total_claims()`, `get_counts()`.

The scoring helpers are pure functions and are unit-tested off-chain:

```bash
python3 test_logic.py   # ALL TESTS PASS
```

## Deploy and demo (GenLayer Studio network, chain 61999)

Constructor takes no arguments. In Studio: create a contract, paste
`claim_check.py`, deploy, then call:

```text
submit_claim(
  "A blockchain is a distributed ledger that records transactions across many computers.",
  "https://en.wikipedia.org/wiki/Blockchain
https://www.britannica.com/technology/blockchain"
)
```

Then read `get_claim(0)` and `get_round(0)` to see the weighted score
and the per-source evidence. Call `recheck_claim(0, ...)` with another
pair of sources to demonstrate the dispute flow and history trail.

Or from the CLI with a Studio testnet wallet:

```bash
pip install genlayer-py==0.19.0rc3
python deploy.py --demo
python interact_demo.py
```

## Previous deployment (v1, superseded)

| | |
|---|---|
| Contract | `0x25bD61cc962298f6fE64Bdc1185753185aa4C43D` |
| Deploy tx | `0x8b7c88c5a35b770ad4726841ee8b01d6d781b515a34e36f19dad56b624247ad4` |
| Proof | Blockchain claim vs Wikipedia stored SUPPORTED, tx `0x09d5d3ba4a103084f77bb38edc984b5ec69d1a8b53819d4ea748e65028cc066d` |

## v2 deployment (GenLayer Studio network)

| | |
|---|---|
| Contract | `0xdb797e835210A24813C0aD4BDF635548f180FA7F` |
| Deploy tx | `0x7bbf4770c842041e38ddf8d44f5d153d6cc41ccd8fa5101dcd3b568035568f89` |
| Explorer | https://explorer-studio.genlayer.com/address/0xdb797e835210A24813C0aD4BDF635548f180FA7F |

Live proof:

- Round 1, tx `0xcd7cf4a24b8a8a84d87ad5763732eaaa69c08b48128e45eea8ac2fbc0d03b847`:
  the blockchain claim checked against Wikipedia (SUPPORTED, weight 2,
  evidence quote stored) and Britannica (INCONCLUSIVE, weight 2, no
  relevant text found). Weighted score +50, verdict SUPPORTED. The
  inconclusive source dilutes the score instead of vanishing, which is
  exactly the honesty v1 lacked.
- Recheck round 2, tx `0x26d4abe509f13ed0d867583605326e06a71102eef03125f7dc3eaaaa46761276`:
  fresh sources, same outcome, `verdict_history` now reads
  `SUPPORTED(+50) > SUPPORTED(+50)` and `get_claim_rounds(0)` returns
  both round ids.

## License

MIT
