# AfyaScribe — Matibabu AI Visit Notes

> A local, private AI scribe for Kenyan hospitals. It listens to the doctor–patient
> conversation (English, Swahili, Sheng, with Kikuyu / Luo / Luhya phrases), writes a
> draft note, and checks every line against what was actually said. The doctor confirms
> it as **TRUE** before the patient leaves. Only then does it go to the pharmacist, the
> patient record and the task list.

**AI DRAFT — the doctor must review and approve. AI is not a doctor.**

---

## Credit

AfyaScribe is adapted from **ClinNote AI** by Bilel Guembri —
<https://github.com/Guembri01/clinnote-ai> (MIT License). Thank you!

Parts of ClinNote AI that AfyaScribe reuses or adapts:

| ClinNote AI file | AfyaScribe file | What changed |
|---|---|---|
| `backend/app/utils/medical_vocab.py` | `backend/afyascribe/medical_vocab.py` | Kept. Added Kenyan medicines (Coartem, artesunate, Septrin, TLD…). Removed rules like `na → Na` that broke Swahili ("niko na homa"). |
| `backend/app/utils/specialty_templates.py` | `backend/afyascribe/templates_lib.py` | Section guidance turned into editable templates. Added Paediatrics, ANC and ART templates. |
| `frontend/src/utils/audioUtils.ts` + `hooks/useRecording.ts` | `frontend/js/recorder.js` | Ported from React/TypeScript to plain JavaScript. Records in 12-second segments for the live transcript, plus the full visit for a final, more accurate pass. |
| 5-stage pipeline idea (transcribe → entities → SOAP → codes → accuracy check) | `backend/afyascribe/pipeline.py` | Rebuilt as the AfyaScribe 5-step pipeline, with the exact prompts from the AfyaScribe spec and a line-by-line grounding audit. |
| `PhysicianReviewPanel` / review flow | `frontend/js/pages/review.js` | Rebuilt as the TRUE / FALSE confirmation screen with red/yellow flags. |

### An honest note about the original repo

The AfyaScribe brief describes ClinNote AI as "Tauri + Rust + WASAPI + local Whisper + Firestore".
**The actual repository is different:**

- React/TypeScript frontend
- FastAPI + PostgreSQL + Redis/Celery backend, run with Docker
- **Cloud** Whisper (DeepInfra) for speech-to-text, with OpenAI-compatible calls for notes
- No Tauri, Rust, WASAPI, local Whisper or Firestore

So AfyaScribe keeps the useful ClinNote pieces listed above and **adds what the brief asked for**:

- **Truly offline Whisper**: `faster-whisper` running on your laptop.
- **Local SQLite** instead of a cloud or server database.
- **A Tauri (Rust) desktop window.** On Windows the microphone is captured through WebView2, which uses WASAPI.
- **A simple Flask backend** instead of Docker + Postgres + Redis, which is much easier on a Windows laptop.

---

## What it does

| Feature | Where |
|---|---|
| Login per doctor / nurse / pharmacist / admin; **each doctor sees only their own visits** | Login page, all pages |
| Record (with consent tick-box), upload audio, or paste/type a transcript | Start Visit |
| **Local Whisper** speech-to-text — audio never leaves the computer | `transcription.py` |
| Swahili / Sheng dictionary ("Nina homa", "Kichwa inauma"…). Words Whisper is unsure of become 🟨 **[Unclear - Please Check]**; it never guesses | `dialect.py`, Settings → Language dictionary |
| **Live Draft** panel updates while you talk | Start Visit (right side) |
| **5-step pipeline** with status display: Cleaning → Extracting → Formatting → Secondary → Auditing | Generate Draft Note |
| **Grounded notes**: every line is checked against the transcript; unsupported lines show 🟥 RED | Review page |
| Editable draft · **TRUE (Approve)** / **FALSE (Edit & Fix)** · nothing is sent before approval | Review page |
| After approval: prescription goes to the **Pharmacy Queue**; record saved (Patient ID, date, doctor, SOAP, prescription, ICD-10, summary); **tasks** created from the Plan; **one-click patient letter** | Review page |
| Billing & Coding (ICD-10/CPT), Patient Summary, Referral Letter tabs | Review page |
| **Adaptive refinement**: your edits to AI drafts are saved and used as style examples for your future notes | `note_edits` table, Step 3 |
| Custom templates + **automatic template from an example note** | My Templates |
| **Task Manager** with checkboxes, overdue in red | Task Manager |
| **AI Assistant** that searches your local knowledge base (+ MCP tools) | AI Assistant |
| **MCP Server** connections (enter a URL) | Settings → MCP Servers |
| **Document processing**: photo/PDF of an ID or form auto-fills Name, ID, DOB, Age… | Start Visit → New patient / Scan ID |
| **30-minute reminder**: "Dr. [Name], you have 1 unconfirmed patient file." (simulated email) + 🟥 red counter | Top bar, Settings → Outbox |
| 50 fake Kenyan patients with visit history (Python Faker) | `backend/seed.py` |
| Works on laptop and phone (responsive; phone uses HTTPS so the mic works) | — |
| **Triage + red-flag alerts**: every transcript is scanned (English + Swahili) for emergencies such as chest pain, *siwezi kupumua*, heavy bleeding, unconscious, *mtoto hachezi*, *degedege*, poison, or severe headache + stiff neck. A match shows a big red **"URGENT - Refer to Emergency NOW"** banner and plays an alert sound. Every visit is scored RED / YELLOW / GREEN. Questions ("Any chest pain?") and negations ("no chest pain", "hakuna…") are ignored | Start Visit, Review, Dashboard, History filter (`triage.py`) |
| **Drug interaction checker**: a local list of 50 common Kenyan medicines (with brands such as Coartem/AL, Panadol, Septrin, Flagyl, Augmentin) and their known interactions. Dangerous combinations show 🟥 "Warning: Drug A + Drug B = Dangerous", cautions show amber, and "No interaction found" shows green. **Allergy check**: penicillin, sulfa and NSAID groups. Approval is blocked until dangerous warnings are acknowledged | Review page, Settings → Drug list (`drugs.py`) |
| **Offline mode + auto-sync**: the top bar shows "Online" / "Offline". Without Wi-Fi, visits are saved on the device and sent automatically when the connection returns. Without internet, notes use the offline engine and are re-generated with AI automatically once you're back online (only drafts the doctor hasn't edited) | Top bar (`network.js`, `connectivity.py`) |
| **SMS to patient** after approval: *"Hi [Name], from Matibabu Clinic: [medicines]. Come back if [red flag]. - Dr. [Name]"*. Simulated in a phone pop-up and saved to Settings → SMS outbox | Review page |
| **Analytics dashboard**: patients today and this week, unconfirmed notes (red), urgent referrals, most common diagnosis, average time per visit, a bar chart (patients per day) and a donut chart (triage mix), and the summary line *"Dr. X, you saw N patients today, N unconfirmed notes, N urgent referrals"* | Dashboard |
| **Voice commands**: "Matibabu, start visit / generate note / approve". Press the 🎤 button in the top bar (understood by **local** Whisper), or just say the command while recording. Demo buttons simulate each command | Top bar (`voice.js`) |
| **Patient QR codes**: every patient has a unique QR, shown and printable on the Patient Profile page. **Scan QR** uses the camera (Chrome on Android), a photo, or **Simulate scan** for demos, and opens that patient's history instantly | Dashboard, Start Visit, History, Profile |

---

## Module 2 - Cover For A Missed Shift

When a nurse or doctor calls in sick at the last minute, the manager opens **Cover Shift** and
Matibabu instantly shows who is **free**, **qualified** and **closest**. The manager assigns cover in one click.

| Feature | Where |
|---|---|
| **Staff database**: 30 fake Kenyan staff (doctors, clinical officers, nurses, pharmacists, lab techs) with phone, role, ward, qualifications / licences (RN, BSN, ICU Trained, Paediatric Nurse, Pharmacy License (PPB), Lab License (KMLTTB)…), experience, distance, max hours/week, overtime rate, reliability | Staff Roster → Staff database |
| **Weekly roster**: Mon–Sun, Day (7am–7pm) / Night (7pm–7am), Ward 1 (General), Ward 2 (Paediatrics), Ward 3 (ICU/HDU), Pharmacy, Lab. Shows ON / COVER / waiting YES / UNCOVERED / on leave / sick. The manager can add, edit and delete shifts | Staff Roster |
| **Smart cover finder**: Step 1 only staff who are OFF (and rested, not on leave, available). Step 2 only fully QUALIFIED staff (ICU needs ICU Trained, Pharmacy needs a Pharmacy License…). Step 3 nobody pushed over max hours. Step 4 ranked by qualification → fewest hours → closest → reliability. Each card shows a match %, why the person matches, and their hours, distance and overtime cost. Unqualified people are **never suggested**; they're listed with the reason (red), with a manager override only for same-role staff | Cover Shift |
| **1-click Assign + SMS**: the roster updates instantly and an SMS is sent: *"Hi [Name], You are needed to cover Night Shift today Ward 3, 7pm-7am for Wanjiru (sick). Reply YES to confirm. - Matibabu"* (simulated popup + 🔔 notification). Staff reply **YES / NO**; on NO, the next best person is suggested automatically | Cover Shift, 🔔 bell |
| **Sick leave tracker**: date, reason, optional doctor's note upload, and history (*"Wanjiru has called sick 3 times this month"*). Dashboard tiles: Sick today, Shifts uncovered, Waiting for YES, Shifts covered | Cover Shift |
| **Fairness + overtime**: *"Kevin Otieno has covered 4 extra shifts this week - Risk of burnout"*. Overtime = 12 extra hrs × (hourly rate × 1.5), with the weekly cover cost shown in KES | Cover Shift |
| **Multi-user**: the manager sees all staff. Staff see only their own shifts and cover requests, can mark themselves **Available / Not available**, and can report themselves sick | Cover Shift, Staff Roster |

**Demo logins** (password `demo1234`):
- `manager` (Jane Njeri, Nursing Manager): sees everything.
- Staff: `faith.chebet`, `peter.kiprotich`, `kevin.otieno`, `wanjiru.kamau`, `john.kariuki`, `ali.hassan`, `agnes.atieno`…

**Demo data:**
- Today has 3 sick cases: Wanjiru Kamau (Ward 3 ICU Night), Esther Wambui (Pharmacy Day) and Moses Kiplagat (Lab Night).
- Each case has at least 2 qualified cover options, plus unqualified staff who are free but correctly not suggested. For example, John Kariuki and Kevin Otieno are not ICU-trained.
- Lucy Nyambura is ICU-trained but already at her maximum hours, so she's excluded at Step 3.
- To rebuild the staffing demo for "today" on another day, run `.\.venv\Scripts\python.exe seed_staff.py --reset` in `backend`. Module 1 patients and notes are not touched.

**New files:**
- `backend/afyascribe/staffing.py`: cover finder, roster, sick leave and notifications API.
- `backend/afyascribe/staffing_seed.py`: generates the demo staff and roster.
- `backend/seed_staff.py`: script to create or reset the staffing demo.
- `frontend/js/pages/cover.js` and `frontend/js/pages/roster.js`: the two new pages.
- `frontend/js/notifications.js`: the 🔔 bell.

**Updated files:**
- Backend: `db.py` (new tables, created automatically), `auth.py` (new roles: manager, clinical officer, lab tech), `__init__.py`, `seed.py`.
- Frontend: `app.js` (sidebar), `api.js` and `index.html` (Live Server support), `styles.css`.

### Using VS Code Live Server

The Flask server must be running (`start-afyascribe.bat`); Live Server only shows the pages.

1. Right-click `frontend/index.html` and choose **Open with Live Server**. The project setting makes Live Server serve the `frontend` folder at http://127.0.0.1:5500.
2. The pages automatically send their requests to the Flask server on port 5000.
3. If you changed `PORT` in `backend/.env`, open the page once as `http://127.0.0.1:5500/?api=http://127.0.0.1:YOURPORT`. It's remembered on that device; use `?api=reset` to undo.

The normal address http://localhost:5000 still works exactly as before.

---

## Step-by-step setup (Windows, beginner friendly)

### Step 1 — Install the tools (one time)

1. **Git**: <https://git-scm.com/download/win> → install with the default options.
2. **Python 3.12**: <https://www.python.org/downloads/> → during install, **tick "Add python.exe to PATH"**.
   (Use 3.11 or 3.12. The very newest Python versions may not have `faster-whisper` packages yet.)
3. **VS Code**: <https://code.visualstudio.com/>. When you open the project, VS Code suggests extensions — click **Install**.

*Optional — only for the Tauri desktop window (you can skip this and use the browser):*

4. **Microsoft C++ Build Tools**: <https://visualstudio.microsoft.com/visual-cpp-build-tools/> → tick **"Desktop development with C++"**.
5. **Rust**: <https://www.rust-lang.org/tools/install> → run `rustup-init.exe` and accept the defaults.
6. **Node.js LTS**: <https://nodejs.org/> (needed for the Tauri command-line tool).
7. **WebView2** is already included in Windows 11.

### Step 2 — Get the code

Open **PowerShell** (Start menu → type "PowerShell"):

```powershell
cd $HOME\Desktop
# (Optional) the original project, for reference and credit:
git clone https://github.com/Guembri01/clinnote-ai upstream-clinnote
```

If you received AfyaScribe as a folder or zip, put it on your Desktop as `AfyaScribe`.
In VS Code: **File → Open Folder… → Desktop\AfyaScribe**.

### Step 3 — Install everything (one command)

In VS Code open the terminal (**Terminal → New Terminal**) and run:

```powershell
.\setup-windows.bat
```

This:

1. creates `backend\.venv`
2. installs the Python packages
3. creates `backend\.env`
4. adds the 50 fake demo patients

<details><summary>Prefer to type the commands yourself? Click here.</summary>

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.\.venv\Scripts\python.exe seed.py
```
If pip shows an **SSL certificate error**, add `--use-feature=truststore` to the pip command.
</details>

### Step 4 — Put in your ANTHROPIC_API_KEY  🔑

1. Get a key at <https://console.anthropic.com> → **API Keys** → **Create Key** (it starts with `sk-ant-`).
2. In VS Code open **`backend\.env`**. Note: this is `.env`, **not** `.env.example`.
3. Paste the key after the equals sign, with no spaces or quotes:

   ```
   ANTHROPIC_API_KEY=sk-ant-api03-xxxxxxxxxxxxxxxxxxxx
   ```
4. Save the file and restart the server.

- **No key?** AfyaScribe still works. It uses its built-in **offline rules engine**, which needs no internet but writes simpler notes.
- **Never share `backend\.env`** or upload it to GitHub. It is already listed in `.gitignore`.

### Step 5 — Run it

**Option A — double-click** `start-afyascribe.bat`. Your browser opens at <http://localhost:5000>.

**Option B — VS Code**: press **F5** and choose "AfyaScribe: Run server". Or use **Terminal → Run Build Task** (Ctrl+Shift+B).

Log in with one of these demo accounts (password for all: **`demo1234`**):

| Username | Role |
|---|---|
| `dr.wanjiku` | Doctor (has 2 unconfirmed drafts → red counter) |
| `dr.otieno` | Doctor |
| `nurse.akinyi` | Nurse |
| `pharm.mutua` | Pharmacist (Pharmacy Queue) |
| `admin` | Administrator (sees everything, adds users) |

**First recording:** Whisper downloads its model once (~480 MB for `small`). After that it works fully offline.

### Step 6 (optional) — Desktop window with Tauri

The server must be set up (Step 3) first. Then, in the VS Code terminal from the `AfyaScribe` folder:

```powershell
npm install          # installs the Tauri CLI (one time)
npm run desktop      # builds the Rust shell and opens the AfyaScribe window
```

- The first build takes several minutes while Rust compiles.
- The window starts the Python server automatically if it isn't running, and stops it when you close the window.
- `npm run build:desktop` creates an installer in `src-tauri\target\release\bundle\`.
- If the microphone does not work inside the desktop window, use the browser at <http://localhost:5000>. Everything works the same there.

### Step 7 — Use it on a phone 📱

1. Connect the phone to the **same Wi-Fi** as the laptop.
2. The server window prints a line like `Phone : https://192.168.1.23:5443`. Open that address on the phone.
3. The phone warns "connection not private". Tap **Advanced → Proceed**. This is expected: AfyaScribe uses its own local certificate.
4. Log in. You can record (browsers only allow the microphone on HTTPS pages), upload a voice-recorder file, or type.
5. To install it like an app: browser menu → **Add to Home screen**.

If the phone can't connect, allow Python through Windows Firewall when Windows asks, or run this in an Administrator PowerShell:
`netsh advfirewall firewall add rule name="AfyaScribe" dir=in action=allow protocol=TCP localport=5000,5443`

---

## A demo visit (2 minutes)

1. Log in as `dr.wanjiku`. The red **"2 unconfirmed"** counter shows drafts older than 30 minutes, and **Settings → Outbox** has the simulated reminder email.
2. **Start Visit** → pick a patient → tick the consent box.
3. Go to the **Type / paste** tab and click the example link. Watch the **Live Draft** fill in.
4. Click **Generate Draft Note**. You'll see the 5 steps run: Cleaning… Extracting… Formatting… Secondary… Auditing…
5. On the review page: red lines are not supported by the transcript, and yellow lines contain unclear words. Edit the note, then click **Save & re-check**.
6. Click **FALSE** to mark it for fixing, or **TRUE** to approve.
7. After approval: the prescription is in the **Pharmacy Queue** (log in as `pharm.mutua` to dispense it), tasks appear in **Task Manager**, you can click **Generate patient letter**, and **Patient copy** shows the big, simple summary.
8. **Patient History**: search by Patient ID (e.g. `AFY-000001`) or by date.

---

## How the 5-step pipeline works

```
raw transcript (local Whisper, or upload, or typed)
   │
   ▼  STEP 1  Cleanup & speaker attribution   [Clinician]/[Patient], fix "paracetimal", drop "um/uh"   (never skipped)
   ▼  STEP 2  Fact extraction (JSON)          only explicitly stated facts; patient vs clinician       (never skipped)
   ▼  STEP 3  Note in YOUR template           uses ONLY Step-2 facts + your past edits as style examples
   ▼  STEP 4  In parallel:  (a) ICD-10/CPT   (b) patient summary   (c) referral letter
   ▼  STEP 5  Self-audit                      every line checked vs transcript → 🟥 unsupported / 🟨 unclear  (never skipped)
   ▼
 Editable draft → doctor presses TRUE → pharmacy + patient record + tasks + letter
```

- **Step 5 runs twice over:**
  1. Claude audits every numbered line of the note.
  2. A deterministic checker (`grounding.py`) independently confirms that every number, dose and drug name appears in the transcript.

  A line is red if *either* one flags it. The deterministic check runs again every time you save an edit.
- **If step 1, 2 or 5 fails, the whole run fails.** A draft is never shown without its audit.

---

## Files — what each one does

```
AfyaScribe/
├── README.md                     ← this file
├── setup-windows.bat             ← one-time install
├── start-afyascribe.bat          ← start the server
├── package.json                  ← Tauri CLI (desktop window only)
├── .vscode/                      ← F5 launch, tasks, recommended extensions
├── backend/
│   ├── .env.example              ← settings template → copy to .env and add ANTHROPIC_API_KEY
│   ├── requirements.txt          ← Python packages
│   ├── run.py                    ← starts Flask on :5000 (laptop) and HTTPS :5443 (phone)
│   ├── seed.py                   ← 50 fake Kenyan patients + visits (Faker en_KE)
│   ├── knowledge_base/           ← .md/.txt files the AI Assistant can search (SAMPLES — replace)
│   ├── data/                     ← created automatically: afyascribe.db (SQLite), certificate
│   └── afyascribe/
│       ├── __init__.py           ← creates the Flask app, serves the frontend
│       ├── config.py             ← reads .env
│       ├── db.py                 ← SQLite schema (users, patients, encounters, tasks, prescriptions…)
│       ├── auth.py               ← login, roles, per-user access
│       ├── api.py                ← all REST endpoints
│       ├── pipeline.py           ← the 5-step pipeline + live draft
│       ├── prompts.py            ← system prompts for every step
│       ├── llm.py                ← Claude API wrapper
│       ├── offline_engine.py     ← no-internet fallback for every step
│       ├── grounding.py          ← line-by-line transcript check (red flags)
│       ├── transcription.py      ← LOCAL Whisper (faster-whisper)
│       ├── dialect.py            ← Swahili/Sheng/Kikuyu/Luo/Luhya dictionary + [Unclear] marking
│       ├── medical_vocab.py      ← medicine/anatomy spelling fixes (from ClinNote AI)
│       ├── templates_lib.py      ← built-in templates
│       ├── assistant.py          ← AI Assistant agent (knowledge base + MCP tools)
│       ├── knowledge.py          ← local BM25 search
│       ├── mcp_client.py         ← MCP Streamable-HTTP client
│       ├── documents.py          ← ID/form extraction (vision)
│       └── reminders.py          ← 30-minute unconfirmed-file reminder (simulated email)
├── frontend/                     ← plain HTML/CSS/JavaScript (no build step)
│   ├── index.html, manifest.json, css/styles.css, icons/
│   └── js/  app.js · api.js · ui.js · recorder.js · pipeline_status.js
│        pages/ login · dashboard · visit · review · templates · tasks · pharmacy · history · assistant · settings · patient_view
├── src-tauri/                    ← Rust desktop shell (Tauri v2): main.rs, Cargo.toml, tauri.conf.json, icons/
└── scripts/make_icons.py         ← regenerates the desktop icons
```

---

## Settings you can change (`backend/.env`)

| Setting | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | *(empty)* | Your Claude key. Empty = offline rules engine. |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | `claude-sonnet-5-5` is cheaper/faster, `claude-haiku-5-5` is cheapest. |
| `PIPELINE_EFFORT` | `medium` | `low` / `medium` / `high` — how hard Claude thinks per step. |
| `WHISPER_MODEL` | `small` | `base` is faster; `medium` / `large-v3` are more accurate but slower. |
| `WHISPER_DEVICE` | `cpu` | `cuda` if you have an NVIDIA GPU with CUDA set up. |
| `UNCLEAR_WORD_THRESHOLD` | `0.45` | Raise it to mark more words yellow; lower it to mark fewer. |
| `REMINDER_MINUTES` | `30` | Minutes before the "unconfirmed file" reminder. |
| `APP_NAME` / `APP_TAGLINE` | AfyaScribe / Matibabu · AI Visit Notes | Branding. Set `APP_NAME=Matibabu` to rename the app. |
| `CLINIC_NAME` | Matibabu Clinic | Clinic name used in the SMS sent to patients. |

---

## Privacy — what stays local

- **Audio** is transcribed on this computer by Whisper and then deleted. It is never uploaded.
- **The database** (patients, notes, prescriptions) is one local file: `backend/data/afyascribe.db`. Back it up by copying it.
- **With an API key**, the *transcript text* is sent to Anthropic's API to draft the note, letters and codes, and ID photos are sent for extraction. For no data leaving the machine at all, set `OFFLINE_MODE=true` and AfyaScribe uses the offline engine.
- Before real patient use, review your obligations under Kenya's **Data Protection Act (2019)** and your facility's policies, and get patient consent for recording.

## Limits you should know

- **Language support.** Whisper understands **English and Swahili** well. **Sheng, Kikuyu, Luo and Luhya are not officially supported by Whisper**, so those words often come out as phonetic spellings. AfyaScribe marks low-confidence words yellow instead of guessing.
  - Add the phrases your patients use in **Settings → Language dictionary**.
  - Have native speakers check the dictionary entries marked "verify".
- **Sample content.** The knowledge-base documents and seeded notes are **demo samples**. Replace them with current Ministry of Health guidelines before clinical use.
- **Not a medical device.** AfyaScribe is not a certified medical device. Every note must be reviewed and approved by a clinician.
- **Simulated email.** Reminder emails are not actually sent: they go to the Outbox. To send real email, fill in `send_email()` in `reminders.py`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `python` not found | Reinstall Python with "Add to PATH" ticked, or use `py -3.12`. |
| pip SSL / certificate error | `.\.venv\Scripts\python.exe -m pip install --use-feature=truststore -r requirements.txt` |
| `faster-whisper` won't install | Use Python 3.11 or 3.12 (`py -3.12 -m venv .venv`). |
| "Local Whisper is not installed" | `.\.venv\Scripts\python.exe -m pip install faster-whisper` |
| Microphone button greyed out on phone | Open the **https://…:5443** address, not http. |
| Transcription is slow | Set `WHISPER_MODEL=base` in `.env`. |
| "ANTHROPIC_API_KEY was rejected" | Check the key in `backend\.env` (no spaces/quotes), then restart. |
| Start over with fresh demo data | `.\.venv\Scripts\python.exe seed.py --reset` (inside `backend`). **This deletes all data.** |

## License

MIT — see `LICENSE`. Includes code adapted from ClinNote AI © 2026 Bilel Guembri (MIT).
