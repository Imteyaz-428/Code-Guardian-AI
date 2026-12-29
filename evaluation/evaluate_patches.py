from __future__ import annotations

import argparse
import json
from pathlib import Path

from backend.services.patch_verification import PatchVerificationService


def evaluate_patches(manifest_json: Path, output_dir: Path) -> dict:
    """
    manifest_json format:
    [
      {
        "id": "TC01",
        "repo_root": "path/to/repo",
        "relative_file": "app/db.py",
        "proposed_source_path": "evaluation/patches/tc01_fixed.py",
        "run_tests": true
      }
    ]
    """
    items = json.loads(manifest_json.read_text(encoding="utf-8"))
    verifier = PatchVerificationService()

    details: list[dict] = []
    syntax_passed = 0
    tests_run_count = 0
    tests_passed = 0
    verified = 0
    total_duration = 0.0

    for item in items:
        proposed = Path(item["proposed_source_path"]).read_text(encoding="utf-8")
        res = verifier.verify(
            repository_root=item["repo_root"],
            relative_file=item["relative_file"],
            proposed_source=proposed,
            run_tests=bool(item.get("run_tests", True)),
        )
        details.append({"id": item["id"], **res})
        total_duration += res["duration_seconds"]
        if res["syntax_passed"]:
            syntax_passed += 1
        if res["tests_run"]:
            tests_run_count += 1
            if res["tests_passed"]:
                tests_passed += 1
        if res["status"] == "verified":
            verified += 1

    total = len(items)
    summary = {
        "total_patches": total,
        "syntax_pass_rate": round(syntax_passed / total, 4) if total else 0.0,
        "test_pass_rate": round(tests_passed / tests_run_count, 4) if tests_run_count else 0.0,
        "verified_rate": round(verified / total, 4) if total else 0.0,
        "rejected_rate": round((total - verified) / total, 4) if total else 0.0,
        "mean_duration_seconds": round(total_duration / total, 3) if total else 0.0,
        "details": details,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "patch_evaluation.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate proposed patches.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("evaluation/results"))
    args = parser.parse_args()

    res = evaluate_patches(args.manifest, args.out)
    print(
        f"Patches: {res['total_patches']} | "
        f"Syntax: {res['syntax_pass_rate']:.1%} | "
        f"Tests passed: {res['test_pass_rate']:.1%} | "
        f"Verified: {res['verified_rate']:.1%}"
    )