# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
from genlayer import *

from dataclasses import dataclass
import typing


@allow_storage
@dataclass
class ClaimRecord:
    claim: str
    source_url: str
    submitter: str
    verdict: str  # "SUPPORTED", "REFUTED" or "INCONCLUSIVE"


class ClaimCheck(gl.Contract):
    """
    ClaimCheck — an on-chain fact-check attestation registry.

    Anyone can submit a factual claim together with a source URL. The
    contract fetches the source page and asks an LLM, run independently by
    every validator, whether the page supports the claim, refutes it, or
    does not settle it. The verdict that reaches Optimistic Consensus is
    stored permanently next to the claim and its source, so later readers
    get a tamper-evident, validator-attested fact-check instead of a
    screenshot they have to trust.

    Consensus design:
    - One nondet call per submission. Each validator fetches the same URL
      and runs the same judgement prompt on the page text.
    - `gl.eq_principle.prompt_comparative` is used because web pages are
      not byte-stable (timestamps, ads, ordering). The principle restricts
      the comparable result to exactly one of three labels, and an NLP
      judge checks that each validator's label matches the leader's.
      Free-text reasoning is deliberately NOT part of the stored result:
      only the label is consensus-critical, which keeps the bug and
      disagreement surface as small as possible.
    """

    claims: TreeMap[u32, ClaimRecord]
    next_id: u32
    supported_count: u32
    refuted_count: u32
    inconclusive_count: u32

    def __init__(self):
        self.next_id = u32(0)
        self.supported_count = u32(0)
        self.refuted_count = u32(0)
        self.inconclusive_count = u32(0)

    @gl.public.write
    def submit_claim(self, claim: str, source_url: str) -> u32:
        """Fact-check `claim` against `source_url` and store the verdict.

        Returns the new claim's id.
        """
        if not claim.strip():
            raise gl.vm.UserError("claim must not be empty")
        if not source_url.startswith(("http://", "https://")):
            raise gl.vm.UserError("source_url must be an http(s) URL")

        def judge() -> str:
            page = gl.nondet.web.render(source_url, mode="text")
            task = f"""You are an impartial fact-checker.

Claim: {claim}

Source page content:
{page[:4000]}
End of source page content.

Decide whether the source page supports the claim, refutes the claim,
or does not contain enough information to decide.
Respond with exactly one word: SUPPORTED, REFUTED or INCONCLUSIVE."""
            return gl.nondet.exec_prompt(task).strip().upper()

        raw_verdict = gl.eq_principle.prompt_comparative(
            judge,
            principle=(
                "The result is exactly one of: SUPPORTED, REFUTED, "
                "INCONCLUSIVE. It is SUPPORTED when the source page's "
                "content affirms the claim, REFUTED when the source page's "
                "content contradicts the claim, and INCONCLUSIVE when the "
                "page does not contain enough relevant information. Two "
                "results are equivalent only if they are the same label."
            ),
        )
        verdict = raw_verdict.strip().upper().strip(".")
        if verdict not in ("SUPPORTED", "REFUTED", "INCONCLUSIVE"):
            verdict = "INCONCLUSIVE"

        claim_id = self.next_id
        self.claims[claim_id] = ClaimRecord(
            claim=claim,
            source_url=source_url,
            submitter=str(gl.message.sender_address),
            verdict=verdict,
        )
        self.next_id = u32(claim_id + 1)
        if verdict == "SUPPORTED":
            self.supported_count = u32(self.supported_count + 1)
        elif verdict == "REFUTED":
            self.refuted_count = u32(self.refuted_count + 1)
        else:
            self.inconclusive_count = u32(self.inconclusive_count + 1)
        return claim_id

    @gl.public.view
    def get_claim(self, claim_id: u32) -> typing.Any:
        record = self.claims[claim_id]
        return {
            "claim": record.claim,
            "source_url": record.source_url,
            "submitter": record.submitter,
            "verdict": record.verdict,
        }

    @gl.public.view
    def get_verdict(self, claim_id: u32) -> str:
        return self.claims[claim_id].verdict

    @gl.public.view
    def total_claims(self) -> u32:
        return self.next_id

    @gl.public.view
    def get_counts(self) -> typing.Any:
        return {
            "supported": self.supported_count,
            "refuted": self.refuted_count,
            "inconclusive": self.inconclusive_count,
        }
