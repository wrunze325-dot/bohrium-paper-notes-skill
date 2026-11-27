# A Synthetic Study of Anchor-Faithful Note Taking

## Abstract
We study whether structured notes can be verified against the source paper. We introduce an anchor
contract that binds every note item to a parsed paragraph. On a synthetic benchmark of 120 papers the
anchor resolution rate reaches 0.98 while unanchored summaries reach only 0.41.

## 1 Introduction
Manual note taking is slow and inconsistent. Existing summarization tools produce fluent prose but
lose the link back to the source. We argue that notes must remain checkable after they are written.

## 2 Method
We parse each paper into paragraphs with stable identifiers. Every note item must cite at least one
paragraph and quote a contiguous span of the original text. A verifier then checks the quote as a
substring and checks that reported numbers appear in the cited paragraph.

## 3 Experiments
We evaluate on 120 papers from three disciplines. The proposed pipeline resolves 0.98 of anchors and
preserves 0.96 of numeric claims. A baseline summarizer resolves 0.41 of anchors and preserves 0.62 of
numeric claims.

## 4 Results
The anchor-first pipeline improves anchor resolution from 0.41 to 0.98 and numeric fidelity from 0.62
to 0.96. Errors that remain are concentrated in mathematics-heavy papers where display equations are
split across text blocks.

## 5 Limitations
Our evaluation uses synthetic and public papers, not the private cases of any benchmark. Quotes are
checked as substrings, so a faithful paraphrase is reported as a failure unless it is marked as such.

## 6 Conclusion
Anchors make notes auditable. We release the contract and the verifier so that other readers can
reproduce the checks and extend them.
