PY := .venv/bin/python
SEEDS ?= 30
ARMS  ?= A,B

.PHONY: help test prove eval walkthrough site demo demo-frame demo-live report chaos check-glyphs refresh-cache lint regdoc explain chaos-duplicate run tail replay results demo-hinglish replay-first outreach outreach-adversarial demo-ladder parse-eval sweep try cases

help:
	@grep -E '^[a-z-]+:.*?## .*$$' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | column -t -s "$$(printf '\t')"

test:            ## run the whole suite
	$(PY) -m pytest -q

prove:           ## the guarantee table: every invariant, its test, PASS/FAIL
	@$(PY) -m src.ui.prove

eval:            ## run the arms and print the rupee table  (make eval ARMS=A,B SEEDS=30)
	$(PY) -m recovery eval --arms $(ARMS) --seeds $(SEEDS)

demo: demo-frame run replay-first eval  ## the recording sequence, in DEMO.md order

demo-hinglish: check-glyphs  ## the beats that render Devanagari -- glyph-gated
	@echo "Hinglish beats; check-glyphs must be green before recording these."

replay-first:    ## replay whatever the last run produced first
	@$(PY) -m recovery replay $$($(PY) -c "import json,sys;print(json.loads(open('out/audit.jsonl').readline())['event_id'])") --explain

demo-frame:      ## render the cold-open frame from a committed fixture
	@$(PY) -m recovery replay evt_10427 --explain --fixture tests/fixtures/cold_open.json

demo-live:       ## same demo but calling the API for real (offered to the panel)
	RECOVERY_LLM=live $(MAKE) demo

results:         ## regenerate docs/RESULTS.md from a real 30-seed run
	@$(PY) -m src.eval.headline

sweep:           ## misspecification sweep: lift degrades, violations stay zero
	@$(PY) -c "from src.eval.sweep import misspecification as m; \
	  [print(f'{r.scenario.name:30s} lift={r.lift_pct:+7.1f}%  {r.wins}/{r.n} seeds  violations={r.violations_c}') for r in m()]"

ablate:          ## leave-one-out: which of the 17 policy rules actually bind
	@$(PY) -m src.eval.ablation

report:          ## build out/report.html from real runs (~4 min: headline + sweeps)
	$(PY) -m recovery report

walkthrough:     ## build out/walkthrough.html: every demo frame, captured from the real CLI
	$(PY) -m recovery walkthrough

site:            ## assemble public/ for Vercel from the pages in docs/ (no build on deploy)
	$(PY) -m src.ui.site

chaos:           ## injected-fault suite; asserts the SAFE state, not the absence of exceptions
	$(PY) -m pytest tests/chaos -q

try:             ## one raw webhook in, the whole chain out  (make try CASE=04_issuer_down)
	@$(PY) -m recovery try --event tests/fixtures/cases/$(or $(CASE),01_insufficient_funds_upi).json \
	  $(shell test -f tests/fixtures/cases/$(or $(CASE),01_insufficient_funds_upi).context.json \
	    && echo --context tests/fixtures/cases/$(or $(CASE),01_insufficient_funds_upi).context.json)

cases:           ## every case in the pack, back to back
	@for c in tests/fixtures/cases/[0-9]*.json; do \
	  case "$$c" in *.context.json) continue;; esac; \
	  b=$${c%.json}; \
	  $(PY) -m recovery try --event $$c $$(test -f $$b.context.json && echo --context $$b.context.json); \
	done

chaos-duplicate: ## the same webhook three times -> one charge, duplicates logged
	@$(PY) -m recovery chaos-duplicate

run:             ## one arm at one seed into out/audit.jsonl  (make run ARM=C SEED=7)
	@$(PY) -m recovery run --arm $(or $(ARM),B) --seed $(or $(SEED),7)

tail:            ## audit.jsonl, one coloured line per record (second pane)
	@$(PY) -m recovery tail --limit $(or $(N),40)

replay:          ## reconstruct one decision chain from the log alone (make replay E=evt_...)
	@$(PY) -m recovery replay $(E) --explain

check-glyphs:    ## fail if the demo would render tofu or break the 80-col grid
	@$(PY) -m src.ui.glyphs

refresh-cache:   ## re-record the LLM cache (then COMMIT the new entries)
	RECOVERY_LLM=record $(PY) -m pytest tests/unit -q -k llm

demo-ladder:     ## walk one customer up the ladder and show every rung that is closed
	@$(PY) -m recovery demo-ladder

parse-eval:      ## reply-understanding evaluation (needs tests/fixtures/replies.jsonl)
	@$(PY) -m recovery parse --eval

outreach:        ## render five Hinglish messages from real event slots, 0 network calls
	@$(PY) -m src.ui.outreach $(A)

outreach-adversarial:  ## the contamination beat: a promotional token flips ALLOW to DENY
	@$(PY) -m src.ui.outreach --adversarial

regdoc:          ## regenerate docs/REGULATIONS.md from config/policy.yaml
	@$(PY) -m src.ui.regdoc

explain:         ## print the rule ladder for a proposal  (make explain P=<file>)
	@$(PY) -m recovery explain --proposal $(or $(P),tests/fixtures/aggressive_retry.json)

lint:            ## import-linter contracts
	.venv/bin/lint-imports --config setup.cfg
