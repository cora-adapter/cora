"""Convert reviewed Lite Skill teaching exports. No automatic joins or raw span text."""
import json, re, sys
from pathlib import Path
for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    row=json.loads(line)
    if row.get("approved") is not True or row.get("verified") is not True:
        continue
    if not re.fullmatch(r"[a-zA-Z0-9_-]+\.md",row["procedure"]):
        raise ValueError("invalid procedure")
    features={"query":row["symptom"]}
    for item in row.get("span",{}).get("attributes",[]):
        for k in ("retries","failures"):
            if item["key"]=="lite_skill.telemetry."+k:
                value=str(item["value"]["intValue"])
                if k in features or not re.fullmatch("[0-9]{1,10}",value) or int(value)>4294967295:
                    raise ValueError("invalid counter")
                features[k]=int(value)
    print(json.dumps({"input":features,"source":row["procedure"]}))
