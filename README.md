# hebrew-voice-control

Offline Hebrew voice control for Windows. Hold Left Ctrl (or tap it once) and speak.

Installed copies download new versions from the `app` folder of the `main` branch,
so **everything pushed there is installed automatically**.

## Publishing a version

1. Change `app/voice.py` and raise `VERSION`.
2. Run `python publish.py` (needs `numpy` and `rapidfuzz`). It runs the tests and
   writes `app/update.json`.
3. Commit and push to `main`.

New messages need a recording: add them to `PHRASES` in `app/voice.py` and run
`tools/make_speech.py` (the tests say so when one is missing).

A version that does not start is rolled back on the PC and never tried again, so a
fix needs a higher version number.

## On the PC

- `start.bat` starts `launcher.py`, which installs updates and runs `voice.py`.
  Updates never replace these two.
- `update_url.txt` holds the address to update from. Without it there are no updates:
  `https://raw.githubusercontent.com/YANIV3487/hebrew-voice-control/main/app`
- `settings.json` holds settings for that PC, for example `{"MUTE_WHILE_LISTENING": false}`.
  `{"SPEAK": false}` turns the voice off.

Python and the speech models are not in this repository. They are in the portable folder.

## Third-party parts

- [TinyASR](https://github.com/dkaraush/tinyasr), Apache 2.0, slightly changed
  (`app/tinyasr/tinyasr-changes.patch`)
- The Hebrew voice: [Phonikud](https://github.com/thewh1teagle/phonikud) "shaul", MIT
- [whisper.cpp](https://github.com/ggml-org/whisper.cpp), MIT
