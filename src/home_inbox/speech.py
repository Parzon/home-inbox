"""Make text fit to be read aloud: no Markdown, no addresses, no line breaks, not too long."""

SENTENCE_ENDS = ".!?।"
"""The marks that end a sentence. The last one is the danda of Hindi and Marathi."""


def speakable(text: str) -> str:
    """`text` as one line that a voice can read. These steps, in this order:

      1. "[words](address)" becomes "words", when the words have no square brackets and the address no
         white space or parentheses in it
      2. any other web address, from "http://" or "https://" in any mix of capitals to the next white space, becomes
         "a link"
      3. The text is split at line breaks (str.splitlines). From the beginning of each line one mark is removed with the
         white space around it, when white space follows it: one or more "#", ">", "-", "*", "•", or a number with "." or ")"
      4. in each line, "*" and "`" are removed and "_" becomes a space; each run of white space becomes one space, with
         none at either end; lines that are empty then are dropped
      5. the lines are joined with a space. A line that has another one after it and does not end in one of
         SENTENCE_ENDS or in ":", ";" or "," gets a "." first, so that the voice pauses

    So "## Milk\\n- *two* litres\\n- see https://a.example/x" gives "Milk. two litres. see a link", and text that has
    nothing to read gives "".
    """
    raise NotImplementedError


def shorten(text: str, most_characters: int) -> str:
    """`text` with at most `most_characters` characters (at least 2), cut where a voice can stop.

    Short enough text is returned unchanged. Otherwise the result is the longest beginning of `text` that fits and
    ends with one of SENTENCE_ENDS that is followed by a space. When there is none, it is the longest beginning that is
    followed by a space and leaves room for a "…", with that "…" added; when there is none of these either, the
    first `most_characters` - 1 characters and "…".
    """
    raise NotImplementedError
