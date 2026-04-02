#!/usr/bin/env python3
"""Build dashboard_data_v2.json from existing JSONL data + validator categorization."""

import json
import os
from collections import defaultdict
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))

# ── Validator categorization (research-backed) ──────────────────────────────
CATEGORIES = {
    "Wallet": [
        "cantonloop-mainnet-1", "cantor8-digik-1", "send-cantonwallet-1",
        "cypherock-mainnet-1", "nightly-validator-1", "C8-wallet",
        "nodeMonster-wallet-1", "NodesGuru-wallet-1", "blocknbones-mnwallet-1",
        "primroseCapital-walletHostingMainNet-1", "qcp-wallet-hosting-mainnet-1",
    ],
    "Exchange/Trading": [
        "temple-mainnet-1", "Cantex-validator-1",
    ],
    "Tokenization/RWA": [
        "validator_Hashnote", "Fairmint-validator-1", "Obligate-validator-1",
        "trakx-validator-1", "iBTC-validator-1", "validator_Broadridge",
        "Openeden-validator-1", "ownera-validator-1", "treasuryspring-validator-1",
        "Spiko-validator-1", "monetalis-validator-1", "franklintempleton-mainnet-1",
        "Centrifuge-validator-1", "particula-mainnet-1", "iEstateSRL-validator-1",
        "Equitize-validator-1",
    ],
    "DeFi/DEX": [
        "openvector-mainnet-1", "HelloMoon-validator-1", "Cumberland-GasStation-1",
        "Cumberland-Home-1", "Cumberland-Home-2", "Cumberland-Home-3",
        "Cumberland-DenexSweep-1", "Pythagoras-validator-1", "deltafinance-validator-1",
        "flowdesk-validator-1", "caviarnine-mainnet-1",
    ],
    "Infrastructure/NaaS": [
        "pixelplex-mainnet-3", "pixelplex-mainnet-1", "digitalasset_utility_validator_admin",
        "digitalasset-bridge-2", "ObsidianSystems-validator-1", "ObsidianSystems-validator-2",
        "dsrv-mainnetValidator-01", "FinoaConsensusServices-validator-1",
        "kiln-validator-1", "kiln-mtvalidator-2", "IntellectEU-validator-1",
        "IntellectEU-validator-2", "IntellectEU-multitenantValidator-1",
        "alumlabs-mainnet-1", "nethermind-angkor-1", "Blockdaemon-Validator-3",
        "blockdaemon-validator-2", "figment-mainnetValidator-1", "figment-mainnetValidator-2",
        "FigmentCapital-mainnetValidator-1", "everstake-validator-1",
        "luganodes-validator-1", "launchnodes-mainNetValidator-2",
        "edgevana-mainnet-01", "unit410-validator-1", "senseiNode-validator-2",
        "Alchemy-MainnetValidator-1", "dfns1",
    ],
    "Data/Analytics": [
        "the_tie_validator", "akasec-mainnet-1", "chata-main-1", "chata-main-2",
        "CoinMetrics-validator-1", "Elliptic-validator-1", "Glassnode-mainnetValidator-1",
        "noves-validator-1", "kaiko-mainnet-1",
    ],
}

# All MPCH validators → Infrastructure (they run validators for separate clients)
MPCH_PREFIX = "MPCH-"

def categorize(name):
    if name.startswith(MPCH_PREFIX):
        return "Infrastructure/NaaS"
    for cat, validators in CATEGORIES.items():
        if name in validators:
            return cat
    return "Other"


# ── Load existing v1 data ───────────────────────────────────────────────────
with open(os.path.join(BASE, "dashboard_data.json")) as f:
    v1 = json.load(f)

# ── Process traffic data: bandwidth by category and month ───────────────────
traffic_files = {
    "2025-12": "ts_2025_12_traffic.jsonl",
    "2026-01": "ts_2026_01_traffic.jsonl",
    "2026-02": "ts_2026_02_traffic.jsonl",
    "2026-03": "ts_2026_03_traffic.jsonl",
}

bw_by_month = {}          # month → total MB
bw_by_cat_month = {}      # month → {category → MB}
bw_by_validator = defaultdict(lambda: {"total_bytes": 0, "events": 0, "months": set()})
cost_by_month = {}         # month → USD at $60/MB

for month, fname in traffic_files.items():
    path = os.path.join(BASE, fname)
    if not os.path.exists(path):
        continue

    month_bytes = 0
    cat_bytes = defaultdict(int)

    with open(path) as f:
        for line in f:
            if not line.strip():
                continue
            evt = json.loads(line)
            args = evt.get("choice_argument", {})
            ta = args.get("trafficAmount")
            provider = args.get("provider", "")
            if "::" in provider:
                provider = provider.split("::")[0]

            if ta is not None:
                ta = int(ta)
                month_bytes += ta
                cat = categorize(provider)
                cat_bytes[cat] += ta
                bw_by_validator[provider]["total_bytes"] += ta
                bw_by_validator[provider]["events"] += 1
                bw_by_validator[provider]["months"].add(month)

    mb = month_bytes / 1_000_000
    bw_by_month[month] = round(mb, 1)
    cost_by_month[month] = round(mb * 60, 0)  # $60/MB
    bw_by_cat_month[month] = {cat: round(b / 1_000_000, 1) for cat, b in cat_bytes.items()}

# Top validators by bandwidth
top_bw_validators = sorted(bw_by_validator.items(), key=lambda x: x[1]["total_bytes"], reverse=True)[:20]
top_bw_names = [v[0] for v in top_bw_validators]
top_bw_mb = [round(v[1]["total_bytes"] / 1_000_000, 1) for v in top_bw_validators]
top_bw_cats = [categorize(v[0]) for v in top_bw_validators]

# Category totals across all months
cat_totals = defaultdict(float)
for month_cats in bw_by_cat_month.values():
    for cat, mb in month_cats.items():
        cat_totals[cat] += mb

# ── Build v2 data ───────────────────────────────────────────────────────────
v2 = {
    "generated": datetime.now().isoformat(),
    "version": 2,
    "data_caveat": "Traffic data covers ~1 day per month due to pagination limits. Full-month scans pending.",

    # ── H2: Validator Health (carried from v1) ──
    "total_validators": v1["total_validators"],
    "current_round": v1["current_round"],
    "round_duration_sec": v1["round_duration_sec"],
    "all_months": v1["all_months"],
    "cum_vals": v1["cum_vals"],
    "new_vals": v1["new_vals"],
    "active_by_month": v1["active_by_month"],
    "inactive_by_month": v1["inactive_by_month"],
    "reliability_buckets": v1["reliability_buckets"],
    "current_active_1d": v1["current_active_1d"],
    "current_active_1w": v1["current_active_1w"],
    "all_svs": v1["all_svs"],
    "sv_cum": v1["sv_cum"],

    # ── H1: Bandwidth Demand (NEW) ──
    "traffic_months": list(traffic_files.keys()),
    "bandwidth_mb_by_month": bw_by_month,
    "bandwidth_cost_usd_by_month": cost_by_month,
    "bandwidth_by_category_month": bw_by_cat_month,
    "bandwidth_category_totals": {k: round(v, 1) for k, v in sorted(cat_totals.items(), key=lambda x: -x[1])},
    "bandwidth_price_per_mb_usd": 60.0,
    "bandwidth_free_tier_mb_per_day": 14.4,

    # ── H4: Top Participants (NEW + updated) ──
    "top_bw_names": top_bw_names,
    "top_bw_mb": top_bw_mb,
    "top_bw_cats": top_bw_cats,

    # Transfer data (from v1, kept as-is)
    "transfer_months": v1["transfer_months"],
    "transfer_vals": v1["transfer_vals"],
    "top_senders": v1["top_senders"],
    "top_providers": v1["top_providers"],

    # Traffic event counts (from v1, kept for reference)
    "traffic_event_counts": v1["traffic_vals"],

    # Top buyers by event count (from v1)
    "top_buyers_events": v1["top_buyers"],

    # Party growth (from v1)
    "party_labels": v1["party_labels"],
    "party_vals": v1["party_vals"],

    # ── H3: Holdings & Economics ──
    "total_cc": v1["total_cc"],
    "validators_with_balance": v1["validators_with_balance"],
    "top_holder_names": v1["top_holder_names"],
    "top_holder_vals": v1["top_holder_vals"],

    # On-chain config (from DSO sample data)
    "onchain_config": {
        "extraTrafficPrice_usd_per_mb": 60.0,
        "readVsWriteScalingFactor": 4,
        "minTopupAmount_bytes": 200000,
        "burstAmount_bytes": 200000,
        "burstWindow_minutes": 20,
        "amuletPrice_usd": 0.145,
        "amuletToIssuePerYear": 10_000_000_000,
        "validatorRewardPercentage": 0.18,
        "appRewardPercentage": 0.62,
        "transferFee": 0.0,
        "holdingFeeRate": 0.0000190259,
    },
}

# Serialize (convert sets to lists for JSON)
out_path = os.path.join(BASE, "dashboard_data_v2.json")
with open(out_path, "w") as f:
    json.dump(v2, f, indent=2, default=str)

print(f"Written {out_path}")
print(f"Bandwidth by month: {bw_by_month}")
print(f"Category totals: {dict(cat_totals)}")
print(f"Top 5 validators: {top_bw_names[:5]}")
