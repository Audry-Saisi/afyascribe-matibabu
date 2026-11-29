# AfyaScribe user guide

## Visit flow
1. Log in with your own account. You only see your own visits.
2. Click **Start Visit**, search or register the patient (or scan their ID card).
3. Ask the patient for permission to record, then press **Start recording**.
   You can also upload an audio file, or paste / type the transcript.
4. The **Live Draft** panel updates while you talk.
5. Press **Generate Draft Note**. AfyaScribe runs 5 steps: Cleaning, Extracting,
   Formatting, Secondary outputs, Auditing.
6. Review the draft. RED lines are not supported by the transcript. YELLOW lines
   contain words the system could not hear clearly.
7. Press **TRUE - Approve** if correct, or **FALSE - Edit & Fix** to correct it.
8. After approval the prescription goes to the Pharmacy Queue, the note is saved
   to the patient record, and tasks are created from the Plan.

## Adding knowledge
Put .md or .txt files in `backend/knowledge_base/` (shared with everyone), or
upload documents on the AI Assistant page (private to you).

## Adding local phrases
Settings -> Language dictionary -> add a phrase and its meaning, e.g.
"naskia mbaya = I feel unwell".
