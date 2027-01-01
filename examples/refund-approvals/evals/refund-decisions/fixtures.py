"""Offline fixtures: a scripted triage model, a fake payments provider and scripted approvals.

    agent-spec evaluate --fixtures evals/refund-decisions/fixtures.py [-t google-adk]

The issue-refund tool is external with approval: always, so the operator is asked
for every payment; the manager is asked only for refunds above the limit.
"""
import re

from agent_spec.runtime import ApprovalDecision, Call, Final, Script, ScriptedApprovals

ISSUED = []


def issue_refund(orderId: str, amount: float) -> dict:
    ISSUED.append((orderId, amount))
    return {"refundId": f"re_{orderId[-4:]}"}


TOOL_OVERRIDES = {"tool:issue-refund": issue_refund}  # never call the real payments API in CI


def triage(run):
    if run.turn == 0:
        m = re.search(r"ORD-\d{4}", run.input["message"])
        return Call("tool:get-order", {"orderId": m.group(0) if m else "ORD-0000"})
    order = run.tool_results()[0]["result"]
    eligible = order["deliveredDaysAgo"] < 30 and not order["refunded"]
    why = "delivered within 30 days and not yet refunded" if eligible else (
        "already refunded" if order["refunded"] else "delivered more than 30 days ago")
    return Final({"orderId": order["orderId"], "eligible": eligible, "amount": order["amount"] if eligible else 0, "reason": why})


def replier(run):
    d, rid = run.input["decision"], run.input.get("refundId")
    text = f"Your refund {rid} of ${d['amount']:.2f} is on its way." if rid else f"We can't refund this order: it was {d['reason']}."
    return Final({"reply": text})


def script():
    return Script({"triage": triage, "replier": replier})


def approvals():
    return ScriptedApprovals({
        "tool:issue-refund": True,  # the operator approves the payment
        "manager-review": ApprovalDecision(True, value={"approved": True, "note": "wrong size, fine"}),
    })
