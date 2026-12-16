# Error analysis

## Scope and method

This review covers all nine answers scored below `correct` in the
600-token `translated_vector` run (`results/hebrew_translated_vector_600.jsonl`).
The original judge scored 33 of 42 answers as correct.

Eight flagged cases came from the 18 manually written Hebrew questions.
That subset had a Recall@5 of 94.4% and 10 of 18 answers scored as correct.
The retrieved passages were reviewed for those eight cases. Row 26 is
included from the original review and still requires a passage-level check.
Row numbers refer to the saved evaluation results.

## Primary category counts

| Category | Cases | Rows |
|---|---:|---|
| Answer generation error | 3 | 12, 14, 16 |
| Retrieval missed supporting passages | 2 | 4, 17 |
| Named entity changed during translation | 1 | 8 |
| Supporting evidence missing, cause unconfirmed | 1 | 9 |
| Unclear answer wording | 1 | 10 |
| Possible judge error | 1 | 26 |
| **Total** | **9** | |

## Case review

### Tokyo–Osaka high-speed rail (row 4)

**Retrieval missed supporting passages.** The retrieved passages identified
the Tokaido Shinkansen, but omitted its 1964 opening and its status as the
first purpose-built high-speed railway. The question asked for both the
line's name and what made it distinctive.

### LE BAL, Paris (row 8)

**Named entity changed during translation.** The English query replaced
LE BAL with Centre Pompidou, and the expected LE BAL URL was absent from
the top five.

### Names of the Thames (row 9)

**Supporting evidence missing, cause unconfirmed.** The retrieved passages
contained Tamesis and Tamisiam, but lacked the reference forms Tamis and
Temes. Check the full indexed article to determine whether retrieval missed
a supporting passage or the reference needs revision.

### ShortCutz Amsterdam (row 10)

**Unclear answer wording.** The source says that the jury selects the
monthly winner, but the Hebrew answer garbled who makes the selection.
The judge's stated reason focused on excessive detail.

### Casa de la Arquitectura, Madrid (row 12)

**Answer generation error.** The source distinguishes the museum's founding
in 2006 from its inauguration in 2023. The answer opens by calling 2023 the
founding year.

### Buckingham Palace residents (row 14)

**Answer generation error.** The sources say Charles III lives at Clarence
House and conducts official business at Buckingham Palace. The answer opens
by saying the monarch lives at the palace. The translation also changed
the question from present to past tense.

### Romics and Palazzo Massimo (row 16)

**Answer generation error.** The retrieved Romics passage gives October
for the autumn edition, but the answer says June. The answer correctly
identifies Termini as the station near Palazzo Massimo. The judge also
misread the Romics passage as supporting June.

### Musée de l’Homme and Musée Carnavalet (row 17)

**Retrieval missed supporting passages.** Both expected URLs were found,
but the retrieved Musée de l’Homme passage lacked the expected details
about human evolution and cultural diversity. The answer covered Carnavalet.

### Santorini wine aromas (row 26)

**Possible judge error.** The judge cited “malt iodide,” a phrase that does
not appear in the answer. Check the retrieved passage and assess the answer's
wording before revising the label.


## Conclusion

Eight of the nine flagged cases had full URL-level recall. Reviewing
the retrieved passages showed why that metric alone was insufficient.
In three cases, the answer misstated information that was available
in the retrieved passages. In two other cases, the expected page
appeared in the top five, but the passages lacked details needed to
answer the question. One query also replaced LE BAL with Centre
Pompidou before retrieval.

These findings make multipart handling the R3 experiment with the
broadest potential impact on answer quality. The latency work remains
the first implementation priority because the R3 plan sets a separate
target of reducing p95 latency from 9.4 seconds to below 6 seconds.

## Experiments ranked by potential failure coverage

| Rank | Experiment | Cases it could address | Why |
|---|---|---|---|
| 1 | Partial answers and multipart questions | Up to 3 (rows 4, 16, 17) | Search for each part separately to improve evidence coverage in rows 4 and 17. Verify each part against its source to catch errors like the wrong month in row 16. |
| 2 | Multilingual embeddings without query translation | 1 clear candidate (row 8) | Searching with the original Hebrew query would bypass the LE BAL mistranslation. The experiment must still verify that the correct page is retrieved. |
| 3 (tie) | Latency profiling | 0 direct answer-quality fixes | Identify which stages contribute most to p95 latency. |
| 3 (tie) | Streaming on `/ask` | 0 direct answer-quality fixes | Measure whether users see the first token sooner. Track time to first token separately from end-to-end latency. |
| 3 (tie) | Compare and select the final configuration | 0 direct answer-quality fixes | Choose a configuration using measured answer quality and latency. |

The case counts are hypotheses for the next evaluation. Recheck the
listed rows and run the full evaluation to see which failures are
resolved and whether any previously correct answers regress.