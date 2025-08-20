import json
from pathlib import Path

# 直接调用同步管道函数，无需命令行
from pipeline.run import run_pipeline_sync


def main() -> None:
    # 确保环境变量已配置：
    #   export MINERU_API_KEY=...
    #   export OPENROUTER_API_KEY=...
    url = (
        "https://raw.githubusercontent.com/threecatsago/my-public-files/main/Acme%20Corp%20-%20Software%20Development%20Services.pdf"
    )
    summary = run_pipeline_sync(url, name="acme-corp", timeout=900, poll=5)
    out_dir = Path(summary["files"]["highlighted_pdf"]).parent

    print("Outputs dir:", out_dir)
    print("Highlighted PDF:", summary["files"]["highlighted_pdf"])
    print("Summary JSON:", out_dir / "summary.json")

    # 展示命中结果（可选）
    hi = json.loads((out_dir / "highlight_info.json").read_text(encoding="utf-8"))
    for h in hi:
        bbox = h["bbox"]
        print(
            f"- {h['field_name']} @ page {h['page_idx']} bbox({bbox['x1']},{bbox['y1']},{bbox['x2']},{bbox['y2']})"
        )


if __name__ == "__main__":
    main()

