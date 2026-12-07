"""Сверить авторов файлов и число звёзд через публичный API GitVerse."""
import argparse
import http.client
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


class ApiError(Exception):
    pass


class InvalidJson(ApiError):
    pass


def repo_reader(repo):
    parts = repo.split("/")
    if len(parts) != 2 or not all(parts):
        raise ApiError("Нужен REPOSITORY в формате владелец/репозиторий.")
    url = "https://api.gitverse.ru/repos/" + "/".join(urllib.parse.quote(p, safe="") for p in parts)
    headers = {"Accept": "application/vnd.gitverse.object+json;version=1", "User-Agent": "smartclass-exam-slides"}
    token = os.environ.get("GV_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = "Bearer " + token

    def read(suffix, expected_type=dict):
        request = urllib.request.Request(url + suffix, headers=headers)
        context = f"GET {request.full_url}"
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                content_type = response.headers.get("Content-Type", "отсутствует")
                context += f" | HTTP {response.status} | Content-Type: {content_type}"
                body = response.read()
        except urllib.error.HTTPError as exc:
            content_type = exc.headers.get("Content-Type", "отсутствует")
            hint = " Проверьте GV_API_TOKEN и права чтения." if exc.code in (401, 403) else ""
            raise ApiError(f"{context} | HTTP {exc.code} | Content-Type: {content_type}.{hint}") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise ApiError(f"{context} | Ошибка передачи ответа: {exc}") from exc

        context += f" | Получено байт: {len(body)}"
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise InvalidJson(f"{context} | Некорректный JSON: {exc}") from exc
        if not isinstance(data, expected_type):
            raise ApiError(f"{context} | Ожидался {expected_type.__name__}, получен {type(data).__name__}.")
        return data

    return read


def read_commit(sha, read):
    try:
        data = read("/commits/" + sha)
    except InvalidJson as exc:
        print(f"[WARN] {exc}. Запрашиваем тот же SHA через список коммитов.", flush=True)
        query = urllib.parse.urlencode({"sha": sha, "per_page": 1})
        commits = read("/commits?" + query, expected_type=list)
        data = commits[0] if commits else None
    if not isinstance(data, dict) or data.get("sha") != sha:
        raise ApiError(f"GitVerse не подтвердил SHA {sha}.")
    return data


def verify_authors(claims, read):
    authors = {}
    for claim in claims:
        sha = claim["commit"]
        if sha not in authors:
            data = read_commit(sha, read)
            author = data.get("author")
            authors[sha] = author.get("login") if isinstance(author, dict) else None
        actual = authors[sha]
        if not isinstance(actual, str) or not actual:
            raise ValueError(f"{claim['file']}: GitVerse не связал автора {sha[:10]} с аккаунтом. Проверьте email автора коммита в своём профиле.")
        if actual.lower() != claim["login"]:
            raise ValueError(f"{claim['file']}: автор {sha[:10]} — @{actual}, ожидается @{claim['login']}.")
        print(f"[OK] {claim['file']} — {sha[:10]} от @{actual}")



def verify_stars(read):
    repo = read("")
    for field in ("stargazers_count", "stars_count", "stars"):
        if field in repo:
            count = repo[field]
            break
    else:
        raise ApiError("В ответе GitVerse отсутствует число звёзд.")
    if type(count) is not int or count < 0:
        raise ApiError("GitVerse вернул некорректное число звёзд.")
    if count < 5:
        raise ValueError(f"Звёзды: {count}/5. Поделитесь ссылкой на работу и повторите проверку.")
    print(f"[OK] Звёзды: {count}/5.")


def verify(claims, read):
    verify_authors(claims, read)
    verify_stars(read)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    file_type = argparse.FileType("r", encoding="utf-8")
    mode.add_argument("claims", nargs="?", type=file_type, help="Проверить авторов и звёзды")
    mode.add_argument("--authors-only", metavar="CLAIMS", type=file_type)
    mode.add_argument("--stars-only", action="store_true")
    args = parser.parse_args()
    try:
        repository = os.environ.get("REPOSITORY", "")
        read = repo_reader(repository)
        if args.stars_only:
            print(f"[INFO] Проверяем звёзды {repository}. Минимум: 5.", flush=True)
            verify_stars(read)
        else:
            with (args.authors_only or args.claims) as claims_file:
                claims = json.load(claims_file)
            if args.authors_only:
                verify_authors(claims, read)
            else:
                verify(claims, read)
    except ApiError as exc:
        print(f"[API ERROR] {exc}", file=sys.stderr)
        sys.exit(2)
    except ValueError as exc:
        sys.exit(f"[FAIL] {exc}")
