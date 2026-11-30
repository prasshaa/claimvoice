"""Seed data and the demo insurer requirements map.

The requirements map is ILLUSTRATIVE: it encodes what a typical cashless
pre-authorisation needs (clinical findings, supporting investigations,
justification, cost) so the demo can flag gaps. It is not an official checklist
published by PM-JAY, Star Health or HDFC ERGO.
"""

PATIENTS = [
    {"id": "p1", "suspected": "E11.10", "name": "Lakshmi Devi", "age": 54, "sex": "F", "bed": "Ward B / Bed 12",
     "payer": "PM-JAY", "policy": "PMJAY-AP-0042-7781", "complaint": "Vomiting, drowsy, high sugar",
     "doctor": "Dr. Ananya Rao (Medicine)"},
    {"id": "p2", "suspected": "A90", "name": "Ramesh Kumar", "age": 38, "sex": "M", "bed": "Ward A / Bed 4",
     "payer": "Star Health", "policy": "STAR-FHO-2291-0045", "complaint": "Fever 4 days, body ache",
     "doctor": "Dr. Ananya Rao (Medicine)"},
    {"id": "p3", "suspected": "I21.9", "name": "Syed Imran", "age": 61, "sex": "M", "bed": "Emergency / Bay 2",
     "payer": "HDFC Ergo", "policy": "HDFCE-OPT-7710-3321", "complaint": "Chest pain, sweating",
     "doctor": "Dr. K. Srinivas (Cardiology)"},
    {"id": "p4", "suspected": "K35.80", "name": "Kavitha Reddy", "age": 29, "sex": "F", "bed": "Ward C / Bed 7",
     "payer": "PM-JAY", "policy": "PMJAY-TS-1180-2290", "complaint": "Right lower abdominal pain",
     "doctor": "Dr. M. Prasad (Surgery)"},
    {"id": "p5", "suspected": "J18.9", "name": "Venkat Rao", "age": 70, "sex": "M", "bed": "Ward A / Bed 9",
     "payer": "Star Health", "policy": "STAR-SNR-5521-8812", "complaint": "Cough, breathlessness",
     "doctor": "Dr. Ananya Rao (Medicine)"},
]

SAMPLE_DICTATIONS = {
    "p1": ("54 year old female, known diabetic on metaformin for 10 years. Sugar bahut high, GRBS 486, "
           "vomiting since 2 days. BP 100/70, pulse 112, SpO2 97 percent, temperature 98.6. "
           "Diagnosis diabetic ketoacidosis. Plan insulin infusion and IV fluids, needs ICU monitoring for 3 days. "
           "Admit in general ward. Estimated cost 65 thousand."),
    "p2": ("38 year old male, bukhar since 4 days with body pain. NS1 positive, platelets 42000, Hb 14.2. "
           "BP 110/70, pulse 98, temperature 102 F. Diagnosis dengue fever with thrombocytopenia. "
           "Plan IV fluids and platelet monitoring. Requires admission because platelets are falling. "
           "General ward, 4 days, estimate 45000 rupees."),
    "p3": ("61 year old male, seene mein dard since 2 hours with sweating. ECG shows ST elevation, troponin positive. "
           "BP 150/90, pulse 104, SpO2 95. Diagnosis acute myocardial infarction. Plan coronary angiography and PTCA "
           "with stenting. ICU for 2 days, total stay 5 days. Estimated cost 2.5 lakh."),
    "p4": ("29 year old female with pet dard right side since 1 day, vomiting. USG abdomen shows inflamed appendix. "
           "WBC 14500. Temperature 100.4. Diagnosis acute appendicitis. Plan laparoscopic appendectomy. "
           "Semi private room, 3 days, estimate 55000."),
    "p5": ("70 year old male, daggu and saans phoolna since 5 days, jwaram. SpO2 88 percent on room air, "
           "respiratory rate 28, pulse 108. Chest x ray shows right lower lobe consolidation, WBC 16200, CRP 96. "
           "Diagnosis community acquired pneumonia. Plan IV ceftriaxone, oxygen support. HDU for 2 days then ward, "
           "total 6 days. Estimated 80 thousand."),
}

SUSPECTED_LABELS = {"E11.10": "Suspected DKA", "A90": "Suspected dengue", "I21.9": "Suspected heart attack (MI)",
                    "K35.80": "Suspected appendicitis", "J18.9": "Suspected pneumonia"}

# Stage 2 demo: a typical insurer / TPA query per patient (illustrative)
SAMPLE_QUERIES = {
    "p1": "Query from PM-JAY reviewer: Please justify ICU admission and share the ketone report.",
    "p2": "Query from TPA: Share serial platelet counts and justify admission for dengue.",
    "p3": "Enhancement review: Justify the ICU stay and the PTCA estimate; attach ECG and troponin.",
    "p4": "Query from PM-JAY reviewer: Attach the USG report and confirm the planned procedure.",
    "p5": "Query from TPA: Justify the HDU stay; share SpO2 on room air and the chest X-ray finding.",
}
QUERY_REPLY_SAMPLES = {
    "p1": ("ICU needed because patient was drowsy with GRBS 486 and urine ketones positive, on insulin infusion "
           "needing hourly sugar monitoring. Ketone report attached. Requesting 2 more days, revised estimate 85 thousand."),
}

DISCHARGE_SAMPLES = {
    "p1": ("Patient improved, sugar controlled, ketones negative. Treated with insulin infusion and IV fluids, "
           "shifted to subcutaneous insulin. Discharge on insulin glargine 14 units at night and metformin 500 twice daily. "
           "Follow up after 1 week in medicine OPD with sugar chart."),
}

# Base requirements every payer in the demo asks for on a pre-auth.
BASE_REQUIRED = ["diagnosis", "vitals", "procedure", "room_type", "los_days", "estimated_cost", "justification"]

PAYER_RULES = {
    "PM-JAY": {
        "label": "PM-JAY (Ayushman Bharat)",
        "required": BASE_REQUIRED + [],
        "notes": "Package-based. Desk maps diagnosis to the PM-JAY package on the scheme portal; supporting investigation reports are mandatory uploads.",
    },
    "Star Health": {
        "label": "Star Health (via insurer / TPA desk)",
        "required": BASE_REQUIRED + ["icd10", "history"],
        "notes": "Asks for ICD-10 code, duration of illness and relevant past history (e.g. diabetes since when).",
    },
    "HDFC Ergo": {
        "label": "HDFC ERGO (via insurer / TPA desk)",
        "required": BASE_REQUIRED + ["icd10", "history"],
        "notes": "Asks for ICD-10 code, past history and line of treatment with planned procedure.",
    },
}

# Diagnosis-specific supporting evidence the demo checks for.
DIAGNOSIS_EVIDENCE = {
    "E11.10": [("labs.blood_sugar", "Blood sugar value (GRBS/RBS)"), ("labs.ketones", "Urine/serum ketones result")],
    "A91": [("labs.platelets", "Platelet count"), ("labs.ns1", "Dengue NS1 / IgM result")],
    "A90": [("labs.platelets", "Platelet count"), ("labs.ns1", "Dengue NS1 / IgM result")],
    "I21.9": [("labs.ecg", "ECG finding"), ("labs.troponin", "Troponin result")],
    "K35.80": [("labs.usg", "USG abdomen finding"), ("labs.wbc", "WBC / TLC count")],
    "J18.9": [("labs.xray", "Chest X-ray finding"), ("vitals.spo2", "SpO2 on room air")],
    "A01.00": [("labs.widal", "Typhoid test (Widal / culture)")],
    "B54": [("labs.malaria", "Malaria test result")],
    "A09": [("vitals.bp", "BP (dehydration)")],
}

FIELD_LABELS = {
    "diagnosis": "Provisional diagnosis",
    "icd10": "ICD-10 code",
    "vitals": "Vitals (BP, pulse, SpO2, temp)",
    "labs": "Key investigations",
    "procedure": "Planned procedure / line of treatment",
    "room_type": "Room type",
    "los_days": "Expected length of stay",
    "estimated_cost": "Estimated cost",
    "justification": "Medical necessity justification",
    "history": "Duration of illness / past history",
    "medications": "Medications mentioned",
}
