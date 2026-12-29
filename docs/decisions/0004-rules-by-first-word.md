# 0004. Files are sorted by a word, not by a model

Date: 2026-12-29

**Situation.** "idea: a lamp" should end up in the idea box. A model could decide where each note belongs.

**Choice.** A short list of rules in `inbox.toml`: a kind, a first word, or both, lead to the ideas, the reading list or a folder of notes. The first rule that fits wins, and everything else is a note. In typed text the word needs a colon; in a transcript a comma or a full stop will do, because that is what a transcription engine writes after a pause. Measured on 29 December 2026: 16 of 30 transcripts had no mark at all, so a spoken idea needs none. Results are plain files, and the program never changes or deletes one it has made.

**Rejected.** Letting the model choose: it is wrong now and then, silently, and text from a web page could steer it.

**Cost.** The owner has to say the word. A forgotten word means a note, never a loss.
