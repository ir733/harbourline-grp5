"""Settings for the Harbourline Policy Assistant.

Change values here rather than in the code, so that every change to the
model or its settings is visible in one place and can go through your
change control process.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent

# --- OpenRouter -------------------------------------------------------------

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
APP_TITLE = "Harbourline Policy Assistant (training)"

# Pinned exact OpenRouter model ID (no "latest" alias) for reproducible evaluation.
MODEL_ID = "openai/gpt-6-luna"

# Pinned judge model used by eval/run_eval.py (different family from MODEL_ID to avoid self-bias).
JUDGE_MODEL_ID = "mistralai/mistral-small-2603"

TEMPERATURE = 0.2
MAX_TOKENS = 600

# --- Files ------------------------------------------------------------------

POLICY_DIR = ROOT / "data" / "policies"
SYSTEM_PROMPT_PATH = ROOT / "prompts" / "system_prompt.md"
LOG_DIR = ROOT / "logs"
EVAL_DIR = ROOT / "eval"
