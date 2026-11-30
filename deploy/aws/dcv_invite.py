"""Validate expiring reviewer links for the local DCV server."""

import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import time
from urllib.parse import parse_qs

SESSION_ID = "supercedric"
TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43}")
ACCEPTED = b'<auth result="yes"><username>supercedric-reviewer</username></auth>'
REJECTED = b'<auth result="no"><message>Invalid or expired demo link.</message></auth>'


@dataclass(frozen=True)
class Invite:
    digest: str
    expires_at: int

    def allows(self, session_id: str, token: str, now: float) -> bool:
        if session_id != SESSION_ID or now >= self.expires_at or not TOKEN_FORMAT.fullmatch(token):
            return False
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        return hmac.compare_digest(digest, self.digest)


class InviteHandler(BaseHTTPRequestHandler):
    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(3)

    def do_POST(self) -> None:
        accepted = False
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.path == "/" and 0 < length <= 4096:
                fields = parse_qs(self.rfile.read(length).decode(), strict_parsing=True, max_num_fields=8)
                session_id, = fields["sessionId"]
                token, = fields["authenticationToken"]
                accepted = self.server.invite.allows(session_id, token, time())
        except (KeyError, OSError, ValueError):
            pass
        body = ACCEPTED if accepted else REJECTED
        self.send_response(200)
        self.send_header("Content-Type", "application/xml")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        pass


def main() -> None:
    credential = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "dcv-invite"
    invite = Invite(**json.loads(credential.read_text()))
    with ThreadingHTTPServer(("127.0.0.1", 8444), InviteHandler) as server:
        server.invite = invite
        server.serve_forever()


if __name__ == "__main__":
    main()
