TARGET ?= engagements/example/target
INTENSITY ?= max
OUT ?= engagements/example
ENGAGEMENT ?= engagements/example
PIPELINE := pipeline/bin/audit.py

.PHONY: status plan run lead blindspot reiterate harpe-scout knowledge formal differential package replay replay-index replay-fetch

status:
	python3 $(PIPELINE) status

plan:
	python3 $(PIPELINE) plan $(TARGET)

# `run` is the primary hunt: target in, report + zip out.
run:
	python3 $(PIPELINE) run $(TARGET) --out $(OUT) --intensity $(INTENSITY)

# `make hunt` = the full OFFSEC_MODE hunt loop (scope→route→select→blindspot→hypotheses→runbook).
hunt:
	python3 $(PIPELINE) hunt $(TARGET) --out $(OUT) --intensity $(INTENSITY)

# Lead agent: scope assessment + highest-value target selection.
lead:
	python3 $(PIPELINE) lead $(TARGET) --out $(ENGAGEMENT)

# Blindspot scan: AI & developer blindspot code shapes.
blindspot:
	python3 $(PIPELINE) blindspot $(TARGET) --out $(ENGAGEMENT)/blindspots

# Ruthless reiteration & escalation runbook.
reiterate:
	python3 $(PIPELINE) reiterate $(ENGAGEMENT) --max-iterations 20

# Proofread loop: self-critique that attacks prior conclusions to find MORE bugs.
proofread:
	python3 $(PIPELINE) proofread $(ENGAGEMENT) --max-new 25

# Abstraction engine: abstract leads into bug classes; find every instance + co-occurrence.
abstraction:
	python3 $(PIPELINE) abstraction $(TARGET) --engagement $(ENGAGEMENT)

# Fingerprint: deep codebase study + value/data-flow map BEFORE the hunt.
fingerprint:
	python3 $(PIPELINE) fingerprint $(TARGET) --engagement $(ENGAGEMENT)

# Benchmark: ground-truth scoreboard — detectors vs known-vuln fixtures.
# Runs the fingerprint precision selftest first: the fixtures prove recall,
# the selftest locks the false-positive classes the fixtures cannot express.
benchmark: selftest
	python3 $(PIPELINE) benchmark

selftest:
	python3 $(PIPELINE) fingerprint --selftest

# OPPLAN: objective DAG (init/status/dispatch/complete/block/retry/propose).
opplan-init:
	python3 $(PIPELINE) opplan init $(ENGAGEMENT)
opplan-status:
	python3 $(PIPELINE) opplan status $(ENGAGEMENT)

# Incident replay: real DeFiHackLabs hacks as detector ground truth.
# index+run are offline; fetch is the only network step (Sourcify first,
# Etherscan keyless MCP as fallback — re-run fetch after its 12h cap resets).
replay-index:
	python3 $(PIPELINE) replay index
replay-fetch:
	python3 $(PIPELINE) replay fetch
replay:
	python3 $(PIPELINE) replay run

# Dashboard: real-time hunt graph + provenance web (serves on :8777).
dashboard:
	python3 $(PIPELINE) dashboard --port $(PORT)

# Harpe-scout target selection.
harpe-scout-list:
	python3 $(PIPELINE) harpe-scout --list

harpe-scout-pick:
	python3 $(PIPELINE) harpe-scout --pick $(TARGET_ID) --out $(ENGAGEMENT)

# Refresh the harpe-scout target list (login + scrape) and re-evaluate the best targets to hunt.
HARPE_TOP ?= 25
harpe-refresh:
	bash pipeline/bin/harpe_refresh.sh

harpe-evaluate:
	python3 $(PIPELINE) harpe-evaluate engagements/harpe-scout/targets.json --top $(HARPE_TOP) --report engagements/harpe-scout/top-targets.md --json engagements/harpe-scout/top-targets.json

# Distilled offsec knowledge base.
knowledge:
	python3 $(PIPELINE) knowledge

# Integrated tools from pashov/ai-web3-security (renamed). See knowledge/pashov-hub-survey.md.
tools:
	@echo "Integrated tools (~/audit-kit/tools/):"
	@for d in tools/*/; do printf "  %-14s %s\n" "$$(basename $$d)" "$$(head -1 $$d/README.md 2>/dev/null | cut -c1-60)"; done

# Build the two Rust engines that strengthen the PoC + prior-art gates.
proofgate:
	cd tools/proofgate && cargo build --release 2>&1 | tail -3

precedent:
	cd tools/precedent && cargo build --release 2>&1 | tail -3

formal:
	python3 $(PIPELINE) formal --target $(TARGET) --out $(OUT)/formal

differential:
	python3 $(PIPELINE) differential --out $(OUT)/differential --target $(TARGET) \
		--reference "$(REFERENCE)" --candidate "$(CANDIDATE)"

package:
	python3 $(PIPELINE) package --engagement $(ENGAGEMENT) --out $(OUT).zip
