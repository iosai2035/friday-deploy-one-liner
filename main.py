#!/usr/bin/env python3
"""One Line, Real Pain: Deploying on a Friday.

A tiny, honest joke-selection engine. It holds a pool of original
candidate one-liners about Friday deploys and scores each one with
transparent craft rules, then writes the deterministic winner to
/output/entry.txt (falling back to ./entry.txt).

Craft rules encoded below, drawn from standard one-liner practice:
  * a true, recognisable observation beats a generic slogan;
  * the setup builds an expectation, the punchline breaks it,
    and the funniest, most specific word lands last;
  * specific beats generic (a clock time, a named pager, a
    rollback button all beat the word "bad");
  * padding is cut: lines over ~110 characters are penalised;
  * stock phrasing everyone has already seen is penalised hard.

Standard library only. No network. No randomness: same input,
same winner, every run.
"""

import os
import re
import sys

MAX_LEN = 140
SOFT_LEN = 110

# ---------------------------------------------------------------------------
# Candidate pool: 14 original lines, varied mechanisms.
#   misdirection, rule-of-three, reversal, analogy, exaggeration.
# Every line is a single line, <= 140 chars, about deploying on Friday.
# ---------------------------------------------------------------------------
CANDIDATES = [
    # misdirection: confident announcement, quiet confession
    "Deploying at 4:59pm on Friday because I trust our rollback button the way sailors trust a screen door.",
    # rule of three, punch last
    "Friday deploy checklist: tests green, feature flag ready, weekend already wearing a PagerDuty costume.",
    # reversal: the deploy is not the risk, the calendar is
    "The code was ready Tuesday; my courage only shipped Friday at 5pm, right as on-call opened its eyes.",
    # analogy
    "A Friday deploy is a group project where everyone else logs off and the pager adopts you.",
    # exaggeration, specific time
    "I pushed to prod Friday 4:59pm and my calendar renamed Saturday 'rollback appreciation day'.",
    # misdirection: safety feature as the threat
    "Our canary deploy went fine Friday; it was the other 99% of traffic that filed the incident.",
    # reversal: feature flag as escape hatch that is also locked
    "I hid the Friday release behind a feature flag, then realised the flag needed a deploy too.",
    # rule of three
    "Friday rules: no meetings after three, no deploys after four, no exceptions explained to PagerDuty at midnight.",
    # analogy, weekend-ruining alert
    "Deploying Friday is mailing yourself a 3am alarm clock and calling it a release note.",
    # exaggeration
    "One tiny Friday hotfix later, my weekend plans were just watching dashboards like weather radar.",
    # misdirection: confidence performed for the team
    "I said 'ship it' Friday with total confidence, then quietly opened the rollback runbook in a private tab.",
    # reversal: the weekend deploys you
    "On Friday you don't ship code; the on-call rotation ships you.",
    # specific-token stack, punch last
    "4:59pm Friday deploy: green build, empty office, one brave click, and PagerDuty clearing its throat.",
    # analogy / confession
    "My Friday deploy had a canary, a flag, and a prayer; only the prayer had been tested.",
]

# Concrete tokens that make a line recognisable instead of generic.
SPECIFIC_TOKENS = {
    "4:59": 6,
    "5pm": 5,
    "3am": 5,
    "midnight": 4,
    "pagerduty": 7,
    "pager": 5,
    "rollback": 6,
    "on-call": 6,
    "feature flag": 6,
    "flag": 3,
    "canary": 5,
    "runbook": 5,
    "dashboard": 4,
    "hotfix": 4,
    "prod": 4,
    "ship it": 3,
    # The real pain is the ruined weekend, so naming it counts.
    "weekend": 4,
    "saturday": 4,
    "logs off": 3,
    "tests green": 3,
    "green build": 3,
}

# Phrases so stock they read as copied, however true they are.
STOCK_PHRASES = [
    "never deploy on friday",
    "don't deploy on friday",
    "do not deploy on friday",
    "i don't always deploy",
    "but when i do",
    "friday deploy, monday regret",
    "deploy on friday, fix on monday",
]

# Words that, placed at the very end, land the punch.
PUNCH_ENDINGS = {
    "pagerduty", "rollback", "midnight", "throat", "prayer",
    "costume", "eyes", "incident", "too", "you", "radar",
    "tab", "note", "day", "door",
}

FRIDAY_WORDS = ("friday",)
DEPLOY_WORDS = ("deploy", "ship", "push", "release", "hotfix", "prod")


def score_line(line):
    """Return (total, breakdown dict) for one candidate line."""
    text = line.strip()
    low = text.lower()
    parts = {}

    # On-subject gate: must name Friday and a deploy concept.
    on_subject = any(w in low for w in FRIDAY_WORDS) and any(
        w in low for w in DEPLOY_WORDS
    )
    parts["on_subject"] = 20 if on_subject else -100

    # Concision: full marks at/under the soft limit, then a
    # per-character tax; hard fail past the competition limit.
    n = len(text)
    if n > MAX_LEN:
        parts["length"] = -100
    elif n <= SOFT_LEN:
        parts["length"] = 10
    else:
        parts["length"] = 10 - (n - SOFT_LEN)

    # Specificity: concrete tokens, each counted once. Longest
    # match wins and consumes its span, so "feature flag" is not
    # also counted as "flag", nor "pagerduty" as "pager".
    remaining = low
    specificity = 0
    for token, weight in sorted(
        SPECIFIC_TOKENS.items(), key=lambda kv: -len(kv[0])
    ):
        if token in remaining:
            specificity += weight
            remaining = remaining.replace(token, " ", 1)
    parts["specificity"] = specificity

    # Concision bonus: under 100 chars, shorter still earns a
    # little, because concision is judged, not just the cap.
    parts["brevity"] = max(0, (100 - n) // 15) if n <= MAX_LEN else 0

    # Structure: a turn (comma / semicolon / colon) after the setup
    # suggests setup -> punchline rather than a flat statement.
    parts["turn"] = 6 if re.search(r"[,;:]", text) else 0

    # Rule of three: two or more list separators before the punch.
    parts["rule_of_three"] = 4 if len(re.findall(r"[,;]", text)) >= 2 else 0

    # Punch-last: final word carries the joke.
    words = re.findall(r"[a-z0-9:']+", low)
    last = words[-1] if words else ""
    parts["punch_last"] = 8 if last in PUNCH_ENDINGS else 0

    # Originality: stock phrasing is heavily taxed.
    parts["stock_penalty"] = -25 * sum(1 for p in STOCK_PHRASES if p in low)

    # Single line only.
    parts["single_line"] = 0 if "\n" not in text else -100

    return sum(parts.values()), parts


def pick_winner(candidates=CANDIDATES):
    """Deterministically pick the highest-scoring line.

    Ties break toward the shorter line, then pool order, so the
    result never depends on dict or hash ordering.
    """
    scored = []
    for index, line in enumerate(candidates):
        total, parts = score_line(line)
        scored.append((total, -len(line), -index, line, parts))
    scored.sort(reverse=True)
    total, _neglen, _negidx, line, parts = scored[0]
    return line, total, parts, scored


def self_check(line):
    assert 1 <= len(line) <= MAX_LEN, f"length {len(line)} out of range"
    assert "\n" not in line.strip(), "winner must be a single line"
    low = line.lower()
    assert "friday" in low, "winner must mention Friday"
    assert any(w in low for w in DEPLOY_WORDS), "winner must mention deploying"
    for candidate in CANDIDATES:
        assert len(candidate) <= MAX_LEN, f"candidate too long: {candidate!r}"
        assert "\n" not in candidate, "candidate must be single-line"


def write_output(line):
    """Write to /output/entry.txt, falling back to ./entry.txt."""
    for path in ("/output/entry.txt", os.path.join(os.getcwd(), "entry.txt")):
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(line + "\n")
            return path
        except OSError:
            continue
    raise OSError("could not write entry.txt anywhere")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    line, total, parts, scored = pick_winner()
    self_check(line)

    if "--check" in argv:
        print(f"self-check OK: {len(line)} chars, single line, on subject")
        print(line)
        return 0

    path = write_output(line)
    print(line)
    print(f"chars: {len(line)}/{MAX_LEN}  score: {total}")
    print("breakdown: " + ", ".join(f"{k}={v}" for k, v in parts.items()))
    print(f"written to: {path}")
    if "--all" in argv:
        print("\nfull ranking:")
        for rank, (t, _nl, _ni, cand, _p) in enumerate(scored, 1):
            print(f"{rank:2}. [{t:3}] ({len(cand):3} chars) {cand}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
