# Sony A7 III mod pack — common tasks.
# Every external path is resolved by tools/buildenv.py; run `make env` first.
# Override the interpreter with: make PYTHON=.venv/bin/python

PYTHON ?= python3

.PHONY: help env build test pack all clean

help:
	@echo "make env    - show the resolved toolchain/firmware paths"
	@echo "make build  - rebuild every .mod"
	@echo "make test   - run the Unicorn/QEMU tests with pytest"
	@echo "make pack   - repack MLV2.TAR + libJit.so from components/"
	@echo "make all    - build, test, pack"
	@echo "make clean  - remove build intermediates"

env:
	$(PYTHON) tools/buildenv.py

build:
	$(PYTHON) build_all.py --build

test:
	$(PYTHON) -m pytest

pack:
	$(PYTHON) build_all.py --pack

all:
	$(PYTHON) build_all.py --build
	$(PYTHON) -m pytest
	$(PYTHON) build_all.py --pack

clean:
	rm -rf src/*/build src/*/build_liro
