# Suomen Tuutori

A daily Finnish word notebook that runs on this computer.

## Start

    ./run.sh

Then open http://127.0.0.1:8000. Stop with Ctrl+C.

Needs `uv`, a signed-in Claude Code (`claude`) and internet for new words.
Cards use your Claude plan's usage limits (three calls per word).
For Opus instead of Sonnet: `SUOMI_MODEL=opus ./run.sh`

## Practise

"Practise" gives one B2-C1 English sentence per word of a day. Write it in Finnish and press Check
for a score, a corrected version and an explanation of each mistake. One Claude call writes the
day's sentences, and each check is one call.

## Where things come from

- **Sourced:** inflection tables and definitions from Wiktionary; example sentences from
  Tatoeba, by self-declared native speakers; pictures from Wikimedia Commons.
- **Written by Claude:** meaning in plain words, rections and their examples, phrases, spoken forms,
  translations Tatoeba lacks, and synonyms or related words Wiktionary does not list. These carry no
  label. Two further Claude checks remove anything either one doubts.
- Voice: Piper, `fi_FI-harri-medium` (synthetic).

A checked card can still contain mistakes.

Your words, pictures and audio are in `data/`. Copy that folder to back them up.
