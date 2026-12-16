import glob
import json
import os
import string
import time
from dataclasses import dataclass
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Final

import requests
from requests import Response


@dataclass()
class Config:
    paperlessngx_url: str = None
    paperlessngx_token: str = None
    paperlessngx_filter_tag_id: str = None
    paperlessngx_filter_document_type_id: str = None
    paperlessngx_webhook_port: int = None
    paperlessngx_expense_tag_id: int = None
    paperlessngx_revenue_tag_id: int = None
    paperlessngx_synced_tag_id: int = None
    sevdesk_token: str = None
    sevdesk_tag: str = None
    run_interval: int = None

    def is_valid(self):
        polling = self.paperlessngx_token and self.paperlessngx_url
        webhooks = self.paperlessngx_webhook_port

        if not polling and not webhooks:
            return False

        if not self.sevdesk_token:
            return False

        if self.expense_revenue_configured() and not self.expense_revenue_enabled():
            return False

        return True

    def expense_revenue_configured(self):
        # at least one of the expense/revenue tag settings is given
        return bool(self.paperlessngx_expense_tag_id
                    or self.paperlessngx_revenue_tag_id
                    or self.paperlessngx_synced_tag_id)

    def expense_revenue_enabled(self):
        # uploading expenses/revenues by tag needs polling access, the synced tag and at least one trigger tag
        polling = self.paperlessngx_token and self.paperlessngx_url
        trigger = self.paperlessngx_expense_tag_id or self.paperlessngx_revenue_tag_id

        return bool(polling and trigger and self.paperlessngx_synced_tag_id)


sevdesk_url: Final[string] = "https://my.sevdesk.de/api/v1"
last_downloaded_document_id: int = 0
expense_revenue_uploaded_document_ids: set = set()
config: Config = Config(
    paperlessngx_url=os.getenv('PAPERLESSNGX_URL') or "",
    paperlessngx_token=os.getenv('PAPERLESSNGX_TOKEN') or "",
    paperlessngx_filter_tag_id=os.getenv('PAPERLESSNGX_FILTER_TAG_ID') or 0,
    paperlessngx_filter_document_type_id=os.getenv('PAPERLESSNGX_FILTER_DOCUMENT_TYPE_ID') or 0,
    paperlessngx_webhook_port=int(os.getenv('PAPERLESSNGX_WEBHOOK_PORT') or 0),
    paperlessngx_expense_tag_id=int(os.getenv('PAPERLESSNGX_EXPENSE_TAG_ID') or 0),
    paperlessngx_revenue_tag_id=int(os.getenv('PAPERLESSNGX_REVENUE_TAG_ID') or 0),
    paperlessngx_synced_tag_id=int(os.getenv('PAPERLESSNGX_SYNCED_TAG_ID') or 0),
    sevdesk_token=os.getenv('SEVDESK_TOKEN') or 0,
    sevdesk_tag=os.getenv('SEVDESK_TAG') or "",
    run_interval=int(os.getenv('RUN_INTERVAL')) or 300,
)


def paperlessngx_get(path: string) -> Response:
    return requests.get(
        config.paperlessngx_url + path,
        allow_redirects=False,
        headers={
            "Authorization": "Token " + config.paperlessngx_token
        }
    )


def paperlessngx_patch(path: string, data: dict) -> Response:
    return requests.patch(
        config.paperlessngx_url + path,
        allow_redirects=False,
        headers={
            "Authorization": "Token " + config.paperlessngx_token
        },
        json=data
    )


def paperlessngx_expense_revenue_lookup(trigger_tag_id: int) -> list:
    # all documents having the trigger tag, but not (yet) the synced tag
    documents = []
    page = 1
    while True:
        response = paperlessngx_get(
            "/api/documents/?tags__id__all=" + str(trigger_tag_id) +
            "&tags__id__none=" + str(config.paperlessngx_synced_tag_id) +
            "&fields=id,tags" +
            "&page_size=100" +
            "&page=" + str(page)
        )
        if response.status_code != 200:
            print("Looking up documents with tag " + str(trigger_tag_id) +
                  " failed (HTTP " + str(response.status_code) + ")")
            break

        data = json.loads(response.content)
        documents += data['results']
        if not data.get('next'):
            break

        page += 1

    return documents


def paperlessngx_mark_synced(document_id: int, known_tags: list) -> bool:
    # read the current tags right before changing them, to not overwrite changes made in the meantime
    tags = known_tags
    response = paperlessngx_get("/api/documents/" + str(document_id) + "/?fields=id,tags")
    if response.status_code == 200:
        tags = json.loads(response.content)['tags']

    if config.paperlessngx_synced_tag_id in tags:
        return True

    response = paperlessngx_patch(
        "/api/documents/" + str(document_id) + "/",
        {"tags": tags + [config.paperlessngx_synced_tag_id]}
    )

    return response.status_code == 200


def paperlessngx_upload_expenses_and_revenues():
    trigger_tags = [
        (config.paperlessngx_expense_tag_id, "C", "expense"),
        (config.paperlessngx_revenue_tag_id, "D", "revenue"),
    ]

    for trigger_tag_id, credit_debit, label in trigger_tags:
        if not trigger_tag_id:
            continue

        for document in paperlessngx_expense_revenue_lookup(trigger_tag_id):
            document_id = document['id']

            if document_id in expense_revenue_uploaded_document_ids:
                # uploaded before, but the synced tag could not be set: never upload twice
                continue

            if (config.paperlessngx_expense_tag_id in document['tags']
                    and config.paperlessngx_revenue_tag_id in document['tags']):
                print("Skipping " + str(document_id) + ": it has both the expense and the revenue tag")
                continue

            print("Downloading " + str(document_id))
            response = paperlessngx_get(
                "/api/documents/" + str(document_id) + "/download/"
            )
            if response.status_code != 200:
                print("- failed (HTTP " + str(response.status_code) + ")")
                continue

            file = Path("workdir/tagged_" + str(document_id) + ".pdf")
            file.write_bytes(response.content)

            print("Uploading " + str(document_id) + " as " + label)
            try:
                uploaded = sevdesk_upload_file(str(file), credit_debit)
            finally:
                file.unlink()

            if not uploaded:
                continue

            expense_revenue_uploaded_document_ids.add(document_id)
            if not paperlessngx_mark_synced(document_id, document['tags']):
                print("- WARNING: uploaded, but the synced tag could not be set. " +
                      "The document will not be uploaded again until this tool is restarted.")


def paperlessngx_lookup_new_documents():
    global last_downloaded_document_id

    # lookup documents
    lookup_url = ("/api/documents/?query=added:%5B-1%20week%20to%20now%5D" +
                  "&sort=created" +
                  "&reverse=1")

    if config.paperlessngx_filter_tag_id:
        lookup_url += "&tags__id__all=" + config.paperlessngx_filter_tag_id

    if config.paperlessngx_filter_document_type_id:
        lookup_url += "&document_type__id__in=" + config.paperlessngx_filter_document_type_id

    response = paperlessngx_get(
        lookup_url
    )
    data = json.loads(response.content)
    new_document_ids = sorted(data['all'])
    if last_downloaded_document_id == 0:
        if len(new_document_ids):
            last_downloaded_document_id = new_document_ids[len(new_document_ids) - 1]
            print("Connection successful, start scanning for new documents after " + str(last_downloaded_document_id))

        return

    # download found documents
    for current_document_id in new_document_ids:
        if current_document_id <= last_downloaded_document_id:
            continue

        print("Downloading " + str(current_document_id))
        response = paperlessngx_get(
            "/api/documents/" + str(current_document_id) + "/download/"
        )
        file = Path("workdir/" + str(current_document_id) + ".pdf")
        file.write_bytes(response.content)

        last_downloaded_document_id = current_document_id


def sevdesk_upload_file(local_file_path: string, credit_debit: string = "C") -> bool:
    headers = {
        "Authorization": config.sevdesk_token,
        "Accept": "application/json",
    }

    # step 1: upload the file, sevDesk answers with an internal filename
    with open(local_file_path, 'rb') as read_file:
        response = requests.post(
            sevdesk_url + "/Voucher/Factory/uploadTempFile",
            headers=headers,
            files={"file": (os.path.basename(local_file_path), read_file)}
        )

    if response.status_code != 201:
        print("- upload failed (HTTP " + str(response.status_code) + "): " + response.text[:200])
        return False

    sevdesk_filename = response.json()["objects"]["filename"]

    # step 2: create a draft voucher with the uploaded file attached
    # credit_debit: "C" = credit (expense), "D" = debit (revenue)
    # note: sevDesk requires "voucherPosDelete" and "filename" to be the last two attributes, in that order
    response = requests.post(
        sevdesk_url + "/Voucher/Factory/saveVoucher",
        headers=headers,
        json={
            "voucher": {
                "objectName": "Voucher",
                "mapAll": True,
                "status": 50,
                "creditDebit": credit_debit,
                "voucherType": "VOU",
                "taxType": "default",
                "voucherDate": date.today().isoformat(),
            },
            "voucherPosSave": [],
            "voucherPosDelete": None,
            "filename": sevdesk_filename,
        }
    )

    if response.status_code != 201:
        print("- creating voucher failed (HTTP " + str(response.status_code) + "): " + response.text[:200])
        return False

    if config.sevdesk_tag:
        sevdesk_tag_voucher(response.json()["objects"]["voucher"]["id"])

    return True


def sevdesk_tag_voucher(voucher_id):
    # sevDesk creates the tag if it does not exist yet, otherwise the existing tag is used
    # a failure is only logged: the voucher itself has been created and must not be uploaded again
    try:
        response = requests.post(
            sevdesk_url + "/Tag/Factory/create",
            headers={
                "Authorization": config.sevdesk_token,
                "Accept": "application/json",
            },
            json={
                "name": config.sevdesk_tag,
                "object": {
                    "id": int(voucher_id),
                    "objectName": "Voucher",
                },
            }
        )
        if response.status_code not in (200, 201):
            print("- WARNING: voucher created, but tagging it failed (HTTP " + str(response.status_code) + "): " +
                  response.text[:200])
    except Exception as e:
        print(f"- WARNING: voucher created, but tagging it failed: {e}")


def sevdesk_upload_workdir():
    for file in glob.glob("workdir/*.pdf"):
        print("Uploading " + file)
        if sevdesk_upload_file(file):
            os.unlink(file)
        else:
            print("- failed")


class PaperlessNgxWebhookHandler(BaseHTTPRequestHandler):
    # noinspection PyPep8Naming
    def do_POST(self):
        content_length = int(self.headers['Content-Length'])
        if content_length <= 0:
            print(f"Invalid webhook request received")

            self.send_response(400)
            self.send_header('Content-type', 'text/plain')
            self.end_headers()
            self.wfile.write(b"Error: No data received")
            return

        pdf_data = self.rfile.read(content_length)
        if not pdf_data:
            print(f"Invalid webhook request received")

            self.send_response(400)
            self.send_header('Content-type', 'text/plain')
            self.end_headers()
            self.wfile.write(b"Error: Empty PDF data")
            return

        print(f"Webhook request received")

        timestamp = int(time.time())
        file = Path(f"workdir/webhook_{timestamp}.pdf")
        file.write_bytes(pdf_data)

        sevdesk_upload_workdir()

        self.send_response(200)
        self.send_header('Content-type', 'text/plain')
        self.end_headers()


def start_webhook_server(port: int):
    try:
        # noinspection PyTypeChecker
        server = HTTPServer(("", port), PaperlessNgxWebhookHandler)

        print(f"Webhook server started on port {port}, polling is disabled")
        server.serve_forever()

        return True
    except Exception as e:
        print(f"Failed to start webhook server: {e}")
        return False


def main():
    if not config.is_valid():
        print("Config invalid")
        print("- SEVDESK_TOKEN")

        print("and either")
        print("- PAPERLESSNGX_URL")
        print("- PAPERLESSNGX_TOKEN")

        print("or")
        print("- PAPERLESSNGX_WEBHOOK_PORT")

        print("and for uploading expenses/revenues by tag additionally")
        print("- PAPERLESSNGX_URL")
        print("- PAPERLESSNGX_TOKEN")
        print("- PAPERLESSNGX_SYNCED_TAG_ID")
        print("- PAPERLESSNGX_EXPENSE_TAG_ID and/or PAPERLESSNGX_REVENUE_TAG_ID")
        exit(1)

    if config.paperlessngx_webhook_port:
        start_webhook_server(config.paperlessngx_webhook_port)
    elif config.expense_revenue_enabled():
        print("Uploading expenses and revenues by tag enabled")
        if (str(config.paperlessngx_filter_tag_id) not in ("", "0")
                or str(config.paperlessngx_filter_document_type_id) not in ("", "0")):
            print("- PAPERLESSNGX_FILTER_TAG_ID and PAPERLESSNGX_FILTER_DOCUMENT_TYPE_ID are ignored")

        while True:
            try:
                paperlessngx_upload_expenses_and_revenues()
            except Exception as e:
                print(f"Uploading expenses and revenues by tag failed: {e}")

            time.sleep(config.run_interval)
    else:
        while True:
            paperlessngx_lookup_new_documents()
            sevdesk_upload_workdir()

            time.sleep(config.run_interval)


if __name__ == '__main__':
    main()
