"""Planted text cases for verify.repeated_runs(), no ASR involved.

Each case carries two truths:

- `expect`: the adjacent repeats a mechanical detector must report. This is
  what rules/cutting.md:117-120 asks of it ("The detector flags adjacent
  repeats mechanically"), so it is what precision and recall are scored on.
- `defect`: whether the repeat is a seam artefact. Grammatical doubles such as
  "that that" are real speech; the rule leaves that call to the editor, so it
  is reported but not gated.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    id: str
    text: str
    expect: tuple          # normalised hits, longest first; () = nothing to flag
    defect: bool
    kind: str


LONG = "every single caption has to follow the voice or the whole edit feels wrong to people"  # 16 words

CASES = (
    # stutters at a join
    Case("so_so_join", "Captions matter more than music. So. So the first thing to fix", ("so",), True, "stutter"),
    Case("the_the", "open the the transcript and read it", ("the",), True, "stutter"),
    Case("and_and", "and and then you cut", ("and",), True, "stutter"),
    Case("case_insensitive", "We We should start", ("we",), True, "stutter"),
    Case("apostrophe", "don't don't upload it", ("dont",), True, "stutter"),
    Case("triple", "go go go", ("go",), True, "stutter"),
    Case("single_letter_i", "I I think this works", ("i",), True, "stutter"),
    Case("wants_wants", "that the viewer wants wants answered", ("wants",), True, "stutter"),
    # phrase and whole-sentence repeats across a join
    Case("two_gram", "this tool this tool saves time", ("this tool",), True, "phrase"),
    Case("three_gram", "the best hook the best hook asks a question", ("the best hook",), True, "phrase"),
    Case("sentence", "Start every video with one. Start every video with one.",
         ("start every video with one",), True, "sentence"),
    Case("sentence_9", "That is the whole trick and it always works well. "
         "That is the whole trick and it always works well.",
         ("that is the whole trick and it always works well",), True, "sentence"),
    Case("sentence_16", f"{LONG}. {LONG}.", (LONG,), True, "sentence"),
    Case("two_separate", "this tool this tool is is great", ("this tool", "is"), True, "phrase"),
    Case("segment_tokens", ("Record every line twice", "Record every line twice and keep it"),
         ("record every line twice",), True, "phrase"),
    # grammatical doubles: mechanically adjacent repeats, not defects
    Case("that_that", "I know that that is true", ("that",), False, "grammatical"),
    Case("had_had", "she had had enough by then", ("had",), False, "grammatical"),
    Case("is_is", "what it is is a habit", ("is",), False, "grammatical"),
    Case("very_very", "it is very very fast", ("very",), False, "grammatical"),
    # no adjacent repeat at all
    Case("clean_sentence", "Most people edit their videos far too slowly.", (), False, "clean"),
    Case("non_adjacent", "the cat and the dog and the bird", (), False, "clean"),
    Case("separated_phrase", "this tool is great and this tool is fast", (), False, "clean"),
    Case("negation", "Uploading your raw footage to a random website is not safe.", (), False, "clean"),
    Case("single_letter_a", "a a b", (), False, "clean"),
    Case("punctuation_only", "Wait , what ? Really .", (), False, "clean"),
    Case("near_repeat", "edit edits edited", (), False, "clean"),
    Case("empty", "", (), False, "clean"),
    Case("alternating", "yes no yes no maybe", ("yes no",), False, "grammatical"),
)


def tokens(case):
    return list(case.text) if isinstance(case.text, tuple) else case.text.split()
