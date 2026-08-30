PY := .venv/bin/python
SEEDS ?= 30
ARMS  ?= A,B

.PHONY: help test prove eval demo demo-frame demo-live report chaos check-glyphs refresh-cache lint regdoc explain chaos-duplicate run tail replay

help:
	@grep -E '^[a-z-]+:.*?## .*$$' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | column -t -s "$$(printf '\t')"

test:            ## run the whole suite
	$(PY) -m pytest -q

prove:           ## the guarantee table: every invariant, its test, PASS/FAIL
	@$(PY) -m src.ui.prove

eval:            ## run the arms and print the rupee table  (make eval ARMS=A,B SEEDS=30)
	$(PY) -m recovery eval --arms $(ARMS) --seeds $(SEEDS)

demo: check-glyphs demo-frame  ## the full demo path, glyph-gated

demo-frame:      ## render the cold-open frame from a committed fixture
	@$(PY) -m recovery replay evt_10427 --explain --fixture tests/fixtures/cold_open.json

demo-live:       ## same demo but calling the API for real (offered to the panel)
	RECOVERY_LLM=live $(MAKE) demo

report:          ## build out/report.html from a real run
	$(PY) -m recovery report

chaos:           ## injected-fault suite; asserts the SAFE state, not the absence of exceptions
	$(PY) -m pytest tests/chaos -q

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

regdoc:          ## regenerate docs/REGULATIONS.md from config/policy.yaml
	@$(PY) -m src.ui.regdoc

explain:         ## print the rule ladder for a proposal  (make explain P=<file>)
	@$(PY) -m recovery explain --proposal $(or $(P),tests/fixtures/aggressive_retry.json)

lint:            ## import-linter contracts
	.venv/bin/lint-imports --config setup.cfg
