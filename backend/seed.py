"""
Create FAKE demo data so you can try AfyaScribe without typing real patients.

    python seed.py            # adds demo users + 50 fake Kenyan patients with visit history
    python seed.py --reset    # DELETES the database first, then seeds again

Everything here is invented with Python Faker (en_KE locale). No real people.

Demo logins (password for all: demo1234):
    dr.wanjiku    Doctor
    dr.otieno     Doctor
    nurse.akinyi  Nurse
    pharm.mutua   Pharmacist
    admin         Administrator
"""
import random
import sys
from datetime import datetime, timedelta, timezone

from faker import Faker

from afyascribe import config, db, extras, grounding, offline_engine, triage
from afyascribe.auth import create_user
from afyascribe.db import dumps
from afyascribe.templates_lib import seed_builtin_templates

PASSWORD = "demo1234"
N_PATIENTS = 50

COUNTIES = ["Nairobi", "Kiambu", "Kisumu", "Kakamega", "Nakuru", "Mombasa", "Machakos", "Nyeri", "Murang'a",
            "Bungoma", "Siaya", "Homa Bay", "Uasin Gishu", "Kajiado", "Meru", "Vihiga", "Busia", "Kilifi"]

# Each scenario: a realistic mixed-language consultation + the approved note.
SCENARIOS = [
    {
        "transcript": "[Clinician] Habari, karibu. Unajisikiaje leo?\n[Patient] Daktari, nina homa siku tatu. Kichwa inauma na mwili inauma.\n"
                      "[Clinician] Any vomiting?\n[Patient] Hapana, lakini nasikia baridi usiku.\n"
                      "[Clinician] Temperature is 38.5. The malaria RDT is positive.\n"
                      "[Clinician] I will give you artemether-lumefantrine 20/120 mg, 4 tablets twice daily for 3 days, and paracetamol 1 g three times a day for 3 days. "
                      "Come back in 3 days if the fever does not go away.",
        "note": {
            "Subjective": "C/o fever x 3/7 (\"nina homa siku tatu\")\nHeadache (\"kichwa inauma\")\nGeneralised body aches (\"mwili inauma\")\nNight chills; no vomiting",
            "Objective": "Temp 38.5 °C\nMalaria RDT: positive",
            "Assessment": "Uncomplicated malaria",
            "Plan": "Artemether-lumefantrine 20/120 mg 4 tabs PO BD x 3 days\nParacetamol 1 g PO TDS x 3 days\nFollow up in 3 days if fever persists",
        },
        "rx": "Artemether-lumefantrine 20/120 mg 4 tabs PO BD x 3 days\nParacetamol 1 g PO TDS x 3 days",
        "icd": "B54, R50.9",
        "summary_lang": "Kiswahili",
        "summary": "Tulichopata: Una malaria. Kipimo cha malaria kilionyesha una malaria.\n\nDawa zako:\n- Artemether-lumefantrine: vidonge 4, mara mbili kwa siku, kwa siku 3.\n- Paracetamol 1 g: mara tatu kwa siku, kwa siku 3.\n\nRudi hospitali MARA MOJA ukiona: kutapika kila kitu, kuchanganyikiwa, degedege, au kupumua kwa shida.\n\nKama homa haijaisha baada ya siku 3, rudi hospitali.",
        "task": ("Follow up malaria review", 3),
    },
    {
        "transcript": "[Clinician] Good morning, what brings you in?\n[Patient] Nina kikohozi wiki moja, na mafua.\n[Clinician] Any difficulty breathing or chest pain?\n"
                      "[Patient] No, ni kikohozi tu.\n[Clinician] Temperature 37.2. Chest is clear on auscultation.\n"
                      "[Clinician] This looks like an upper respiratory infection. Take paracetamol 1 g three times a day for 3 days, drink plenty of fluids. "
                      "Come back if you have difficulty breathing.",
        "note": {
            "Subjective": "C/o cough x 1/52 (\"nina kikohozi wiki moja\")\nRunny nose (\"mafua\")\nNo difficulty breathing, no chest pain",
            "Objective": "Temp 37.2 °C\nChest clear on auscultation",
            "Assessment": "Acute upper respiratory tract infection",
            "Plan": "Paracetamol 1 g PO TDS x 3 days\nPlenty of oral fluids\nReturn if difficulty breathing",
        },
        "rx": "Paracetamol 1 g PO TDS x 3 days",
        "icd": "J06.9",
        "summary_lang": "English",
        "summary": "What we found: You have a cold that affects your nose and throat.\n\nYour medicines:\n- Paracetamol 1 g, three times a day, for 3 days.\n\nAt home: Drink plenty of water and rest.\n\nCome back to hospital immediately if: you struggle to breathe or have chest pain.",
        "task": None,
    },
    {
        "transcript": "[Patient] Tumbo inauma, naharisha siku mbili, na nimetapika mara tatu.\n[Clinician] Is there blood in the stool?\n[Patient] Hapana.\n"
                      "[Clinician] Pulse 96. Mild dehydration, abdomen soft, mild tenderness.\n"
                      "[Clinician] Likely gastroenteritis. Take ORS after every loose stool. We will do a stool test. Come back in 2 days if not better.",
        "note": {
            "Subjective": "Abdominal pain (\"tumbo inauma\")\nDiarrhoea x 2/7 (\"naharisha siku mbili\")\nVomiting x 3 episodes\nNo blood in stool",
            "Objective": "Pulse 96 bpm\nMild dehydration\nAbdomen soft, mild tenderness",
            "Assessment": "Acute gastroenteritis",
            "Plan": "ORS after every loose stool\nStool test\nReview in 2 days if no improvement",
        },
        "rx": "ORS sachets - 1 after every loose stool",
        "icd": "A09",
        "summary_lang": "English",
        "summary": "What we found: You have a stomach infection causing diarrhoea and vomiting.\n\nYour medicines:\n- ORS: drink one sachet after every loose stool.\n\nCome back to hospital immediately if: you cannot drink, you see blood in the stool, or you feel very weak.\n\nYour next visit: in 2 days if you are not better.",
        "task": ("Check stool test result", 2),
    },
    {
        "transcript": "[Clinician] How have you been with the blood pressure tablets?\n[Patient] Nimekuwa nikitumia amlodipine 5 mg kila siku. Kichwa inauma kidogo asubuhi.\n"
                      "[Clinician] Blood pressure today is 150/95.\n[Clinician] We will increase amlodipine to 10 mg once daily. Reduce salt. Review in 2 weeks.",
        "note": {
            "Subjective": "Known hypertensive on amlodipine 5 mg OD\nMild morning headache (\"kichwa inauma kidogo\")",
            "Objective": "BP 150/95 mmHg",
            "Assessment": "Hypertension, not at target",
            "Plan": "Amlodipine 10 mg PO OD\nReduce salt intake\nReview in 2 weeks",
        },
        "rx": "Amlodipine 10 mg PO OD x 30 days",
        "icd": "I10",
        "summary_lang": "English",
        "summary": "What we found: Your blood pressure is still high.\n\nYour medicines:\n- Amlodipine: now 10 mg once a day (increased from 5 mg).\n\nAt home: Use less salt.\n\nCome back immediately if: severe headache, chest pain, weakness of one side of the body.\n\nYour next visit: in 2 weeks.",
        "task": ("BP review", 14),
    },
    {
        "transcript": "[Clinician] Are you taking the metformin?\n[Patient] Ndiyo, 500 mg twice a day. Lakini nimechoka sana siku hizi.\n"
                      "[Clinician] Random blood sugar is 12.4 mmol/L.\n[Clinician] Continue metformin 500 mg twice daily. We will order HbA1c. Come back in 1 month with the result.",
        "note": {
            "Subjective": "Known T2DM on metformin 500 mg BD\nFatigue (\"nimechoka sana\")",
            "Objective": "RBS 12.4 mmol/L",
            "Assessment": "Type 2 diabetes mellitus, suboptimal control",
            "Plan": "Continue metformin 500 mg PO BD\nOrder HbA1c\nReview in 1 month with results",
        },
        "rx": "Metformin 500 mg PO BD x 30 days",
        "icd": "E11.9",
        "summary_lang": "English",
        "summary": "What we found: Your blood sugar is higher than it should be.\n\nYour medicines:\n- Metformin 500 mg, two times a day (no change).\n\nCome back immediately if: you feel confused, very thirsty, or faint.\n\nYour next visit: in 1 month, bring your HbA1c result.",
        "task": ("Order HbA1c and review result", 30),
    },
    {
        "transcript": "[Patient] Mkojo unauma, siku tatu sasa. Naenda choo mara nyingi.\n[Clinician] Any fever or back pain?\n[Patient] Hakuna homa.\n"
                      "[Clinician] Urinalysis shows nitrites positive. Likely urinary tract infection. "
                      "Take nitrofurantoin 100 mg twice daily for 5 days, drink plenty of water.",
        "note": {
            "Subjective": "Dysuria x 3/7 (\"mkojo unauma\")\nUrinary frequency\nNo fever",
            "Objective": "Urinalysis: nitrites positive",
            "Assessment": "Urinary tract infection",
            "Plan": "Nitrofurantoin 100 mg PO BD x 5 days\nIncrease oral fluids",
        },
        "rx": "Nitrofurantoin 100 mg PO BD x 5 days",
        "icd": "N39.0",
        "summary_lang": "Kiswahili",
        "summary": "Tulichopata: Una maambukizi kwenye njia ya mkojo.\n\nDawa zako:\n- Nitrofurantoin 100 mg: mara mbili kwa siku, kwa siku 5.\n\nNyumbani: Kunywa maji mengi.\n\nRudi hospitali MARA MOJA ukiona: homa, maumivu ya mgongo, au damu kwenye mkojo.",
        "task": None,
    },
    {
        "transcript": "[Patient] Nina homa wiki moja na tumbo inauma.\n[Clinician] Have you been drinking untreated water?\n[Patient] Labda, sijui.\n"
                      "[Clinician] Temperature 38.9. Abdomen mildly tender.\n[Clinician] We need a stool antigen test and blood culture before treatment. "
                      "Paracetamol 1 g three times a day for now. Come back tomorrow with results.",
        "note": {
            "Subjective": "Fever x 1/52 (\"nina homa wiki moja\")\nAbdominal pain (\"tumbo inauma\")\nPossible untreated water exposure (unsure)",
            "Objective": "Temp 38.9 °C\nAbdomen mildly tender",
            "Assessment": "Fever with abdominal pain - typhoid to be excluded",
            "Plan": "Stool antigen test\nBlood culture\nParacetamol 1 g PO TDS\nReview tomorrow with results",
        },
        "rx": "Paracetamol 1 g PO TDS x 3 days",
        "icd": "R50.9, R10.4",
        "summary_lang": "English",
        "summary": "What we found: You have a fever and stomach pain. We are testing for typhoid.\n\nYour medicines:\n- Paracetamol 1 g, three times a day.\n\nCome back to hospital immediately if: very bad stomach pain, vomiting everything, or confusion.\n\nYour next visit: tomorrow, with your test results.",
        "task": ("Review typhoid test results", 1),
    },
    {
        "transcript": "[Companion] Mtoto ana kikohozi siku nne na anapumua haraka.\n[Clinician] Is the child able to drink and breastfeed?\n[Companion] Ndiyo, anakunywa.\n"
                      "[Clinician] Weight 14 kg. Respiratory rate 48. Temperature 38.2. Chest indrawing absent.\n"
                      "[Clinician] This is pneumonia. Amoxicillin 250 mg dispersible, 2 tablets twice daily for 5 days. Review in 2 days.",
        "note": {
            "Subjective": "Cough x 4/7 (\"mtoto ana kikohozi siku nne\") - per mother\nFast breathing\nAble to drink and breastfeed",
            "Objective": "Weight 14 kg\nRR 48/min\nTemp 38.2 °C\nNo chest indrawing",
            "Assessment": "Pneumonia (no danger signs)",
            "Plan": "Amoxicillin DT 250 mg 2 tabs PO BD x 5 days (wt 14 kg)\nReview in 2 days",
        },
        "rx": "Amoxicillin DT 250 mg 2 tabs PO BD x 5 days (wt 14 kg)",
        "icd": "J18.9",
        "summary_lang": "Kiswahili",
        "summary": "Tulichopata: Mtoto ana nimonia (maambukizi ya kifua).\n\nDawa:\n- Amoxicillin vidonge 2, mara mbili kwa siku, kwa siku 5. Mpe zote hata akipata nafuu.\n\nRudi hospitali MARA MOJA ukiona: hawezi kunywa, anatapika kila kitu, degedege, au kupumua kwa shida sana.\n\nRudi baada ya siku 2.",
        "task": ("Paediatric pneumonia review", 2),
    },
    {
        "transcript": "[Patient] Mgongo inauma tangu jana, nilibeba mzigo mzito.\n[Clinician] Any numbness or weakness in the legs?\n[Patient] Hapana.\n"
                      "[Clinician] Tenderness over the lower back, straight leg raise negative.\n"
                      "[Clinician] Mechanical low back pain. Ibuprofen 400 mg three times a day after food for 5 days. Avoid heavy lifting.",
        "note": {
            "Subjective": "Low back pain since yesterday (\"mgongo inauma tangu jana\") after lifting heavy load\nNo leg numbness or weakness",
            "Objective": "Lumbar tenderness\nSLR negative",
            "Assessment": "Mechanical low back pain",
            "Plan": "Ibuprofen 400 mg PO TDS after food x 5 days\nAvoid heavy lifting",
        },
        "rx": "Ibuprofen 400 mg PO TDS after food x 5 days",
        "icd": "M54.5",
        "summary_lang": "English",
        "summary": "What we found: You strained your lower back.\n\nYour medicines:\n- Ibuprofen 400 mg, three times a day after food, for 5 days.\n\nAt home: Do not lift heavy things.\n\nCome back immediately if: your legs become weak or numb, or you cannot control urine.",
        "task": None,
    },
    {
        "transcript": "[Patient] Nina upele mwili mzima na kuwashwa sana tangu juzi.\n[Clinician] Did you start any new medicine or food?\n[Patient] Nilikula samaki.\n"
                      "[Clinician] Urticarial rash on the trunk and arms, no lip swelling, breathing normal.\n"
                      "[Clinician] Allergic urticaria. Cetirizine 10 mg once daily for 5 days. Avoid that fish.",
        "note": {
            "Subjective": "Generalised itchy rash x 2/7 (\"nina upele... kuwashwa\")\nAte fish before onset",
            "Objective": "Urticarial rash on trunk and arms\nNo lip swelling, breathing normal",
            "Assessment": "Acute allergic urticaria",
            "Plan": "Cetirizine 10 mg PO OD x 5 days\nAvoid the suspected fish",
        },
        "rx": "Cetirizine 10 mg PO OD x 5 days",
        "icd": "L50.0",
        "summary_lang": "English",
        "summary": "What we found: You have an allergic skin rash, probably from the fish.\n\nYour medicines:\n- Cetirizine 10 mg, once a day, for 5 days.\n\nCome back to hospital immediately if: your lips or face swell, or you struggle to breathe.",
        "task": None,
    },
]

SCENARIOS += [
    {   # RED - chest pain, urgent referral
        "transcript": "[Patient] Daktari, nina chest pain tangu asubuhi, inaenda kwa mkono wa kushoto. Nimetoka jasho sana.\n"
                      "[Clinician] Pulse 112, BP 160/100. ECG shows ST changes.\n"
                      "[Clinician] Give aspirin 300 mg chewed now. Refer to emergency department immediately.",
        "note": {
            "Subjective": "Chest pain since morning (\"chest pain tangu asubuhi\") radiating to left arm\nProfuse sweating",
            "Objective": "Pulse 112 bpm\nBP 160/100 mmHg\nECG: ST changes",
            "Assessment": "Suspected acute coronary syndrome",
            "Plan": "Aspirin 300 mg PO chewed stat\nUrgent referral to emergency department",
        },
        "rx": "Aspirin 300 mg PO chewed stat",
        "icd": "I20.9, R07.4",
        "summary_lang": "English",
        "summary": "What we found: Your chest pain may be from your heart. You need emergency care now.\n\nYour medicines:\n- Aspirin 300 mg, chewed once now.\n\nGo to the emergency department immediately.",
        "task": ("Confirm emergency referral arrived", 1),
    },
    {   # RED - child with convulsions
        "transcript": "[Companion] Mtoto ana homa kali na ana degedege mara mbili leo.\n[Clinician] Temperature 39.8. Child is drowsy.\n"
                      "[Clinician] Give rectal diazepam now and paracetamol. Refer urgently to the paediatric ward.",
        "note": {
            "Subjective": "High fever (\"homa kali\") - per mother\nConvulsions x 2 today (\"degedege\")",
            "Objective": "Temp 39.8 °C\nDrowsy",
            "Assessment": "Febrile convulsions - severe illness, rule out cerebral malaria / meningitis",
            "Plan": "Rectal diazepam stat\nParacetamol [dose not stated]\nUrgent referral to paediatric ward",
        },
        "rx": "Diazepam rectal stat\nParacetamol [dose not stated]",
        "icd": "R56.9, R50.9",
        "summary_lang": "Kiswahili",
        "summary": "Tulichopata: Mtoto ana homa kali na degedege. Anahitaji kulazwa haraka.\n\nNenda wodi ya watoto SASA.",
        "task": ("Follow up on paediatric admission", 1),
    },
    {   # YELLOW - pregnant woman with high fever
        "transcript": "[Patient] Nina mimba ya miezi sita, na nina homa kali tangu jana.\n[Clinician] Temperature 39.2. Fetal heart rate normal.\n"
                      "[Clinician] Malaria RDT positive. Give artemether-lumefantrine 4 tablets twice daily for 3 days. Review in 2 days.",
        "note": {
            "Subjective": "Pregnant, ~24 weeks (\"nina mimba ya miezi sita\")\nHigh fever since yesterday (\"homa kali\")",
            "Objective": "Temp 39.2 °C\nFetal heart rate normal\nMalaria RDT: positive",
            "Assessment": "Uncomplicated malaria in pregnancy (2nd trimester)",
            "Plan": "Artemether-lumefantrine 20/120 mg 4 tabs PO BD x 3 days\nReview in 2 days",
        },
        "rx": "Artemether-lumefantrine 20/120 mg 4 tabs PO BD x 3 days",
        "icd": "B54",
        "summary_lang": "Kiswahili",
        "summary": "Tulichopata: Una malaria. Mtoto tumboni yuko salama.\n\nDawa: Artemether-lumefantrine vidonge 4, mara mbili kwa siku, siku 3.\n\nRudi MARA MOJA ukitoka damu au mtoto akiacha kucheza tumboni.",
        "task": ("ANC malaria review", 2),
    },
]

# Raw (messy) transcripts for UNCONFIRMED drafts - shows the pipeline + red/yellow flags.
DRAFT_TRANSCRIPTS = [
    "Doctor: um karibu, unaumwa na nini?\nPatient: uh daktari nina homa na kichwa inauma siku tatu, na mwili inauma.\n"
    "Doctor: temperature is 38.5. Patient thinks its malaria. We will do BS for MPS.\n"
    "Patient: na pia [Unclear - Please Check: \"nyakwar\"] inauma.\nDoctor: give paracetamol and come back with the results.",
    "Doctor: what is the problem today?\nPatient: nina kikohozi wiki mbili, na nimechoka.\n"
    "Doctor: any night sweats or weight loss?\nPatient: eeh, jasho usiku.\nDoctor: we will do sputum test for TB and a chest x-ray. Follow up in 3 days.",
]


def iso(dt):
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def kenyan_phone():
    return random.choice(["+2547", "07"]) + "".join(random.choices("0123456789", k=8))


def main():
    if "--reset" in sys.argv and config.DB_PATH.exists():
        config.DB_PATH.unlink()
        for extra in ("-wal", "-shm"):
            p = config.DB_PATH.with_name(config.DB_PATH.name + extra)
            if p.exists():
                p.unlink()
        print("Old database deleted.")
    db.init_db()
    conn = db.connect()
    seed_builtin_templates(conn)
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        print("Database already has users - skipping. Use  python seed.py --reset  to start fresh.")
        return

    random.seed(42)
    Faker.seed(42)
    fake = Faker("en_KE")

    users = {
        "admin": create_user(conn, "admin", PASSWORD, "System Administrator", "admin", "admin@afyascribe.local"),
        "dr.wanjiku": create_user(conn, "dr.wanjiku", PASSWORD, "Dr. Grace Wanjiku", "doctor", "dr.wanjiku@afyascribe.local"),
        "dr.otieno": create_user(conn, "dr.otieno", PASSWORD, "Dr. Brian Otieno", "doctor", "dr.otieno@afyascribe.local"),
        "nurse.akinyi": create_user(conn, "nurse.akinyi", PASSWORD, "Nurse Mercy Akinyi", "nurse", "nurse.akinyi@afyascribe.local"),
        "pharm.mutua": create_user(conn, "pharm.mutua", PASSWORD, "Pharm. Daniel Mutua", "pharmacist", "pharm.mutua@afyascribe.local"),
    }
    doctors = [users["dr.wanjiku"], users["dr.otieno"]]
    soap_tpl = conn.execute("SELECT id FROM templates WHERE user_id IS NULL ORDER BY id LIMIT 1").fetchone()[0]
    now = datetime.now(timezone.utc)

    patient_ids = []
    for i in range(N_PATIENTS):
        sex = random.choice(["Female", "Male"])
        first = fake.first_name_female() if sex == "Female" else fake.first_name_male()
        name = f"{first} {fake.last_name()} {fake.last_name()}" if random.random() < 0.4 else f"{first} {fake.last_name()}"
        dob = fake.date_of_birth(minimum_age=1, maximum_age=85)
        adult = (now.date() - dob).days > 18 * 365
        cur = conn.execute(
            "INSERT INTO patients (patient_code, full_name, national_id, dob, sex, phone, county, allergies, created_by, created_at, qr_token) "
            "VALUES ('TEMP', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (name, str(random.randint(10_000_000, 39_999_999)) if adult else "", dob.isoformat(), sex, kenyan_phone(),
             random.choice(COUNTIES), random.choices(["NKDA", "Penicillin", "Sulfa drugs", "NKDA"], weights=[8, 1, 1, 8])[0],
             users["nurse.akinyi"], iso(now - timedelta(days=random.randint(200, 600))), extras.new_qr_token()))
        pid = cur.lastrowid
        conn.execute("UPDATE patients SET patient_code = ? WHERE id = ?", (f"AFY-{pid:06d}", pid))
        patient_ids.append(pid)

    # ---- past approved visits (1-3 each)
    n_visits = 0
    for idx, pid in enumerate(patient_ids):
        for visit_no in range(random.randint(1, 3)):
            sc = random.choice(SCENARIOS)
            doc = random.choice(doctors)
            created = now - timedelta(days=random.randint(3, 540), hours=random.randint(0, 8))
            if 16 <= idx < 44 and visit_no == 0:
                # visits spread over the last 6 days -> weekly bar chart + open tasks in the demo
                created = now - timedelta(days=random.randint(1, 6), hours=random.randint(0, 6))
            if idx < 16 and visit_no == 0:
                # ~16 visits TODAY (local time) -> analytics dashboard + pending prescriptions
                local_midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
                window = max(60, int((datetime.now().astimezone() - local_midnight).total_seconds()) - 60)
                created = (local_midnight + timedelta(seconds=random.randint(0, window))).astimezone(timezone.utc)
            visit_minutes = random.randint(6, 18)
            started = created - timedelta(minutes=visit_minutes)
            tri = triage.assess(sc["transcript"])
            sections = [{"title": k, "content": v} for k, v in sc["note"].items()]
            audit = grounding.merge_audit(grounding.split_note_lines(sections), {}, sc["transcript"])
            audit["summary"] = "Approved by clinician (demo data)."
            enc = conn.execute(
                "INSERT INTO encounters (patient_id, doctor_id, template_id, status, language, note_language, raw_transcript, "
                "clean_transcript, draft_note_json, final_note_json, audit_json, prescription_text, icd_codes, patient_summary, "
                "billing_json, pipeline_engine, created_at, generated_at, approved_at, started_at, triage_level, triage_json) "
                "VALUES (?, ?, ?, 'approved', 'Mixed (English/Swahili/Sheng)', 'English', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'demo', ?, ?, ?, ?, ?, ?)",
                (pid, doc, soap_tpl, sc["transcript"], sc["transcript"], dumps(sections), dumps(sections), dumps(audit),
                 sc["rx"], sc["icd"], sc["summary"],
                 dumps({"icd10": [{"code": c.strip(), "description": extras.ICD_NAMES.get(c.strip(), ""), "justification": "Demo data",
                                   "transcript_evidence": ""} for c in sc["icd"].split(",")], "cpt": []}),
                 iso(created), iso(created + timedelta(minutes=1)), iso(created + timedelta(minutes=2)),
                 iso(started), tri["level"], dumps(tri))).lastrowid
            recent = (now - created).days < 3
            conn.execute("INSERT INTO prescriptions (encounter_id, patient_id, doctor_id, items_text, status, created_at, "
                         "dispensed_at, dispensed_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (enc, pid, doc, sc["rx"], "pending" if recent else "dispensed", iso(created + timedelta(minutes=9)),
                          None if recent else iso(created + timedelta(minutes=30)), None if recent else users["pharm.mutua"]))
            if sc["task"] and (now - created).days < 45:
                title, days = sc["task"]
                due = (created + timedelta(days=days)).date().isoformat()
                conn.execute("INSERT INTO tasks (user_id, encounter_id, patient_id, title, category, due_date, done, created_at) "
                             "VALUES (?, ?, ?, ?, 'follow_up', ?, ?, ?)",
                             (doc, enc, pid, title, due, 1 if (now - created).days > days else 0, iso(created)))
            n_visits += 1

    # ---- 2 UNCONFIRMED drafts for Dr. Wanjiku, generated 45 min ago (triggers the 30-min reminder)
    for raw in DRAFT_TRANSCRIPTS:
        pid = random.choice(patient_ids)
        created = now - timedelta(minutes=50)
        clean = offline_engine.clean_transcript(raw)
        facts = offline_engine.extract_facts(clean)
        sections = offline_engine.build_note(facts, [{"title": t} for t in ("Subjective", "Objective", "Assessment", "Plan")])
        # Demo of the guardrail: a line the transcript does NOT support -> shows RED
        for s in sections:
            if s["title"] == "Objective":
                s["content"] = (s["content"].replace("Not documented.", "").strip() +
                                "\nChest clear, BP 120/80 mmHg").strip()
        audit = grounding.merge_audit(grounding.split_note_lines(sections), {}, raw + "\n" + clean)
        audit["summary"] = f"{audit['counts']['unsupported']} unsupported, {audit['counts']['unclear']} unclear (offline audit)."
        audit["engine"] = "offline"
        bill = offline_engine.billing(sections)
        rx = "\n".join(m["name"] + (" " + m["dose"] if m["dose"] else " [dose not stated]")
                       for m in facts["plan"]["medications_prescribed"])
        conn.execute(
            "INSERT INTO encounters (patient_id, doctor_id, template_id, status, language, note_language, raw_transcript, "
            "clean_transcript, facts_json, draft_note_json, final_note_json, billing_json, audit_json, patient_summary, "
            "referral_letter, prescription_text, icd_codes, pipeline_engine, created_at, generated_at) "
            "VALUES (?, ?, ?, 'draft', 'Mixed (English/Swahili/Sheng)', 'English', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'offline', ?, ?)",
            (pid, users["dr.wanjiku"], soap_tpl, raw, clean, dumps(facts), dumps(sections), dumps(sections), dumps(bill),
             dumps(audit), offline_engine.patient_summary(sections, "English"),
             offline_engine.referral_letter(sections, "Dr. Grace Wanjiku", config.APP_NAME), rx,
             ", ".join(c["code"] for c in bill["icd10"]), iso(created), iso(created + timedelta(minutes=5))))

    conn.commit()
    # ---- Module 2: staff, roster and today's sick cases
    from afyascribe.staffing_seed import seed_staffing
    seed_staffing(conn, reset=True)
    n_staff = conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0]
    conn.close()
    print(f"Seeded {len(users)} users, {N_PATIENTS} patients, {n_visits} past visits, {len(DRAFT_TRANSCRIPTS)} unconfirmed drafts.")
    print(f"Module 2: {n_staff} staff + this week's roster + 3 sick cases today (login: manager / demo1234).")
    print(f"Log in with  dr.wanjiku / {PASSWORD}  (or dr.otieno, nurse.akinyi, pharm.mutua, admin)")


if __name__ == "__main__":
    main()
