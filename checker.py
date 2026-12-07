"""Проверить рабочие материалы и найти в истории коммиты их текущих версий."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from assign import LOGIN, ROOT, branch_owner, task_text, variant

DRAFT = "slides/draft.pdf"
FINAL = "slides/final.pdf"
DIAGRAMS = "slides/diagrams"


def git(root, *args):
    return subprocess.check_output(
        ["git", "--literal-pathspecs", "-C", str(root), *args], text=True
    ).strip()


def file_at(root, name):
    path = root / name
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"Нужен обычный файл {name}.")
    return path


def page_count(path):
    try:
        pdf = PdfReader(path)
        if pdf.is_encrypted:
            raise ValueError(f"Снимите защиту PDF: {path.name}.")
        count = len(pdf.pages)
    except (PyPdfError, OSError, KeyError, TypeError) as exc:
        raise ValueError(f"Не удалось прочитать PDF {path.name}: {exc}") from exc
    if not 1 <= count <= 10:
        raise ValueError(f"{path.name}: {count} стр. Нужна презентация от 1 до 10 слайдов.")
    print(f"[OK] {path.name} — {count} стр.")


def read_roles(readme, actor):
    text = re.sub(r"<!--.*?-->", "", readme, flags=re.S)
    text = re.sub(r"\b(?:TODO|TBD|заполнить)\b", "", text, flags=re.I)

    def role(label):
        hits = re.findall(rf"^{label}:[ \t]*@({LOGIN.pattern})[ \t]*$", text, re.M)
        if len(hits) != 1:
            raise ValueError(f"Заполните в README одну строку «{label}: @логин».")
        return hits[0].lower()

    if role("Автор") != actor:
        raise ValueError(f"В поле «Автор» нужен логин получателя темы @{actor}.")
    editor = role("Редактор")
    if editor == actor:
        raise ValueError("Финальную презентацию собирает другой пользователь GitVerse.")
    for heading in ("Что подготовил автор", "Что изменил редактор"):
        section = re.search(
            rf"^## {heading}[ \t]*\n(.*?)(?=^#{{1,6}} |\Z)", text, re.M | re.S
        )
        if not section or len(re.findall(r"[^\W\d_]+", section[1])) < 3:
            raise ValueError(f"Добавьте описание своей работы в раздел README «{heading}».")
    return editor


def check_services(readme):
    text = re.sub(r"<!--.*?-->", "", readme, flags=re.S)
    section = re.search(r"^## Использованные ИИ-сервисы[ \t]*\n(.*?)(?=^#{1,6} |\Z)", text, re.M | re.S)
    if not section:
        raise ValueError("Добавьте в README раздел «Использованные ИИ-сервисы».")
    for label in ("Черновик", "Mermaid", "Обложка", "Финал"):
        values = re.findall(rf"^(?:[-*] )?{label}:[ \t]*([^\n]*)$", section[1], re.M)
        value = values[0].strip() if len(values) == 1 else ""
        generic = {"ии", "ai", "сервис", "нейросеть", "вручную", "нет", "не использовал", "название сервиса"}
        if (not re.search(r"[^\W_]", value) or value.casefold() in generic
                or re.search(r"\b(?:TODO|TBD|заполнить)\b", value, re.I)):
            raise ValueError(f"README, строка «{label}»: укажите название использованной системы или редактора.")


def cover_path(root):
    names = [p.relative_to(root).as_posix() for p in (root / "slides").glob("cover.*")
             if p.suffix.lower() in (".png", ".jpg", ".jpeg")]
    if len(names) != 1:
        raise ValueError("В slides/ нужен один файл обложки с именем cover.png, cover.jpg или cover.jpeg.")
    return names[0]


def blob_at(root, rev, path):
    # Пустой вывод означает, что в этом коммите файла ещё нет.
    return git(root, "ls-tree", "--format=%(objectname)", rev, "--", path)


def parents(root, sha):
    return git(root, "show", "-s", "--format=%P", sha).split()


def content_commit(root, path):
    """Пропустить merge без правок файла и коммит, изменивший только права."""
    current = blob_at(root, "HEAD", path)
    if not current:
        raise ValueError(f"Добавьте {path} в коммит.")
    for sha in git(root, "log", "--format=%H", "--", path).splitlines():
        if blob_at(root, sha, path) != current:
            continue
        if all(blob_at(root, p, path) != current for p in parents(root, sha)):
            return sha, current
    raise ValueError(f"Нет коммита с содержимым {path}. Нужна полная история Git.")


def is_ancestor(root, earlier, later):
    result = subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", earlier, later])
    if result.returncode not in (0, 1):
        raise ValueError("Не удалось сопоставить коммиты передачи и финальной версии.")
    return result.returncode == 0


def inspect(root, branch):
    if git(root, "rev-parse", "--is-shallow-repository") == "true":
        raise ValueError("Для проверки авторства нужна полная история Git (fetch-depth: 0).")
    actor = branch_owner(branch)
    assignment, topic = variant(actor, root)
    if json.loads(file_at(root, "variant.json").read_text(encoding="utf-8")) != assignment:
        raise ValueError("Вариант не совпал с выданным для этой ветки.")
    if file_at(root, "TASK.md").read_text(encoding="utf-8") != task_text(assignment, topic):
        raise ValueError("Восстановите TASK.md из коммита выдачи варианта.")

    readme = file_at(root, "README.md").read_text(encoding="utf-8")
    editor = read_roles(readme, actor)
    draft = file_at(root, DRAFT)
    final = file_at(root, FINAL)
    page_count(draft)
    page_count(final)
    if draft.read_bytes() == final.read_bytes():
        raise ValueError("Финальный PDF совпадает с черновиком. Передайте его редактору.")

    diagrams = sorted(path.relative_to(root).as_posix() for path in (root / DIAGRAMS).glob("*.mmd"))
    if len(diagrams) != 5:
        raise ValueError(f"В {DIAGRAMS}/ нужно 5 файлов .mmd, найдено {len(diagrams)}.")
    paths = [file_at(root, name) for name in diagrams]
    subprocess.run(["node", str(ROOT / "course/mermaid.mjs"), *paths], check=True)

    author_files = [DRAFT, *diagrams]
    if assignment.get("edition") == 2:
        from cover import check_cover

        check_services(readme)
        cover = cover_path(root)
        check_cover(file_at(root, cover), final)
        print(f"[OK] {cover} найден на титульном слайде.")
        author_files.append(cover)
    checked = ["variant.json", "TASK.md", "README.md", FINAL, *author_files]
    git(root, "ls-files", "--error-unmatch", "--", *checked)
    if git(root, "diff", "--name-only", "HEAD", "--", *checked):
        raise ValueError("В проверяемых файлах есть изменения после последнего коммита.")

    sources = {path: content_commit(root, path) for path in author_files}
    final_sha, _ = content_commit(root, FINAL)
    # При обычном merge коммит редактора может лежать на второй ветке.
    if not any(
        all(blob_at(root, p, path) == blob and is_ancestor(root, sha, p)
            for path, (sha, blob) in sources.items())
        for p in parents(root, final_sha)
    ):
        raise ValueError("До коммита финального PDF в истории должны быть все переданные автором файлы в сдаваемых версиях.")

    claims = [{"file": path, "commit": sha, "login": actor} for path, (sha, _) in sources.items()]
    claims.append({"file": FINAL, "commit": final_sha, "login": editor})
    print(f"[OK] Вариант {topic['id']}, автор @{actor}, редактор @{editor}.")
    return claims


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--branch", help="Персональная ветка (по умолчанию — текущая)")
    parser.add_argument("--claims", type=Path, help="Записать SHA для онлайн-проверки авторства")
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        claims = inspect(root, args.branch or git(root, "branch", "--show-current"))
        if args.claims:
            args.claims.write_text(json.dumps(claims, ensure_ascii=False), encoding="utf-8")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"[FAIL] {exc}")
