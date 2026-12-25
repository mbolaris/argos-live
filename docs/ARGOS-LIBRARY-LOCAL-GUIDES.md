# Your own guides in Argos Library

Argos Library shows the owner's own Markdown guides on a shelf called **Your area**, beside the field guides and books.
The guides stay in the owner's home folder. They are not part of this repository or the archive drives.

## Where they go

Put `.md` files in `~/Documents/Local survival guides` on the machine that runs the library. Use `--local FOLDER` for another place.
With no folder, or an empty one, the shelf does not appear. A new or changed file shows the next time a page is opened; nothing needs restarting.

- Pictures (`.png`, `.jpg`, `.webp`) go in the same folder: `![What it shows](map.png)`. Selecting a picture enlarges it.
- Guides can link to each other by file name: `[Water](1-water.md)`.
- `- [ ] Something to do` becomes a box that can be ticked. Ticks are kept with the saved pages, so every device shows the same list.
- `README.md`, links to other places, subfolders and all other file types are ignored.

A guide may start with a short block. Every line is optional:

```
---
title: Finding and treating water
short: Water
summary: One sentence for lists and search.
source: Where the facts came from
license: Private
---
```

Without it, the first heading is the title and the opening text is the summary. `short` is the name on the book's spine.

## Who can read them

The library answers only on the machine itself and through its Tailscale address (see `scripts/phone/one-address.sh`).
Anyone who can open the library there can read the guides, so check who shares that network before adding something private.
Pictures are served only to the library's own page. Book pages have another address and cannot read guides or pictures.

The Argos assistant does not search these guides. Its archive tool reads only the archive drives.

## Tests

`tests/test_archive_library.py`, class `LocalGuideTests`. Never add a real guide to this repository, even as a test file.
