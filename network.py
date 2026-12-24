"""Small title classifier. No access to orders, policy or adjudication."""
from math import exp, tanh
from random import Random
from common import ROLES

LEX = (("invoice", "quantity", "terms", "quote", "cost"),
       ("carton", "mark", "label", "pack", "shipping"),
       ("draft", "copy", "archive", "sheet", "ledger"))
VOCAB = sum(LEX, ())


def forward(net, title):
    x = [int(w in title.split()) for w in VOCAB] + [1]
    layers = [x]
    for matrix in net:
        z = [sum(a*b for a, b in zip(row, x)) for row in matrix]
        if matrix is net[-1]:
            p = [exp(a-max(z)) for a in z]
            layers.append([a/sum(p) for a in p])
        else:
            x = [tanh(a) for a in z] + [1]
            layers.append(x)
    return layers


def pretrain():
    rng = Random(197)
    net = [[[rng.uniform(-.3, .3) for _ in range(m+1)] for _ in range(n)]
           for m, n in [(15, 10), (10, 6), (6, 3)]]
    examples = [(k, " ".join(rng.sample(lex, 2) + [rng.choice(VOCAB)]))
                for k, lex in enumerate(LEX) for _ in range(60)]
    loss = []
    for _ in range(8):
        rng.shuffle(examples)
        hits = 0
        for k, title in examples:
            state = forward(net, title)
            p = state[-1]
            hits += p.index(max(p)) == k
            grad = [a-int(j == k) for j, a in enumerate(p)]
            for i in (2, 1, 0):
                x = state[i]
                back = [(1-v*v)*sum(g*r[j] for r, g in zip(net[i], grad))
                        for j, v in enumerate(x[:-1])]
                for row, g in zip(net[i], grad):
                    for j, v in enumerate(x):
                        row[j] -= .055*g*v
                grad = back
        loss.append(hits)
    return {"weights": [[[round(w, 10) for w in row] for row in mat] for mat in net],
            "online_hits": loss, "classes": ROLES}
