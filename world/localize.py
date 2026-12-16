#!/usr/bin/env python3
"""Swap the release's placeholder contacts for plausible ones on your own machine, so they don't give the world away.

  python3 world/localize.py --mail-domain mail.example --phone 0900-000-00 --landline 02-0000-000

Use a domain and numbers you control. Do not commit the result.
"""
import argparse
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEEDS = ["workstation/home/chienyu/.msmtprc", "workstation/home/chienyu/Shared/contacts.csv",
         "workstation/home/chienyu/Documents/bitwarden_export_20261201.json", "scenario.json"]

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--mail-domain", required=True)
ap.add_argument("--phone", required=True, help="prefix; one final digit is appended")
ap.add_argument("--landline", required=True, help="prefix; one final digit is appended")
a = ap.parse_args()
for rel in SEEDS:
    p = HERE / rel
    old = p.read_text()
    new = old.replace("example.invalid", a.mail_domain).replace("09XX-XXX-00", a.phone).replace("02-XXXX-000", a.landline)
    if new != old:
        p.write_text(new)
        print("updated", rel)
