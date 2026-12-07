# ClaimCheck — an on-chain fact-check attestation registry

An Intelligent Contract for [GenLayer](https://genlayer.com) that fact-checks
claims against a source page and stores the verdict on-chain, attested by
validator consensus.

Anyone can submit a factual claim together with a source URL. The contract
fetches the source page and asks an LLM — run independently by every
validator — whether the page **supports** the claim, **refutes** it, or does
not settle it (**inconclusive**). The agreed verdict is stored permanently
next to the claim and its source, so later readers get a tamper-evident,
validator-attested fact-check instead of a screenshot they have to trust.

## Live deployment (GenLayer Studio network)

| | |
|---|---|
| Contract | `0x25bD61cc962298f6fE64Bdc1185753185aa4C43D` |
| Deploy tx | `0x8b7c88c5a35b770ad4726841ee8b01d6d781b515a34e36f19dad56b624247ad4` |
| Network | GenLayer Studio (chain 61999) |
| Explorer | https://explorer-studio.genlayer.com/address/0x25bD61cc962298f6fE64Bdc1185753185aa4C43D |

Proof it works end to end — this claim was submitted and judged on-chain:

- Claim: *"A blockchain is a distributed ledger that records transactions
  across many computers."*
- Source: https://en.wikipedia.org/wiki/Blockchain
- Tx: `0x09d5d3ba4a103084f77bb38edc984b5ec69d1a8b53819d4ea748e65028cc066d`
- Stored verdict: **SUPPORTED** (`get_verdict(0)`), record readable via
  `get_claim(0)`.

## How it works

`claim_check.py` is a single Python Intelligent Contract:

- `submit_claim(claim, source_url) -> u32` — the only write method. It runs
  one non-deterministic judgement and stores the result.
- `get_claim(id)`, `get_verdict(id)`, `total_claims()`, `get_counts()` —
  views over the attestation registry.

### Consensus design

- Each validator fetches the same URL (`gl.nondet.web.render`) and runs the
  same judgement prompt (`gl.nondet.exec_prompt`) on the page text.
- Agreement uses `gl.eq_principle.prompt_comparative`, because web pages are
  not byte-stable (timestamps, ads, ordering). The principle restricts the
  comparable result to exactly one of three labels — `SUPPORTED`,
  `REFUTED`, `INCONCLUSIVE` — and an NLP judge checks that each validator's
  label matches the leader's.
- Free-text reasoning is deliberately **not** part of the stored result.
  Only the label is consensus-critical, which keeps the disagreement and bug
  surface as small as possible. (An earlier design lesson from other Studio
  contracts: principles that only check output *format* instead of the
  label itself let wrong verdicts through — this contract's principle
  compares the label's meaning.)

## Run it yourself

Prerequisites: Python 3.12, a GenLayer Studio account/wallet with test GEN.

```bash
pip install genlayer-py==0.19.0rc3   # or use GenLayer Studio in the browser

# Deploy (uses the wallet configured in deploy.py)
python deploy.py

# Or interact with the live deployment
python interact_demo.py
```

In GenLayer Studio (web): create a new contract, paste `claim_check.py`,
deploy, then call `submit_claim` with any claim + source URL and read the
verdict back with `get_verdict`.

## Ideas for extension

- Multi-source claims: require 2+ independent sources and store per-source
  labels before aggregating.
- Appeals: let anyone challenge a verdict by staking on a re-judgement with
  a larger validator set.
- A small frontend that renders the registry as a public fact-check feed.

## License

MIT
