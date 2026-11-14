# FrameMaker binary format notes

The project's main record of what we know about the binary `.fm` and `.book`
formats. There is no public specification, so everything here is learned from
sample files. This is clean-room work: no Adobe code, SDKs, FDK headers or
third-party FrameMaker parsers are consulted or used.

For each finding, note **which sample files and versions** it was checked
against, and mark anything not yet confirmed as **(hypothesis)**.

Status: no sample files have been examined yet (2026-11-14).

## How to explore

`tools/fmexplore.py` (standard library only) has the basic tools:

```sh
python3 tools/fmexplore.py hexdump sample.fm --start 0 --length 0x200
python3 tools/fmexplore.py strings sample.fm --utf16   # offsets in hex
python3 tools/fmexplore.py find sample.fm "Some body text"
python3 tools/fmexplore.py diff before.fm after.fm     # byte regions that differ
python3 tools/fmexplore.py common a.fm b.fm c.fm       # strings in every file
python3 -m fm2md info sample.fm                        # signature and version
```

Most useful technique: two files that differ by one edit (one word typed,
one paragraph tag changed, one character tag applied). `diff` then points at
where that thing is stored.

Put sample files under `samples/` (git-ignored, since they may be
proprietary). Name them so the version is obvious, e.g. `samples/fm12/…`.

## Signature (header line)

Confirmed by: the handoff brief only; no samples checked yet.

- A binary document starts with ASCII `<MakerFile X.Y>`, for example
  `<MakerFile 12.0>`. (hypothesis for versions 6 to 11)
- A binary book is expected to start with `<BookFile X.Y>`. (hypothesis)
- MIF (text) starts with `<MIFFile X.YY>` and MIF books with `<Book X.YY>`.
  The tool recognises these only to reject them with a clear message.
- `fm2md/signature.py` parses `<Keyword version>` from the first 64 bytes.
- Still to learn: what follows the `>` (padding, a newline, binary data), and
  whether the version text differs in format between releases.

## Header layout

Unknown.

## Text runs

Unknown. Questions to answer:

- Is body text stored as plain bytes, in a legacy 8-bit encoding (FrameMaker
  Roman for older versions), UTF-8 or UTF-16? Does this change by version
  (Unicode support arrived around FrameMaker 8)?
- Is text stored in reading order, or in a separate flow/page structure?
- How are paragraph boundaries marked?
- Is any of it compressed?

## Paragraph and character tags

Unknown. Tag names appear as readable strings in samples (per the brief),
probably in a catalog table. Still to learn: how a paragraph refers to its
tag (index, offset, inline name) and how character formatting is applied to a
run (tag reference vs. inline overrides).

## Book files

Unknown. Need the ordered list of chapter file paths and how they are encoded
(absolute or relative, path separators, encoding).

## Differences between versions

| Version | Signature seen | Notes |
| --- | --- | --- |
| 6 to 12 | not yet | no samples examined |
