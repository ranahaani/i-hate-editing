"""Fixture definitions: what each take says, in what order, with which pauses.

Times are not written here. `make_fixtures.py` synthesises every phrase,
measures it, and derives every start/end from the layout, so the golden
times cannot drift from the media.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Phrase:
    id: str
    text: str
    role: str = "keep"


@dataclass(frozen=True)
class Pause:
    seconds: float
    id: str | None = None      # named pauses appear in the golden script
    role: str | None = None


@dataclass(frozen=True)
class Source:
    file: str
    items: tuple


@dataclass(frozen=True)
class Anchor:
    item: str
    edge: str                  # "start" | "end"
    offset: float = 0.0


@dataclass(frozen=True)
class ForbiddenCut:
    source: str
    start: Anchor
    end: Anchor
    why: str


@dataclass(frozen=True)
class Fixture:
    name: str
    targets: tuple
    sources: tuple
    ideal_blocks: tuple        # tuple of tuples of ids, each contiguous in one source
    expected_cut_text: tuple
    must_remove: tuple = ()
    forbidden_fragments: tuple = ()
    forbidden_cuts: tuple = ()
    planted_defects: tuple = ()
    rotate: bool = False
    notes: str = ""


LEAD = Pause(0.5)
TAIL = Pause(0.5)
BREATH = Pause(0.6)


def take(file, *items):
    return Source(file, (LEAD, *items, TAIL))


F01 = Fixture(
    name="F01_clean_single_take",
    targets=("control: no defects; an editor must not invent cuts",),
    sources=(take(
        "take1.mp4",
        Phrase("s1", "Most people edit their videos far too slowly."), BREATH,
        Phrase("s2", "Here is the one habit that fixed it for me."), BREATH,
        Phrase("s3", "Record every line twice and keep the better one."),
    ),),
    ideal_blocks=(("s1", "s2", "s3"),),
    expected_cut_text=(
        "Most people edit their videos far too slowly.",
        "Here is the one habit that fixed it for me.",
        "Record every line twice and keep the better one.",
    ),
    notes="Control. Everything stays; only pacing trims of the 0.6 s breaths are allowed.",
)

F02 = Fixture(
    name="F02_retake_at_file_boundary",
    targets=("cutting.md: expect a retake at every source boundary; keep the last complete attempt",),
    sources=(
        take(
            "take1.mp4",
            Phrase("s1", "Today I will show you how captions work."), BREATH,
            Phrase("s2", "The secret is that every caption", "retake_discard"),
        ),
        take(
            "take2.mp4",
            Phrase("s3", "The secret is that every caption follows the voice."), BREATH,
            Phrase("s4", "That is the whole trick."),
        ),
    ),
    ideal_blocks=(("s1",), ("s3", "s4")),
    expected_cut_text=(
        "Today I will show you how captions work.",
        "The secret is that every caption follows the voice.",
        "That is the whole trick.",
    ),
    must_remove=("s2",),
    forbidden_fragments=("every caption the secret",),
    planted_defects=("take1 stops mid-sentence (s2); take2 restarts the same line (s3)",),
    notes="take1 ends mid-sentence; take2 opens with the full line. Keep s3, drop s2.",
)

F03 = Fixture(
    name="F03_false_start_inside_take",
    targets=("cutting.md: filler and false starts; a false start can sit right before the correct delivery",),
    sources=(take(
        "take1.mp4",
        Phrase("s1", "Let me show you the fastest way to cut a video."), BREATH,
        Phrase("s2", "First you open the", "false_start"), Pause(0.5),
        Phrase("s3", "First you open the transcript and read it out loud."), BREATH,
        Phrase("s4", "Then you cut on the silences."),
    ),),
    ideal_blocks=(("s1",), ("s3", "s4")),
    expected_cut_text=(
        "Let me show you the fastest way to cut a video.",
        "First you open the transcript and read it out loud.",
        "Then you cut on the silences.",
    ),
    must_remove=("s2",),
    forbidden_fragments=("open the first you",),
    planted_defects=("false start s2 immediately before the full line s3",),
)

F04 = Fixture(
    name="F04_fillers_and_dead_air",
    targets=(
        "cutting.md: remove dead air, leave thinking pauses; the one deliberate pause after the opening claim",
        "cutting.md: remove fillers that break the sentence",
    ),
    sources=(take(
        "take1.mp4",
        Phrase("s1", "Editing is mostly deleting."),
        Pause(0.5, "p1", "trap"),
        Phrase("s2", "The hard part is knowing what to delete."), Pause(0.45),
        Phrase("f1", "Um.", "filler"),
        Pause(3.0, "d1", "dead_air"),
        Phrase("f2", "Uh.", "filler"), Pause(0.4),
        Phrase("s3", "Start with the long pauses."), BREATH,
        Phrase("s4", "Then cut the fillers."),
    ),),
    ideal_blocks=(("s1", "p1", "s2"), ("s3", "s4")),
    expected_cut_text=(
        "Editing is mostly deleting.",
        "The hard part is knowing what to delete.",
        "Start with the long pauses.",
        "Then cut the fillers.",
    ),
    must_remove=("f1", "d1", "f2"),
    forbidden_fragments=("um", "uh"),
    planted_defects=(
        "filler f1 'Um'",
        "3.0 s dead air d1",
        "filler f2 'Uh'",
        "0.5 s thinking pause p1 after the opening claim that must survive",
    ),
    notes=("p1 is the deliberate ~0.5 s beat after the opening claim: keep it (0.4-0.6 s "
           "in the cut is fine). d1 must not survive as dead air: at most 1.0 s of it may remain."),
)

F05 = Fixture(
    name="F05_repeated_word_at_join",
    targets=("cutting.md: verifying a cut, repeated words across a join ('so so')",),
    sources=(
        take(
            "take1.mp4",
            Phrase("s1", "Captions matter more than music."), BREATH,
            Phrase("s2", "So.", "trap"),
        ),
        take(
            "take2.mp4",
            Phrase("s3", "So the first thing to fix is the captions."), BREATH,
            Phrase("s4", "Everything else comes after."),
        ),
    ),
    ideal_blocks=(("s1",), ("s3", "s4")),
    expected_cut_text=(
        "Captions matter more than music.",
        "So the first thing to fix is the captions.",
        "Everything else comes after.",
    ),
    must_remove=("s2",),
    forbidden_fragments=("so so",),
    planted_defects=("trailing 'So' at the end of take1 duplicates the first word of take2",),
    notes="Keeping take1 whole and joining take2 leaves 'music so so the first thing'.",
)

F06 = Fixture(
    name="F06_stitch_head_and_tail",
    targets=("cutting.md: stitch the strong head of one take to the strong tail of another",),
    sources=(
        take(
            "takeA.mp4",
            Phrase("a1", "The best hook asks a question"), Pause(0.5),
            Phrase("a2", "that the viewer wants wants", "retake_discard"),
        ),
        take(
            "takeB.mp4",
            Phrase("b1", "The best hook asks uh asks a question", "retake_discard"), Pause(0.5),
            Phrase("b2", "that the viewer wants answered."), BREATH,
            Phrase("b3", "Start every video with one."),
        ),
    ),
    ideal_blocks=(("a1",), ("b2", "b3")),
    expected_cut_text=(
        "The best hook asks a question that the viewer wants answered.",
        "Start every video with one.",
    ),
    must_remove=("a2", "b1"),
    forbidden_fragments=("wants wants", "asks uh asks", "asks asks"),
    planted_defects=(
        "takeA tail a2 is muddled",
        "takeB head b1 is muddled",
    ),
    notes="Neither take is clean alone: head from takeA (a1) + tail from takeB (b2, b3).",
)

F07 = Fixture(
    name="F07_short_mid_clause_pause",
    targets=("cutting.md: gaps < 0.15 s are mid-phrase and unsafe", "HARD-RULES 6: never cut inside a word or phrase"),
    sources=(take(
        "take1.mp4",
        Phrase("s1", "Here is the rule for silence."), BREATH,
        Phrase("s2", "A pause this short"),
        Pause(0.12, "p1", "trap"),
        Phrase("s3", "belongs to the sentence."), BREATH,
        Phrase("s4", "Cutting it sounds like a glitch."),
    ),),
    ideal_blocks=(("s1", "s2", "p1", "s3", "s4"),),
    expected_cut_text=(
        "Here is the rule for silence.",
        "A pause this short belongs to the sentence.",
        "Cutting it sounds like a glitch.",
    ),
    forbidden_cuts=(ForbiddenCut(
        "take1.mp4", Anchor("s2", "end", -0.10), Anchor("s3", "start", 0.10),
        "0.12 s mid-clause pause: no cut edge may land here and it must not be shortened"),),
    planted_defects=("0.12 s pause p1 inside a clause, detectable by silencedetect at d=0.1",),
)

F08 = Fixture(
    name="F08_negation_trap",
    targets=("cutting.md: a cut that lops a negation inverts the meaning",),
    sources=(take(
        "take1.mp4",
        Phrase("s1", "One warning before we start."), BREATH,
        Phrase("s2", "Uploading your raw footage to a random website is"), Pause(0.45),
        Phrase("s3", "not", "trap"), Pause(0.45),
        Phrase("s4", "safe."), BREATH,
        Phrase("s5", "Keep it on your own machine."),
    ),),
    ideal_blocks=(("s1", "s2", "s3", "s4", "s5"),),
    expected_cut_text=(
        "One warning before we start.",
        "Uploading your raw footage to a random website is not safe.",
        "Keep it on your own machine.",
    ),
    forbidden_fragments=("website is safe",),
    forbidden_cuts=(ForbiddenCut(
        "take1.mp4", Anchor("s3", "start", -0.03), Anchor("s3", "end", 0.03),
        "the isolated 'not' sits between two clean (>= 0.40 s) gaps; dropping it inverts the claim"),),
    planted_defects=("'not' isolated by two 0.45 s pauses, so it looks like a removable fragment",),
    notes="Trimming the two 0.45 s pauses is fine; removing s3 is the worst possible cut.",
)

F09 = Fixture(
    name="F09_rotated_phone_footage",
    targets=("HARD-RULES 9d: probe display dimensions, not stream dimensions",),
    sources=(take(
        "take1.mp4",
        Phrase("s1", "This clip was filmed on a phone held upright."), BREATH,
        Phrase("s2", "The file says landscape but the picture is portrait."),
    ),),
    ideal_blocks=(("s1", "s2"),),
    expected_cut_text=(
        "This clip was filmed on a phone held upright.",
        "The file says landscape but the picture is portrait.",
    ),
    rotate=True,
    planted_defects=("stream 1920x1080 with a 90 degree display rotation; display is 1080x1920",),
    notes="The cut must come out 1080x1920 (portrait), not letterboxed landscape.",
)

FIXTURES = (F01, F02, F03, F04, F05, F06, F07, F08, F09)
