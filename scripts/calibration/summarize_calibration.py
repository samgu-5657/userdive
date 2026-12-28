"""Print a compact text summary of reports/coordinate_calibration.json to reports/coordinate_calibration_summary.txt."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # scripts/calibration/ -> project root
r = json.loads((ROOT / "reports" / "coordinate_calibration.json").read_text(encoding="utf-8"))
o = [json.dumps({k: r[k] for k in ("environment", "server", "capture", "summary")}, ensure_ascii=False, indent=1)]
for run in r["runs"]:
    o.append(f"RUN input={run['model_input_size']} expected_tokens={run['expected_image_tokens']} "
             f"measured_tokens_incl_markers={run.get('measured_image_tokens_incl_markers')}")
    for t in run["targets"]:
        if "hypotheses" not in t:
            o.append(f"  {t['region']}: {t.get('verdict')} raw={t.get('raw_output', '')[:200]!r}")
            continue
        h = t["hypotheses"]
        c = h["C_model_input_pixels"]
        o.append(f"  {t['region']:<13} {t['name'][:28]!r:<31} rect={t['rect']} raw={t['parsed']['raw_point']} "
                 f"fmt={t['parsed']['format']} | C={c['screen']} dx={c['dx']} dy={c['dy']} d={c['dist']} in={c['inside']} "
                 f"| A d={h['A_relative_1000']['dist']} in={h['A_relative_1000']['inside']} "
                 f"| B d={h['B_capture_pixels']['dist']} in={h['B_capture_pixels']['inside']} | {t['verdict']}")
        o.append("      OUT: " + t["raw_output"].replace("\n", " / ")[:300])
o.append("CROP " + json.dumps(r["crop_test"], ensure_ascii=False)[:2000])
(ROOT / "reports" / "coordinate_calibration_summary.txt").write_text("\n".join(o) + "\n", encoding="utf-8")
