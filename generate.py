"""Generate latent transactions first; render a separate dossier and evaluator key."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from random import Random
from datetime import datetime, timedelta, timezone
from common import DATA, ROOT, ROLES, checksum, get, put
from network import LEX, pretrain


def family(rng, start, variant, i):
    def stamp(h):
        return (start+timedelta(hours=h)).isoformat()
    def token():
        return "%012x" % rng.getrandbits(48)

    fid = "S"+token()
    po = "P"+token()
    sku = "X"+token()
    pair = {}
    docs = {}
    gold = {}
    lock = rng.choice([None]*4 + ["new", "revise"])
    # Transactions are independent of the order in which attachments arrive.
    qty, cents = rng.randint(8, 250), rng.randint(85, 2400)
    def money(n):
        return f"{n//100}.{n%100:02d}"
    def terms(q, c):
        return dict(sku=sku, pieces=q, usd_each=money(c), usd_total=money(q*c))
    def pack():
        return {"inner": "I"+token()[:4], "outer": "O"+token()[:4]}
    a = terms(qty, cents)
    b = terms(qty+rng.randrange(0, 3), cents+rng.choice([0, 0, 1]))
    p, q = pack(), pack()
    field = rng.choice(["inner", "outer", None])
    if field:
        q[field] = p[field]
    base = dict(a, **p, keep="K"+token(), po=po)
    for phase, offset in [("new", 0), ("revise", 24)]:
        current = dict(terms=a, pack=p) if not offset else dict(terms=b, pack=q, base=base)
        refs = {}
        for j, (role, truth) in enumerate(current.items()):
            old = {"terms": terms(qty+7, cents+3), "pack": pack(),
                   "base": dict(base, outer="O"+token()[:4], pieces=qty+1,
                                usd_total=money((qty+1)*cents))}[role]
            # Version numbers restart after a cycle change. Re-export time may be later.
            rollover = rng.random() < (.26 if variant != "bundle" else .44)
            rev = rng.randrange(3, 10)
            era = rng.randrange(1, 8)
            later = rng.random() < (.46 if variant != "bundle" else .33)
            recent = rng.random() < .68
            direct = rng.random() < .72
            for fresh, values in [(False, old), (True, truth)]:
                name = "D"+token()
                title = rng.sample(LEX[j], rng.choice([1, 2]))
                if rng.random() < (.36 if variant != "bundle" else .62):
                    title.extend(rng.sample(LEX[(j+1)%3], 2))
                title = " ".join(title)
                if variant == "relay":
                    title = "fw thread "+title
                elif variant == "bundle":
                    title = "digest "+ " ".join(reversed(title.split()))
                docs[name] = dict(role=role, title=title, po=po, released=True,
                                  cycle=era+int(rollover and fresh),
                                  revision=(1 if rollover else rev+1) if fresh else rev,
                                  issued=stamp(offset+int(recent == fresh)),
                                  direct=int(direct == fresh),
                                  available_at=stamp(offset+3+j+3*int(later == fresh)),
                                  values=values)
                if fresh:
                    refs[role] = name+"#/values"
            # A sister order and a withheld draft must never enter the ranker.
            for foreign in (True, False):
                docs["D"+token()] = dict(docs[name], po="P"+token() if foreign else po,
                                         released=foreign, revision=99, values=old)
        cut = stamp(offset+12)
        docs["D"+token()] = dict(docs[name], revision=100, available_at=cut, values=old)
        alert = None
        if phase == lock:
            alert = "D"+token()
            docs[alert] = dict(role="pause", available_at=stamp(offset+10), po=po,
                               released=True, values={"reason": "await_confirmation"})
        key = fid+"-"+phase
        pair[key] = {"po": po, "since": stamp(offset), "cutoff": cut}
        if alert:
            gold[key] = dict(po=po, action="hold", reason=alert+"#/values/reason")
        else:
            after = dict(current["terms"], **current["pack"], po=po)
            if offset:
                after["keep"] = base["keep"]
            delta = {k: [base[k], v] for k, v in after.items() if offset and base[k] != v}
            gold[key] = dict(po=po, action=phase, values=after, changes=delta, evidence=refs)
    return dict(family=fid, variant=variant, cases=pair, docs=docs), gold


def build(folder, config):
    rng = Random(config["generator_seed"])
    day = datetime(2035, 1, 1, tzinfo=timezone.utc)
    groups = [("train", config["train"], "plain")]
    groups += [(f"gate{n+1}", config["block"], "relay") for n in range(config["rounds"])]
    groups += [("held", config["held"], "bundle")]
    index = {}
    for split, count, style in groups:
        dst = folder / split
        dst.mkdir(parents=True)
        answers = {}
        families = []
        for k in range(count):
            raw, gold = family(rng, day, style, k)
            day += timedelta(days=3)
            fid = raw["family"]
            families.append(fid)
            put(dst / (fid+".json"), raw)
            answers.update(gold)
        put(folder / (split+".key"), answers)
        index[split] = families
    put(folder / "index.json", index)
    put(folder / "classifier.json", pretrain())


if __name__ == "__main__":
    if list(DATA.iterdir()):
        raise SystemExit("Refusing to replace a dataset")
    build(DATA, get(ROOT / "config.json"))
