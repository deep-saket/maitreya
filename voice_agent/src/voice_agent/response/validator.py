"""Conservative extractive safety gate, not comprehensive factual verification."""

import re


def normalized(text):
    return re.sub(r"\s+", " ", text).strip().casefold()


def grounded_text(generated, canonical_answers):
    """Accept only exact extracts of supplied answers; otherwise return canonical data.

    A free-form paraphrase cannot be proven grounded by schema or lexical overlap.
    The conservative fallback is intentional until an evaluated claim checker exists.
    """
    canonical = "\n\n".join(answer for answer in canonical_answers if answer)
    candidate = normalized(generated)
    source = normalized(canonical)
    sentences = [
        normalized(part)
        for part in re.split(r"(?<=[.!?])\s+|\n+", generated)
        if part.strip()
    ]
    # Require all canonical qualifications to remain: only verbatim complete answer(s).
    if candidate and candidate == source:
        return generated.strip(), "exact_canonical_match"
    if sentences and candidate == normalized(canonical.strip('"')):
        return generated.strip(), "exact_canonical_match"
    return canonical, "canonical_fallback_unverified_generation"


def engagement_text(generated):
    allowed = {
        "i see.",
        "go on.",
        "i’m following.",
        "i'm following.",
        "i am following.",
        "i'm listening.",
        "i’m listening.",
    }
    return generated.strip() if normalized(generated) in allowed else "I’m following."
