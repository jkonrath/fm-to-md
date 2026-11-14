# AGENTS.md

Guidance for AI coding agents (Claude Code and others) working in this repository.
Read this file before making changes, and keep it current as you work.

## Project status

`fm-to-md` is at its very beginning. As of the initial commit the repository
contains only a README, with no source code, dependencies, build system or
tests yet. The sections below are scaffolding: fill them in as the project
takes shape, and replace any "not yet decided" note as soon as a decision is
made.

## Purpose

A converter from Adobe FrameMaker documents (`fm`) to Markdown (`md`).

Still to be decided, and to be recorded here once settled:

- **Input format.** Native FrameMaker `.fm`/`.book` files are binary, so
  converters usually read MIF (Maker Interchange Format), FrameMaker's text
  export, instead. Note which input(s) are supported and how users produce them.
- **Output flavor.** CommonMark, GitHub Flavored Markdown, a
  static-site-generator dialect, etc.

## Design and architecture

Not yet decided. When code is added, describe here:

- **Pipeline.** The stages a document passes through, for example
  read/parse the source, build an intermediate representation, transform it,
  and render Markdown. Name the module or file that owns each stage.
- **Intermediate representation.** The data model between parsing and
  rendering, if there is one, and why it looks the way it does.
- **Entry points.** The CLI command(s), library API, or both, and how they map
  onto the pipeline.
- **Mapping rules.** How source constructs (headings, lists, tables, cross
  references, images, conditional text, variables, etc.) map to Markdown, and
  what is dropped or approximated when there is no direct equivalent.
- **Directory layout.** A short map of the top-level folders and what lives in
  each.

Keep this section a summary. Put long design notes in `.claude/docs/` (see
below) and link to them from here.

## Tools and dependencies

Not yet decided. When chosen, list here:

- Language and minimum version.
- Package/dependency manager and the lockfile it uses.
- Key libraries (parsers, Markdown renderers) and why each was chosen.
- How to set up a development environment.
- How to build, run, test, lint and format, as exact commands.

## Documenting your changes (required)

Every agent that changes this repository must document the change here, in the
same commit or pull request as the change itself:

1. **Update the relevant section above** whenever you change the architecture,
   add or remove a dependency or tool, add a command, or change how things are
   built, run or tested. This file should always describe the code as it is now,
   not as it was.
2. **Add an entry to the change log below** for any non-trivial change. Keep it
   short: the date, what changed, and why. Newest entries go first.
3. **Remove what is no longer true.** Delete or rewrite outdated statements
   rather than leaving them alongside the new ones.

If a change needs more explanation than fits comfortably here (a design
rationale, a format mapping table, a tricky edge case, research notes on the
source format), write it up as a Markdown file under `.claude/docs/` and link to
it from this file. Create new files there as needed; use short, descriptive,
kebab-case names such as `.claude/docs/table-conversion.md`.

## Additional documentation

Detailed docs live in `.claude/docs/`. Index them here as they are added:

- _(none yet)_

## Change log

- **2026-11-14:** Stated that `fm` means Adobe FrameMaker in the Purpose
  section.
- **2026-11-14:** Added this AGENTS.md and the `.claude/docs/` folder for
  agent-maintained documentation.
