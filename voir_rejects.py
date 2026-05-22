import json, random
data = [json.loads(l) for l in open("output/audit_rejected_test.jsonl", encoding="utf-8")]
random.seed(42)
sample = random.sample(data, min(10, len(data)))
for d in sample:
    print(f"[{d['reject_reason'][:50]}] {d['question'][:80]}")
