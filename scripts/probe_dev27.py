"""Reproduce DEV-27 (#35): collection reads return 500 while pets are written concurrently.

Local only (rule 2): refuses any base URL that is not localhost. Writer threads add and delete pets in a loop
while one reader calls findByStatus, findByTags and getInventory; then the reader runs again with no writers.
Every pet a writer adds is deleted by the same writer. Usage::

    make up
    uv run python scripts/probe_dev27.py > docs/evidence/M2.5/DEV-27-race-local.txt

Kept until #35 (DEV-27) is closed, then delete it (G2 decision C7). It uses httpx directly on purpose: it is a
diagnostic script outside the client layer and outside ``tests/``.
"""

from __future__ import annotations

import argparse
import secrets
import threading
from collections import Counter
from urllib.parse import urlparse

import httpx

from petstore.config import load_settings

READS: dict[str, tuple[str, dict[str, str]]] = {
    "findByStatus": ("/pet/findByStatus", {"status": "available"}),
    "findByTags": ("/pet/findByTags", {"tags": "dev27probe"}),
    "getInventory": ("/store/inventory", {}),
}


def writer(client: httpx.Client, stop: threading.Event, failures: Counter[str]) -> None:
    while not stop.is_set():
        pet_id = secrets.randbits(63)
        pet = {
            "id": pet_id,
            "name": "qa_dev27",
            "photoUrls": ["u"],
            "status": "available",
            "tags": [{"id": 1, "name": "dev27probe"}],
        }
        if client.post("/pet", json=pet).status_code != 200:
            failures["addPet"] += 1
        if client.delete(f"/pet/{pet_id}").status_code != 200:
            failures["deletePet"] += 1


def read_loop(client: httpx.Client, rounds: int) -> Counter[str]:
    statuses: Counter[str] = Counter()
    for _ in range(rounds):
        for name, (path, params) in READS.items():
            statuses[f"{name} {client.get(path, params=params).status_code}"] += 1
    return statuses


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--writers", type=int, default=3)
    parser.add_argument("--rounds", type=int, default=300)
    args = parser.parse_args()
    base_url = load_settings("local").base_url
    if urlparse(base_url).hostname not in {"localhost", "127.0.0.1", "petstore"}:
        raise SystemExit(f"refusing to probe {base_url}: local only (CLAUDE.md rule 2)")

    print(f"# DEV-27 probe against {base_url}: {args.writers} writer threads, {args.rounds} read rounds")
    stop = threading.Event()
    write_failures: Counter[str] = Counter()
    with httpx.Client(base_url=base_url, timeout=10) as client:
        threads = [
            threading.Thread(target=writer, args=(client, stop, write_failures)) for _ in range(args.writers)
        ]
        for thread in threads:
            thread.start()
        try:
            with_writers = read_loop(client, args.rounds)
        finally:
            stop.set()
            for thread in threads:
                thread.join()
        without_writers = read_loop(client, args.rounds)

    print(f"\n## Reads with {args.writers} concurrent writers (operation status: count)")
    for key, count in sorted(with_writers.items()):
        print(f"{key}: {count}")
    print(f"writer failures (non-200 add/delete): {dict(write_failures) or 'none'}")
    print("\n## Reads with no concurrent writers")
    for key, count in sorted(without_writers.items()):
        print(f"{key}: {count}")


if __name__ == "__main__":
    main()
