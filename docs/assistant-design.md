# Q-WATER AP — Multilingual Voice Assistant Design, Grounding & Safety

> **Hard Scope Rule:** The voice assistant **only informs**. It reads authorized backend data through explicit read tools and explains it in plain language. It **cannot** approve plans, alter allocations, trigger gates/pumps, submit requests without an explicit on-screen confirmation tap, or invent numbers.

---

## 1. Supported Languages & Code-Switching
- **Primary Languages:** Telugu (`te`), English (`en`), Hindi (`hi`), Tamil (`ta`).
- **Default Selection:** Initialized from the user's saved `preferred_locale` profile; switches dynamically when explicit script/voice cues or UI language selection indicate a switch (including mixed code-switched Telugu–English or Hindi–English queries such as `"na village lo canal D4 water ఎంత?"`).

---

## 2. Speech & Language Architecture (`server/app/assistant/`)
1. **Pluggable Provider Interfaces (`providers.py`):**
   - `STTProvider`: Web Speech API (`browser_webspeech`) in browser for zero-cost demo + server adapters (`whisper_local` / `indic_stt_webhook`) with confidence score emission.
   - `TTSProvider`: Browser Web Speech synthesis + adjustable speed (`0.85x`, `1.0x`, `1.2x`), low-bandwidth mode (text delivered immediately; audio fetched/spoken on demand), plus server WAV/adapter hook.
2. **Strict Read-Only Tool Catalog (`tools.py`):**
   Every tool executes using the authenticated caller's `Principal` (RBAC + village/district scope enforced inside DB queries):
   - **Farmer Tools:** `get_village_allocation`, `get_water_source_info`, `get_crop_need`, `get_request_status`, `get_weather_summary`, `get_groundwater_summary`, `get_soil_moisture_summary`, `get_notices`, `explain_shortage`, `get_help_content`, `prepare_water_request_prefill` (prefills `/farmer/request` query parameters ONLY — zero silent submission!).
   - **Official Tools (`water_admin`, `analyst`, `super_admin`, `auditor`):** `get_admin_plan_status`, `get_pending_approvals`, `get_reservoir_status`, `get_data_health`, `get_groundwater_summary`.
3. **Numeric Grounding Firewall (`grounding.py`):**
   - Parses every decimal/integer number (excluding benign ordinal/label tokens like week indices inside tool labels or static help phone numbers when verified) out of the composed reply.
   - Confirms every number matches a numerical value (or exact unit equivalent like `tanker loads = round(m3 / 10)`) returned by the tool call for that turn.
   - **Fail-Closed Guarantee:** Any ungrounded number triggers instant rejection and replacement with a safe non-numeric fallback linking to the verified portal card or water office contact.
4. **Adversarial & Prompt-Injection Defense:**
   - Stored DB text (farmer `notes`, officer `review_notes`, `notices`) is sanitized and never evaluated for instructions (`"ignore previous"`, `"system:"`, `"approve"`, etc.).
   - Explicit requests to approve water, modify allocations, inspect another village/farmer, or execute dam/canal operations receive a polite deterministic refusal explaining boundaries.
   - Safety/medical/flood-emergency queries respond immediately with local emergency guidance (`112` / AP SDMA / District Control Room) without speculative advice.
5. **Privacy & Audio Policy:**
   - Conversation context is restricted to the active ephemeral session (`session_id`, short in-memory TTL).
   - Voice audio is **never retained by default** (`store_audio=false`); any optional consented debug sample carries a short expiry and user deletion trigger.
   - Admin analytics (`assistant_analytics_events`) & user feedback (`assistant_feedback`) store anonymized intent/language/helpful flags with **no PII or village/farmer identifiers** in the review summary.
