SHELL := /bin/bash

# Builds the four LaTeX documents of the repository. The GitHub Actions workflows
# (presentation.yml and docs-pdf.yml) build the same files the same way.

PRESENTATION_DIR := Praesentation
PRESENTATION_PDF := $(PRESENTATION_DIR)/imms-rion-inor.pdf

SPEC_DIR := docs/spezifikation
LASTENHEFT_PDF := $(SPEC_DIR)/Lastenheft.pdf
PFLICHTENHEFT_PDF := $(SPEC_DIR)/Pflichtenheft.pdf
TESTVERZEICHNIS_TEX := $(SPEC_DIR)/testverzeichnis.tex
TESTZAHLEN_TEX := $(SPEC_DIR)/testzahlen.tex
TESTGRUPPEN_TEX := $(SPEC_DIR)/testgruppen.tex
STAND_TEX := $(SPEC_DIR)/stand.tex
# gen_testverzeichnis.py writes these files in one run, and only changes a file when its content changes
TEST_GENERATED := $(TESTVERZEICHNIS_TEX) $(TESTZAHLEN_TEX) $(TESTGRUPPEN_TEX) $(STAND_TEX)

PROTOCOL_DIR := docs/testprotokoll
PROTOCOL_PDF := $(PROTOCOL_DIR)/Testprotokoll.pdf

COMPARISON_DIR := docs/vergleich
COMPARISON_PDF := $(COMPARISON_DIR)/Vergleich.pdf

# Fixed dates make the PDFs identical when the sources did not change.
SOURCE_DATE_EPOCH := $(shell git log -1 --no-show-signature --format=%ct 2>/dev/null)
ifneq ($(SOURCE_DATE_EPOCH),)
export SOURCE_DATE_EPOCH
export FORCE_SOURCE_DATE := 1
endif

LATEX := pdflatex -interaction=nonstopmode -halt-on-error -file-line-error

# Input files of a document: everything except the generated PDFs (argument 2 lists them).
sources = $(shell find $(1) -type f \
	\( -name '*.tex' -o -name '*.sty' -o -name '*.jpg' -o -name '*.png' -o -name '*.pdf' -o -name '*.tsv' -o -name '*.py' \) \
	$(2))

PRESENTATION_DEPS := $(call sources,$(PRESENTATION_DIR),! -name imms-rion-inor.pdf) $(TESTZAHLEN_TEX)
SPEC_DEPS := $(call sources,$(SPEC_DIR),! -name Lastenheft.pdf ! -name Pflichtenheft.pdf)
# The Lastenheft does not contain the generated test directory.
LASTENHEFT_DEPS := $(filter-out $(TEST_GENERATED),$(SPEC_DEPS)) $(STAND_TEX)
# The test protocol shares the preamble and logos with the specification and measures its
# coverage against the Lastenheft.
PROTOCOL_DEPS := $(call sources,$(PROTOCOL_DIR),! -name Testprotokoll.pdf) \
	$(SPEC_DIR)/Lastenheft.tex $(SPEC_DIR)/vorspann.tex $(wildcard $(SPEC_DIR)/images/*) $(STAND_TEX)
COMPARISON_DEPS := $(call sources,$(COMPARISON_DIR),! -name Vergleich.pdf) $(SPEC_DIR)/vorspann.tex $(wildcard $(SPEC_DIR)/images/*) $(STAND_TEX)
TEST_FILES := $(wildcard rion/tests/*.py inor/tests/*.py tests/e2e/*.py)

.PHONY: FORCE all pdf presentation web-presentation spec specs lastenheft pflichtenheft testprotokoll vergleich site serve clean help

all: presentation spec testprotokoll vergleich
pdf: all

presentation: $(PRESENTATION_PDF)

spec: lastenheft pflichtenheft
specs: spec

lastenheft: $(LASTENHEFT_PDF)

pflichtenheft: $(PFLICHTENHEFT_PDF)

testprotokoll: $(PROTOCOL_PDF)

vergleich: $(COMPARISON_PDF)

# The web presentation (Reveal.js) is built on its own, it needs Node.js 22 or newer.
web-presentation:
	@cd presentation-web && npm ci --silent && node scripts/build.mjs

# The project page: needs hugo, Go and Node.js (and poppler for the tests of the web presentation). It builds all PDFs first.
# Hugo does not know the web presentation, it is copied into the page afterwards.
site: all web-presentation
	@python3 site/prepare.py
	@hugo --source site --minify
	@rm -rf site/public/presentation && mkdir site/public/presentation
	@cp -r presentation-web/dist/. site/public/presentation/

serve: all
	@python3 site/prepare.py
	@hugo server --source site

$(PRESENTATION_PDF): $(PRESENTATION_DEPS)
	@echo "Building $@"
	@cd $(PRESENTATION_DIR) && \
		for pass in 1 2; do $(LATEX) imms-rion-inor.tex >/dev/null || exit $$?; done
	@# The template photos are large, so shrink the PDF like the workflow does.
	@if command -v gs >/dev/null; then \
		gs -q -dNOPAUSE -dBATCH -sDEVICE=pdfwrite -dPDFSETTINGS=/ebook \
			-sOutputFile=$@.small $@ && mv $@.small $@; \
	else \
		echo "warning: ghostscript (gs) not found, the presentation PDF is not shrunk"; \
	fi

# Always run the generator. It only changes a file when the content changes, so documents are only rebuilt then.
$(TESTVERZEICHNIS_TEX): FORCE
	@python3 $(SPEC_DIR)/gen_testverzeichnis.py >/dev/null

$(TESTZAHLEN_TEX) $(TESTGRUPPEN_TEX) $(STAND_TEX): $(TESTVERZEICHNIS_TEX)
	@test -f $@

FORCE:

$(LASTENHEFT_PDF): $(LASTENHEFT_DEPS)
	@echo "Building $@"
	@cd $(SPEC_DIR) && \
		for pass in 1 2 3; do $(LATEX) Lastenheft.tex >/dev/null || exit $$?; done

$(PFLICHTENHEFT_PDF): $(SPEC_DEPS) $(TEST_GENERATED)
	@echo "Building $@"
	@cd $(SPEC_DIR) && \
		for pass in 1 2 3; do $(LATEX) Pflichtenheft.tex >/dev/null || exit $$?; done

$(COMPARISON_PDF): $(COMPARISON_DEPS)
	@echo "Building $@"
	@bash $(COMPARISON_DIR)/build.sh

# build.sh generates ergebnisse.tex, abdeckung.tex and zahlen.tex and runs LaTeX three times.
$(PROTOCOL_PDF): $(PROTOCOL_DEPS)
	@echo "Building $@"
	@bash $(PROTOCOL_DIR)/build.sh

AUX := aux log out toc nav snm vrb fls fdb_latexmk synctex.gz
GENERATED := $(TEST_GENERATED) $(addprefix $(PROTOCOL_DIR)/,abdeckung.tex ergebnisse.tex zahlen.tex)

# The PDFs and the generated .tex files are build results, they are not stored in the repository.
clean:
	@for dir in $(PRESENTATION_DIR) $(SPEC_DIR) $(PROTOCOL_DIR) $(COMPARISON_DIR); do \
		for ext in $(AUX); do rm -f $$dir/*.$$ext; done; \
	done
	@rm -rf site/public site/resources site/static/pdf presentation-web/dist
	@rm -f $(PRESENTATION_PDF) $(LASTENHEFT_PDF) $(PFLICHTENHEFT_PDF) $(PROTOCOL_PDF) $(COMPARISON_PDF) $(GENERATED)

help:
	@printf '%s\n' \
		'Targets:' \
		'  make all            Build all five PDFs' \
		'  make presentation   Build the presentation PDF' \
		'  make spec|specs     Build Lastenheft.pdf and Pflichtenheft.pdf' \
		'  make lastenheft     Build Lastenheft.pdf' \
		'  make pflichtenheft  Build Pflichtenheft.pdf' \
		'  make testprotokoll  Build Testprotokoll.pdf' \
		'  make vergleich      Build Vergleich.pdf' \
		'  make web-presentation  Build presentation-web/dist (Reveal.js, needs Node.js)' \
		'  make site           Build the project page into site/public' \
		'  make serve          Show the project page at http://localhost:1313' \
		'  make clean          Remove the PDFs, generated files and LaTeX helper files' \
		'  make help           Show this help'
