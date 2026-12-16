#!/usr/bin/env python3
"""Fetch one pinned model or verify an existing local copy, Python >=3.10.

Run with python -I in a trusted, private, local directory. Do not share the
directory with other writers. The script reads no API tokens and uses no
proxy, cookies, netrc, third-party dependencies or untrusted configuration.

Model card / Apache-2.0: https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm
Published Git LFS metadata: see /raw/main/gemma-4-E2B-it.litertlm on that repo.
The download below uses only the pinned revision. This is a file integrity
check, not a signature check or a claim that the model is safe or suitable.
"""
import argparse
import contextlib
import hashlib
import http.client
import io
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import time
from urllib import error, parse, request

REVISION = "ee5aff3ceb300961612fa38b314dd4ff8dfabea0"
NAME = "gemma-4-E2B-it.litertlm"
SIZE = 2_481_831_936
SHA256 = "3bbd6af6e175fec302cf1a0ebbbf13a0dd15a446215e20abec980042d9f27415"
URL = f"https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm/resolve/{REVISION}/{NAME}"
DEFAULT = Path(__file__).resolve().parents[1] / "models" / NAME
CHUNK = 1 << 20


class Refused(Exception):
    pass


class Transient(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Refused(message)


class SafeRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = parse.urlsplit(newurl)
        name = host.hostname or ""
        trusted = name in {
            "huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs.hf.co",
            "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co", "cas-bridge.xethub.hf.co",
            "cas-bridge.xethub-eu.hf.co", "transfer.xethub.hf.co", "transfer.xethub-eu.hf.co",
            "us.aws.cdn.hf.co", "us.gcp.cdn.hf.co",
        }
        require(host.scheme == "https" and host.port in (443, None)
                and host.username is None and host.password is None and trusted,
                "Unexpected model redirect. Check the publisher before changing hosts.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_remote(offset):
    headers = {"Accept-Encoding": "identity", "User-Agent": "Duty-local-setup/1"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    opener = request.build_opener(request.ProxyHandler({}), SafeRedirect())
    try:
        return opener.open(request.Request(URL, headers=headers), timeout=90)
    except error.HTTPError as exc:
        exc.close()
        if exc.code in (408, 429, 500, 502, 503, 504):
            raise Transient() from None
        raise Refused(f"HTTP {exc.code}. No alternate model or credentials will be used.") from None
    except (OSError, http.client.HTTPException):
        raise Transient() from None


def file_size(path):
    try:
        meta = path.lstat()
    except FileNotFoundError:
        return None
    require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1,
            f"Expected a regular, unlinked file: {path.name}")
    return meta.st_size


def verify(path, total, expected):
    require(file_size(path) == total, f"{path.name} missing or wrong byte count. Expected {total}.")
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    require(h.hexdigest() == expected, f"{path.name} SHA-256 mismatch. Do not install this file.")


@contextlib.contextmanager
def writer_lock(path):
    # Keep an empty lock file. The OS releases the lock even on process death.
    file_size(path)
    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("Model directory busy or locking unsupported.") from None
        yield


def transfer(part, offset, total, open_fn, verbose):
    with open_fn(offset) as response:
        hdr = response.headers
        require(hdr.get("Content-Encoding", "identity").lower() == "identity",
                "Encoded response refused.")
        skip = 0
        if response.status == 206:
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", hdr.get("Content-Range", ""))
            require(match is not None, "Missing or invalid Content-Range.")
            start, end, size = map(int, match.groups())
            require(start == offset and start <= end < size == total, "Wrong range or model size.")
            length = end - start + 1
        elif response.status == 200:
            # A host may ignore Range. Consume and compare the existing prefix.
            require("Content-Range" not in hdr, "Unexpected Content-Range.")
            length, skip = total, offset
        else:
            raise Refused("Only 200 or 206 is accepted.")
        require(hdr.get("Content-Length", str(length)) == str(length), "Wrong Content-Length.")
        mode = "xb" if file_size(part) is None else "r+b"
        with part.open(mode) as f:
            require(os.fstat(f.fileno()).st_size == offset, "Partial file changed.")
            if not skip:
                f.seek(offset)
            while length:
                amount = min(length, skip or CHUNK, CHUNK)
                try:
                    chunk = response.read(amount)
                except (OSError, http.client.HTTPException):
                    raise Transient() from None
                if not chunk:
                    raise Transient()
                if skip:
                    require(f.read(len(chunk)) == chunk, "Partial file does not match remote prefix.")
                    skip -= len(chunk)
                else:
                    f.write(chunk)
                    offset += len(chunk)
                    if verbose and (offset == total or offset % (64 * CHUNK) < len(chunk)):
                        print(f"Received {offset}/{total} bytes", file=sys.stderr, flush=True)
                length -= len(chunk)
            f.flush()
            os.fsync(f.fileno())


def fetch(path, *, total=SIZE, expected=SHA256, open_fn=open_remote, pause=time.sleep, verbose=True):
    if file_size(path) is not None:
        verify(path, total, expected)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with writer_lock(path.with_name(path.name + ".lock")):
        if file_size(path) is not None:
            verify(path, total, expected)
            return
        offset = file_size(part) or 0
        require(offset <= total, "Partial file too large.")
        if offset < total:
            require(shutil.disk_usage(path.parent).free >= total - offset + 16 * CHUNK,
                    "Insufficient free space for model.")
        for attempt in range(8):
            offset = file_size(part) or 0
            if offset == total:
                break
            try:
                transfer(part, offset, total, open_fn, verbose)
            except Transient:
                if attempt == 7:
                    raise Refused("Interrupted. Rerun to resume verified delivery.") from None
                if verbose:
                    print("Transfer interrupted. Retrying.", file=sys.stderr)
                pause(min(2 ** attempt, 20))
        require(file_size(part) == total, "Incomplete transfer. Rerun to resume.")
        verify(part, total, expected)
        # No overwrite of an existing target, even if created during verification.
        if os.name == "nt":
            os.rename(part, path)
        else:
            os.link(part, path)
            part.unlink()


def self_test():
    """Local fixtures only. Do not run or import any bytes from fixtures."""
    data = b"Duty synthetic model."
    sha = hashlib.sha256(data).hexdigest()
    n = len(data)

    class Response(io.BytesIO):
        def __init__(self, body, offset=0, total=n):
            super().__init__(body)
            self.status = 206 if offset else 200
            self.headers = {"Content-Length": str(total - offset)}
            if offset:
                self.headers["Content-Range"] = f"bytes {offset}-{total-1}/{total}"

    def fail(label, action):
        try:
            action()
        except Refused:
            print("PASS refused", label)
        else:
            raise RuntimeError("Expected rejection: " + label)

    with tempfile.TemporaryDirectory(prefix="duty-test-") as tmp:
        path = Path(tmp) / "test.bin"
        part = path.with_name("test.bin.part")
        def get(source):
            fetch(path, total=n, expected=sha, open_fn=source, pause=lambda _: None, verbose=False)
        def offline(_):
            raise RuntimeError("Unexpected network request")
        def check():
            verify(path, n, sha)
            require(not part.exists(), "Partial left behind")
            path.unlink()

        fail("missing local model", lambda: verify(path, n, sha))
        fail("HTTP redirect", lambda: SafeRedirect().redirect_request(None, None, 302, "", {}, "http://huggingface.co/a"))
        fail("untrusted redirect", lambda: SafeRedirect().redirect_request(None, None, 302, "", {}, "https://example.org/a"))
        fail("malformed length", lambda: get(lambda _: Response(data, total=n+1)))
        fail("wrong digest", lambda: get(lambda _: Response(b"x" * n)))
        require(not path.exists(), "Bad model published")
        part.unlink()
        offsets = []
        def interrupted(start):
            offsets.append(start)
            return Response(data[:7] if start == 0 else data[start:], start)
        get(interrupted)
        require(offsets == [0, 7], "Wrong offset")
        get(offline)
        check()
        print("PASS interrupted transfer, resume, cached delivery")
        part.write_bytes(data[:5])
        fail("incorrect range", lambda: get(lambda _: Response(data[3:], 3)))
        fail("wrong prefix", lambda: get(lambda _: Response(b"x" * n)))
        get(lambda _: Response(data))
        check()
        print("PASS restart with server ignoring Range")
        part.write_bytes(data)
        get(offline)
        check()
        print("PASS complete partial file after restart")
        path.write_bytes(b"x" * n)
        fail("bad existing model", lambda: get(offline))
        require(path.read_bytes() == b"x" * n, "Existing file overwritten")
        print("PASS no overwrite, no real network or weights")


def main():
    parser = argparse.ArgumentParser(description="Duty Android model fetch and offline verification")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--self-test", action="store_true", help="Local synthetic data only")
    modes.add_argument("--verify-only", action="store_true", help="No network, no writes")
    parser.add_argument("--output", type=Path, default=DEFAULT, help="Trusted local file path")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    path = args.output.absolute()
    require(not path.as_posix().startswith("//"), "Use a local directory.")
    if args.verify_only:
        verify(path, SIZE, SHA256)
    else:
        fetch(path)
    print(f"PASS {path}\nbytes {SIZE}\nsha256 {SHA256}")


if __name__ == "__main__":
    try:
        main()
    except Refused as exc:
        print(f"STOP {exc}", file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        print(f"STOP {type(exc).__name__}. Check local files and connectivity.", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("Interrupted. Rerun to resume.", file=sys.stderr)
        sys.exit(130)
