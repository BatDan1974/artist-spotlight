# Curated cover lists

One CSV per artist, named after the artist (`brian-bolland.csv`, `jock.csv`, `frank-miller.csv`,
`mike-allred.csv`, `neal-adams.csv`, `norm-breyfogle.csv`).

| column | what to put |
| --- | --- |
| series | the series name as Comic Vine spells it, e.g. `Animal Man` |
| start_year | the year that run started, to pick the right volume (e.g. Wonder Woman `1987`, not the 1942 or 2006 runs) |
| issues | one issue (`1`), a range (`1-63`) or a list (`1, 5, 9-12`) |
| note | optional: your own line for the card's quote panel and caption |
| image | optional: a direct link to the exact cover image, for variants Comic Vine can't identify |
| first | optional: `yes` to post this row before any random picks |
| variant | optional: words in Comic Vine's caption for the variant image, e.g. `1:100`, when the artist only did a variant |

Every pick is still checked against Comic Vine's credits. If Comic Vine doesn't credit the artist
with that cover, it's skipped, so a slip in the list can't put the wrong art on a card.
An artist with no CSV falls back to random confirmed covers from Comic Vine.
