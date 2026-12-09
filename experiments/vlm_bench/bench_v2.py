"""用 robofig.tag 的正式提示词（v2）在 8 张样本上测试。需先启动 scripts/tag_server.sh。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from robofig import tag  # noqa: E402

SAMPLES = [("corl2025", "black25a"), ("corl2024", "kim25a"), ("corl2024", "sanghvi25a"),
           ("corl2024", "wang25a"), ("rss2025", "p012"), ("corl2025", "bendikas25a"),
           ("sig2025", "3730851"), ("sig2025", "3730930")]
model = sys.argv[1] if len(sys.argv) > 1 else "qwen3-vl-4B"
out = Path(__file__).resolve().parent / "results" / f"{model}_v2.jsonl"
out.unlink(missing_ok=True)
tag.run(only=SAMPLES, out=out, model=model)
