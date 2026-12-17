# Harbourline Policy Assistant — Team 5

A staff-facing Streamlit policy assistant for **Harbourline Housing** contact centre advisers, built for a four-week pilot with Team B (8 advisers). It answers live-call policy questions across Harbourline's six core policies in plain English with exact section citations, blocks tenant personal data before any API call, and enforces strict legal/eviction referral boundaries.

## Team

| Role | Team Member |
| --- | --- |
| Requirements & Change Lead | Isla |
| Build Lead | Noah |
| Evaluation & Quality Lead | Abid |

## Repository Structure

```text
app.py                          Streamlit chat UI with pre-send PII blocking and call-detail expander
assistant.py                    Combines prompts/system_prompt.md with the full 6-policy pack (no RAG)
llm_client.py                   Calls OpenRouter via the OpenAI SDK and writes metadata-only logs
guardrails.py                   Over-cautious pre-send personal data detector (regex-based)
config.py                       Centralised settings: pinned MODEL_ID, JUDGE_MODEL_ID, temperature, paths
policies.py                     Loads all six policies from data/policies/ (~8,433 tokens)
prompts/
  system_prompt.md              Active system prompt (v2 / iteration-1)
  baseline_system_prompt.md     Archived baseline system prompt (v1) for change control
  judge_prompt.md               LLM-as-judge scoring rubric (correctness & faithfulness, 1–5)
data/
  policies/                     Six Harbourline policies (REP, ARR, ASB, ADP, COM, TEN)
  call_themes.md / .csv         Q3 2026 top 20 call themes (volumes, handling times, transfer rates)
eval/
  test_cases.csv                25-case golden test set (15 answerable, 5 must-refer/OOS, 3 PII, 2 adversarial)
  run_eval.py                   Full-suite runner with deterministic checks, LLM judge & 429 retry/backoff
  results/                      Evaluation output CSVs (ignored by Git)
scripts/
  check_connection.py           Verifies OpenRouter key, active credit limit, and pinned model response
logs/                           Metadata-only JSONL call logs (ignored by Git)
```

## Getting Started

Requires **Python 3.10+** and an **OpenRouter API key with a credit limit set**.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # paste your OpenRouter API key into .env
```

1. **Verify your OpenRouter key, credit limit, and pinned model:**

   ```bash
   python scripts/check_connection.py
   ```

   *(Fails if no credit limit is set on the key—configure one at https://openrouter.ai/settings/keys.)*

2. **Launch the Streamlit app:**

   ```bash
   streamlit run app.py
   ```

3. **Run the full 25-case evaluation:**

   ```bash
   python eval/run_eval.py --label baseline
   python eval/run_eval.py --label iteration-1
   ```

## Model Choice & Design Decisions

- ** Assistant Model (`config.py`):** `openai/gpt-6-luna` (`TEMPERATURE = 0.2`, `MAX_TOKENS = 600`).
  - **Why:** Strong policy grounding and citation compliance across all six policies, fast warm latency (**6.26s mean / 7.97s p95**, within the 8.0s live-call target), and very low running cost (**£0.00016/question**).
- **Pinned Judge Model (`config.py`):** `mistralai/mistral-small-2603` (`temperature = 0`). Chosen from a different model family than `MODEL_ID` to avoid self-scoring bias.
- **Personal Data Guardrail (`guardrails.py`, `app.py`):** Over-cautious pre-send check blocks questions containing Harbourline tenancy references (`HL-000000`), UK postcodes, street/flat addresses, UK phone numbers, email addresses, dates of birth, or titled names (`Mr`/`Mrs`/`Ms`, etc.) before anything reaches OpenRouter, while still allowing anonymised health/vulnerability details (e.g. *"a three-month-old baby"*).
  - *Known limitation:* Pattern matching cannot reliably catch unlabelled free-text names without an NLP/NER model; advisers remain responsible for not pasting CRM records.
- **Privacy-Safe Logging (`llm_client.py`):** Appends metadata only (`timestamp_utc`, `model`, `latency_s`, `prompt_tokens`, `completion_tokens`, `cost`) to `logs/calls.jsonl`. Question text, answer text, tenant details, and adviser identity are never logged (meeting both DPO and union requirements).
