"""Off-chain tests for ClaimCheck deterministic helpers.

Extracts the pure helpers and tier tables from claim_check.py by AST so
the contract file stays the single source of truth.
Run: python3 test_logic.py
"""
import ast

src = open("claim_check.py").read()
tree = ast.parse(src)
wanted = {"_host", "_credibility_weight", "_score_round"}
nodes = []
for n in tree.body:
    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "").startswith("_TIER"):
        nodes.append(n)
    elif isinstance(n, ast.FunctionDef) and n.name in wanted:
        nodes.append(n)
ns = {}
exec(compile(ast.Module(body=nodes, type_ignores=[]), "helpers", "exec"), ns)

host = ns["_host"]
weight = ns["_credibility_weight"]
score = ns["_score_round"]

assert host("https://en.wikipedia.org/wiki/Blockchain") == "en.wikipedia.org"
assert weight("nasa.gov") == 3 and weight("www.reuters.com".replace("www.", "")) == 3
assert weight("en.wikipedia.org") == 2 and weight("random-blog.example") == 1
assert weight("sub.bbc.co.uk") == 3

# Unanimous support scores +100.
r = score(["SUPPORTED", "SUPPORTED"], [3, 2])
assert r["verdict"] == "SUPPORTED" and r["score"] == 100, r
assert not r["contested"], r

# A tier-3 refutation outweighs a tier-1 support, and it is contested.
r = score(["SUPPORTED", "REFUTED"], [1, 3])
assert r["verdict"] == "REFUTED" and r["score"] == -50 and r["contested"], r

# Even split is inconclusive, still contested.
r = score(["SUPPORTED", "REFUTED"], [2, 2])
assert r["verdict"] == "INCONCLUSIVE" and r["score"] == 0 and r["contested"], r

# Inconclusive sources dilute the score instead of vanishing.
r = score(["SUPPORTED", "INCONCLUSIVE", "INCONCLUSIVE"], [1, 3, 3])
assert r["verdict"] == "INCONCLUSIVE" and r["score"] == 14, r

print("ALL TESTS PASS")
