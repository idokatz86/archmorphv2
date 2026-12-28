# Live evaluation

Measures how well the real model reads diagrams and descriptions. It costs about $0.01 for each case, so CI does not run it. Run it before changing the model, its settings, the instructions or the catalog names:

```bash
cd server
export ARCHMORPH_MODEL_ENDPOINT=https://NAME.openai.azure.com/openai/v1/
uv run python ../evals/live/run.py 3
```

- `cases/`: ten pictures and six texts, all synthetic. `draw.py` made the first eight pictures.
- `answers.json`: the expected components, Terraform types and connections, written before the first run.
- A connection means that the source depends on the target. A service whose type is not in the catalog must be `unknown`.

They include hidden instructions, unsupported services, boxes without a service name, a poor photo, a negation, Hebrew and a picture that is not an architecture.

## Results

| Date | Change | Runs | Perfect | Facts right | Invented |
|---|---|---|---|---|---|
| 27 Dec 2026 | First version | 12 | 7 | 81 of 92 | 0 |
| 27 Dec 2026 | Service names in the instructions, main types only | 36 | 34 | 276 of 276 | 4 |
| 27 Dec 2026 | Connections only when shown; shorter service names | 48 | 48 | 368 of 368 | 0 |
| 28 Dec 2026 | Same instructions, **four new cases** (`new-*`) | 12 | 6 | 84 of 93 | 21 |
| 28 Dec 2026 | Same instructions, first twelve cases again | 12 | 12 | 92 of 92 | 0 |

GPT-6.2 Sol, low effort: about $0.01 and 2 to 7 seconds for each case.

**Read these numbers with care.** The instructions were improved with the first twelve cases, so those rows are too optimistic. The four new cases show what to expect: both pictures were always right. Both texts failed every time, one because of the model and one because of a wrong expected answer.

- `new-text-long`: "runs on Google Kubernetes Engine" became a second component. This is a real weakness and caused 18 of the 21 invented items.
- `new-text-vague`: the model connected the reporting tool to the database. The text does say so, and the expected answer missed it. The answer was corrected after this run.

Regions are not checked, because reading a diagram does not capture them yet.

 The cases are small and clean. After the very first run, `also_named` was added for three texts, because the graph was right but used another name than expected. The first row was measured after that change. Add new cases that nobody has tuned on before drawing conclusions about quality.
