"""DEMO beneficiary registry (simulates the PM-JAY Beneficiary Identification System).

All people, IDs and wallet balances here are invented demo data. In production this
lookup is the BIS / TMS beneficiary search (by PM-JAY ID, mobile or ABHA) with
Aadhaar biometric or OTP verification, which ClaimVoice does not have access to.
"""
from __future__ import annotations

import difflib

CARDS = [
    {"card_id": "PMJAY-TS-7781-0042", "name": "Laxmi Devi", "age": 54, "sex": "F", "family_id": "TS-FAM-220931", "abha": "91-4421-7781-0042",
     "mobile": "98xxxxxx12", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-3321-7710", "name": "Syed Imran", "age": 61, "sex": "M", "family_id": "TS-FAM-118204", "abha": "91-2290-3321-7710",
     "mobile": "99xxxxxx40", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 412000},
    {"card_id": "PMJAY-TS-1180-2290", "name": "Kavitha Reddy", "age": 29, "sex": "F", "family_id": "TS-FAM-330911", "abha": "91-1180-2290-5512",
     "mobile": "97xxxxxx88", "state": "Telangana", "district": "Rangareddy", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-5521-8812", "name": "Venkat Rao", "age": 70, "sex": "M", "family_id": "TS-FAM-071122", "abha": "91-5521-8812-0901",
     "mobile": "96xxxxxx03", "state": "Telangana", "district": "Medchal", "active": True, "wallet": 465000},
    {"card_id": "PMJAY-TS-6610-4432", "name": "Padma Kumari", "age": 46, "sex": "F", "family_id": "TS-FAM-554210", "abha": "91-6610-4432-2280",
     "mobile": "95xxxxxx61", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 468900},
    {"card_id": "PMJAY-TS-9902-1175", "name": "Mohammed Rafi", "age": 58, "sex": "M", "family_id": "TS-FAM-610073", "abha": "91-9902-1175-6634",
     "mobile": "94xxxxxx27", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 487000},
    {"card_id": "PMJAY-TS-4407-3390", "name": "Suresh Babu", "age": 33, "sex": "M", "family_id": "TS-FAM-882145", "abha": "91-4407-3390-1102",
     "mobile": "93xxxxxx55", "state": "Telangana", "district": "Sangareddy", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-2208-6671", "name": "Ramulu Goud", "age": 50, "sex": "M", "family_id": "TS-FAM-447120", "abha": "91-2208-6671-3019",
     "mobile": "92xxxxxx19", "state": "Telangana", "district": "Nalgonda", "active": True, "wallet": 500000},
    # extra demo beneficiaries (used by the gap audit and for registering new patients)
    {"card_id": "PMJAY-TS-9000-0001", "name": "Anita Verma", "age": 38, "sex": "F", "family_id": "TS-FAM-90001", "abha": "91-9000-0001-1000",
     "mobile": "91xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0002", "name": "Bhaskar Naidu", "age": 62, "sex": "M", "family_id": "TS-FAM-90002", "abha": "91-9000-0002-1000",
     "mobile": "92xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0003", "name": "Chandrika Rao", "age": 44, "sex": "F", "family_id": "TS-FAM-90003", "abha": "91-9000-0003-1000",
     "mobile": "93xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0004", "name": "Devendra Singh", "age": 57, "sex": "M", "family_id": "TS-FAM-90004", "abha": "91-9000-0004-1000",
     "mobile": "94xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0005", "name": "Esha Fatima", "age": 26, "sex": "F", "family_id": "TS-FAM-90005", "abha": "91-9000-0005-1000",
     "mobile": "95xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0006", "name": "Gopal Krishna", "age": 49, "sex": "M", "family_id": "TS-FAM-90006", "abha": "91-9000-0006-1000",
     "mobile": "96xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0007", "name": "Hema Latha", "age": 35, "sex": "F", "family_id": "TS-FAM-90007", "abha": "91-9000-0007-1000",
     "mobile": "97xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0008", "name": "Imtiaz Ali", "age": 66, "sex": "M", "family_id": "TS-FAM-90008", "abha": "91-9000-0008-1000",
     "mobile": "98xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0009", "name": "Jagan Mohan", "age": 51, "sex": "M", "family_id": "TS-FAM-90009", "abha": "91-9000-0009-1000",
     "mobile": "99xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0010", "name": "Kamala Devi", "age": 59, "sex": "F", "family_id": "TS-FAM-900010", "abha": "91-9000-0010-1000",
     "mobile": "90xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0011", "name": "Lokesh Babu", "age": 42, "sex": "M", "family_id": "TS-FAM-900011", "abha": "91-9000-0011-1000",
     "mobile": "91xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0012", "name": "Manjula Rani", "age": 31, "sex": "F", "family_id": "TS-FAM-900012", "abha": "91-9000-0012-1000",
     "mobile": "92xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0013", "name": "Nirmala Devi", "age": 47, "sex": "F", "family_id": "TS-FAM-900013", "abha": "91-9000-0013-1000",
     "mobile": "93xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0014", "name": "Omkar Reddy", "age": 53, "sex": "M", "family_id": "TS-FAM-900014", "abha": "91-9000-0014-1000",
     "mobile": "94xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0015", "name": "Pallavi Rao", "age": 29, "sex": "F", "family_id": "TS-FAM-900015", "abha": "91-9000-0015-1000",
     "mobile": "95xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-9000-0016", "name": "Qadir Hussain", "age": 61, "sex": "M", "family_id": "TS-FAM-900016", "abha": "91-9000-0016-1000",
     "mobile": "96xxxxxx00", "state": "Telangana", "district": "Hyderabad", "active": True, "wallet": 500000},
    {"card_id": "PMJAY-TS-0001-0000", "name": "Ravi Teja", "age": 41, "sex": "M", "family_id": "TS-FAM-000001", "abha": "",
     "mobile": "90xxxxxx00", "state": "Telangana", "district": "Warangal", "active": False, "wallet": 0},
]


def find(card_id: str) -> dict | None:
    c = (card_id or "").strip().upper()
    return next((x for x in CARDS if x["card_id"] == c or x["abha"] == card_id.strip()), None)


def search(q: str) -> list[dict]:
    q = (q or "").strip().lower()
    if not q:
        return CARDS
    out = [x for x in CARDS if q in x["card_id"].lower() or q in x["name"].lower() or q in x["abha"] or q in x["mobile"]]
    if not out:
        names = {x["name"].lower(): x for x in CARDS}
        out = [names[n] for n in difflib.get_close_matches(q, names, n=3, cutoff=0.6)]
    return out
