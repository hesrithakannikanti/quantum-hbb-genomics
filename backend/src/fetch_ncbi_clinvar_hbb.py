"""
Fetch real human HBB gene variants from NCBI ClinVar via E-utilities API.
Saves a clean CSV to data/ncbi_clinvar_hbb.csv for Classical vs Quantum ML.
"""
from __future__ import annotations

import csv
import json
import time
import urllib.request
from collections import Counter
from pathlib import Path

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
OUT_CSV = Path("data/clinvar_hbb/ncbi_clinvar_hbb.csv")
BATCH_SIZE = 200


def fetch_json(url: str, timeout: int = 30) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "quantum-genomics-edu/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def map_label(sig: str) -> str:
    s = sig.lower()
    if "pathogenic" in s and "benign" not in s and "uncertain" not in s and "conflicting" not in s:
        return "Pathogenic"
    if "benign" in s and "pathogenic" not in s and "uncertain" not in s and "conflicting" not in s:
        return "Benign"
    return "Other"


def main():
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    search_url = f"{BASE}/esearch.fcgi?db=clinvar&term=HBB[gene]&retmax=10000&retmode=json"
    search_data = fetch_json(search_url)
    ids = search_data["esearchresult"]["idlist"]
    print(f"Found {len(ids)} NCBI ClinVar HBB variant IDs")

    rows = []
    for i in range(0, len(ids), BATCH_SIZE):
        batch = ids[i : i + BATCH_SIZE]
        sum_url = f"{BASE}/esummary.fcgi?db=clinvar&id={','.join(batch)}&retmode=json"
        data = fetch_json(sum_url)
        result = data.get("result", {})
        for vid in batch:
            rec = result.get(vid)
            if not isinstance(rec, dict):
                continue
            gc = rec.get("germline_classification", {}) or {}
            sig = gc.get("description", "") or ""
            review = gc.get("review_status", "") or ""
            traits = ";".join(
                t.get("trait_name", "") for t in (gc.get("trait_set") or []) if t.get("trait_name")
            )
            vs = (rec.get("variation_set") or [{}])[0]
            var_name = vs.get("variation_name", "") or rec.get("title", "")
            var_type = vs.get("variant_type", "") or rec.get("obj_type", "")
            locs = vs.get("variation_loc") or []
            loc38 = next((l for l in locs if l.get("assembly_name") == "GRCh38"), locs[0] if locs else {})
            chrom = loc38.get("chr", "")
            start = loc38.get("start", "")
            stop = loc38.get("stop", "")
            vlen = ""
            if start and stop:
                try:
                    vlen = abs(int(stop) - int(start)) + 1
                except ValueError:
                    vlen = ""
            mol_cons = ";".join(rec.get("molecular_consequence_list") or [])
            rows.append(
                {
                    "clinvar_id": vid,
                    "variation_name": var_name,
                    "variant_type": var_type,
                    "clinical_significance": sig,
                    "label": map_label(sig),
                    "review_status": review,
                    "chr": chrom,
                    "start_grch38": start,
                    "stop_grch38": stop,
                    "variant_length": vlen,
                    "molecular_consequence": mol_cons,
                    "traits": traits,
                }
            )
        print(f"  Fetched {min(i + BATCH_SIZE, len(ids))}/{len(ids)}")
        time.sleep(0.35)  # Polite NCBI rate limit (<= 3 req/sec)

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nSaved {len(rows)} rows to {OUT_CSV}")
    print("Label counts:", dict(Counter(r["label"] for r in rows)))
    print("Variant types:", dict(Counter(r["variant_type"] for r in rows).most_common(6)))


if __name__ == "__main__":
    main()
