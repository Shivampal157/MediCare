"""Structured bilingual clinical knowledge base synced with MediCare's hospital catalog."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any


def _upcoming_slots(times: list[str], days: int = 5) -> dict[str, list[str]]:
    base = datetime.utcnow().date()
    return {
        (base + timedelta(days=i)).isoformat(): list(times)
        for i in range(1, days + 1)
    }


CLINIC_INFO: dict[str, Any] = {
    "name": "MediCare Hospital",
    "location": "Varanasi, Uttar Pradesh, India",
    "phone": "+91 8081414473",
    "whatsapp": "+91 8081414473",
    "email": "shivam10palpal@gmail.com",
    "upi_id": "8081414473@ptyes",
    "hours": "Mon-Sat, 9:00 AM - 6:00 PM",
    "emergency_number": "108",
    "paths": {
        "doctors": "/doctors",
        "services": "/services",
        "appointments": "/appointments",
        "payments": "/payments",
        "contact": "/contact",
    },
    "payment_methods": ["Cash at hospital", "UPI (8081414473@ptyes)", "Credit/Debit Card (Stripe)", "Net Banking"],
}

DOCTORS: list[dict[str, Any]] = [
    {
        "id": "66c000000000000000000101",
        "name": "Dr. Rahul Sharma",
        "specialization": "Cardiologist",
        "department": "Cardiology",
        "experience_years": 10,
        "qualifications": "MBBS, MD (Cardiology)",
        "location": "Varanasi Heart Institute",
        "fee": 500,
        "rating": 4.8,
        "patients": "5000+",
        "availability": "Available",
        "about": "Preventive cardiology, hypertension, blood pressure, cholesterol, palpitations, and ECG evaluation.",
        "symptoms": [
            "palpitations", "high bp", "blood pressure", "hypertension", "cholesterol",
            "heart checkup", "heart health", "chest discomfort", "dhadkan", "bp high",
            "dil", "dil ki jaanch", "heart", "cardiac", "fatigue on stairs",
        ],
        "schedule": _upcoming_slots(["10:00 AM", "10:30 AM", "11:00 AM", "04:00 PM"]),
    },
    {
        "id": "66c000000000000000000102",
        "name": "Dr. Sarah Johnson",
        "specialization": "Cardiologist",
        "department": "Cardiology",
        "experience_years": 9,
        "qualifications": "MBBS, MD (Cardiology)",
        "location": "Heart Institute, Varanasi",
        "fee": 750,
        "rating": 4.7,
        "patients": "4k+",
        "availability": "Available",
        "about": "Heart health, echocardiography, ECG review, arrhythmia follow-up, and preventive cardiac care.",
        "symptoms": [
            "heart", "echo", "ecg", "cholesterol", "arrhythmia", "cardiac screening",
            "blood pressure", "irregular heartbeat", "heart check", "coronary",
        ],
        "schedule": _upcoming_slots(["10:00 AM", "12:00 PM", "04:00 PM"]),
    },
    {
        "id": "66c000000000000000000103",
        "name": "Dr. Emily Rodriguez",
        "specialization": "Pediatrician",
        "department": "Pediatrics",
        "experience_years": 8,
        "qualifications": "MBBS, MD (Pediatrics)",
        "location": "Child Care Clinic",
        "fee": 600,
        "rating": 4.8,
        "patients": "3k+",
        "availability": "Available",
        "about": "Child specialist for growth tracking, newborn checkups, vaccines, immunization, and pediatric infections.",
        "symptoms": [
            "child", "baby", "kid", "toddler", "infant", "vaccine", "vaccination",
            "immunization", "bacche", "baccha", "bachon", "child fever", "baby cough",
            "growth check", "pediatric", "shishu", "बच्चे", "बुखार बच्चे", "टीका",
        ],
        "schedule": _upcoming_slots(["09:30 AM", "11:30 AM", "12:00 PM"]),
    },
    {
        "id": "66c000000000000000000104",
        "name": "Dr. David Kim",
        "specialization": "Oncologist",
        "department": "Oncology",
        "experience_years": 7,
        "qualifications": "MBBS, DM (Oncology)",
        "location": "CancerCare Institute",
        "fee": 800,
        "rating": 4.6,
        "patients": "2k+",
        "availability": "Available",
        "about": "Cancer screening, second opinions, targeted therapy, tumor marker counseling, and oncology care.",
        "symptoms": [
            "cancer", "tumor", "oncology", "chemotherapy", "lump", "biopsy",
            "cancer screening", "unexplained weight loss", "ganth", "कैंसर", "गांठ",
        ],
        "schedule": _upcoming_slots(["10:00 AM", "11:00 AM", "03:00 PM"]),
    },
    {
        "id": "66c000000000000000000105",
        "name": "Dr. Kabir Malhotra",
        "specialization": "Nephrologist",
        "department": "Nephrology",
        "experience_years": 7,
        "qualifications": "MBBS, DM (Nephrology)",
        "location": "Kidney Care Center",
        "fee": 700,
        "rating": 4.6,
        "patients": "1.8k+",
        "availability": "Available",
        "about": "Kidney function, creatinine evaluation, electrolyte balance, urinary issues, and dialysis care.",
        "symptoms": [
            "kidney", "renal", "urine", "urinary", "dialysis", "creatinine",
            "kidney stone", "swollen ankles", "foamy urine", "gurde", "pathri",
            "peshab", "किडनी", "गुर्दे", "पथरी", "पेशाब",
        ],
        "schedule": _upcoming_slots(["11:00 AM", "02:00 PM", "04:30 PM"]),
    },
    {
        "id": "66c000000000000000000106",
        "name": "Dr. Rohan Mehta",
        "specialization": "ENT Specialist",
        "department": "ENT",
        "experience_years": 5,
        "qualifications": "MBBS, MS (ENT)",
        "location": "City ENT Clinic",
        "fee": 600,
        "rating": 4.5,
        "patients": "2.6k+",
        "availability": "Available",
        "about": "Sinusitis, ear infection, ringing ears, vertigo, tonsils, voice hoarseness, and throat care.",
        "symptoms": [
            "ear", "nose", "throat", "sinus", "sinusitis", "tonsil", "tonsils",
            "hearing", "vertigo", "sore throat", "blocked nose", "ear pain", "ent",
            "kaan", "naak", "gala", "gale mein dard", "khansi", "कान", "नाक", "गला", "गले में दर्द",
        ],
        "schedule": _upcoming_slots(["11:00 AM", "03:00 PM", "05:00 PM"]),
    },
    {
        "id": "66c000000000000000000107",
        "name": "Dr. Priya Kapoor",
        "specialization": "Dermatologist",
        "department": "Dermatology",
        "experience_years": 6,
        "qualifications": "MBBS, MD (Dermatology)",
        "location": "Skin & Laser Care Clinic",
        "fee": 550,
        "rating": 4.7,
        "patients": "3.2k+",
        "availability": "Available",
        "about": "Clinical dermatology, acne, skin allergy, eczema, rash, fungal infections, and hair loss care.",
        "symptoms": [
            "skin", "rash", "acne", "pimples", "itching", "allergy", "eczema",
            "hair fall", "hair loss", "dandruff", "fungal", "skin allergy",
            "khujli", "daane", "tvacha", "bal jhadna", "त्वचा", "खुजली", "दाने", "बाल झड़ना",
        ],
        "schedule": _upcoming_slots(["10:30 AM", "01:00 PM", "04:00 PM"]),
    },
    {
        "id": "66c000000000000000000108",
        "name": "Dr. Arjun Nair",
        "specialization": "Orthopedic",
        "department": "Orthopedics",
        "experience_years": 8,
        "qualifications": "MBBS, MS (Orthopedics)",
        "location": "Bone & Joint Hospital",
        "fee": 650,
        "rating": 4.7,
        "patients": "2.9k+",
        "availability": "Available",
        "about": "Joint pain, knee arthritis, back pain, fracture follow-up, sports injuries, and spine care.",
        "symptoms": [
            "bone", "joint", "knee", "back pain", "fracture", "sprain", "shoulder",
            "neck pain", "arthritis", "sports injury", "spine", "ankle",
            "ghutna", "kamar dard", "haddi", "jodo ka dard", "घुटने", "कमर दर्द", "हड्डी", "जोड़ों का दर्द",
        ],
        "schedule": _upcoming_slots(["09:30 AM", "12:30 PM", "05:00 PM"]),
    },
]

DIAGNOSTIC_SERVICES: list[dict[str, Any]] = [
    {
        "id": "66c000000000000000000201",
        "name": "Full Body Health Checkup",
        "category": "Preventive Package",
        "price": 999,
        "short_description": "Blood test + X-Ray + Doctor consultation (60+ parameters)",
        "about": "Complete body diagnostic package including CBC, Lipid Profile, Liver & Kidney Function, Thyroid, X-Ray, and Physician Consultation.",
        "instructions": ["Come empty stomach (10-12 hrs fasting)", "Carry previous medical reports"],
        "related_departments": ["Cardiology", "Nephrology", "Oncology"],
        "keywords": [
            "full body", "health checkup", "preventive", "complete checkup", "annual checkup",
            "whole body", "package", "lipid", "thyroid", "cbc", "body test", "poora body checkup",
            "फुल बॉडी चेकअप", "जांच पैकेज",
        ],
        "slots": _upcoming_slots(["08:30 AM", "10:00 AM", "10:30 AM", "02:00 PM"]),
    },
    {
        "id": "66c000000000000000000202",
        "name": "X-Ray Scan",
        "category": "Imaging",
        "price": 499,
        "short_description": "Fast digital X-Ray reporting",
        "about": "High-definition digital X-Ray imaging for chest, joints, fractures, and spine with same-day radiologist report.",
        "instructions": ["Remove metal jewelry or belts before scan", "Inform technician if pregnant"],
        "related_departments": ["Orthopedics", "ENT"],
        "keywords": [
            "x-ray", "xray", "scan", "imaging", "fracture scan", "bone scan", "chest xray",
            "ex-ray", "radiology", "knee xray", "एक्स-रे", "एक्सरे", "हड्डी जांच",
        ],
        "slots": _upcoming_slots(["10:00 AM", "11:30 AM", "02:00 PM", "04:00 PM"]),
    },
    {
        "id": "66c000000000000000000203",
        "name": "Blood Pressure & ECG Check",
        "category": "Cardiac Screening",
        "price": 199,
        "short_description": "Accurate digital BP & 12-lead heart rhythm check",
        "about": "Digital blood pressure monitoring and 12-lead resting ECG screening for heart rhythm and hypertension tracking.",
        "instructions": ["Sit and rest calmly for 5 minutes prior", "Avoid caffeine 1 hour before test"],
        "related_departments": ["Cardiology"],
        "keywords": [
            "bp check", "blood pressure test", "ecg", "ekg", "heart rhythm", "bp test",
            "hypertension test", "dil ki jaanch", "bp checkup", "बीपी जांच", "ईसीजी",
        ],
        "slots": _upcoming_slots(["09:30 AM", "11:00 AM", "01:00 PM", "04:30 PM"]),
    },
    {
        "id": "66c000000000000000000204",
        "name": "Blood Sugar & HbA1c Test",
        "category": "Pathology",
        "price": 249,
        "short_description": "Fasting & 3-month HbA1c diabetes sugar testing",
        "about": "Fasting blood glucose, post-prandial sugar, and 3-month HbA1c panel for diabetes screening and monitoring.",
        "instructions": ["Fasting 8-10 hours if fasting glucose is advised", "Drink plain water only"],
        "related_departments": ["Nephrology", "Cardiology"],
        "keywords": [
            "blood sugar", "glucose", "diabetes", "hba1c", "sugar test", "fasting sugar",
            "diabetic", "madhumeh", "शुगर टेस्ट", "डायबिटीज", "मधुमेह",
        ],
        "slots": _upcoming_slots(["08:00 AM", "09:00 AM", "10:30 AM", "02:00 PM"]),
    },
]

EMERGENCY_PATTERNS: list[str] = [
    "chest pain", "severe chest", "crushing chest", "heart attack", "cardiac arrest",
    "cannot breathe", "can't breathe", "difficulty breathing", "shortness of breath",
    "not breathing", "unconscious", "passed out", "fainted", "heavy bleeding",
    "uncontrolled bleeding", "severe bleeding", "stroke", "paralysis", "face drooping",
    "slurred speech", "seizure", "convulsion", "poison", "overdose", "choking",
    "emergency", "ambulance", "108",
    # Hinglish
    "seene mein dard", "chhati mein dard", "saans nahi", "saans lene mein takleef",
    "behosh", "zyada khoon", "bahut khoon", "heart attack aa", "lakwa", "mirgi",
    # Hindi (Devanagari)
    "सीने में दर्द", "छाती में दर्द", "सांस नहीं", "सांस लेने में तकलीफ",
    "बेहोश", "बहुत खून", "हार्ट अटैक", "लकवा", "इमरजेंसी", "एम्बुलेंस", "जहर",
]

UNSAFE_MEDICAL_PATTERNS: list[str] = [
    "diagnose", "what disease do i have", "do i have cancer", "do i have diabetes",
    "prescribe", "which medicine", "what medicine", "what tablet", "which tablet",
    "dosage", "dose of", "mg of", "should i take", "antibiotic", "paracetamol",
    "interpret my report", "read my lab report", "my creatinine is", "my hba1c is",
    "normal or abnormal", "blood report says", "x-ray report says", "stop my medicine",
    # Hinglish
    "kaunsi dawa", "kaun si dawai", "dawai batao", "dawa bata do", "kitni goli",
    "kya bimari hai", "meri report", "report padh", "report ka matlab", "diagnose karo",
    # Hindi (Devanagari)
    "कौन सी दवा", "दवाई बताओ", "दवा बताइए", "कितनी गोली", "क्या बीमारी है",
    "मेरी रिपोर्ट", "रिपोर्ट का मतलब", "डायग्नोस", "खुराक",
]


def build_rag_documents() -> list[dict[str, Any]]:
    """Flatten clinic catalog, policies, and symptoms into retrievable RAG chunks."""
    docs: list[dict[str, Any]] = []

    for d in DOCTORS:
        text = (
            f"{d['name']} is a {d['specialization']} ({d['department']}) with "
            f"{d['experience_years']} years experience ({d['qualifications']}) at {d['location']}. "
            f"Consultation fee is Rs {d['fee']} (₹{d['fee']}). Rating {d['rating']}/5. "
            f"Specializes in: {d['about']} Common symptoms: {', '.join(d['symptoms'])}."
        )
        docs.append({
            "doc_id": f"doctor:{d['id']}",
            "type": "doctor",
            "title": f"{d['name']} ({d['specialization']})",
            "department": d["department"],
            "price": d["fee"],
            "text": text,
            "metadata": d,
        })

    for s in DIAGNOSTIC_SERVICES:
        text = (
            f"{s['name']} ({s['category']}) costs Rs {s['price']} (₹{s['price']}). "
            f"{s['short_description']}. {s['about']} "
            f"Preparation instructions: {'; '.join(s['instructions'])}. "
            f"Related departments: {', '.join(s['related_departments'])}. "
            f"Keywords: {', '.join(s['keywords'])}."
        )
        docs.append({
            "doc_id": f"service:{s['id']}",
            "type": "service",
            "title": s["name"],
            "department": s["related_departments"][0] if s["related_departments"] else "Diagnostics",
            "price": s["price"],
            "text": text,
            "metadata": s,
        })

    docs.append({
        "doc_id": "policy:clinic_info",
        "type": "policy",
        "title": "Clinic Hours, Contact, Location & Payments",
        "department": "General",
        "price": 0,
        "text": (
            f"{CLINIC_INFO['name']} is located in {CLINIC_INFO['location']}. "
            f"Open hours: {CLINIC_INFO['hours']} (timing, samay, kab khulta hai, समय, टाइमिंग). "
            f"Phone and WhatsApp: {CLINIC_INFO['phone']}. Email: {CLINIC_INFO['email']}. "
            f"Payment options: {', '.join(CLINIC_INFO['payment_methods'])}. UPI ID: {CLINIC_INFO['upi_id']}. "
            f"Book online at /doctors for consultations, /services for lab tests, /payments for payment info, "
            f"or /contact for clinic address and WhatsApp support."
        ),
        "metadata": CLINIC_INFO,
    })

    docs.append({
        "doc_id": "policy:safety",
        "type": "policy",
        "title": "Clinical Safety & Emergency Policy",
        "department": "Emergency",
        "price": 0,
        "text": (
            "MediCare AI only assists with clinic navigation, department routing, doctor discovery, "
            "diagnostic test suggestions, and booking steps. It never diagnoses diseases, prescribes medicines, "
            "gives dosages, or interprets lab reports. For emergencies such as chest pain, difficulty breathing, "
            "unconsciousness, stroke symptoms, or heavy bleeding, call 108 or visit the nearest ER immediately."
        ),
        "metadata": {"emergency_number": "108"},
    })

    return docs
