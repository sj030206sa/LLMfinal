"""Fetch only the two approved, immutable Hugging Face model files."""
import concurrent.futures
import hashlib
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


MODELS = {
    "qwen": (
        "Qwen/Qwen3-8B-GGUF", "7c41481f57cb95916b40956ab2f0b139b296d974",
        "Qwen3-8B-Q4_K_M.gguf", 5027783488,
        "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785",
    ),
    "gemma": (
        "google/gemma-4-E4B-it-qat-q4_0-gguf", "4b4a2c1d584be7264f87aac328a1bc739ce81b6c",
        "gemma-4-E4B_q4_0-it.gguf", 5154941280,
        "676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee",
    ),
}


class ModelRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        host = url.hostname or ""
        if (url.scheme != "https" or url.username or url.password
                or not (host == "huggingface.co" or host.endswith((".huggingface.co", ".hf.co")))):
            raise ValueError(f"Unapproved redirect host: {host}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(key):
    repo, revision, name, size, sha = MODELS[key]
    root = Path(__file__).resolve().parent / "models"
    destination = root / name
    partial = root / (name + ".part")
    if destination.exists():
        with destination.open("rb") as fp:
            if destination.stat().st_size == size and hashlib.file_digest(fp, "sha256").hexdigest() == sha:
                print(f"{key} existing verified {size} bytes", flush=True)
                return
        raise ValueError(f"{key} destination exists with invalid content")
    offset = partial.stat().st_size if partial.exists() else 0
    if offset > size:
        raise ValueError(f"{key} partial file too large")
    if offset < size:
        url = f"https://huggingface.co/{repo}/resolve/{revision}/{name}"
        headers = {"Accept-Encoding": "identity", "User-Agent": "python-urllib"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), ModelRedirect(),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        )
        try:
            with opener.open(urllib.request.Request(url, headers=headers), timeout=60) as response:
                if offset and (response.status != 206 or response.headers.get("Content-Range") !=
                               f"bytes {offset}-{size - 1}/{size}"):
                    raise ValueError(f"{key} invalid resume response")
                count = offset
                checkpoint = count // (256 * 1024**2)
                with partial.open("ab" if offset else "xb") as output:
                    while chunk := response.read(4 * 1024**2):
                        count += len(chunk)
                        if count > size:
                            raise ValueError(f"{key} unexpected download size")
                        output.write(chunk)
                        if count // (256 * 1024**2) > checkpoint:
                            checkpoint = count // (256 * 1024**2)
                            print(f"{key} {count * 100 // size}%", flush=True)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"{key} HTTP {exc.code}") from None
    with partial.open("rb") as fp:
        digest = hashlib.file_digest(fp, "sha256").hexdigest()
    if partial.stat().st_size != size or digest != sha:
        raise ValueError(f"{key} integrity check failed")
    partial.rename(destination)
    print(f"{key} verified {size} bytes {digest}", flush=True)


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(fetch, MODELS):
            pass
