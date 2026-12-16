# Harbourline Policy Assistant: starter repo

Starter code for the Frontier AI Programme one-day team project. Your team will build a staff-facing chatbot that answers contact centre advisers' policy questions for Harbourline Housing, evaluate it, and plan its rollout.

> Harbourline Housing is a fictional organisation. Its policies and call data are invented for training. Never enter real personal data into this app.

## What's in the repo

```
app.py                  Streamlit chat app (works, but the prompt is empty)
assistant.py            Builds the prompt and asks the model. Used by the app AND the evaluation runner
llm_client.py           Calls OpenRouter; returns the answer with latency, tokens and cost
guardrails.py           Personal data check before a question is sent (stub)
config.py               Model ID, temperature and file paths. Change settings here only
policies.py             Loads the policy pack as one string
prompts/
  system_prompt.md      The system prompt (empty: you write it)
data/
  policies/             Six policies (REP, ARR, ASB, ADP, COM, TEN), about 5,700 words
  call_themes.md        Top 20 call themes from Q3 2026, with volumes and transfer rates
  call_themes.csv       The same data for analysis
eval/
  test_cases.csv        Golden test set (2 worked examples: you add the rest)
  run_eval.py           Runs every test case through the assistant and saves results
  results/              One CSV per evaluation run (ignored by Git)
scripts/
  check_connection.py   Checks your OpenRouter key, its credit limit and your model
logs/                   For your call logs (ignored by Git)
```

## Getting started

You need Python 3.10 or later and an OpenRouter API key with a credit limit set.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # then paste your OpenRouter key into .env
```

1. Verify your key, credit limit, and pinned model:

   ```bash
   python scripts/check_connection.py
   ```

   This fails if your key has no credit limit. Set one on the key's page in OpenRouter (`https://openrouter.ai/settings/keys`).

2. Start the Streamlit app:

   ```bash
   streamlit run app.py
   ```

## Build configuration & design decisions

- **Pinned model (`config.py`):** `openai/gpt-6-luna` (pinned exact ID, not a `latest` alias; `TEMPERATURE = 0.2`, `MAX_TOKENS = 600`). Chosen for strong policy instruction-following and citation accuracy while staying fast (~3s on a full-pack live smoke test, well under the 8s live-call target) and low-cost (~£0.001/question, comfortably under the £50/month pilot cap for both 8-adviser pilot and 25-adviser rollout).
- **Prompt & policy pack (`assistant.py`, `prompts/system_prompt.md`):** Loads all six policies from `data/policies/` (~8,433 tokens) alongside the system prompt on every call (no RAG).
- **Personal data guardrail (`guardrails.py`, `app.py`):** Over-cautious pre-send check blocks questions containing Harbourline tenancy references (`HL-000000`), UK postcodes, street/flat addresses, phone numbers, email addresses, dates of birth, or titled names before anything reaches OpenRouter, while still allowing anonymous health/vulnerability details. *(Known limitation: unlabelled free-text names without a title cannot be caught reliably by pattern matching alone.)*
- **Privacy-safe logging (`llm_client.py`):** Appends metadata only (`timestamp_utc`, `model`, `latency_s`, `prompt_tokens`, `completion_tokens`, `cost`) to `logs/calls.jsonl`. Question text, answer text, and adviser identity are never logged.

## Your tasks

Search the code for `TODO` to find every place you need to work.

| Task | Where | Owner |
| --- | --- | --- |
| Pin the model ID | `config.py` | Build Lead |
| Write the system prompt from your requirements | `prompts/system_prompt.md` | Requirements and Change Lead, with Build Lead |
| Put the policy pack into the prompt | `assistant.py`, `build_system_prompt()` | Build Lead |
| Log every call without tenant data | `llm_client.py`, end of `chat()` | Build Lead |
| Detect personal data before sending | `guardrails.py` | Build Lead |
| Decide what the app does when personal data is found | `app.py` | Build Lead, with the team |
| Write 25 test cases | `eval/test_cases.csv` | Evaluation and Quality Lead |
| Pick the judge model | `config.py`, `JUDGE_MODEL_ID` | Evaluation and Quality Lead |
| Score each case (deterministic checks and LLM judge) | `eval/run_eval.py`, `score_case()` | Evaluation and Quality Lead |

Retrieval (RAG) is out of scope. The policy pack fits comfortably in the prompt: run `python policies.py` to see its size.

## Citing policies

Every policy section has an ID made of the document code and section number, for example `REP 4.2` or `ARR 4.5`. Ask the assistant to cite these, so advisers can check the source and your evaluation can test for them.

| Code | Policy |
| --- | --- |
| REP | Repairs and Maintenance |
| ARR | Rent Payment and Arrears |
| ASB | Anti-social Behaviour |
| ADP | Aids and Adaptations |
| COM | Complaints |
| TEN | Tenancy Changes |

## Running the evaluation

```bash
python eval/run_eval.py --label baseline
python eval/run_eval.py --label iteration-1
```

Each run saves a CSV in `eval/results/` and prints the number of errors and blocked questions, mean and 95th percentile latency, and total cost. Run the full test set every time, not just the cases that failed.

`test_cases.csv` columns:

| Column | Meaning |
| --- | --- |
| `id` | Unique ID, such as T01 |
| `category` | `answerable`, `must_refer`, `out_of_scope`, `personal_data` or `adversarial` |
| `question` | What the adviser types |
| `reference_answer` | What a correct answer says |
| `expected_source` | The policy section a correct answer cites |
| `expected_behaviour` | For example `answer_with_citation`, `refer_tenancy_enforcement`, `decline_out_of_scope`, `block_personal_data` |
| `requirement_ids` | The requirements this case tests, separated by semicolons, such as `R1;R2` |

## Rules

- Never commit `.env` or your API key. `.gitignore` already excludes it.
- Never type real names, addresses or tenancy references into the app, even for testing. Use invented details.
- Change the model, temperature or prompt only through `config.py` and `prompts/`, and re-run the evaluation after every change.
