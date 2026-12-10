"""Text normalization applied IDENTICALLY to reference and hypothesis before WER/CER.

Steps (deliberately simple, so the choice is easy to defend in the report):
  1. Unicode NFKC, lowercase.
  2. Separators inside numbers are removed ("1,000" and "1.000" -> "1000", "3.5" -> "35"), so
     both English and Indonesian number formatting compare equal. Decimals lose their point,
     which is harmless for WER because reference and hypothesis are treated the same way.
  3. Hyphens/underscores/slashes become spaces ("end-to-end" -> "end to end").
  4. Apostrophes are removed ("don't" -> "dont").
  5. All other punctuation is removed.
  6. Whitespace is collapsed.
Number WORDS are NOT converted to digits ("lima" != "5"): write references the way the system is
expected to output them and state this limitation in the report.
"""
import re
import unicodedata


def normalize(text: str) -> str:
    """Return the normalized text used for WER/CER (see the module docstring)."""
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"(?<=\d)[.,](?=\d)", "", t)
    t = re.sub(r"[-_/]", " ", t)
    t = re.sub(r"['’`]", "", t)
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()
