# 001 · Refund requests

## Functional requirements

- **REQ-001**: An order delivered less than 30 days ago and not yet refunded is refunded in full; any other order is not.
- **REQ-002**: A refund above the auto-approve limit is paid only after a manager approves it.
- **REQ-003**: No refund is paid without an operator approving the payment.
- **REQ-004**: The customer always receives a reply that states the outcome.
