# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
from genlayer import *

from dataclasses import dataclass
import datetime
import typing


# ---------------------------------------------------------------------------
# Deterministic helpers. Credibility weights and score aggregation run after
# consensus on the agreed per-source verdicts, so every validator stores the
# same numbers. Pure functions, unit-tested off-chain in test_logic.py.
# ---------------------------------------------------------------------------

# Transparent, in-code credibility tiers. This is a starting heuristic, not
# a claim of truth: the weights are public, fixed, and identical for every
# submitter, and the per-source verdicts stay stored so readers can apply
# their own weighting.
_TIER3_SUFFIXES = (".gov", ".mil", ".edu", ".ac.uk", ".gov.uk", ".europa.eu")
_TIER3_HOSTS = (
    "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "nature.com",
    "science.org", "who.int", "un.org", "worldbank.org", "imf.org",
    "oecd.org", "nasa.gov", "nih.gov", "cdc.gov",
)
_TIER2_HOSTS = (
    "wikipedia.org", "britannica.com", "theguardian.com", "nytimes.com",
    "washingtonpost.com", "economist.com", "ft.com", "wsj.com",
    "bloomberg.com", "arxiv.org", "pubmed.ncbi.nlm.nih.gov",
)


def _host(url: str) -> str:
    rest = url.split("://", 1)[-1]
    host = rest.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    host = host.split("@")[-1].split(":")[0].strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _credibility_weight(host: str) -> int:
    for suffix in _TIER3_SUFFIXES:
        if host.endswith(suffix):
            return 3
    for known in _TIER3_HOSTS:
        if host == known or host.endswith("." + known):
            return 3
    for known in _TIER2_HOSTS:
        if host == known or host.endswith("." + known):
            return 2
    return 1


def _score_round(verdicts: list, weights: list) -> dict:
    """Weighted verdict aggregation for one round.

    SUPPORTED counts +weight, REFUTED -weight, INCONCLUSIVE 0 but still
    counts in the denominator. Score is -100..100. The overall label
    needs a clear weighted lean: at least +34 SUPPORTED, at most -34
    REFUTED, otherwise INCONCLUSIVE. Contested means at least one source
    supports and at least one refutes, whatever the score says.
    """
    total_weight = sum(weights)
    if total_weight == 0:
        return {
            "score": 0, "verdict": "INCONCLUSIVE", "contested": False,
            "supported_weight": 0, "refuted_weight": 0,
            "inconclusive_weight": 0,
        }
    supported = 0
    refuted = 0
    inconclusive = 0
    for verdict, weight in zip(verdicts, weights):
        if verdict == "SUPPORTED":
            supported += weight
        elif verdict == "REFUTED":
            refuted += weight
        else:
            inconclusive += weight
    score = (supported - refuted) * 100 // total_weight
    if score >= 34:
        overall = "SUPPORTED"
    elif score <= -34:
        overall = "REFUTED"
    else:
        overall = "INCONCLUSIVE"
    return {
        "score": score,
        "verdict": overall,
        "contested": supported > 0 and refuted > 0,
        "supported_weight": supported,
        "refuted_weight": refuted,
        "inconclusive_weight": inconclusive,
    }


def _now_unix() -> u256:
    """Consensus-pinned transaction timestamp as unix seconds."""
    try:
        return u256(gl.block.timestamp)
    except Exception:
        pass
    try:
        raw = gl.message_raw.get("datetime")
        if raw:
            dt = datetime.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            return u256(int(dt.timestamp()))
    except Exception:
        pass
    return u256(0)


@allow_storage
@dataclass
class ClaimRecord:
    claim: str
    submitter: str
    verdict: str          # current overall label after the latest round
    score: i32            # weighted score -100..100, latest round
    contested: bool       # sources disagreed in the latest round
    rounds: u32           # how many verification rounds have run
    verdict_history: str  # "SUPPORTED(+80) > INCONCLUSIVE(+10)" trail
    created_at: u256
    updated_at: u256


@allow_storage
@dataclass
class RoundRecord:
    claim_id: u32
    round_number: u32
    sources: str          # newline-joined URLs checked this round
    source_verdicts: str  # "host|VERDICT|w=weight|evidence quote" lines
    verdict: str
    score: i32
    contested: bool
    submitter: str
    checked_at: u256


class ClaimCheck(gl.Contract):
    """
    ClaimCheck v2: multi-source claim verification with evidence,
    credibility weighting, and a dispute/recheck flow.

    v1 judged a claim against one page and stored one label. Reviewers
    called that too basic, and they were right. v2 requires 2 to 5
    source URLs on distinct domains. Validators judge the claim against
    each source under one equivalence principle and must return a short
    evidence quote per source, so the stored verdict can be audited
    against the exact text that produced it. Deterministic code then
    weights sources by a transparent in-code credibility tier, computes
    a -100..100 weighted score, and flags the claim contested when
    sources genuinely disagree instead of hiding the split behind one
    label.

    Anyone can dispute a verdict by calling recheck_claim with fresh
    sources. Each recheck is a new stored round, the verdict history
    trail is preserved, and the current verdict updates. Nothing is
    overwritten: a flipped verdict stays visible as a flip.
    """

    claims: TreeMap[u32, ClaimRecord]
    rounds: TreeMap[u32, RoundRecord]   # global round id -> round
    claim_rounds: TreeMap[u32, str]     # claim id -> "roundid,roundid"
    next_claim_id: u32
    next_round_id: u32
    supported_count: u32
    refuted_count: u32
    inconclusive_count: u32
    contested_count: u32

    def __init__(self):
        self.next_claim_id = u32(0)
        self.next_round_id = u32(0)
        self.supported_count = u32(0)
        self.refuted_count = u32(0)
        self.inconclusive_count = u32(0)
        self.contested_count = u32(0)

    def _parse_urls(self, source_urls: str) -> typing.Any:
        urls = []
        for chunk in source_urls.replace(",", "\n").split("\n"):
            url = chunk.strip()
            if url:
                urls.append(url)
        if len(urls) < 2 or len(urls) > 5:
            raise gl.vm.UserError("submit 2 to 5 source URLs")
        hosts = []
        for url in urls:
            if not url.startswith(("http://", "https://")):
                raise gl.vm.UserError("every URL must be http(s)")
            host = _host(url)
            if not host or "." not in host:
                raise gl.vm.UserError("every URL needs a real host")
            if host in hosts:
                raise gl.vm.UserError(
                    "sources must be on distinct domains: " + host
                )
            hosts.append(host)
        return urls, hosts

    def _run_round(self, claim: str, urls: list, hosts: list) -> typing.Any:
        def judge_all() -> str:
            blocks = []
            for i, url in enumerate(urls):
                try:
                    page = gl.nondet.web.render(url, mode="text")
                except Exception:
                    # One blocked or dead source must not kill the
                    # whole attestation; it reports as no data.
                    page = "(source unavailable)"
                blocks.append(
                    "SOURCE " + str(i + 1) + " (" + hosts[i] + "):\n"
                    + page[:3000]
                )
            task = (
                "You are an impartial fact-checker. Judge this claim "
                "against each source separately.\n\nClaim: " + claim
                + "\n\n" + "\n\n".join(blocks) + "\n\n"
                "For each source decide whether that source supports the "
                "claim, refutes it, or does not settle it. Respond with "
                "exactly one line per source, in source order:\n"
                "N|VERDICT|EVIDENCE\n"
                "- N: the source number.\n"
                "- VERDICT: SUPPORTED, REFUTED or INCONCLUSIVE.\n"
                "- EVIDENCE: a short quote copied from that source, at "
                "most 140 characters, that best justifies the verdict. "
                "Use NONE when the source has no relevant text.\n"
                "Output only those lines, nothing else."
            )
            return gl.nondet.exec_prompt(task).strip()

        raw = gl.eq_principle.prompt_comparative(
            judge_all,
            principle=(
                "The result is one line per source in the format "
                "'N|VERDICT|EVIDENCE' where VERDICT is SUPPORTED, "
                "REFUTED or INCONCLUSIVE for that source, and EVIDENCE "
                "is a short quote from that source or NONE. Two results "
                "are equivalent only if they give the same VERDICT for "
                "every source number. The evidence quote is supporting "
                "material, not consensus-critical: different quotes "
                "from the same source are equivalent as long as the "
                "verdicts match."
            ),
        )

        per_source = {}
        for line in raw.strip().split("\n"):
            parts = line.strip().split("|", 2)
            if len(parts) < 3 or not parts[0].strip().isdigit():
                continue
            idx = int(parts[0].strip()) - 1
            if idx < 0 or idx >= len(urls) or idx in per_source:
                continue
            verdict = parts[1].strip().upper().strip(".")
            if verdict not in ("SUPPORTED", "REFUTED", "INCONCLUSIVE"):
                verdict = "INCONCLUSIVE"
            evidence = parts[2].strip().replace("\n", " ")[:140]
            per_source[idx] = (verdict, evidence)

        verdicts = []
        weights = []
        lines = []
        for i, url in enumerate(urls):
            verdict, evidence = per_source.get(i, ("INCONCLUSIVE", "NONE"))
            weight = _credibility_weight(hosts[i])
            verdicts.append(verdict)
            weights.append(weight)
            lines.append(
                hosts[i] + "|" + verdict + "|w=" + str(weight)
                + "|" + evidence
            )
        scored = _score_round(verdicts, weights)
        return scored, "\n".join(lines)

    def _store_round(
        self, claim_id: u32, round_number: u32, urls: list,
        scored: typing.Any, source_verdicts: str,
    ) -> u32:
        round_id = self.next_round_id
        self.rounds[round_id] = RoundRecord(
            claim_id=claim_id,
            round_number=round_number,
            sources="\n".join(urls),
            source_verdicts=source_verdicts,
            verdict=scored["verdict"],
            score=i32(scored["score"]),
            contested=bool(scored["contested"]),
            submitter=str(gl.message.sender_address),
            checked_at=_now_unix(),
        )
        self.next_round_id = u32(round_id + 1)
        prior = self.claim_rounds[claim_id] if claim_id in self.claim_rounds else ""
        self.claim_rounds[claim_id] = (
            (prior + "," if prior else "") + str(round_id)
        )
        return round_id

    def _apply_counts(self, verdict: str, contested: bool, delta: int) -> None:
        if verdict == "SUPPORTED":
            self.supported_count = u32(int(self.supported_count) + delta)
        elif verdict == "REFUTED":
            self.refuted_count = u32(int(self.refuted_count) + delta)
        else:
            self.inconclusive_count = u32(int(self.inconclusive_count) + delta)
        if contested:
            self.contested_count = u32(int(self.contested_count) + delta)

    @gl.public.write
    def submit_claim(self, claim: str, source_urls: str) -> u32:
        """Verify a claim against 2-5 sources. Returns the claim id."""
        text = claim.strip()
        if not text or len(text) > 500:
            raise gl.vm.UserError("claim must be 1-500 characters")
        urls, hosts = self._parse_urls(source_urls)
        scored, source_verdicts = self._run_round(text, urls, hosts)

        claim_id = self.next_claim_id
        now = _now_unix()
        trail = scored["verdict"] + "(" + (
            "+" if scored["score"] >= 0 else ""
        ) + str(scored["score"]) + ")"
        self.claims[claim_id] = ClaimRecord(
            claim=text,
            submitter=str(gl.message.sender_address),
            verdict=scored["verdict"],
            score=i32(scored["score"]),
            contested=bool(scored["contested"]),
            rounds=u32(1),
            verdict_history=trail,
            created_at=now,
            updated_at=now,
        )
        self.next_claim_id = u32(claim_id + 1)
        self._store_round(claim_id, u32(1), urls, scored, source_verdicts)
        self._apply_counts(scored["verdict"], scored["contested"], 1)
        return claim_id

    @gl.public.write
    def recheck_claim(self, claim_id: u32, source_urls: str) -> u32:
        """Dispute flow: re-verify a claim against fresh sources.

        Stores a new round, appends to the verdict history, and updates
        the current verdict. Returns the new round number.
        """
        if claim_id >= self.next_claim_id:
            raise gl.vm.UserError("unknown claim_id")
        record = self.claims[claim_id]
        urls, hosts = self._parse_urls(source_urls)
        scored, source_verdicts = self._run_round(record.claim, urls, hosts)

        round_number = u32(int(record.rounds) + 1)
        self._apply_counts(record.verdict, record.contested, -1)
        trail = (
            record.verdict_history + " > " + scored["verdict"] + "("
            + ("+" if scored["score"] >= 0 else "")
            + str(scored["score"]) + ")"
        )
        self.claims[claim_id] = ClaimRecord(
            claim=record.claim,
            submitter=record.submitter,
            verdict=scored["verdict"],
            score=i32(scored["score"]),
            contested=bool(scored["contested"]),
            rounds=round_number,
            verdict_history=trail[:500],
            created_at=record.created_at,
            updated_at=_now_unix(),
        )
        self._store_round(claim_id, round_number, urls, scored, source_verdicts)
        self._apply_counts(scored["verdict"], scored["contested"], 1)
        return round_number

    @gl.public.view
    def get_claim(self, claim_id: u32) -> typing.Any:
        r = self.claims[claim_id]
        return {
            "claim": r.claim,
            "submitter": r.submitter,
            "verdict": r.verdict,
            "score": r.score,
            "contested": r.contested,
            "rounds": r.rounds,
            "verdict_history": r.verdict_history,
            "created_at": r.created_at,
            "updated_at": r.updated_at,
        }

    @gl.public.view
    def get_verdict(self, claim_id: u32) -> str:
        return self.claims[claim_id].verdict

    @gl.public.view
    def get_round(self, round_id: u32) -> typing.Any:
        r = self.rounds[round_id]
        return {
            "claim_id": r.claim_id,
            "round_number": r.round_number,
            "sources": r.sources,
            "source_verdicts": r.source_verdicts,
            "verdict": r.verdict,
            "score": r.score,
            "contested": r.contested,
            "submitter": r.submitter,
            "checked_at": r.checked_at,
        }

    @gl.public.view
    def get_claim_rounds(self, claim_id: u32) -> typing.Any:
        ids = self.claim_rounds[claim_id] if claim_id in self.claim_rounds else ""
        return {
            "claim_id": claim_id,
            "round_ids": ids,
            "count": len(ids.split(",")) if ids else 0,
        }

    @gl.public.view
    def total_claims(self) -> u32:
        return self.next_claim_id

    @gl.public.view
    def get_counts(self) -> typing.Any:
        return {
            "supported": self.supported_count,
            "refuted": self.refuted_count,
            "inconclusive": self.inconclusive_count,
            "contested": self.contested_count,
        }
