PYTHON ?= python3

.PHONY: generate check test ci

generate:
	$(PYTHON) scripts/generate.py --output output

check:
	$(PYTHON) scripts/check.py output

test:
	$(PYTHON) -m unittest discover -s tests -v

ci: test check
	$(PYTHON) scripts/check.py output --regenerate

