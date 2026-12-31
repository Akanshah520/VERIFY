"""Score VERIFY against the hand-read labels in eval/golden_labels.json.

    python eval/score.py                          # no key or photos needed
    python eval/score.py --photos image_corpus    # full run, uses Groq

The free Groq plan is limited, so --photos waits between photos and saves
each answer. Run it again to retry only the photos that failed.
"""
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app.agent.lookup import find  # noqa: E402

LIVE_RESULTS = HERE / "v2_results.json"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def cas_numbers(names, product_type):
    return {e["cas_number"] or e["name"] for n in names for e in find(n, product_type)}


def score(title, pairs):
    tp = sum(len(truth & found) for truth, found in pairs)
    fp = sum(len(found - truth) for truth, found in pairs)
    fn = sum(len(truth - found) for truth, found in pairs)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    print(f"{title}\n  {len(pairs)} products  found {tp}  missed {fn}  false alarms {fp}  "
          f"precision {precision:.2f}  recall {recall:.2f}")
    return precision, recall


def offline(golden):
    v1 = {r["image"].split("\\")[-1]: r["agent_response"]["_details"] for r in read_json(HERE / "v1_results.json")}
    v1_pairs, matcher_pairs = [], []
    for label in golden:
        old = v1[label["image"]]
        if old.get("extraction_error"):
            continue
        kind = label["product_type"]
        truth = cas_numbers(label["listed_substances"], kind)
        names_v1_read = [h["ingredient"] for h in old["confirmed_hits"] + old["reasoned_hits"]]
        v1_pairs.append((truth, {h["match"]["cas_number"] for h in old["confirmed_hits"]}))
        matcher_pairs.append((truth, cas_numbers(names_v1_read, kind)))
    before = score("v1, as it ran", v1_pairs)
    after = score("v2 matching, on the same names v1 read", matcher_pairs)

    typed = [(cas_numbers(g["listed_substances"], g["product_type"]),
              cas_numbers(g["ingredients"], g["product_type"])) for g in golden]
    perfect = score("v2 matching, if every label is read perfectly", typed)
    return before, after, perfect


def with_photos(golden, folder, wait, fresh):
    from app.agent.graph import agent
    from app.agent.photo import prepare

    done = read_json(LIVE_RESULTS) if LIVE_RESULTS.exists() and not fresh else {}
    todo = [g for g in golden if g["image"] not in done]
    for i, label in enumerate(todo):
        photo = folder / label["image"]
        if not photo.exists():
            print(f"{label['image']}: photo not found, skipped")
            continue
        report = agent.invoke({"image_b64": prepare(photo.read_bytes())})["report"]
        print(f"{label['image']}: {report['summary']}")
        if report.get("error_kind") == "daily_limit":
            break
        if report.get("error_kind") != "rate_limit":
            done[label["image"]] = report
            LIVE_RESULTS.write_text(json.dumps(done, indent=2), encoding="utf-8")
        if i < len(todo) - 1:
            time.sleep(wait)

    pairs = []
    print("\nMistakes:")
    for label in golden:
        if label["image"] in done:
            listed = set(label["listed_substances"])
            flagged = {h["match"]["name"] for h in done[label["image"]]["flagged"]}
            pairs.append((listed, flagged))
            if listed != flagged:
                print(f"  {label['image']}: missed {sorted(listed - flagged) or 'nothing'}, "
                      f"false alarms {sorted(flagged - listed) or 'none'}")
    # Unreadable photos stay in, so their listed substances count as missed.
    unreadable = sum(r["status"] == "unreadable" for r in done.values())
    score(f"\nv2, full run ({unreadable} photos reported as unreadable)", pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--photos", type=Path, help="folder with the photos")
    parser.add_argument("--labels", type=Path, default=HERE / "golden_labels.json")
    parser.add_argument("--wait", type=int, default=60, help="seconds between photos")
    parser.add_argument("--fresh", action="store_true", help="ignore saved answers and read every photo again")
    args = parser.parse_args()
    labels = read_json(args.labels)
    if args.photos:
        with_photos(labels, args.photos, args.wait, args.fresh)
    else:
        offline(labels)
