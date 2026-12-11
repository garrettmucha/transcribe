"""Build tokenizer + train/dev/test windows for the from-scratch Phase B screen.

Source: fast.ai mirror of WikiText-103 (word-tokenised variant with <unk>), because the
original project archives / tokenizer were not available in this session. A NEW 1024-token
BPE tokenizer is trained here, so PPL values are NOT comparable with earlier project numbers.
"""
import argparse, csv, hashlib, json, sys
from pathlib import Path
import numpy as np
from tokenizers import Tokenizer, models, trainers, pre_tokenizers, decoders

CTX = 96
csv.field_size_limit(10**9)

def articles(path, limit_bytes=None, skip=0):
    n = 0
    with open(path, newline="", encoding="utf-8") as f:
        for i, row in enumerate(csv.reader(f)):
            if i < skip or not row:
                continue
            yield row[0]
            n += len(row[0])
            if limit_bytes and n >= limit_bytes:
                return

def windows(tok, arts, first_id=0):
    W, A = [], []
    for k, enc in enumerate(tok.encode_batch(arts)):
        ids = np.asarray(enc.ids, dtype=np.int16)
        m = len(ids) // (CTX + 1)
        if m:
            W.append(ids[: m * (CTX + 1)].reshape(m, CTX + 1))
            A.append(np.full(m, first_id + k, dtype=np.int32))
    return np.concatenate(W), np.concatenate(A)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--train-bytes", type=int, default=45_000_000)
    ap.add_argument("--dev-articles", type=int, default=300)
    ap.add_argument("--tokenizer", default="", help="reuse a saved tokenizer.json instead of training one")
    a = ap.parse_args()
    src, out = Path(a.src), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    all_train = list(articles(src / "train.csv"))
    n_total = len(all_train)
    dev_arts = all_train[-a.dev_articles:]            # tail of train.csv, never trained on
    train_arts, n = [], 0
    for t in all_train[: n_total - a.dev_articles]:
        train_arts.append(t); n += len(t)
        if n >= a.train_bytes:
            break
    del all_train
    test_arts = list(articles(src / "test.csv"))
    if a.tokenizer:
        tok = Tokenizer.from_file(a.tokenizer)
    else:
      tok = Tokenizer(models.BPE(unk_token=None))
      tok.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
      tok.decoder = decoders.ByteLevel()
      tr = trainers.BpeTrainer(vocab_size=1024, initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
                               special_tokens=[], show_progress=False)
      tok.train_from_iterator(train_arts[:4000], tr)
    assert tok.get_vocab_size() == 1024, tok.get_vocab_size()
    tok.save(str(out / "tokenizer.json"))
    man = {"ctx": CTX, "vocab": 1024, "source": "s3.amazonaws.com/fast-ai-nlp/wikitext-103.tgz",
           "train_csv_articles_total": n_total}
    for name, arts in [("train", train_arts), ("dev", dev_arts), ("test", test_arts)]:
        W, A = windows(tok, arts)
        np.save(out / f"{name}_windows.npy", W); np.save(out / f"{name}_articles.npy", A)
        man[name] = {"articles": len(arts), "windows": int(len(W)), "targets": int(len(W) * CTX),
                     "chars": sum(map(len, arts)),
                     "sha256": hashlib.sha256(W.tobytes()).hexdigest()}
        print(name, man[name], flush=True)
    (out / "manifest.json").write_text(json.dumps(man, indent=1))

if __name__ == "__main__":
    main()
