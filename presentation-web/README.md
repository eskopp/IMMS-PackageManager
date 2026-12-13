# Web presentation

The slides of `../Praesentation/imms-rion-inor.tex` (German) as a web page for talks in the browser. It is a small Reveal.js application and does not depend on the Hugo site. The Beamer PDF stays the second, independent form of the same talk. The two are written separately, a change in one is not copied to the other by a tool.

On the project page it is published at `/presentation/`, the PDF at `/pdf/imms-rion-inor.pdf`.

## Run it

You need Node.js 22 or newer.

```bash
cd presentation-web
npm ci
npm start      # builds dist/ and serves http://127.0.0.1:8080/presentation/
```

`npm run build` only builds `dist/`. The folder is plain static files and also opens from the file system (`dist/index.html`). If `../Praesentation/imms-rion-inor.pdf` exists (`make presentation` in the repository root), `npm start` serves it at `/pdf/imms-rion-inor.pdf` for the download link.

## Test it

```bash
npx playwright install chromium   # once
npm test
```

The tests (Playwright, `tests/`) open every slide in seven window sizes (16:9 from 800 to 3840 pixels wide, a 4:3 projector, a phone) and check that nothing is cut off or runs into the footer. They also check the keys, the buttons, full screen, that nothing moves, that no request leaves the own host, that chemistry formulas render, and that `dist/` contains no file that is not used.

They also compare the slides with `../Praesentation/imms-rion-inor.pdf`: the same number of slides, the same title and subtitle on every slide, and the same numbers on every slide. The numbers matter because the test counts on the slides come from `docs/spezifikation/gen_testverzeichnis.py` through the PDF. When a count changes, the test names the slide, and the slide has to be changed by hand. Without the PDF these checks are skipped on your machine, in the workflow a missing PDF fails them. The tests run in the workflow `docs-pdf.yml`, and a failure fails the workflow.

`npm run screenshots` writes a picture of every slide to `screenshots/` (16:9 and 4:3) for a look by eye. Do that after every change of a slide, the tests do not see what looks wrong.

## Layout

```
src/index.html      all slides, one <section> per slide
src/theme.css       the Beamer design (TU Ilmenau colours) on a 1280 x 720 px slide
src/init.js         Reveal settings, footer with the logos, buttons
src/figures/*.svg   figures, made from TikZ (see below), committed
src/images/*.svg    the two logos, made from the PDFs of the Beamer presentation
figures-src/        the TikZ sources, make.sh and logos.sh
scripts/build.mjs   copies src/, the used files of the dependencies and the two photos to dist/
scripts/serve.mjs   a tiny local server for npm start and the tests
tests/              Playwright tests
```

## Write a slide

A slide is a `<section data-section="Name of the section">` in `src/index.html`. The footer and the number come from the script.

```html
<section data-section="Stand">
  <h2>Title</h2>
  <p class="subtitle">Subtitle</p>
  <div class="content">
    <ul><li>An item</li></ul>
  </div>
</section>
```

- Building blocks in `theme.css`: `.columns` (with the width of each child in `style="flex-basis: ..px"`), `.block` and `.block.alert` (title and body), `pre.code`, `.small` and `.foot` for smaller text, `.centered`, `ol` with orange numbers. `.content` centres its children in the free area between the subtitle and the footer.
- Formulas use KaTeX (`$...$` inline, `$$...$$` as a block), chemistry with mhchem (`$\ce{2H2 + O2 -> 2H2O}$`). The slides have no formulas today, the support is there for later talks.
- There are no fragments, animations or transitions, on purpose. `theme.css` switches them off for the whole page.
- Syntax highlighting is not included (the plugin of Reveal.js is 900 KB with every language). Code is plain `<pre class="code">`.
- Pictures that run over the edge of the slide get `data-bleed`, the tests do not count them as cut off.

## Figures from TikZ

`figures-src/name.tex` is a standalone TikZ file (the colours and styles are in `figure-styles.tex`), `figures-src/make.sh` turns every one of them into `src/figures/name.svg` (needs `latex` and `dvisvgm`). The size of an SVG is the size on the slide, a figure that was scaled in Beamer gets its width in the `style` attribute of the `<img>`. The text of a figure becomes paths, so write an `alt` text where it is used. The SVG is committed, the build needs no LaTeX.

## Images and logos

The slides use two photos (`chip.jpg`, `campus.jpg`) and two logos (TU Ilmenau, IMMS). They are the files of the Beamer presentation in `../Praesentation/images/`. The build copies the photos unchanged from there. The logos are converted from PDF to SVG without changing the drawing (`figures-src/logos.sh`). The photo of the campus is 9 MB, it is shipped as it is.

- The photos and the logo of the TU Ilmenau come from the Beamer template of the TU Ilmenau. The IMMS logo was taken from the website of IMMS as a vector drawing.
- **The rights to use and publish these photos and logos have not been clarified.** Neither the TU Ilmenau nor IMMS has given permission for this project, and nothing here assumes one. Publishing them in this repository and on the project page does not mean that they may be reused. Before the slides are used or passed on beyond their present state, the rights have to be clarified or the images removed.
- The same files are in the PDF of the presentation. Until this web presentation they were shown on the project page as slide images.
- The other pictures of the template folder (`bib.jpg`, `humbold.jpg`, `sci1.png`, `sci2.png`) are not used here and not published.

## Dependencies

Reveal.js, KaTeX (with mhchem) and the font Arimo come from npm (`package.json`, `package-lock.json`) and are installed with `npm ci`. Dependabot proposes updates. `scripts/build.mjs` copies only the files the page uses into `dist/`, with their licences. KaTeX loads from `vendor/katex` (`katex.local` in `src/init.js`), the default of the Reveal.js math plugin would load it from a CDN. The fonts of KaTeX are woff2 only.

| Package | Licence |
|---|---|
| reveal.js | MIT |
| katex | MIT |
| @fontsource/arimo (Arimo) | SIL Open Font License 1.1 |
