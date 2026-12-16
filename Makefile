TARGET ?= engagements/example/target
OUT ?= engagements/example
PIPELINE := pipeline/bin/audit.py

.PHONY: status plan formal differential package

status:
	python3 $(PIPELINE) status

plan:
	python3 $(PIPELINE) plan $(TARGET)

formal:
	python3 $(PIPELINE) formal --target $(TARGET) --out $(OUT)/formal

differential:
	python3 $(PIPELINE) differential --out $(OUT)/differential --target $(TARGET) \
		--reference "$(REFERENCE)" --candidate "$(CANDIDATE)"

package:
	python3 $(PIPELINE) package --engagement $(OUT) --out $(OUT).zip
