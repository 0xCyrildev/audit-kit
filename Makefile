TARGET ?= engagements/example/target
INTENSITY ?= max
OUT ?= engagements/example
PIPELINE := pipeline/bin/audit.py

.PHONY: status plan hunt formal differential package

status:
	python3 $(PIPELINE) status

plan:
	python3 $(PIPELINE) plan $(TARGET)

hunt:
	python3 $(PIPELINE) run $(TARGET) --out $(OUT) --intensity $(INTENSITY)

formal:
	python3 $(PIPELINE) formal --target $(TARGET) --out $(OUT)/formal

differential:
	python3 $(PIPELINE) differential --out $(OUT)/differential --target $(TARGET) \
		--reference "$(REFERENCE)" --candidate "$(CANDIDATE)"

package:
	python3 $(PIPELINE) package --engagement $(OUT) --out $(OUT).zip
