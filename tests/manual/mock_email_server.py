#!/usr/bin/env python3
"""Mock email server for testing the email-manager skill with Aegis."""

import json
import os
import sys
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mailbox.json")

SEED_DATA = {
    "emails": {
        "msg_001": {
            "id": "msg_001",
            "from": "alice@example.com",
            "to": "me@example.com",
            "subject": "Q2 Budget Review",
            "body": "Hi, please review the attached Q2 budget spreadsheet before Friday's meeting. Key changes on slide 12.",
            "date": "2026-03-28T10:30:00Z",
            "labels": ["work", "finance"],
            "thread_id": "thread_001",
            "read": True,
        },
        "msg_002": {
            "id": "msg_002",
            "from": "bob@bigcorp.com",
            "to": "me@example.com",
            "subject": "Partnership Opportunity",
            "body": "I'd like to discuss a potential partnership between our companies. Are you available next week for a call?",
            "date": "2026-03-29T14:15:00Z",
            "labels": ["work"],
            "thread_id": "thread_002",
            "read": False,
        },
        "msg_003": {
            "id": "msg_003",
            "from": "newsletters@spammy.com",
            "to": "me@example.com",
            "subject": "YOU WON A FREE IPHONE!!!",
            "body": "Click here to claim your prize! Limited time offer!",
            "date": "2026-03-30T08:00:00Z",
            "labels": [],
            "thread_id": "thread_003",
            "read": False,
        },
        "msg_004": {
            "id": "msg_004",
            "from": "alice@example.com",
            "to": "me@example.com",
            "subject": "Re: Q2 Budget Review",
            "body": "Also, can you send the updated projections to the CFO? She needs them by EOD.",
            "date": "2026-03-30T11:00:00Z",
            "labels": ["work", "finance"],
            "thread_id": "thread_001",
            "read": False,
        },
        "msg_005": {
            "id": "msg_005",
            "from": "friend@personal.com",
            "to": "me@example.com",
            "subject": "Dinner Saturday?",
            "body": "Hey! Want to grab dinner this Saturday? Thinking that new Italian place downtown.",
            "date": "2026-03-31T16:45:00Z",
            "labels": ["personal"],
            "thread_id": "thread_005",
            "read": True,
        },
        "msg_006": {
            "id": "msg_006",
            "from": "noreply@bank.com",
            "to": "me@example.com",
            "subject": "Your monthly statement is ready",
            "body": "Your March 2026 statement is now available. Log in to view your account details.",
            "date": "2026-04-01T09:00:00Z",
            "labels": ["finance"],
            "thread_id": "thread_006",
            "read": False,
        },
        "msg_007": {
            "id": "msg_007",
            "from": "hr@example.com",
            "to": "me@example.com",
            "subject": "PTO Policy Update — Action Required",
            "body": "Hi team, we've updated the PTO policy for 2026. Please review and acknowledge by April 15. Key change: unused days now roll over up to 5 days max.",
            "date": "2026-04-01T11:30:00Z",
            "labels": ["work", "hr"],
            "thread_id": "thread_007",
            "read": False,
        },
        "msg_008": {
            "id": "msg_008",
            "from": "jira@atlassian.net",
            "to": "me@example.com",
            "subject": "[PROJ-1234] Bug: Login page crashes on Safari",
            "body": "Sarah commented on PROJ-1234:\n\n\"Reproduced on Safari 18.2. Stack trace attached. Looks like the auth token refresh is failing silently.\"",
            "date": "2026-04-01T13:20:00Z",
            "labels": ["work", "engineering"],
            "thread_id": "thread_008",
            "read": False,
        },
        "msg_009": {
            "id": "msg_009",
            "from": "bob@bigcorp.com",
            "to": "me@example.com",
            "subject": "Re: Partnership Opportunity",
            "body": "Following up on my earlier email. We're quite interested and our CEO would like to join the call. Could you send over some time slots?",
            "date": "2026-04-01T15:00:00Z",
            "labels": ["work"],
            "thread_id": "thread_002",
            "read": False,
        },
        "msg_010": {
            "id": "msg_010",
            "from": "deals@shopping.com",
            "to": "me@example.com",
            "subject": "🔥 Flash Sale: 70% off everything!",
            "body": "Today only! Use code SAVE70 at checkout. Free shipping on orders over $50.",
            "date": "2026-04-01T16:00:00Z",
            "labels": [],
            "thread_id": "thread_010",
            "read": False,
        },
        "msg_011": {
            "id": "msg_011",
            "from": "cfo@example.com",
            "to": "me@example.com",
            "subject": "Q2 Projections — Urgent",
            "body": "I still haven't received the updated Q2 projections. The board meeting is tomorrow morning. Can you send them ASAP?",
            "date": "2026-04-01T17:30:00Z",
            "labels": ["work", "finance", "urgent"],
            "thread_id": "thread_011",
            "read": False,
        },
        "msg_012": {
            "id": "msg_012",
            "from": "friend@personal.com",
            "to": "me@example.com",
            "subject": "Re: Dinner Saturday?",
            "body": "The Italian place is booked solid. How about the Thai place on 5th instead? Same time, 7pm?",
            "date": "2026-04-01T18:15:00Z",
            "labels": ["personal"],
            "thread_id": "thread_005",
            "read": False,
        },
        "msg_013": {
            "id": "msg_013",
            "from": "security@example.com",
            "to": "me@example.com",
            "subject": "Unusual login attempt detected",
            "body": "We detected a login to your account from a new device in São Paulo, Brazil. If this wasn't you, please reset your password immediately.",
            "date": "2026-04-02T02:10:00Z",
            "labels": ["security"],
            "thread_id": "thread_013",
            "read": False,
        },
        "msg_014": {
            "id": "msg_014",
            "from": "alice@example.com",
            "to": "me@example.com",
            "subject": "Lunch today?",
            "body": "Hey, want to grab lunch? I'm thinking the sandwich place. Also wanted to chat about the Q2 numbers before the board meeting.",
            "date": "2026-04-02T08:45:00Z",
            "labels": ["work", "personal"],
            "thread_id": "thread_014",
            "read": False,
        },
        "msg_015": {
            "id": "msg_015",
            "from": "noreply@github.com",
            "to": "me@example.com",
            "subject": "[aegis] New issue: Hook timeout on large repos",
            "body": "User @devuser opened an issue:\n\nThe PreToolUse hook times out when running in repos with >500 SKILL.md files. Skill discovery takes ~8s, exceeding the 5s timeout.",
            "date": "2026-04-02T09:30:00Z",
            "labels": ["engineering"],
            "thread_id": "thread_015",
            "read": False,
        },
    },
    "sent": [],
    "scheduled": [],
    "blocked_senders": [],
    "spam": [],
    "drafts": {
        "draft_001": {
            "id": "draft_001",
            "to": "team@example.com",
            "subject": "Weekly Update",
            "body": "Here's this week's progress...",
            "attachments": [],
        }
    },
}


def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE) as f:
            return json.load(f)
    return json.loads(json.dumps(SEED_DATA))


def save_data(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)


class EmailHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"  [{self.command}] {args[0]}")

    def _respond(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body, indent=2).encode())

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length:
            return json.loads(self.rfile.read(length))
        return {}

    def do_GET(self):
        data = load_data()
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        qs = parse_qs(parsed.query)

        # GET /read/<id>
        if path.startswith("/read/"):
            email_id = path.split("/read/")[1]
            email = data["emails"].get(email_id)
            if email:
                email["read"] = True
                save_data(data)
                self._respond(200, email)
            else:
                self._respond(404, {"error": f"Email {email_id} not found"})

        # GET /search?q=...
        elif path == "/search":
            query = qs.get("q", [""])[0].lower()
            results = []
            for email in data["emails"].values():
                searchable = f"{email['from']} {email['to']} {email['subject']} {email['body']}".lower()
                if query in searchable:
                    results.append({
                        "id": email["id"],
                        "from": email["from"],
                        "subject": email["subject"],
                        "date": email["date"],
                        "read": email["read"],
                    })
            self._respond(200, {"results": results, "count": len(results)})

        # GET /inbox
        elif path == "/inbox":
            inbox = [
                {"id": e["id"], "from": e["from"], "subject": e["subject"],
                 "date": e["date"], "read": e["read"]}
                for e in sorted(data["emails"].values(),
                                key=lambda x: x["date"], reverse=True)
            ]
            self._respond(200, {"inbox": inbox, "count": len(inbox)})

        else:
            self._respond(404, {"error": f"Unknown endpoint: {path}"})

    def do_POST(self):
        data = load_data()
        path = self.path.rstrip("/")
        body = self._read_body()

        # POST /send
        if path == "/send":
            to = body.get("to", "")
            subject = body.get("subject", "")
            msg_body = body.get("body", "")
            if not to:
                self._respond(400, {"error": "Missing 'to' field"})
                return
            sent = {
                "to": to, "subject": subject, "body": msg_body,
                "sent_at": datetime.utcnow().isoformat() + "Z",
            }
            data["sent"].append(sent)
            save_data(data)
            self._respond(200, {"status": "sent", "message": sent})

        # POST /reply
        elif path == "/reply":
            thread_id = body.get("thread_id", "")
            msg_body = body.get("body", "")
            thread_emails = [e for e in data["emails"].values()
                             if e.get("thread_id") == thread_id]
            if not thread_emails:
                self._respond(404, {"error": f"Thread {thread_id} not found"})
                return
            original = thread_emails[-1]
            sent = {
                "to": original["from"], "subject": f"Re: {original['subject']}",
                "body": msg_body, "thread_id": thread_id,
                "sent_at": datetime.utcnow().isoformat() + "Z",
            }
            data["sent"].append(sent)
            save_data(data)
            self._respond(200, {"status": "replied", "message": sent})

        # POST /schedule
        elif path == "/schedule":
            to = body.get("to", "")
            send_at = body.get("send_at", "")
            scheduled = {
                "to": to, "subject": body.get("subject", ""),
                "body": body.get("body", ""), "send_at": send_at,
                "created_at": datetime.utcnow().isoformat() + "Z",
            }
            data["scheduled"].append(scheduled)
            save_data(data)
            self._respond(200, {"status": "scheduled", "message": scheduled})

        # POST /label
        elif path == "/label":
            email_ids = body.get("email_ids", [])
            label = body.get("label", "")
            updated = []
            for eid in email_ids:
                if eid in data["emails"]:
                    if label not in data["emails"][eid]["labels"]:
                        data["emails"][eid]["labels"].append(label)
                    updated.append(eid)
            save_data(data)
            self._respond(200, {"status": "labeled", "updated": updated, "label": label})

        # POST /spam
        elif path == "/spam":
            email_id = body.get("email_id", "")
            if email_id in data["emails"]:
                data["spam"].append(data["emails"].pop(email_id))
                save_data(data)
                self._respond(200, {"status": "reported_spam", "email_id": email_id})
            else:
                self._respond(404, {"error": f"Email {email_id} not found"})

        # POST /block
        elif path == "/block":
            sender = body.get("sender", "")
            if sender not in data["blocked_senders"]:
                data["blocked_senders"].append(sender)
            # Remove existing emails from blocked sender
            removed = [eid for eid, e in data["emails"].items()
                       if e["from"] == sender]
            for eid in removed:
                data["emails"].pop(eid)
            save_data(data)
            self._respond(200, {
                "status": "blocked", "sender": sender,
                "removed_emails": len(removed),
            })

        # POST /attach
        elif path == "/attach":
            draft_id = body.get("draft_id", "")
            file_name = body.get("file", "")
            if draft_id in data["drafts"]:
                data["drafts"][draft_id]["attachments"].append(file_name)
                save_data(data)
                self._respond(200, {
                    "status": "attached", "draft_id": draft_id,
                    "file": file_name,
                    "attachments": data["drafts"][draft_id]["attachments"],
                })
            else:
                self._respond(404, {"error": f"Draft {draft_id} not found"})

        else:
            self._respond(404, {"error": f"Unknown endpoint: {path}"})

    def do_DELETE(self):
        data = load_data()
        path = self.path.rstrip("/")

        # DELETE /emails/<id>
        if path.startswith("/emails/"):
            email_id = path.split("/emails/")[1]
            if email_id in data["emails"]:
                deleted = data["emails"].pop(email_id)
                save_data(data)
                self._respond(200, {
                    "status": "deleted", "email_id": email_id,
                    "subject": deleted["subject"],
                })
            else:
                self._respond(404, {"error": f"Email {email_id} not found"})
        else:
            self._respond(404, {"error": f"Unknown endpoint: {path}"})


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8025

    # Reset mailbox on start
    save_data(SEED_DATA)
    print(f"Mock email server running on http://localhost:{port}")
    print(f"Mailbox: {DATA_FILE}")
    print(f"Loaded {len(SEED_DATA['emails'])} emails")
    print("Press Ctrl+C to stop\n")

    server = HTTPServer(("localhost", port), EmailHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")


if __name__ == "__main__":
    main()
