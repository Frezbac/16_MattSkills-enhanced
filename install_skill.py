"""Install a thin skill entry for the selected host; hook setup happens at invocation."""
import argparse
import json
import os
from pathlib import Path
import shutil

SOURCE = Path(__file__).resolve().parent / "skills" / "mattskills-enhanced"


def install(host):
    home = Path.home()
    roots = {"codex": home / ".agents", "claude": Path(os.getenv("CLAUDE_CONFIG_DIR") or home / ".claude"),
             "deepseek": Path(os.getenv("DSH_HOME") or home / ".dsh")}
    skills = roots[host] / "skills"
    destination = skills / SOURCE.name
    source = SOURCE / "SKILL.md"
    front = source.read_text(encoding="utf-8").split("\n---\n", 1)[0]
    text = (front + "\n---\n\n# MattSkills-enhanced\n\n读取维护源 \x60" + str(source) +
            "\x60，保留调用项目作为工作目录。首次调用时按维护源的步骤为当前宿主执行 ensure。"
            "维护源不可读时报告路径并停止派工。\n")
    entry = destination / "SKILL.md"
    if entry.exists():
        existing = entry.read_text(encoding="utf-8")
        if existing != text and ("读取维护源" not in existing or str(source) not in existing):
            raise SystemExit("Existing unmanaged entry: " + str(entry))
    destination.mkdir(parents=True, exist_ok=True)
    if not entry.exists() or entry.read_text(encoding="utf-8") != text:
        entry.write_text(text, encoding="utf-8")
    if host == "codex":
        (destination / "agents").mkdir(exist_ok=True)
        shutil.copyfile(SOURCE / "agents" / "openai.yaml", destination / "agents" / "openai.yaml")
    old = skills / "16-mattskills-enhanced"
    old_entry = old / "SKILL.md"
    if old_entry.is_file() and not old.is_symlink():
        old_source = SOURCE.parent / old.name / "SKILL.md"
        old_text = old_entry.read_text(encoding="utf-8")
        if "name: 16-mattskills-enhanced\n" in old_text and str(old_source) in old_text:
            old_entry.unlink()
            old_meta = old / "agents" / "openai.yaml"
            if old_meta.exists() and old_meta.read_text(encoding="utf-8").strip() == (SOURCE / "agents" / "openai.yaml").read_text(encoding="utf-8").replace("MattSkills-enhanced", "16_MattSkills-enhanced").strip():
                old_meta.unlink()
            for folder in (old / "agents", old):
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
    print(json.dumps({"host": host, "entry": str(entry)}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("host", choices=["codex", "claude", "deepseek"])
    install(parser.parse_args().host)
