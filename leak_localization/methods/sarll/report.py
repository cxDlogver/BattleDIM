from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
import re


from wdn_ld.leak_detection.methods.paths import LOCALIZATION, historical_outputs, output_directory


def lambda_sort_key(name: str) -> float:
    match = re.search(r"lambda_([0-9.]+)$", name)
    return float(match.group(1)) if match else float("inf")


def pct(value: float) -> str:
    return f"{value * 100:.2f}%"


def load_rows(results_dir) -> list[dict]:
    rows: list[dict] = []
    for csv_path in sorted(results_dir.glob("lambda_*/csv_export/summary_all_thresholds.csv")):
        lambda_name = csv_path.parents[1].name
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                rows.append(
                    {
                        "lambda": lambda_name,
                        "threshold": float(row["threshold"]),
                        "leak_num": int(row["leak_num"]),
                        "tp": float(row["tp"]),
                        "fp": float(row["fp"]),
                        "total": float(row["total"]),
                        "num": float(row["num"]),
                        "tpr": float(row["tpr"]),
                        "fpr": float(row["fpr"]),
                        "success": float(row["success"]),
                        "S": float(row["S"]),
                    }
                )
    return rows


def best_row(rows: list[dict]) -> dict:
    return sorted(
        rows,
        key=lambda x: (
            -x["success"],
            -x["tpr"],
            x["fpr"],
            lambda_sort_key(x["lambda"]),
            x["threshold"],
            x["leak_num"],
        ),
    )[0]


def build_markdown(rows: list[dict]) -> str:
    lambdas = sorted({row["lambda"] for row in rows}, key=lambda_sort_key)
    thresholds = sorted({row["threshold"] for row in rows})
    leak_nums = sorted({row["leak_num"] for row in rows})

    by_threshold: dict[float, dict[tuple[str, int], dict]] = defaultdict(dict)
    for row in rows:
        by_threshold[row["threshold"]][(row["lambda"], row["leak_num"])] = row

    lines: list[str] = []
    lines.append("# Detection Result Summary")
    lines.append("")
    lines.append(f"- Source rows: {len(rows)}")
    lines.append(f"- Lambda count: {len(lambdas)}")
    lines.append(f"- Threshold count: {len(thresholds)}")
    lines.append(f"- Leak count: {len(leak_nums)}")
    lines.append("")

    lines.append("## 1. Success rate by threshold, lambda, and leak count")
    lines.append("")
    for threshold in thresholds:
        lines.append(f"### Threshold = {threshold:.2f}")
        lines.append("")
        header = ["lambda"] + [f"leak_{leak_num}" for leak_num in leak_nums]
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join(["---"] * len(header)) + " |")
        for lambda_name in lambdas:
            cells = [lambda_name]
            for leak_num in leak_nums:
                row = by_threshold[threshold][(lambda_name, leak_num)]
                cells.append(pct(row["success"]))
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")

    lines.append("## 2. Best threshold by average success rate")
    lines.append("")
    lines.append("| threshold | mean_success | min_success | max_success |")
    lines.append("| --- | --- | --- | --- |")
    threshold_stats = []
    for threshold in thresholds:
        subset = [row for row in rows if row["threshold"] == threshold]
        successes = [row["success"] for row in subset]
        threshold_stats.append(
            {
                "threshold": threshold,
                "mean_success": sum(successes) / len(successes),
                "min_success": min(successes),
                "max_success": max(successes),
            }
        )
    threshold_stats.sort(key=lambda x: (-x["mean_success"], x["threshold"]))
    for item in threshold_stats:
        lines.append(
            f"| {item['threshold']:.2f} | {pct(item['mean_success'])} | {pct(item['min_success'])} | {pct(item['max_success'])} |"
        )
    lines.append("")

    lines.append("## 3. Best result for each leak count")
    lines.append("")
    lines.append("| leak_num | lambda | threshold | success | tpr | fpr | tp | fp | total | num |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for leak_num in leak_nums:
        subset = [row for row in rows if row["leak_num"] == leak_num]
        best = best_row(subset)
        lines.append(
            "| "
            + " | ".join(
                [
                    str(leak_num),
                    best["lambda"],
                    f"{best['threshold']:.2f}",
                    pct(best["success"]),
                    pct(best["tpr"]),
                    pct(best["fpr"]),
                    str(int(best["tp"])),
                    str(int(best["fp"])),
                    str(int(best["total"])),
                    str(int(best["num"])),
                ]
            )
            + " |"
        )
    lines.append("")

    overall_best = best_row(rows)
    lines.append("## 4. Overall best detection result")
    lines.append("")
    lines.append(f"- Best lambda: {overall_best['lambda']}")
    lines.append(f"- Best threshold: {overall_best['threshold']:.2f}")
    lines.append(f"- Best leak count: {overall_best['leak_num']}")
    lines.append(f"- Success rate: {pct(overall_best['success'])}")
    lines.append(f"- TPR: {pct(overall_best['tpr'])}")
    lines.append(f"- FPR: {pct(overall_best['fpr'])}")
    lines.append(f"- tp / fp: {int(overall_best['tp'])} / {int(overall_best['fp'])}")
    lines.append(f"- total / num: {int(overall_best['total'])} / {int(overall_best['num'])}")
    lines.append("")

    return "\n".join(lines)


def write_csv(rows: list[dict], report_csv: Path) -> None:
    fieldnames = ["threshold", "lambda", "leak_num", "success", "tpr", "fpr", "tp", "fp", "total", "num", "S"]
    with report_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in sorted(
            rows,
            key=lambda x: (
                x["threshold"],
                lambda_sort_key(x["lambda"]),
                x["leak_num"],
            ),
        ):
            writer.writerow(
                {
                    "threshold": f"{row['threshold']:.2f}",
                    "lambda": row["lambda"],
                    "leak_num": row["leak_num"],
                    "success": f"{row['success']:.12f}",
                    "tpr": f"{row['tpr']:.12f}",
                    "fpr": f"{row['fpr']:.12f}",
                    "tp": int(row["tp"]),
                    "fp": int(row["fp"]),
                    "total": int(row["total"]),
                    "num": int(row["num"]),
                    "S": f"{row['S']:.12f}",
                }
            )


def main(argv=None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Summarize SARLL threshold and lambda results.")
    parser.add_argument("--input", type=Path, default=historical_outputs(LOCALIZATION, "sarll"))
    args = parser.parse_args(argv)
    rows = load_rows(args.input)
    if not rows:
        raise SystemExit("No summary_all_thresholds.csv files were found.")

    output = output_directory(LOCALIZATION, "sarll_report")
    report_md = output / "analysis_detection_report.md"
    report_csv = output / "analysis_detection_report.csv"
    write_csv(rows, report_csv)
    report_md.write_text(build_markdown(rows), encoding="utf-8")
    print(f"Wrote {report_md}")
    print(f"Wrote {report_csv}")


if __name__ == "__main__":
    main()
