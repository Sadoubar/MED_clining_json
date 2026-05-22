import json, random
data = [json.loads(l) for l in open("output/tagged_v2_complementaires.jsonl", encoding="utf-8")]
random.seed(42)
for d in random.sample(data, 10):
    print(f"[{d['type_question'][:18]:18s}] {d['question'][:100]}")
