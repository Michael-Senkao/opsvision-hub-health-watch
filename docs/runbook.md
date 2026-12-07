# Runbook: Hub Health Watch alerts

For the hub operations and support team. Each alert arrives in Telegram with a summary naming what is affected and a
link to the dashboard panel. Open **Hub Health Watch** (folder Hackathon-team1) and follow the section for the alert.

## Transfer failure rate high (Option 1)

**Means:** more than 10% of the transfer requests DFSPs sent through Pivotal failed over the last 5 minutes
(at least 3 requests). Customers are seeing failed payments.

**First checks**
1. *Totals* row, time picker on the last 15 minutes: **DFSP responses by HTTP code** shows which codes are rising.
2. **Failed DFSP requests: the responses** shows the response text. Look for `errorCode` and `errorDescription`:
   - `4001` Payer FSP insufficient liquidity: one DFSP has reached its net debit cap. See *Liquidity* below.
   - `3303` Transfer expired, or `504`: a DFSP or a hub service is not answering in time. Check the other two alerts.
   - `3204` Party not found, `400`: data or validation problem at the sending DFSP, not the hub.
3. Compare **Failed** (inside the hub) with **DFSP requests failed**. If only the DFSP view rises, the problem is
   before the transfer (lookup, quote, Pivotal) or in a callback.
4. **Investigation** row: failing calls with from, to, HTTP code and network flag.

**Recover:** fix the cause found above. **Clears** when the 5-minute failure rate is back under 10%.

### Liquidity (no alert of its own)
The hub does not publish positions or caps. When a DFSP's transfers fail with 4001, check its position and net debit
cap in the Operation portal, and ask the DFSP to fund its position or the scheme to review the cap.

## Hub service down (Option 3)

**Means:** a Mojaloop hub deployment (named in the alert) has no running instance for more than 1 minute.

**First checks**
1. *Service impact* row: the service's tile is DOWN. Note whether **Pod restarts** shows it crash-looping.
2. **Investigation** row: calls to that service fail with network flag `UH` (no healthy instance) or `UF` (could not connect).
3. Impact by service: account lookup (party lookups fail), quoting (quotes fail), ML API adapter or central-ledger
   handlers (transfers fail or expire), notification handler (callbacks to DFSPs stop).

**Recover:** platform team restarts or scales the deployment back to its normal replicas.
**Clears** when the service has a running instance again.

A deployment switched off by design (the single position handler, replaced by the batch one) is excluded in the
dashboard box *Hub services switched off on purpose* and in the rule's query.

## DFSP not responding (Option 2)

**Means:** the connector of the DFSP named in the alert has no running instance for more than 1 minute. Transfers to
and from that DFSP fail or expire (3303).

**First checks**
1. *Participant watch* row: the DFSP's tile is DOWN.
2. **Hub callbacks to DFSPs**: non-2xx codes confirm callbacks are not being accepted.
3. Contact the DFSP's technical contact.

**Recover:** the DFSP restores its connector. **Clears** when the connector is running again.

## Tuning

- Failure threshold: change it in rule *Transfer failure rate high* and in the dashboard box *Failure alert threshold (%)*.
  If normal failure rate rises above 5%, set the threshold to baseline + 10 points.
- Live window: keep the dashboard box and the rules' `[5m]` the same.
- After a change in normal traffic, take a new baseline (30 minutes, no faults) and update *Baseline end* and *Baseline length*.
