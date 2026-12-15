import json, os, sys
sys.path.insert(0, os.path.expanduser("~/workspace/genlayer-portal/venv/lib/python3.12/site-packages"))
from genlayer_py import create_client, create_account
from genlayer_py.chains import studionet

BASE = os.path.expanduser("~/workspace/genlayer-portal")
HERE = os.path.dirname(os.path.abspath(__file__))
fields = {}
with open(os.path.join(BASE, "agent-wallet.txt")) as f:
    for line in f:
        if ":" in line:
            k, v = line.split(":", 1); fields[k.strip()] = v.strip()
account = create_account(fields["private_key"])
client = create_client(chain=studionet, account=account)
dep = json.load(open(os.path.join(HERE, "deployment.json")))
addr = dep["contract_address"]
print("contract:", addr)
print("total_claims before:", client.read_contract(address=addr, function_name="total_claims", args=[]))

claim = "A blockchain is a distributed ledger that records transactions across many computers."
url = ("https://en.wikipedia.org/wiki/Blockchain\n"
       "https://www.britannica.com/technology/blockchain")
est = client.estimate_transaction_fees()
fees = {"distribution": est["distribution"], "feeValue": est["feeValue"]}
tx = client.write_contract(address=addr, function_name="submit_claim", args=[claim, url], value=0, fees=fees)
print("WRITE_TX:", tx)
receipt = client.wait_for_transaction_receipt(transaction_hash=tx, wait_until="finalized", interval=5000, retries=80)
print("receipt status:", receipt.get("status") if isinstance(receipt, dict) else receipt)
print("total_claims after:", client.read_contract(address=addr, function_name="total_claims", args=[]))
print("verdict[0]:", client.read_contract(address=addr, function_name="get_verdict", args=[0]))
print("record[0]:", client.read_contract(address=addr, function_name="get_claim", args=[0]))
print("counts:", client.read_contract(address=addr, function_name="get_counts", args=[]))
print("round[0]:", client.read_contract(address=addr, function_name="get_round", args=[0]))
dep.update({"demo_tx": tx, "demo_claim": claim, "demo_url": url})
json.dump(dep, open(os.path.join(HERE, "deployment.json"), "w"), indent=2)
