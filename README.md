# Gwent Deck Tracker for Linux

Shows which cards your opponent has played in GWENT, which known decks fit best, and what they probably have left.

- Reads the opponent's leader and each card they play
- Compares them with more than 6,000 decks saved on your PC
- Saves every match, with your record against each faction

It only looks at the screen and reads Gwent's own log file. It does not read the game's memory, change the game or press any keys,
and it saves no pictures while you play. It works offline; the internet is used only when you choose
**Update deck list**, **Search these cards online** or click a deck.

## What you need

- Linux with a desktop that supports window sharing (made and tested on KDE Plasma with Wayland)
- Gwent from Steam, in English, in a 16:9 resolution such as 1920x1080 or 2560x1440

On Arch, CachyOS and similar:

```bash
sudo pacman -S --needed git pyside6 python-numpy python-pillow python-gobject gst-plugin-pipewire gst-plugins-base tesseract tesseract-data-afr
```

The Afrikaans text data is used on purpose: it reads the Latin letters of the card names.
Other distributions have the same parts under other package names, but have not been tested.

## Start it

```bash
git clone https://github.com/Trix3ll/gwent-deck-tracker.git
cd gwent-deck-tracker
python3 tracker.py
```

1. Click **Start watching** and pick the Gwent window.
2. Play. Cards appear as your opponent plays them.
3. If a card is missed, add it with **+ Add card**.

**More** holds the match history, the online search and the deck list update. Update it after new cards come out:
the tracker only knows cards that are in the list.

## Good to know

- This is an early version. In its first live match, against the AI, it read 12 of 16 cards. None were wrong, 4 were missed.
- "Probably left" is an estimate from similar decks, not something the tracker can see.
- Wins and losses are saved only in matches against real players.
- If the start or end of a match is not noticed, Gwent's log was not found. Give its folder yourself:
  `GWENT_LOGS="/path/to/CDProjektRED/Gwent" python3 tracker.py`

## Tests

`python3 tests.py` checks the window and the counting. The picture tests are skipped, because the screenshots they need are not included.

## Licence and credits

The code is under the [MIT licence](LICENSE). The deck list is not: it is by [el8ted](https://github.com/el8ted/gwentdecksearch)
and for non-commercial use only. See [NOTICE.md](NOTICE.md) for this and the notes about Gwent.
