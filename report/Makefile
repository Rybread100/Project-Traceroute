# Build the IEEE report: `make` -> main.pdf ; `make pages` checks the 6-page limit.
main.pdf: main.tex references.bib
	latexmk -pdf -interaction=nonstopmode -halt-on-error main.tex

pages: main.pdf
	@pdfinfo main.pdf | grep Pages

clean:
	latexmk -C main.tex
.PHONY: pages clean
