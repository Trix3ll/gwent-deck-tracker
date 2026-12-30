"""Find the opponent's likely deck and what is probably left in it, from the cards seen so far."""
import collections, datetime, json, math, pathlib

FACTIONS = {"MO": "Monsters", "NG": "Nilfgaard", "NR": "Northern Realms", "ST": "Scoia'tael", "SK": "Skellige", "SY": "Syndicate"}

LEADER = 1  # knowing the leader is worth as much as this many cards


class Decks:
    def __init__(self, path):
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        self.cards, self.scraped = d["cards"], d["scrapedAt"][:10]
        newest = datetime.date.fromisoformat(self.scraped)
        self.decks = []
        for x in d["decks"]:
            cards, leader = collections.Counter(), None
            for i, n in x["cards"]:
                t = self.cards[str(i)]["type"]
                if t == "leader": leader = str(i)
                elif t != "stratagem": cards[str(i)] = n
            date = x.get("updated", "")[:10]
            age = max(0, (newest - datetime.date.fromisoformat(date)).days) if date else 365
            self.decks.append(dict(name=x["name"], url=x["url"], updated=date, cards=cards, leader=leader,
                                   faction=self.cards[leader]["faction"], weight=0.25 + math.exp(-age / 180)))

    def faction(self, seen):
        votes = collections.Counter()
        for i, n in seen.items():
            c = self.cards[i]
            if c["faction"] != "NE" and "secondaryFaction" not in c: votes[c["faction"]] += n
        if not votes:  # only two-faction cards so far: go by their main faction
            votes.update(self.cards[i]["faction"] for i in seen if self.cards[i]["faction"] != "NE")
        return votes.most_common(1)[0][0] if votes else None

    def guess(self, seen, leader=None, skip=None):
        """(ranked [(deck, matched)], {(card, copy): chance})"""
        fac = self.faction(seen) or leader and self.cards[leader]["faction"]
        if not (seen or leader): return [], {}
        found = []
        for d in self.decks:
            if d is skip or fac and d["faction"] != fac: continue
            m = sum(min(n, d["cards"][i]) for i, n in seen.items() if i in d["cards"])
            if m or d["leader"] == leader: found.append((d, m))
        fits = lambda d, m: m + LEADER * (d["leader"] == leader)
        found.sort(key=lambda x: (-fits(*x), -x[0]["weight"]))
        # every missing card makes a deck much less likely, but one or two created cards must not rule it out
        best = fits(*found[0]) if found else 0
        chance, whole = collections.Counter(), 0
        for d, m in found[:400]:
            w = d["weight"] * math.exp(-1.6 * (best - fits(d, m))); whole += w
            for i, n in d["cards"].items():
                for k in range(seen.get(i, 0), n): chance[i, k] += w
        # smoothing: with few decks to go on, nothing is certain
        return found, {k: v / (whole + 0.6) for k, v in chance.items()}
