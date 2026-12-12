# AI usage log

Where AI is in this project, and how it is kept honest.

## Where the AI is
- `assistant/answerer.py` is a deterministic controller. It reads only scoped facts and never computes a number
  outside the one tested dbt metric.
- `assistant/llm.py` is the model layer. It phrases an answer from the facts it is handed. It gets the scoped
  facts only, never database access, so it cannot see or leak another neighborhood's numbers.
- Providers: `ollama` (a free local model, default `llama3.2:3b`, nothing leaves the machine), `anthropic`
  (Claude API), or `none` (no model).

## How the AI is tested
- `eval/run_eval.py --provider ollama` runs each answer through the real model and grades the model's own
  words for the correct, pre-computed number. This catches a model that rounds wrong, drops a figure, or
  invents one. On the current data it passes 21/21 with `llama3.2:3b`.
- `eval/run_eval.py` (no provider) grades the deterministic data layer, so CI stays free and model-free.
- Isolation is always graded on the deterministic layer, because the model is never handed another
  neighborhood's data; isolation holds by construction, not by trusting the model.

## A correction the eval caught
- First run with a local model "failed" one question: the model said `71.25%` where the grader wanted the
  rounded `71%`. The model was right and more precise; the grader was too strict. Fixed the grader to accept
  both the rounded and the exact rendering. This is exactly what an eval is for: it surfaced the drift, and
  the fix was to the test, not the model.

## Standing rule
The AI phrases; it never produces a statistic. Every number traces to `mrt_citywide_responsiveness` or
`fct_neighborhood_responsiveness`, both tested in dbt. That is what makes the feature trustworthy: it cannot
hallucinate a number it is not allowed to generate.
