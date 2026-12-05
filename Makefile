PY ?= python3
export PYTHONPATH := src

.PHONY: run test docker
run:            ## build data + audit 100k in-dist calls and 20k out-of-distribution calls
	$(PY) -m voiceaudit run --calls 100000 --seed 42 --out out

test:           ## unit + edge-case + invariant tests (stdlib unittest, no dependencies)
	cd tests && $(PY) -m unittest discover -v

docker:
	docker build -t yubi-voiceaudit . && docker run --rm yubi-voiceaudit
