# NPL NSW Intelligence Engine

Finds the key moments in NPL NSW match commentary and opens the video at each one.

- **Moments:** goals, own goals, disallowed goals, penalties, cards, substitutions, shots, saves, near
  misses, corners, free kicks, offsides and injuries. Each kind can be switched on or off.
- **Filters:** by team, by player, or every line that names a player.
- **Click to watch:** each moment opens the video a few seconds early.
- **Commentator analysis:** who is named most, praise against criticism, and the most excited minutes.
- **Official check:** compares goals, cards, substitutions and penalties with your SofaScore files or an
  NPL NSW match report, and lists what was missed or is not on record.
- **Live:** turns a match's sound into text on your computer and filters it while the match is played.

## Start it

On Windows, install [Python](https://www.python.org/downloads/) 3.10 or newer and double-click `run.bat`.
Anywhere else:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-speech.txt
uvicorn app.main:app --port 8000
```

Then open http://localhost:8000. Matches are kept in memory and forgotten when it stops.

## Where the commentary comes from

| Source | What it needs |
|---|---|
| **Video: Find key moments** | Nothing. Reads the video's own transcript, the quickest way when it has one. YouTube refused it on the one real try (2 January 2027). If it does and `GEMINI_API_KEY` is set, Google's Gemini listens to the public video instead (`GEMINI_MODEL` changes the model). Transcripts are kept in `transcripts/`, so a video is read once. |
| **Paste transcript** | Nothing. The dependable way to use YouTube's transcript: choose *Show transcript*, copy it, and paste it with the video link. `.srt` and `.vtt` text also works. |
| **Video: Play and listen** | For a video without a transcript. Chrome or Edge on a computer. The match plays on the page and Whisper, a speech model, turns the commentary into text **on your computer**. No key, and the sound is not sent anywhere. Share this tab with its sound when asked. |
| **Match report** | A link on nplnsw.com.au or footballnsw.com.au. `NPL_REPORT_HOSTS` allows more sites. |
| **Live** | Chrome or Edge on a computer. Listens to another tab or the microphone with the same speech model. Typed lines also work. |

The speech model (`small.en`, about 500 MB) is downloaded once from huggingface.co, the first time you listen. After that it
works without that site. If your computer cannot keep up, the page shows how far behind it is and nothing is lost; set
`WHISPER_MODEL=base.en` for a faster, less accurate model. What was heard is saved as text in `transcripts/heard-*.txt`,
which can be pasted into *Paste transcript* later. `python scripts/speech_speed.py file.wav` measures the speed.

A match **saved as a video file** does not need playing: `python scripts/listen_to_video.py match.mp4` listens to it, saves the
transcript and lists the moments. Add `--event` with a SofaScore match id, or `--url` with its YouTube link, to compare with
the official record.

Fetching the transcript uses `youtube-transcript-api`, which is not an official YouTube service, and YouTube's
terms restrict automated access. If YouTube refuses, YouTube is not asked again
another way, and the page offers listening or pasting.

If no commentary can be read, the page gives an error. It never shows made-up moments. Set `NPL_SAMPLE_MODE=1` to get
fixed sample lines for development.

## SofaScore

The engine reads the CSV files of a `sofascore-scraper` folder next to this one, or wherever `SOFASCORE_DIR`
points. It only reads them, and sends nothing anywhere. It uses them for:

- the two teams and their players, found from the video link when `videos_user.csv` or `videos.csv` lists it
- the official goals, cards, substitutions and penalties
- where kick-off and the second half are in the video (`video_times_*.csv`), which lines up match minutes
  with the video. You can also type these times on the page.

## How accurate is it?

**Not yet measured on real NPL commentary.** That needs real transcripts with the right answers marked.
What has been checked:

- `scripts/score_detection.py` scores the rules on 24 invented lines. It shows that they handle the lines
  they were written for, nothing more.
- On 1 January 2027 the Match Stats reader was tried on the 82 NPL NSW reports with such a block among the
  site's latest 120 posts. The goals it read matched the score in 80. The other two reports contradict themselves.
- The SofaScore reading rules were tried on the owner's 515 matches. In 458 of the 471 with incidents and a
  score, the goals listed matched the score. Most of the others looked like penalty shoot-outs or incomplete records,
  and the page says when goals are missing from a record.
- Gemini's timed, 20-minute-window reading has only been tested with a stand-in, not the real service.

The detection is a set of hand-written rules, so unusual phrasing will be missed. Moments the rules are not
confident about are marked *unsure*. Run the official check on a few matches to see how it does.

## API

Interactive documentation is at http://localhost:8000/docs while it runs.

## Run the tests

```bash
pytest -v
```

## Run the detection-accuracy check

```bash
python scripts/score_detection.py
```
Scores `app/patterns.py` against `fixtures/labeled_moments.json` — which is **synthetic,
hand-written data**, not real broadcast commentary (see the file's own `_meta` block).
Treat the resulting numbers as "does it handle the cases we wrote down," not "real-world
accuracy."

## Run the performance benchmark

```bash
# in one terminal
NPL_SAMPLE_MODE=1 uvicorn app.main:app --port 8000
# in another, get the PID from the first terminal's process list (or `pgrep -f uvicorn`)
python scripts/bench.py --base-url http://localhost:8000 --requests 20 --pid <server_pid>
```

## Run the security scan

```bash
pip install bandit
bandit -r app/
```

## Check the page in a browser

```bash
node scripts/verify_frontend.js   # needs Node with Playwright
```

## Project layout

```
index.html          The page, served at /
run.bat             Starts everything on Windows
app/
  main.py           The API
  commentary.py     Timed commentary lines, and the parser for every transcript format
  transcript.py     Gets a video's commentary from YouTube's transcript, or through Gemini
  speech.py         Turns sound into text on this computer
  match_report.py   Reads match reports from league websites
  patterns.py       The detection rules, and merging and correcting moments over a whole match
  entities.py       Team and player names
  analysis.py       Mentions, tone and excitement
  official.py       SofaScore files, Match Stats blocks, and the comparison
  match_time.py     Finds the match minute in a sentence of a report
  video_anchor.py   Estimates video positions for a report from known reference points
tests/              pytest suite
fixtures/           Invented labelled lines for scripts/score_detection.py
ralph/, PRD.md, HANDOFF.md, QUALITY_AUDIT.md, COST.md   History of the first version
```

## Next

Run a few real NPL transcripts through it with the official check, and turn every miss or false hit into a
line in `tests/test_detection.py`.
