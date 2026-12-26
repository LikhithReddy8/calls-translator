# Proposal: Prescription & Clinic Note Reader (Unbuilt — Pending Owner Approval)

> **Status:** Proposal only (no code implemented).  
> **Disclaimer:** Output is an automated translation/reading aid only and **is not medical advice**. Always verify medicine names, strengths, and schedules against the original prescription or with a doctor/pharmacist.

## 1. User Flow
1. **Capture:** On `/memories` or `/autotalk`, an elder (or family member) takes or uploads a photo (`.jpg` / `.png` / `.pdf`) of a prescription or clinic discharge slip.
2. **Parse & Guard:** Server submits the image to **Sarvam Document AI**, runs `calls_translator/glossary.py` (`format_caption_with_guards`, `normalize_devanagari_rare`, `spoken_numbers.py`), and keeps drug names, digits, and units (`mg`, `ml`, `tablet`, `times_day`) exact.
3. **Translate & Speak:** Translates into everyday spoken words in the elder's language via `StreamingLLMTranslator` (or `TranslateClient`) and plays the spoken instructions via `bulbul:v4-flash` / `bulbul:v3` (with `0.90×` Slower Voice option).
4. **Optional Care Reminder:** Prompts *"Save these medicines as Care Reminders?"* — if confirmed, writes `CareReminder` items into `MemoryStore` (`calls_translator/memory.py`) scoped to the device's `ct_owner` cookie.

## 2. Sarvam Document AI Endpoint, Limits & Pricing
- **Docs:** `https://docs.sarvam.ai/doc-ai/getting-started/overview.md` · Pricing: `https://docs.sarvam.ai/api-reference-docs/pricing`
- **Endpoints (async jobs, verified in https://docs.sarvam.ai/openapi/apis.json):**
  - **Parse** (`POST /doc-ai/v1/job/parse`): full-page OCR to Markdown/JSON keeping tables/layout (**`₹0.50` / page**, Pay-as-you-go).
  - **Extract** (`POST /doc-ai/v1/job/extract`): schema-driven JSON extraction (**`₹1.00` / page** Basic, **`₹2.50` / page** Advanced).
- **Input formats/limits:** check the Parse docs before building (https://docs.sarvam.ai/doc-ai/parse/overview.md); not verified here.

## 3. Reuse of Existing `Calls Translator` Guards
- **Number & Unit/Magnitude Guard (`calls_translator/glossary.py`):** Verifies every dose (`Dolo 650`, `5 ml`, `500 mg`) in the translated text matches the OCR-extracted source digits and units across all 11 languages; flags any mismatch with a script-neutral `⚠ [...]` warning.
- **Spoken-Number & Script Normaliser (`spoken_numbers.py`, `normalize_devanagari_rare`):** Reads `650` cleanly as `"six fifty"` / local words and cleans rare Devanagari letters in `hi-IN`/`mr-IN`.
- **Per-Device Privacy (`server.py`, `memory.py`):** Photo bytes stay transient (never stored unconsented on disk); saved reminders remain isolated per `ct_owner` cookie with owner-only delete.

## 4. Estimated Credit Cost per Photo (`1 credit = ₹1`)
- **Parse + Translate + TTS (recommended path):** `₹0.50` (Document AI Parse, 1 page) + `~₹0.02–0.05` (105B/Gemma translation) + `~₹0.15–0.25` (Bulbul TTS) ≈ **`0.67–0.80` credits per prescription photo** (or `~1.2–1.3` cr using Extract Basic).

## 5. Risks & Safety Mitigations
- **Doctor handwriting & faded thermal receipts:** Cursive prescriptions can misread `mg` vs `mcg`, `5` vs `15`, or drug look-alikes (`Pan 40` vs `Pan D`). *Mitigation:* Always show the raw extracted source text beside the translation, require a `⚠` warning on any digit/unit uncertainty, and never auto-save reminders without explicit user confirmation.
- **Latency:** Async Document AI job polling adds multi-second latency (fine for async reading/reminders, unsuitable for live call turn loops).
