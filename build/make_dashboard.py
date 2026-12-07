"""Generates dashboards/hub-health-watch.json (Grafana 12). Run: python make_dashboard.py"""
import json, os

DS = {"type": "prometheus", "uid": "${ds}"}
panels, pid, y = [], [0], [0]

# ---------- common PromQL
PREP = "moja_ml_tx_transfer_prepare"
OUT = 'destination_workload="web-outbound"'
OUT_FAIL = 'destination_workload="web-outbound", response_code=~"0|4..|5..", response_code!~"401|404"'
CONN = 'namespace="pivotal", deployment=~".*-java-connector"'
HUB = 'namespace="mojaloop", deployment=~"moja-.*", deployment!~"$hub_ignore"'
BASE = "[$baseline_len] @ $baseline_end"


def istio(sel, window="[$live_window]", by="", fn="rate"):
    """Istio may report one request twice (source and destination side). Count it once:
    sum per reporter, then keep the larger reporter's figure."""
    inner_by = f"{by}, reporter" if by else "reporter"
    outer = f"max by ({by}) " if by else "max "
    return f"{outer}(sum by ({inner_by}) ({fn}(istio_requests_total{{{sel}}}{window})))"

Q = {
    "tpm_now": f"sum(rate({PREP}_count[$live_window])) * 60",
    "tpm_base": f"sum(rate({PREP}_count{BASE})) * 60",
    "fail_hub": f'100 * (sum(rate({PREP}_count{{success="false"}}[$live_window])) or vector(0)) / clamp_min(sum(rate({PREP}_count[$live_window])), 1e-9)',
    "fail_dfsp": f"100 * ({istio(OUT_FAIL)} or vector(0)) / clamp_min({istio(OUT)}, 1e-9)",
    "fail_dfsp_base": f"100 * ({istio(OUT_FAIL, BASE)} or vector(0)) / clamp_min({istio(OUT, BASE)}, 1e-9)",
    "p95_now": f"1000 * histogram_quantile(0.95, sum by (le) (rate({PREP}_bucket[$live_window])))",
    "p95_base": f"1000 * histogram_quantile(0.95, sum by (le) (rate({PREP}_bucket{BASE})))",
    "dfsp_down": f"count(kube_deployment_status_replicas_available{{{CONN}}} < 1) or vector(0)",
    "hub_down": f"count(kube_deployment_status_replicas_available{{{HUB}}} < 1) or vector(0)",
}


# ---------- meanings shown in tables
def textmap(d):
    return {"type": "value", "options": {k: {"text": v, "index": i} for i, (k, v) in enumerate(d.items())}}


def mapcol(name, d):
    return {"matcher": {"id": "byName", "options": name}, "properties": [{"id": "mappings", "value": [textmap(d)]}]}


HTTP = {"0": "0 - no response (connection dropped)", "200": "200 OK", "201": "201 Created",
        "202": "202 Accepted (result comes by callback)", "204": "204 No content", "304": "304 Not modified",
        "400": "400 Bad request (validation)", "401": "401 Unauthorised", "403": "403 Forbidden", "404": "404 Not found",
        "405": "405 Method not allowed", "408": "408 Request timeout", "409": "409 Conflict (duplicate)",
        "417": "417 Expectation failed (rejected downstream)", "429": "429 Too many requests",
        "500": "500 Server error", "502": "502 Bad gateway", "503": "503 Service unavailable",
        "504": "504 Gateway timeout"}
FLAGS = {"-": "none", "UT": "UT upstream timeout", "UF": "UF could not connect to service",
         "UH": "UH no healthy instance (service down)", "URX": "URX retries exhausted",
         "UC": "UC service closed the connection", "UO": "UO circuit breaker open", "NR": "NR no route",
         "DC": "DC caller hung up", "LR": "LR connection reset", "RL": "RL rate limited", "DI": "DI fault injected"}
FSPIOP = {"1000": "1000 Communication error", "1001": "1001 Destination communication error",
          "2000": "2000 Generic server error", "2001": "2001 Internal server error", "2002": "2002 Not implemented",
          "2003": "2003 Service currently unavailable", "2004": "2004 Server timed out", "2005": "2005 Server busy",
          "3000": "3000 Generic client error", "3001": "3001 Unacceptable version", "3002": "3002 Unknown URI",
          "3100": "3100 Generic validation error", "3101": "3101 Malformed syntax",
          "3102": "3102 Missing mandatory element", "3105": "3105 Invalid signature", "3106": "3106 Modified request (duplicate)",
          "3200": "3200 Generic ID not found", "3201": "3201 Destination FSP error", "3202": "3202 Payer FSP ID not found",
          "3203": "3203 Payee FSP ID not found", "3204": "3204 Party not found", "3205": "3205 Quote ID not found",
          "3208": "3208 Transfer ID not found", "3300": "3300 Generic expired error", "3302": "3302 Quote expired",
          "3303": "3303 Transfer expired", "4000": "4000 Generic payer error", "4001": "4001 Payer FSP insufficient liquidity",
          "4100": "4100 Generic payer rejection", "4200": "4200 Payer limit error", "4300": "4300 Payer permission error",
          "4400": "4400 Payer blocked", "5000": "5000 Generic payee error", "5001": "5001 Payee FSP insufficient liquidity",
          "5100": "5100 Generic payee rejection", "5101": "5101 Payee rejected quote",
          "5104": "5104 Payee rejected transaction", "5105": "5105 Payee FSP rejected transaction",
          "5106": "5106 Payee unsupported currency", "5200": "5200 Payee limit error", "5400": "5400 Payee blocked"}

LDS = {"type": "loki", "uid": "${loki}"}
LOGSEL = '{namespace=~"mojaloop|pivotal", container!="istio-proxy"}'


def ltgt(expr, legend="", ref="A", instant=False):
    return {"refId": ref, "datasource": LDS, "expr": expr, "legendFormat": legend,
            "queryType": "instant" if instant else "range", "editorMode": "code"}


def or0(e):
    return f"({e} or vector(0))"


FUL = "moja_ml_tx_transfer_fulfil"
R = "[$__range]"
OK2 = 'response_code=~"2.."'
TRUE, FALSE = '{success="true"}', '{success="false"}'
T = {
    "started": "round(" + or0("sum(increase(" + PREP + "_count" + R + "))") + ")",
    "committed": "round(" + or0("sum(increase(" + FUL + "_count" + TRUE + R + "))") + ")",
    "failed": "round(" + or0("sum(increase(" + PREP + "_count" + FALSE + R + "))") + " + "
              + or0("sum(increase(" + FUL + "_count" + FALSE + R + "))") + ")",
}
T["open"] = "clamp_min(" + T["started"] + " - " + T["committed"] + " - " + T["failed"] + ", 0)"
T["dfsp_ok"] = "round(" + or0(istio(OUT + ", " + OK2, R, fn="increase")) + ")"
T["dfsp_fail"] = "round(" + or0(istio(OUT_FAIL, R, fn="increase")) + ")"
T["fail_range"] = "100 * " + or0(istio(OUT_FAIL, R, fn="increase")) + " / clamp_min(" + istio(OUT, R, fn="increase") + ", 1e-9)"


def nid():
    pid[0] += 1
    return pid[0]


def tgt(expr, legend="", ref="A", instant=False, table=False):
    t = {"refId": ref, "datasource": DS, "expr": expr, "legendFormat": legend or "__auto",
         "range": not instant, "instant": instant, "editorMode": "code"}
    if table:
        t["format"] = "table"
    return t


def row(title):
    panels.append({"id": nid(), "type": "row", "title": title, "collapsed": False, "panels": [],
                   "gridPos": {"h": 1, "w": 24, "x": 0, "y": y[0]}})
    y[0] += 1


def panel(kind, title, targets, x, w, h, unit="short", desc="", fc=None, opts=None, overrides=None):
    p = {"id": nid(), "type": kind, "title": title, "description": desc, "datasource": DS,
         "gridPos": {"h": h, "w": w, "x": x, "y": y[0]}, "targets": targets,
         "fieldConfig": {"defaults": {"unit": unit, **(fc or {})}, "overrides": overrides or []},
         "options": opts or {}}
    panels.append(p)
    return p


def thresholds(*steps):
    s = [{"color": steps[0], "value": None}]
    for i in range(1, len(steps), 2):
        s.append({"color": steps[i + 1], "value": steps[i]})
    return {"thresholds": {"mode": "absolute", "steps": s}, "color": {"mode": "thresholds"}}


STAT = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        "colorMode": "background", "graphMode": "area", "textMode": "value_and_name", "justifyMode": "auto",
        "orientation": "auto", "wideLayout": True, "showPercentChange": False}
TS = {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
      "tooltip": {"mode": "multi", "sort": "desc"}}
TSFC = {"custom": {"drawStyle": "line", "lineWidth": 2, "fillOpacity": 10, "spanNulls": True, "showPoints": "never"}}


def dashed(name, color):
    return {"matcher": {"id": "byName", "options": name}, "properties": [
        {"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [10, 10]}},
        {"id": "custom.fillOpacity", "value": 0},
        {"id": "color", "value": {"mode": "fixed", "fixedColor": color}}]}


UPDOWN = {"mappings": [
    {"type": "value", "options": {"0": {"text": "DOWN", "color": "red", "index": 0}}},
    {"type": "range", "options": {"from": 1, "to": 1000, "result": {"text": "UP", "color": "green", "index": 1}}}],
    **thresholds("red", 1, "green")}

# ================= Summary strip
row("Hub health summary")
panel("stat", "Transfers per minute, last $live_window", [tgt(Q["tpm_now"], "now")], 0, 4, 5, "short",
      "Transfers started over the Live window (box at the top, default 5m), per minute, all DFSPs.", {"decimals": 1, **thresholds("blue")}, STAT)
panel("stat", "Baseline transfers per minute (baseline window)", [tgt(Q["tpm_base"], "baseline")], 4, 4, 5, "short",
      "Same measure over the baseline window set in the variables baseline_end and baseline_len.",
      {"decimals": 1, **thresholds("text")}, STAT)
panel("stat", "Failure rate, last $live_window (%)", [tgt(Q["fail_dfsp"], "failed %")], 8, 4, 5, "percent",
      "Share of transfer requests sent by DFSPs (Pivotal web-outbound) that ended in an error over the Live window (default 5m, the same window as the failure-rate alert). Colours: orange from 5%, red from 10%. Tile colours cannot follow the threshold box; the red dashed line in Failure rate vs threshold does.",
      {"decimals": 1, **thresholds("green", 5, "orange", 10, "red")}, STAT)
panel("stat", "p95 prepare time, last $live_window (ms)", [tgt(Q["p95_now"], "p95")], 12, 4, 5, "ms",
      "95th-percentile time of the transfer prepare step over the Live window (default 5m).",
      {"decimals": 0, **thresholds("green", 1000, "orange", 2000, "red")}, STAT)
panel("stat", "DFSP connectors down (now)", [tgt(Q["dfsp_down"], "DFSPs down")], 16, 4, 5, "short",
      "Number of DFSP connectors (namespace pivotal) with no running replica.", thresholds("green", 1, "red"),
      {**STAT, "graphMode": "none"})
panel("stat", "Hub services down (now)", [tgt(Q["hub_down"], "services down")], 20, 4, 5, "short",
      "Number of Mojaloop hub deployments with no running replica.", thresholds("green", 1, "red"),
      {**STAT, "graphMode": "none"})
y[0] += 5

# ================= Totals for the selected time range
row("Totals for the selected time range (change it with the time picker)")
NOGRAPH = {**STAT, "graphMode": "none", "textMode": "value"}
panel("stat", "Transfers started", [tgt(T["started"], "started", instant=True)], 0, 6, 4, "short",
      "Transfer prepare requests the hub processed in the selected time range, all DFSPs.",
      {"decimals": 0, **thresholds("blue")}, NOGRAPH)
panel("stat", "Committed", [tgt(T["committed"], "committed", instant=True)], 6, 6, 4, "short",
      "Transfers whose fulfil (commit) was processed successfully.", {"decimals": 0, **thresholds("green")}, NOGRAPH)
panel("stat", "Failed", [tgt(T["failed"], "failed", instant=True)], 12, 6, 4, "short",
      "Prepare or fulfil steps the hub marked success=false (rejected, aborted or errored).",
      {"decimals": 0, **thresholds("green", 1, "red")}, NOGRAPH)
panel("stat", "Not completed", [tgt(T["open"], "not completed", instant=True)], 18, 6, 4, "short",
      "Started minus committed minus failed: still in flight, expired or with no fulfil seen.",
      {"decimals": 0, **thresholds("green", 1, "orange")}, NOGRAPH)
y[0] += 4
panel("stat", "DFSP requests OK (2xx)", [tgt(T["dfsp_ok"], "ok", instant=True)], 0, 8, 4, "short",
      "Transfer requests sent by DFSPs through Pivotal (web-outbound) that got a 2xx answer.",
      {"decimals": 0, **thresholds("green")}, NOGRAPH)
panel("stat", "DFSP requests failed", [tgt(T["dfsp_fail"], "failed", instant=True)], 8, 8, 4, "short",
      "Transfer requests sent by DFSPs that got an error (4xx except 401/404, 5xx, or no response).",
      {"decimals": 0, **thresholds("green", 1, "red")}, NOGRAPH)
panel("stat", "Failure rate, selected time range (%)", [tgt(T["fail_range"], "failed %", instant=True)], 16, 8, 4, "percent",
      "Share of transfer requests sent by DFSPs (Pivotal web-outbound) that ended in an error over the whole time-picker range. "
      "The summary strip shows the same measure for the Live window only.",
      {"decimals": 1, **thresholds("green", 5, "orange", 10, "red")}, NOGRAPH)
y[0] += 4
panel("table", "DFSP responses by HTTP code",
      [tgt(f"round({istio(OUT, R, 'response_code', 'increase')}) > 0", "", "A", True, True)], 0, 8, 12, "short",
      "Every answer the DFSPs got when sending transfers in the selected time range, with its meaning.",
      {"decimals": 0}, {"showHeader": True, "cellHeight": "sm", "sortBy": [{"displayName": "Requests", "desc": True}]},
      [mapcol("HTTP code", HTTP)])
panels[-1]["transformations"] = [{"id": "organize", "options": {"excludeByName": {"Time": True},
                                  "renameByName": {"response_code": "HTTP code", "Value": "Requests"}}}]
OUTLOG = '{namespace="pivotal", pod=~"web-outbound.*"}'
OUTFAIL_RE = r'(?i)" (0|4\d\d|5\d\d) |errorInformation|errorDescription|"status(Code)?"\s*:\s*"?[45]\d\d|exception|timed? ?out'
p = panel("logs", "Failed DFSP requests: the responses (web-outbound logs)",
          [ltgt(f"{OUTLOG} |~ `{OUTFAIL_RE}`")], 8, 16, 12, "short",
          "Log lines of the Pivotal web-outbound pods for failed requests, newest first. Two kinds of line: "
          "(1) Istio access log (container istio-proxy): method, path, HTTP code, network flag and duration of the request; "
          "(2) Pivotal's own log: the response body returned, e.g. errorInformation with errorCode and errorDescription. "
          "Click a line to see the pod and container. If only one kind appears, the other is not logged on this sandbox. "
          "Needs the Logs data source (Loki).",
          opts={"showTime": True, "showLabels": False, "showCommonLabels": False, "wrapLogMessage": True,
                "prettifyLogMessage": True, "enableLogDetails": True, "dedupStrategy": "exact", "sortOrder": "Descending"})
p["datasource"] = LDS
y[0] += 12

# ================= Option 1
row("Option 1: Transaction health")
panel("timeseries", "Transfers per minute vs baseline (each point: last $live_window)",
      [tgt(Q["tpm_now"], "now"), tgt(Q["tpm_base"], "baseline", "B")], 0, 8, 8, "short",
      "Live volume against the baseline (dashed). A sharp rise is the volume-surge stretch event.",
      {**TSFC}, TS, [dashed("baseline", "text")])
panel("timeseries", "Failure rate vs threshold (%, each point: last $live_window)",
      [tgt(Q["fail_dfsp"], "DFSP view"), tgt(Q["fail_hub"], "hub view", "B"),
       tgt(Q["fail_dfsp_base"], "baseline", "C"), tgt("vector($fail_threshold_pct)", "alert threshold", "D")],
      8, 8, 8, "percent",
      "DFSP view: Pivotal web-outbound errors. Hub view: prepare events marked success=false. Dashed lines: baseline and the alert threshold (variable fail_threshold_pct).",
      {"min": 0, **TSFC}, TS, [dashed("baseline", "text"), dashed("alert threshold", "red")])
panel("timeseries", "p95 prepare time vs baseline (ms, each point: last $live_window)",
      [tgt(Q["p95_now"], "p95 now"), tgt(Q["p95_base"], "baseline", "B"),
       tgt(f"$latency_factor * ({Q['p95_base']})", "alert limit", "C")], 16, 8, 8, "ms",
      "Alert limit = baseline x latency_factor (variable).",
      {"min": 0, **TSFC}, TS, [dashed("baseline", "text"), dashed("alert limit", "red")])
y[0] += 8
panel("timeseries", "DFSP transfer requests by HTTP code (per minute)",
      [tgt(istio(OUT, by="response_code") + " * 60", "{{response_code}}")],
      0, 12, 8, "short", "What the DFSPs got back when sending transfers. 2xx is success; 4xx/5xx are failures; 504 is a timeout.",
      {**TSFC}, TS)
panel("table", "Affected scope: failing requests, last 15 minutes",
      [tgt(istio(OUT_FAIL, "[15m]", "response_code", "increase") + " > 0", "", "A", True, True),
       ],
      12, 12, 8, "short", "Error codes returned to DFSPs in the last 15 minutes, with counts. Names what is affected.",
      {"decimals": 0}, {"showHeader": True, "cellHeight": "sm"},
      )
panels[-1]["transformations"] = [{"id": "organize", "options": {"excludeByName": {"Time": True},
                                  "renameByName": {"response_code": "HTTP code", "Value": "Failed requests (15 min)"}}}]
y[0] += 8

# ================= Option 2
row("Option 2: Participant watch")
panel("stat", "DFSP connectors ($dfsp)",
      [tgt(f'label_replace(kube_deployment_status_replicas_available{{namespace="pivotal", deployment=~"$dfsp"}}, "dfsp", "$1", "deployment", "(.*)-java-connector")',
           "{{dfsp}}", "A", True)], 0, 14, 9, "short",
      "One tile per DFSP connector: UP when at least one replica is available, DOWN otherwise.", UPDOWN,
      {**STAT, "graphMode": "none", "textMode": "value_and_name"})
panel("timeseries", "Hub callbacks to DFSPs by sender and code (per minute)",
      [tgt(istio('destination_workload="web-inbound"', by="source_workload, response_code") + " * 60",
           "{{source_workload}} {{response_code}}")], 14, 10, 9, "short",
      "Callbacks the hub sends to the DFSPs (Pivotal web-inbound). Non-2xx codes mean the DFSP side is not answering properly.",
      {**TSFC}, TS)
y[0] += 9
panel("timeseries", "Possible liquidity rejections (per minute)",
      [tgt(istio(OUT + ', response_code=~"4..", response_code!~"401|404"', by="response_code") + " * 60",
           "{{response_code}}")], 0, 14, 7, "short",
      "Path D: the hub does not publish positions or limits, so liquidity trouble is detected at the first rejected transfers (4xx from the transfer flow, e.g. error 4001).",
      {**TSFC}, TS)
panel("text", "About liquidity (path D)", [], 14, 10, 7, opts={"mode": "markdown", "content":
      "**Why no proactive warning?** This hub's Prometheus has no position or net-debit-cap metrics. "
      "We detect the first rejections instead and name the DFSP from the portal.\n\n"
      "**Test DFSP:** team1, LRD net debit cap 1,000,200, USD 1,000,000 (Operation portal, 6 Dec).\n\n"
      "**Next step for production:** export position and NDC as metrics (central-ledger) so the warning can fire at 80% of the cap."})
y[0] += 7

# ================= Option 3
row("Option 3: Service impact")
panel("stat", "Hub services",
      [tgt(f'label_replace(kube_deployment_status_replicas_available{{{HUB}}}, "svc", "$1", "deployment", "moja-(.*)")',
           "{{svc}}", "A", True)], 0, 24, 8, "short",
      "One tile per Mojaloop hub deployment: UP or DOWN.", UPDOWN, {**STAT, "graphMode": "none"})
y[0] += 8
panel("timeseries", "Errors by service (5xx per minute)",
      [tgt(istio('destination_workload_namespace="mojaloop", response_code=~"5.."', by="destination_workload") + " * 60",
           "{{destination_workload}}")], 0, 8, 8, "short",
      "Server errors returned by each hub service (Istio).", {**TSFC}, TS)
panel("timeseries", "p95 latency by service (ms): probable source",
      [tgt('histogram_quantile(0.95, max by (destination_workload, le) (sum by (destination_workload, le, reporter) (rate(istio_request_duration_milliseconds_bucket{destination_workload_namespace=~"mojaloop|pivotal"}[$live_window]))))',
           "{{destination_workload}}")], 8, 8, 8, "ms",
      "The service whose line rises first is the probable source of a latency event.", {"min": 0, **TSFC}, TS)
panel("table", "Pod restarts, last 30 minutes",
      [tgt('sum by (pod) (increase(kube_pod_container_status_restarts_total{namespace=~"mojaloop|pivotal"}[30m])) > 0', "", "A", True, True)],
      16, 8, 8, "short", "Pods that restarted recently: a crash-looping service shows here.", {"decimals": 0},
      {"showHeader": True, "cellHeight": "sm"})
panels[-1]["transformations"] = [{"id": "organize", "options": {"excludeByName": {"Time": True},
                                  "renameByName": {"Value": "Restarts (30 min)"}}}]
y[0] += 8


# ================= Investigation
row("Investigation: failed requests")
fail_sel = ('destination_workload_namespace=~"mojaloop|pivotal", response_code=~"0|4..|5..", response_code!~"401|404"')
panel("table", "Failed requests: who called whom, HTTP code, network flag",
      [tgt(f"round({istio(fail_sel, R, 'source_workload, destination_workload, response_code, response_flags', 'increase')}) > 0",
           "", "A", True, True)], 0, 24, 9, "short",
      "Each failing call between services in the selected time range. Network flag is Istio's reason: UH means the "
      "service had no running instance, UT a timeout, UF a failed connection. Start the investigation here, then read the log lines below.",
      {"decimals": 0}, {"showHeader": True, "cellHeight": "sm", "sortBy": [{"displayName": "Requests", "desc": True}]},
      [mapcol("HTTP code", HTTP), mapcol("Network flag", FLAGS)])
panels[-1]["transformations"] = [{"id": "organize", "options": {"excludeByName": {"Time": True}, "renameByName": {
    "source_workload": "From", "destination_workload": "To", "response_code": "HTTP code",
    "response_flags": "Network flag", "Value": "Requests"}}}]
y[0] += 9
p = panel("logs", "Error responses in logs (newest first)",
          [ltgt(f"{LOGSEL} |~ `$log_filter`")], 0, 24, 14, "short",
          "Log lines from the hub and Pivotal that match the Log filter box at the top (default: Mojaloop error bodies, "
          "exceptions and timeouts). Click a line to see its labels: pod, container and namespace name the source. "
          "Needs the Logs data source (Loki).",
          opts={"showTime": True, "showLabels": False, "showCommonLabels": False, "wrapLogMessage": True,
                "prettifyLogMessage": False, "enableLogDetails": True, "dedupStrategy": "exact", "sortOrder": "Descending"})
p["datasource"] = LDS
y[0] += 14


def textbox(name, label, value, desc):
    return {"type": "textbox", "name": name, "label": label, "description": desc, "query": value,
            "current": {"text": value, "value": value}, "options": [{"selected": True, "text": value, "value": value}],
            "hide": 0}


dash = {
    "id": None, "title": "Hub Health Watch", "uid": "opsvision-hub-health", "tags": ["opsvision", "track3", "mojaloop"],
    "description": "OpsVision, Track 3: transaction health, participant watch and service impact for the Mojaloop hub.",
    "editable": True, "graphTooltip": 1, "refresh": "30s", "schemaVersion": 41, "version": 1,
    "time": {"from": "now-1h", "to": "now"}, "timezone": "browser", "panels": panels,
    "templating": {"list": [
        {"type": "datasource", "name": "ds", "label": "Data source", "query": "prometheus",
         "current": {"text": "Prometheus", "value": "Prometheus"}, "hide": 0},
        textbox("live_window", "Live window", "5m",
                "Window for the 'now' panels and for each point of the live graphs. Keep it equal to the alert rules' window (5m)."),
        textbox("baseline_end", "Baseline end (Unix time)", "1796578200",
                "End of the baseline window as a Unix time in seconds."),
        textbox("baseline_len", "Baseline length", "30m", "Length of the baseline window, e.g. 30m."),
        textbox("fail_threshold_pct", "Failure alert threshold (%)", "10", "Failure rate that raises the alert."),
        textbox("latency_factor", "Latency alert factor", "2", "Alert when p95 exceeds baseline x this factor."),
        {"type": "datasource", "name": "loki", "label": "Logs data source", "query": "loki", "current": {}, "hide": 0},
        textbox("hub_ignore", "Hub services switched off on purpose (regex)", "moja-centralledger-handler-transfer-position",
                "Deployments that run with 0 replicas by design (here the batch position handler replaces the single one). They are left out of Hub services down."),
        textbox("log_filter", "Log filter (regex)", "(?i)errorInformation|errorDescription|exception|timed? ?out",
                "Regular expression for the Error responses in logs panel."),
        {"type": "query", "name": "dfsp", "label": "DFSP connector", "datasource": DS,
         "query": {"query": f"label_values(kube_deployment_status_replicas_available{{{CONN}}}, deployment)", "refId": "dfsp"},
         "definition": f"label_values(kube_deployment_status_replicas_available{{{CONN}}}, deployment)",
         "refresh": 2, "multi": True, "includeAll": True, "allValue": ".*-java-connector",
         "current": {"text": ["All"], "value": ["$__all"]}, "sort": 1, "hide": 0},
    ]},
    "annotations": {"list": [{"builtIn": 1, "datasource": {"type": "grafana", "uid": "-- Grafana --"}, "enable": True,
                              "hide": True, "iconColor": "rgba(0, 211, 255, 1)", "name": "Annotations & Alerts", "type": "dashboard"}]},
}

def check(d):
    """Fail loudly if anything Grafana would choke on slipped in."""
    vars_ = {"$baseline_len": "30m", "$baseline_end": "1796578200", "$fail_threshold_pct": "10",
             "$latency_factor": "2", "$dfsp": ".*-java-connector", "$__range": "1h", "$log_filter": "x", "$hub_ignore": "x", "$live_window": "5m"}
    ids = [p["id"] for p in d["panels"]]
    assert len(ids) == len(set(ids)), "duplicate panel ids"
    for p in d["panels"]:
        g = p["gridPos"]
        assert 0 <= g["x"] and g["x"] + g["w"] <= 24, p["title"]
        for t in p.get("targets", []):
            e = t["expr"]
            for k, v in vars_.items():
                e = e.replace(k, v)
            assert "$" not in e.replace("$1", ""), (p["title"], "unknown variable", e)
            for a, b in ("()", "{}", "[]"):
                assert e.count(a) == e.count(b), (p["title"], a + b, e)
            assert e.count('"') % 2 == 0, (p["title"], "quotes", e)
    names = {v["name"] for v in d["templating"]["list"]}
    assert names == {"ds", "baseline_end", "baseline_len", "fail_threshold_pct", "latency_factor", "dfsp", "loki", "log_filter", "hub_ignore", "live_window"}


# Empty results mean "nothing wrong": say so instead of "No data".
NOVALUE = {"Errors by service (5xx per minute)": "No 5xx errors",
           "Pod restarts, last 30 minutes": "No restarts",
           "Affected scope: failing requests, last 15 minutes": "No failed requests",
           "Failed requests: who called whom, HTTP code, network flag": "No failed requests",
           "DFSP responses by HTTP code": "No requests in this time range",
           "Possible liquidity rejections (per minute)": "No rejections"}
for _p in panels:
    if _p["title"] in NOVALUE:
        _p["fieldConfig"]["defaults"]["noValue"] = NOVALUE.pop(_p["title"])
assert not NOVALUE, NOVALUE

check(dash)
out = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dashboards", "hub-health-watch.json"))
with open(out, "w", encoding="utf-8", newline=chr(10)) as f:
    json.dump(dash, f, indent=2, ensure_ascii=True)
    f.write(chr(10))
print("written", out, len(panels), "panels")
