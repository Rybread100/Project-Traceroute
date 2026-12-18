# Course report (IEEE conference format)

`main.tex` is the project report in the IEEE Conference Proceedings template (`IEEEtran`).
Rules from the course: at most **6 pages including references**; extra material goes in the
appendix (after the references), and the report must be complete without the appendix.
Current length: 4 pages of report and references, plus 1 page of appendix.

- **Overleaf:** New Project > Upload Project, and upload `main.tex` and `references.bib`.
  Figures are drawn in TikZ/pgfplots inside `main.tex`, so no image files are needed.
- **Locally (TeX Live):** `make` builds `main.pdf`; `make clean` removes build files.

Every number comes from `docs/findings.md` and `results/` (07-evaluation/report.md for Table II).
If you rerun experiments, update the numbers in `main.tex` by hand.
Before submitting: fill in author last names, university and e-mail addresses (marked TODO).
