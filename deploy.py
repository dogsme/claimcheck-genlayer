"""Deploy ClaimCheck to GenLayer Studio (studionet, chain 61999) with the
Portal agent wallet, then run one real fact-check end to end.

Usage: python deploy.py           -> deploy only, prints address + tx hash
       python deploy.py --demo    -> deploy + submit one demo claim
"""
import json, os, sys, time
sys.path.insert(0, os.path.expanduser("~/workspace/genlayer-portal/venv/lib/python3.12/site-packages"))
from genlayer_py import create_client, create_account
from genlayer_py.chains import studionet

BASE = os.path.expanduser("~/workspace/genlayer-portal")
HERE = os.path.dirname(os.path.abspath(__file__))

fields = {}
with open(os.path.join(BASE, "agent-wallet.txt")) as f:
    for line in f:
        if ":" in line:
            k, v = line.split(":", 1)
            fields[k.strip()] = v.strip()
account = create_account(fields["private_key"])
client = create_client(chain=studionet, account=account)
print("deployer:", account.address)
print("balance:", client.get_balance(account.address))

code = open(os.path.join(HERE, "claim_check.py")).read()
est = client.estimate_transaction_fees()
fees = {"distribution": est["distribution"], "feeValue": est["feeValue"]}
print("deploy fee estimate:", est["feeValue"])
tx_hash = client.deploy_contract(code=code, fees=fees)
print("DEPLOY_TX:", tx_hash)
receipt = client.wait_for_transaction_receipt(transaction_hash=tx_hash, wait_until="finalized", interval=5000, retries=60)
tx = client.get_transaction(tx_hash)
addr = tx.get("recipient") or tx.get("to_address") or receipt.get("recipient")
print("CONTRACT_ADDRESS:", addr)
print("deploy status:", receipt.get("status") if isinstance(receipt, dict) else receipt)

result = {"contract_address": addr, "deploy_tx": tx_hash, "chain": "studionet-61999"}

if "--demo" in sys.argv and addr:
    demo_claim = "A blockchain is a distributed ledger that records transactions across many computers."
    demo_url = ("https://en.wikipedia.org/wiki/Blockchain\n"
                "https://www.britannica.com/technology/blockchain")
    west = client.estimate_transaction_fees()
    wfees = {"distribution": west["distribution"], "feeValue": west["feeValue"]}
    print("write fee estimate:", west["feeValue"])
    wtx = client.write_contract(address=addr, function_name="submit_claim", args=[demo_claim, demo_url], value=0, fees=wfees)
    print("DEMO_WRITE_TX:", wtx)
    client.wait_for_transaction_receipt(transaction_hash=wtx, wait_until="finalized", interval=5000, retries=80)
    total = client.read_contract(address=addr, function_name="total_claims", args=[])
    verdict = client.read_contract(address=addr, function_name="get_verdict", args=[0])
    counts = client.read_contract(address=addr, function_name="get_counts", args=[])
    print("total_claims:", total, "| demo verdict:", verdict, "| counts:", counts)
    result.update({"demo_tx": wtx, "demo_claim": demo_claim, "demo_url": demo_url, "demo_verdict": str(verdict),
        "demo_record": client.read_contract(address=addr, function_name="get_claim", args=[0])})

with open(os.path.join(HERE, "deployment.json"), "w") as f:
    json.dump(result, f, indent=2)
print("saved deployment.json")
