# PaperlessNGX to sevDesk

Simplify and streamline your document management with the [PaperlessNGX](https://docs.paperless-ngx.com/)
to [sevDesk](https://sevdesk.de/) application. This lightweight and efficient tool automates the transfer of files from
PaperlessNGX to sevDesk, seamlessly integrating your document workflow. This application ensures that your expense
documents are accurately recorded and available in sevDesk.

Configuring the application is straightforward using environment variables. The flexibility of the configuration
empowers you to customize the application according to your document categorization preferences.

Installation is a breeze with Docker Compose, and the provided example clearly guides you through the setup process. The
application's continuous loop ensures that it consistently monitors for new documents, providing a hands-free solution
to keep your sevDesk account up-to-date. Take control of your document management, save time, and ensure accuracy with
the PaperlessNGX to sevDesk application.

## Configuration

The following environment variables are used for configuration

| Name                                 | Description                                                                |
|--------------------------------------|----------------------------------------------------------------------------|
| RUN_INTERVAL                         | **Optional:** How often to scan for new files (default: 300)               |
| PAPERLESSNGX_URL                     | **Optional:** The PaperlessNGX url (e.g. `https://paperle.ss`)             |
| PAPERLESSNGX_TOKEN                   | **Optional:** The PaperlessNGX token to be used for fetching new files     |
| PAPERLESSNGX_FILTER_TAG_ID           | **Optional:** The PaperlessNGX tag (ID) to filter documents for            |
| PAPERLESSNGX_FILTER_DOCUMENT_TYPE_ID | **Optional:** The PaperlessNGX document type (ID) to filter documents for  |
| PAPERLESSNGX_WEBHOOK_PORT            | **Optional:** Port to listen for PaperlessNGX webhooks (disabled if unset) |
| PAPERLESSNGX_EXPENSE_TAG_ID          | **Optional:** The tag (ID) of documents to upload as expense (see below)   |
| PAPERLESSNGX_REVENUE_TAG_ID          | **Optional:** The tag (ID) of documents to upload as revenue (see below)   |
| PAPERLESSNGX_SYNCED_TAG_ID           | **Optional:** The tag (ID) set after a successful upload (see below)       |
| SEVDESK_TOKEN                        | The sevDesk token to be used for uploading files                           |
| SEVDESK_TAG                          | **Optional:** Name of a sevDesk tag added to each uploaded voucher         |

You need to either specify `PAPERLESSNGX_URL` and `PAPERLESSNGX_TOKEN` or `PAPERLESSNGX_WEBHOOK_PORT` (see below).

## Polling vs. Webhooks

You can either poll for new documents (see `RUN_INTERVAL`) or you can use
[PaperlessNGX Webhooks](https://docs.paperless-ngx.com/usage/#workflow-action-webhook) (see `PAPERLESSNGX_WEBHOOK_PORT`)
which is more efficient.

### Polling

As long as you don't configure `PAPERLESSNGX_WEBHOOK_PORT`, the tool will use polling to check for new documents. You
can controll the intervall using `RUN_INTERVAL`.

### Expenses and revenues by tag

Decide per document whether it is uploaded to sevDesk as an expense or as a revenue, just by tagging it in
PaperlessNGX. This variant of polling is enabled as soon as you configure `PAPERLESSNGX_SYNCED_TAG_ID` together with
`PAPERLESSNGX_EXPENSE_TAG_ID` and/or `PAPERLESSNGX_REVENUE_TAG_ID` (in addition to `PAPERLESSNGX_URL` and
`PAPERLESSNGX_TOKEN`).

- Each document having the expense tag is uploaded to sevDesk as an expense voucher, each document having the revenue
  tag as a revenue voucher.
- After a successful upload the tool adds the synced tag to the document. Documents having the synced tag are never
  uploaded again. To upload a document once more, just remove its synced tag.
- It does not matter how old a document is or when it was tagged, and the state survives a restart of the tool.
- A document having both the expense and the revenue tag is skipped.
- `PAPERLESSNGX_FILTER_TAG_ID` and `PAPERLESSNGX_FILTER_DOCUMENT_TYPE_ID` are ignored in this mode.

The user of `PAPERLESSNGX_TOKEN` needs the permission to change documents, since the tool has to add the synced tag.

### Webhooks

PaperlessNGX supports webhooks. Once you define `PAPERLESSNGX_WEBHOOK_PORT`, the tool will be ready to be used with
webhooks. You can configure a webhook action like this:

- **Webhook-URL**: Configure the endpoint of this tool, e.g. `http://my-pc:3000`.
- **Webhook payload as JSON**: Should be disabled.
- **Include document**: Must be enabled.

**Important**: Whatever document will be sent to this endpoint, will be uploaded to sevDesk.

## Installation

You can easily run this as a docker compose project:

```yaml
services:
  worker:
    image: lippertsweb/paperlessngx-to-sevdesk:latest
    restart: unless-stopped
    environment:
      # You PaperlessNGX url (e.g. "https://paperle.ss" or "http://192.168.0.1:8080")
      PAPERLESSNGX_URL: "..."

      # You can get your PaperlessNGX token by clicking your icon (top-right on the screen) and select "Profile"
      PAPERLESSNGX_TOKEN: "..."

      # Optional: The tag to filter for (can help to seperate private and busines documents)
      # PAPERLESSNGX_FILTER_TAG_ID: 7

      # Optional: The document type id to filter for (probably you just want invoices to be uploaded)
      # PAPERLESSNGX_FILTER_DOCUMENT_TYPE_ID: 1

      # Optional: Port to listen for PaperlessNGX webhooks (disabled if unset)
      # PAPERLESSNGX_WEBHOOK_PORT: 3000

      # Optional: Expenses and revenues by tag (see above), replaces the two filters
      # PAPERLESSNGX_EXPENSE_TAG_ID: 8
      # PAPERLESSNGX_REVENUE_TAG_ID: 9
      # PAPERLESSNGX_SYNCED_TAG_ID: 10

      # You can get token from user management screen (https://my.sevdesk.de/admin/userManagement)
      SEVDESK_TOKEN: "..."

      # Optional: Name of a sevDesk tag which is added to each uploaded voucher (created if it does not exist)
      # SEVDESK_TAG: "Paperless"

      # Optional: Run all five minutes (5 minutes * 60 seconds = 300 seconds)
      # RUN_INTERVAL: 300
```

# Thanks

Many thanks to the [PaperlessNGX](https://github.com/paperless-ngx/paperless-ngx) team for the hard work and the nice
and stable open source project :)
